import {createOxygenFirebaseBridge} from "/auth/firebase/bridge.mjs";
import {authPostReferrer,mountNativeFirebaseForm,showLoginFailure,showResetCooldown,RESET_WAIT_MS} from "/auth/firebase/flow.mjs";
// Honor explicit guest theme choices; fresh accounts start in light mode.
// Backward-compatible fallback if an older standalone fixture lacks the
// synchronous same-origin appearance bootstrap.
if(!window.chatTPGAppearance)try {
  const theme=localStorage.getItem("oxygen-preview-theme");
  if(["light","dark","black","system"].includes(theme))document.documentElement.dataset.authTheme=theme;
} catch {}
// Remember a short-lived registered connector destination only. The
// authenticated workspace consumes it once; an auth success must not clear it.
const connectorIntentKey = "oxygen:connector-intent:v1";
const connectorIntentSlugs = new Set(["google-drive","gmail","google-calendar","outlook","github"]);
function clearConnectorIntent(){try{sessionStorage.removeItem(connectorIntentKey);}catch{}}
function reviewConnectorIntent(){
  try{
    const raw=sessionStorage.getItem(connectorIntentKey);
    if(!raw)return;
    const value=JSON.parse(raw), now=Date.now();
    if(!value || Object.keys(value).sort().join(",")!=="expiresAt,provider" ||
       !connectorIntentSlugs.has(value.provider) || !Number.isSafeInteger(value.expiresAt) ||
       value.expiresAt<=now || value.expiresAt>now+30*60*1000){clearConnectorIntent();return;}
    setTimeout(()=>{
      // Don't clear a later intent in the unlikely event the same tab replaced it.
      try{if(sessionStorage.getItem(connectorIntentKey)===raw)clearConnectorIntent();}catch{}
    },value.expiresAt-now);
  }catch{clearConnectorIntent();}
}
reviewConnectorIntent();
document.querySelectorAll('a[href="/oxygen-app/"]').forEach(link=>link.addEventListener("click",clearConnectorIntent));
const form=document.querySelector("form"), status=document.querySelector("#status");
// Each mode has its own SDK form binding. Re-enter a clean document after
// changing a supported fragment rather than reuse handlers closed over the
// old signup/login mode. Never treat an arbitrary fragment as a reset or a
// provider launch, and never carry an address/password into the new mode.
const authIntentKeys=["oxygen.auth.method.v1","oxygen.auth.email-handoff.v1","oxygen.auth.google-handoff.v1"];
const validModeHashes=["","#signup","#qr-phone","#qr-phone-signup"];
function clearModeHandoffs(){
  try{
    for(const key of authIntentKeys)sessionStorage.removeItem(key);
    sessionStorage.removeItem("oxygen.auth.redirect-view.v1");
    // The Firebase project ID is not fetched yet on an invalid initial
    // fragment. Clear only this app's per-project redirect marker namespace
    // in this tab. A normal, valid provider return never calls this cleanup.
    for(let i=sessionStorage.length-1;i>=0;i--){
      const key=sessionStorage.key(i);
      if(key?.startsWith("oxygen.google.redirect.v1."))sessionStorage.removeItem(key);
    }
  }catch{}
}
if(!validModeHashes.includes(location.hash)&&location.pathname==="/auth/firebase/login"&&!location.search){
  clearModeHandoffs();
  try{history.replaceState(null,"",location.pathname);}catch{}
}
const startingHash=location.hash;
const phoneModeHash=startingHash.startsWith("#qr-phone");

// The UI preference alone never launches or authorizes authentication.
let selectedMethod=null,explicitGoogleHandoff=false,handedEmail=null,authEntry="protected";
try {
  const key="oxygen.auth.method.v1", raw=sessionStorage.getItem(key);
  sessionStorage.removeItem(key);
  if(raw){
    const v=JSON.parse(raw),now=Date.now();
    if(["google","qr","apple","phone","email","reset"].includes(v.method)&&typeof v.signup==="boolean"&&v.signup===(location.hash==="#signup")&&["","#signup"].includes(location.hash)&&Number.isSafeInteger(v.expiresAt)&&v.expiresAt>now&&v.expiresAt<=now+120000){selectedMethod=v.method;authEntry="guest";}
  }
 }catch{}
// Consume the address-only preference once. It is neither an identity check
// nor a permission to request verification or submit credentials.
try{
  const key="oxygen.auth.email-handoff.v1",raw=sessionStorage.getItem(key);
  sessionStorage.removeItem(key);
  if(raw){
    const v=JSON.parse(raw),age=Date.now()-v.issuedAt;
    if(selectedMethod==="email"&&location.pathname==="/auth/firebase/login"&&!location.search&&
      ["","#signup"].includes(location.hash)&&document.referrer===location.origin+"/"&&
      performance.getEntriesByType("navigation")[0]?.type==="navigate"&&Object.keys(v).sort().join(",")==="address,issuedAt,signup"&&
      typeof v.signup==="boolean"&&v.signup===(location.hash==="#signup")&&Number.isSafeInteger(v.issuedAt)&&age>=0&&age<=30000&&
      typeof v.address==="string"&&v.address.length<=254&&/^[\x21-\x7e]+$/.test(v.address)&&/^\S+@[^\s@]+\.[^\s@]+$/.test(v.address))handedEmail=v.address;
  }
}catch{}
// Independently consume a fresh, exact first-party click handoff. Neither
// marker grants an identity/session, influences the selected Google account,
// or substitutes for the Firebase SDK and the strict server verification.
try{
  const key="oxygen.auth.google-handoff.v1",raw=sessionStorage.getItem(key);
  sessionStorage.removeItem(key);
  if(raw){
    const v=JSON.parse(raw),age=Date.now()-v.issuedAt;
    explicitGoogleHandoff=selectedMethod==="google"&&location.pathname==="/auth/firebase/login"&&!location.search&&
      ["","#signup"].includes(location.hash)&&document.referrer===location.origin+"/"&&
      performance.getEntriesByType("navigation")[0]?.type==="navigate"&&Object.keys(v).sort().join(",")==="issuedAt,signup"&&
      typeof v.signup==="boolean"&&v.signup===(location.hash==="#signup")&&Number.isSafeInteger(v.issuedAt)&&age>=0&&age<=15000;
  }
}catch{}

// Preserve only the harmless view choice in this own history entry. Refresh
// and browser Back must not rehydrate the general chooser, a private address,
// or an automatic provider launch. The actual SDK/session remains authoritative.
const ownAuthViewRoute=location.pathname==="/auth/firebase/login"&&!location.search&&["","#signup"].includes(location.hash);
function rememberAuthView(method){
  if(!ownAuthViewRoute||!["email","google"].includes(method))return;
  try{const old=history.state;history.replaceState({...((old&&typeof old==="object"&&!Array.isArray(old))?old:{}),
    oxygenAuthEntry:authEntry,oxygenAuthView:{method,signup:location.hash==="#signup"}},"",location.href);}catch{}
}
if(ownAuthViewRoute){
  try{
    const prior=history.state?.oxygenAuthView;
    if(!selectedMethod&&["guest","protected"].includes(history.state?.oxygenAuthEntry))authEntry=history.state.oxygenAuthEntry;
    if(!selectedMethod&&prior&&Object.keys(prior).sort().join(",")==="method,signup"&&["email","google"].includes(prior.method)&&
       typeof prior.signup==="boolean"&&prior.signup===(location.hash==="#signup"))selectedMethod=prior.method;
    if(selectedMethod)rememberAuthView(selectedMethod);
    else history.replaceState({...((history.state&&typeof history.state==="object")?history.state:{}),oxygenAuthEntry:authEntry},"",location.href);
  }catch{}
}


// Hash navigation and browser Back/Forward deliberately use a fresh form.
// pagehide below performs the existing verification/phone/QR cleanup. No
// new SDK calls, mail request or provider launch originate from a hash.
window.addEventListener("hashchange",()=>{
  if(location.pathname!=="/auth/firebase/login"||location.search)return;
  const next=location.hash;
  if(next===startingHash)return;
  const allowed=phoneModeHash?["#qr-phone","#qr-phone-signup"]:["","#signup","#login"];
  const target=allowed.includes(next)?(next==="#login"?"":next):(phoneModeHash?"#qr-phone":"");
  clearModeHandoffs();
  form.hidden=true;
  form.reset();
  form.elements.email.value=form.elements.password.value="";
  form.elements.password.type="password";
  document.querySelector("#profile-form").reset();
  document.querySelector("#phone-number").value=document.querySelector("#phone-code").value="";
  try{history.replaceState({oxygenAuthEntry:authEntry},"",location.pathname+target);}catch{}
  location.reload();
});

try {
  const response=await fetch("/auth/firebase/config",{credentials:"same-origin",cache:"no-store",redirect:"error"});
  if (!response.ok) throw new Error("Configuration unavailable");
  const config=await response.json(), flow=createOxygenFirebaseBridge(config);
  const qrPhone=["#qr-phone","#qr-phone-signup"].includes(location.hash);
  if(qrPhone)document.querySelector("#qr-phone-instructions").hidden=false;
  const signupMode=["#signup","#qr-phone-signup"].includes(location.hash) && typeof flow?.signup==="function";
  if(signupMode){document.title="Create your ChatTPG account";document.querySelector("#auth-title").textContent="Create your ChatTPG account";document.querySelector("#auth-email-mode").textContent="Create account by email";const login=document.querySelector("#return-login");login.hidden=false;
    login.addEventListener("click",event=>{event.preventDefault();location.hash=qrPhone?"#qr-phone":"";});
    form.querySelector("button[type=submit]").textContent="Create account";form.setAttribute("aria-label","Create your ChatTPG account");form.elements.password.autocomplete="new-password";document.querySelector("#signup-notice").hidden=false;}
  const passwordToggle=document.querySelector("#auth-password-toggle");
  const hidePassword=()=>{
    form.elements.password.type="password";
    if(passwordToggle){passwordToggle.setAttribute("aria-pressed","false");passwordToggle.setAttribute("aria-label","Show password");}
  };
  if(passwordToggle){
    passwordToggle.addEventListener("click",()=>{
      const reveal=form.elements.password.type==="password";
      form.elements.password.type=reveal?"text":"password";
      passwordToggle.setAttribute("aria-pressed",String(reveal));
      passwordToggle.setAttribute("aria-label",reveal?"Hide password":"Show password");
      form.elements.password.focus({preventScroll:true});
    });
  }
  form.addEventListener("submit",hidePassword,true);
  if (!mountNativeFirebaseForm({form,email:form.elements.email,password:form.elements.password,
       submit:form.querySelector("button[type=submit]"),status,flow,signupMode})) throw new Error("Sign-in disabled");
  const panel=document.querySelector("#verification-return"), check=document.querySelector("#check-verification"), cancel=document.querySelector("#cancel-verification"), send=document.querySelector("#send-verification"), instructions=document.querySelector("#verification-instructions");
  const create=document.querySelector("#create-account"), resetPassword=document.querySelector("#reset-password"), returnHome=document.querySelector("#auth-return-home"), watchBox=document.querySelector("#watch-verification"), defaultSend=document.querySelector("#send-default-verification"), setup=document.querySelector("#first-profile"), profileForm=document.querySelector("#profile-form");
  if(qrPhone)profileForm.querySelector("button[type=submit]").textContent="Continue to QR approval";
  let pending=false, checking=false, timer=null, mailAttempted=false, setupTimer=null, autoCheck=false, resetTimer=null;
  if(watchBox)watchBox.addEventListener("change",()=>{if(pending)autoCheck=watchBox.checked;});
  const signupAvailable=typeof flow.signup==="function";
  create.hidden=!signupAvailable||signupMode;
  resetPassword.hidden=signupMode||typeof flow.resetPassword!=="function";
  const clearResetTimer=()=>{if(resetTimer){clearTimeout(resetTimer);resetTimer=null;}};
  resetPassword.addEventListener("click",async()=>{
    if(typeof flow.resetPassword!=="function"||checking||resetPassword.disabled)return;
    const input=form.elements.email;
    hidePassword();form.elements.password.value="";
    if(!input.value.trim()||!input.validity.valid){status.textContent="Enter a valid email address to request a password reset.";input.focus();return;}
    const waitUntil=Date.now()+RESET_WAIT_MS;
    checking=true;resetPassword.disabled=true;status.textContent="Requesting password reset…";
    try{await flow.resetPassword(input.value.trim());}
    catch{/* Do not disclose account status or provider errors. */}
    finally{
      status.textContent="If an eligible account exists, check its inbox or spam folder for the reset link. After resetting, sign in to ChatTPG with your new password.";
      if(returnHome)returnHome.hidden=false;
      checking=false;clearResetTimer();
      showResetCooldown(resetPassword,waitUntil,{later:(fn,ms)=>{resetTimer=setTimeout(fn,ms);}});
    }
  });
  const showSetup=()=>{
    pending=false;clearTimeout(timer);panel.hidden=true;form.hidden=true;setup.hidden=false;profileForm.reset();
    status.textContent="Complete your first-time setup.";
    setupTimer=setTimeout(()=>{flow.cancelOnboarding?.();setup.hidden=true;profileForm.reset();restore("Sign in again to continue.");},240000);
    profileForm.elements.name.focus();
  };
  form.addEventListener("oxygen:setup",showSetup);
  const showPhoneReady=()=>{
    clearTimeout(timer);clearTimeout(setupTimer);pending=false;panel.hidden=setup.hidden=form.hidden=true;
    document.querySelector("#qr-phone-instructions").hidden=true;document.querySelector("#qr-phone-ready").hidden=false;
    document.querySelector("#auth-title").textContent="Return to QR approval";document.querySelector("#return-login").hidden=true;document.querySelector("#signup-notice").hidden=true;
    status.textContent="Phone sign-in complete. Your laptop has not been approved.";
    document.querySelector("#qr-close-tab").focus();
  };
  document.querySelector("#qr-close-tab").addEventListener("click",()=>{
    status.textContent="If this tab stays open, use your browser’s tab switcher to return to the QR approval tab.";
    window.close();
  });
  form.addEventListener("oxygen:qr-phone-ready",showPhoneReady);
  const google=document.querySelector("#google-login");
  google.hidden=typeof flow.googleLogin!=="function";
  let useRedirect=typeof flow.startGoogleRedirect==="function";
  const describeGoogle=()=>{const note=useRedirect?"Google opens in this tab.":"Google opens in a separate window.";google.title=note;google.setAttribute("aria-description",note);};
  describeGoogle();
  const offerPopup=()=>{useRedirect=false;describeGoogle();google.querySelector(".provider-label").textContent="Continue with Google in a popup";};
  // A cancelled navigation may restore this page from bfcache with the old tap still pending.
  window.addEventListener("pageshow",event=>{if(event.persisted && useRedirect && flow.hasGoogleRedirect?.())location.reload();});
  const launchGoogle=async(automatic=false)=>{
    if(checking||google.disabled||form.getAttribute("aria-busy")==="true"||typeof flow.googleLogin!=="function")return;
    // No programmatic popup. Only the reviewed, explicit guest handoff may
    // start a same-tab SDK redirect before displaying the full form again.
    if(automatic&&!useRedirect)return;
    checking=true;google.disabled=true;form.setAttribute("aria-busy","true");hidePassword();form.elements.password.value="";status.textContent=useRedirect?"Opening Google in this tab…":"Opening the Google sign-in window…";
    try{
      if(useRedirect&&ownAuthViewRoute){
        try{sessionStorage.setItem("oxygen.auth.redirect-view.v1",JSON.stringify({entry:authEntry,signup:location.hash==="#signup",issuedAt:Date.now()}));}catch{}
      }
      const result=useRedirect ? await flow.startGoogleRedirect() : await flow.googleLogin();
      if(result==="onboarding_required")showSetup();else if(result==="signed_in_for_qr")showPhoneReady();
      else if(automatic){offerPopup();status.textContent="If Google did not open, continue with the Google popup.";}
    }
    catch(error){try{sessionStorage.removeItem("oxygen.auth.redirect-view.v1");}catch{}if(["auth/popup-closed-by-user","auth/cancelled-popup-request"].includes(error?.code))clearConnectorIntent();if(useRedirect)offerPopup();showLoginFailure(status,error,"google");}
    finally{checking=false;google.disabled=false;form.removeAttribute("aria-busy");}
  };
  google.addEventListener("click",()=>launchGoogle());
  const apple=document.querySelector("#apple-login");
  apple.hidden=qrPhone||typeof flow.appleLogin!=="function";
  apple.addEventListener("click",async()=>{
    if(typeof flow.appleLogin!=="function"){status.textContent="Apple sign-in is not available yet. Choose another sign-in option.";return;}
    if(checking||apple.disabled)return;
    checking=true;apple.disabled=true;hidePassword();form.elements.password.value="";
    try{const result=await flow.appleLogin();if(result==="onboarding_required")showSetup();else if(result==="signed_in_for_qr")showPhoneReady();}
    catch(error){if(["auth/popup-closed-by-user","auth/cancelled-popup-request"].includes(error?.code))clearConnectorIntent();status.textContent="Apple sign-in was not completed. Try again or use your original sign-in method.";}
    finally{checking=false;apple.disabled=false;}
  });
  const phone=document.querySelector("#phone-login"), phonePanel=document.querySelector("#phone-panel"), codePanel=document.querySelector("#phone-code-panel"), number=document.querySelector("#phone-number"), code=document.querySelector("#phone-code"), requestCode=document.querySelector("#phone-request"), confirmCode=document.querySelector("#phone-confirm");
  phone.hidden=qrPhone||typeof flow.requestPhoneCode!=="function";
  const clearPhoneUI=()=>{flow.cancelPhone?.();phonePanel.hidden=true;codePanel.hidden=true;number.value=code.value="";};
  phone.addEventListener("click",()=>{if(typeof flow.requestPhoneCode!=="function"){status.textContent="Phone OTP is not available yet. Choose another sign-in option.";return;}if(checking||phone.hidden)return;form.hidden=true;hidePassword();form.elements.password.value="";phonePanel.hidden=false;status.textContent="Requesting a code sends your number to Google Firebase for sign-in and abuse prevention. Google may store it. Text-message rates may apply.";number.focus();});
  document.querySelector("#phone-cancel").addEventListener("click",()=>{if(checking)return;clearConnectorIntent();clearPhoneUI();restore("Phone sign-in cancelled.");});
  requestCode.addEventListener("click",async()=>{
    if(checking||requestCode.disabled)return;checking=true;requestCode.disabled=true;codePanel.hidden=true;code.value="";
    try{
      const result=await flow.requestPhoneCode(number.value.trim(),"phone-recaptcha");
      codePanel.hidden=result!=="phone_code_requested";
      status.textContent=({phone_code_requested:"Enter the verification code.",phone_invalid:"Use an international phone number.",phone_cooldown:"Wait before requesting another code.",phone_request_unknown:"Code delivery is not confirmed. Wait before trying again."})[result]||"Could not request a code.";
    }catch{status.textContent="Could not request a code. Wait before trying again.";}
    finally{checking=false;requestCode.disabled=false;}
  });
  confirmCode.addEventListener("click",async()=>{
    if(checking)return;checking=true;confirmCode.disabled=true;
    try{
      const result=await flow.confirmPhoneCode(code.value);
      if(result==="onboarding_required"){clearPhoneUI();showSetup();}
      else if(result==="phone_code_invalid")status.textContent="Check your verification code.";
      else if(result!=="signed_in"){codePanel.hidden=true;status.textContent="Code expired or sign-in incomplete. Request a new code when ready.";}
    }catch{codePanel.hidden=true;status.textContent="Phone sign-in was not completed.";}
    finally{code.value="";checking=false;confirmCode.disabled=false;}
  });
  const qr=document.querySelector("#qr-login"),qrPanel=document.querySelector("#qr-panel"),qrImage=document.querySelector("#qr-picture"),qrCode=document.querySelector("#qr-code"),qrCancel=document.querySelector("#qr-cancel");
  qr.hidden=qrPhone||config.qrEnabled!==true;
  // Unconfigured providers are informational only; no simulated login or OTP.
  const providerAvailability=document.querySelector("#auth-provider-availability");
  const unavailable=[];
  if(!qrPhone && apple.hidden)unavailable.push("Apple");
  if(!qrPhone && phone.hidden)unavailable.push("Phone");
  providerAvailability.hidden=!unavailable.length;
  providerAvailability.textContent=unavailable.length?unavailable.join(" and ")+" sign-in unavailable.":"";
  const unavailableInfo=document.querySelector("#auth-unavailable-info");
  unavailableInfo.hidden=!unavailable.length;
  for(const [method,label] of [["apple","Apple sign-in"],["phone","Phone verification code sign-in"]]){
    const button=document.querySelector("#"+method+"-unavailable");
    button.hidden=!unavailable.includes(method==="apple"?"Apple":"Phone");
    button.onclick=()=>{status.textContent=label+" is currently unavailable. Choose another sign-in method.";};
  }

  for (const [button,available] of [[apple,typeof flow.appleLogin==="function"],[phone,typeof flow.requestPhoneCode==="function"],[qr,config.qrEnabled===true]]) {
    button.querySelector(".availability").hidden=available;
    if(!available)button.setAttribute("aria-label",button.querySelector("span").textContent+", unavailable");
  }
  const qrLabel=qr.querySelector(".provider-label"),qrTime=document.querySelector("#qr-time");
  let qrGrant=null,qrTimer=null,qrClock=null,qrExpiry=0,qrPolling=false;
  const showTime=()=>{const n=Math.max(0,Math.ceil((qrExpiry-Date.now())/1000));qrTime.textContent=Math.floor(n/60)+":"+String(n%60).padStart(2,"0");};
  const qrRequest=async(path,payload)=>fetch("/auth/qr/"+path,{method:"POST",credentials:"same-origin",mode:"same-origin",cache:"no-store",redirect:"error",...authPostReferrer,headers:{"Content-Type":"application/json","X-Oxygen-Auth":"1"},body:JSON.stringify(payload)});
  const clearQR=()=>{const old=qrGrant;qrGrant=null;clearInterval(qrClock);clearTimeout(qrTimer);qrTimer=null;qrPanel.hidden=true;qrImage.removeAttribute("src");qrCode.textContent="";return old;};
  const qrEnded=(message,restart=true)=>{clearQR();restore(message);qrLabel.textContent=restart?"Get a new QR code":"Continue with QR code";qr.focus();};
  const pollQR=async()=>{
    const current=qrGrant;if(!current||qrPolling)return;
    if(Date.now()>=qrExpiry){qrEnded("This QR code expired. Stay signed in on your phone and scan a new code.");return;}
    qrPolling=true;
    try{
      const response=await qrRequest("redeem",current);
      if(qrGrant!==current)return;
      const data=await response.json();
      if(response.ok&&data.state==="approved"){clearQR();location.replace("/");return;}
      if(!response.ok||data.state!=="pending"){qrEnded("This QR request ended. Get a new code to start again.");return;}
      qrTimer=setTimeout(pollQR,3000);
    }catch{if(qrGrant===current){qrEnded("The QR result could not be confirmed. Check your connection before starting again.");}}
    finally{qrPolling=false;}
  };
  qr.addEventListener("click",async()=>{
    if(config.qrEnabled!==true){status.textContent="QR sign-in is not available yet.";return;}
    if(checking||qrGrant)return;checking=true;qr.disabled=true;qrLabel.textContent="Continue with QR code";
    try{
      const response=await qrRequest("create",{}),data=await response.json();
      if(!response.ok||!Number.isInteger(data.expiresIn)||data.expiresIn<1||data.expiresIn>120||!/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(data.image)||!/^\d{8}$/.test(data.code))throw Error();
      form.elements.password.value="";hidePassword();qrGrant={ticket:data.ticket,secret:data.secret};qrExpiry=Date.now()+data.expiresIn*1000;
      showTime();qrClock=setInterval(showTime,1000);qrImage.src=data.image;qrCode.textContent=data.code;form.hidden=true;qrPanel.hidden=false;status.textContent="Waiting for explicit approval on your signed-in device.";
      qrTimer=setTimeout(pollQR,3000);
    }catch{qrEnded("Could not start QR sign-in. Wait before requesting a new code.");}
    finally{checking=false;qr.disabled=false;if(!form.hidden)qr.focus();}
  });
  qrCancel.addEventListener("click",async()=>{
    // No cancel versus in-flight redeem race: disable while polling and offer a retry.
    if(qrPolling){status.textContent="Checking approval. Try cancel again in a moment.";return;}
    clearConnectorIntent();const grant=clearQR();let confirmed=false;
    if(grant){try{confirmed=(await qrRequest("cancel",grant)).ok;}catch{}}
    qrEnded(confirmed?"QR sign-in cancelled.":"Stopped watching this code. Cancellation was not confirmed; do not approve the old request.",!confirmed);
  });
  create.addEventListener("click",()=>{
    if(!signupAvailable||checking)return;
    hidePassword();form.elements.password.value="";
    location.hash=qrPhone?"#qr-phone-signup":"#signup";
  });
  profileForm.addEventListener("submit",async event=>{
    event.preventDefault();if(checking||!profileForm.reportValidity())return;
    checking=true;
    try{
      const result=await flow.finishOnboarding({name:profileForm.elements.name.value,birthday:profileForm.elements.birthday.value,acknowledged:profileForm.elements.acknowledged.checked});
      if(result==="invalid_setup")status.textContent="Check your name, date of birth and confirmation.";
      else if(result==="sign_in_again"){setup.hidden=true;profileForm.reset();restore("Sign in again to continue.");}
      else if(result==="signed_in_for_qr"){profileForm.reset();showPhoneReady();}
      else if(result==="signed_in")profileForm.reset();
    }catch{status.textContent="Could not confirm your profile. Sign in again if needed.";}
    finally{checking=false;}
  });
  document.querySelector("#cancel-profile").addEventListener("click",()=>{
    if(checking)return;clearConnectorIntent();clearTimeout(setupTimer);flow.cancelOnboarding?.();setup.hidden=true;profileForm.reset();restore("Setup cancelled. Sign in again.");
  });
  const restore=(message)=>{pending=false;clearTimeout(timer);panel.hidden=true;send.hidden=true;defaultSend.hidden=true;form.hidden=false;status.textContent=message;};
  function showVerification(fresh=false){
    pending=true;mailAttempted=false;autoCheck=fresh||Boolean(watchBox?.checked);if(watchBox)watchBox.checked=autoCheck;instructions.textContent="Verify using your existing email link, then return to this tab. No new email was sent.";form.hidden=true;panel.hidden=false;send.hidden=typeof flow.sendVerificationEmail!=="function";send.disabled=false;defaultSend.hidden=typeof flow.sendDefaultVerification!=="function";defaultSend.disabled=false;status.textContent="Waiting for email verification.";if(!send.hidden&&!defaultSend.hidden)instructions.textContent="Choose ChatTPG or Firebase verification email, or use an existing link. Return here to check verification.";
    check.focus();
    timer=setTimeout(()=>{void flow.cancelVerification().catch(()=>{});restore("Verification window expired. Sign in again.");},240000);
    // Creating a new account explicitly requests a single verification email. Never resend on returning login or focus.
    if(fresh)queueMicrotask(()=>{if(!pending||mailAttempted)return;if(!send.hidden)send.click();else if(!defaultSend.hidden)defaultSend.click();});
  }
  form.addEventListener("oxygen:verification-pending",()=>showVerification(false));
  form.addEventListener("oxygen:signup-verification-pending",()=>showVerification(true));
  async function verify(){
    if(!pending||checking)return;
    checking=true;check.disabled=true;cancel.disabled=true;send.disabled=true;
    try{
      const result=await flow.checkVerification();
      if(result==="verification_pending")status.textContent="Email is not verified yet. Try again when ready.";
      else if(result==="onboarding_required")showSetup();
      else if(result==="signed_in_for_qr")showPhoneReady();
      else if(result!=="signed_in")restore("Sign in again to continue.");
    }catch{restore("Could not confirm this account. Sign in again.");}
    finally{checking=false;check.disabled=false;cancel.disabled=false;send.disabled=defaultSend.disabled=mailAttempted;}
  }
  send.addEventListener("click",async()=>{
    if(!pending||checking||mailAttempted||typeof flow.sendVerificationEmail!=="function")return;
    checking=true;mailAttempted=true;defaultSend.disabled=true;status.textContent="Requesting verification email…";instructions.textContent="Use your verification email, then return here. Check your inbox before requesting another email.";send.disabled=check.disabled=cancel.disabled=true;
    try{
      const result=await flow.sendVerificationEmail();
      if(!pending)return;
      status.textContent=({
        mail_accepted:"Verification email request accepted. Check your inbox and then Check verification.",
        mail_cooldown:"Please wait before requesting another email. You can still check verification.",
        mail_unavailable:"Custom verification email is unavailable. Use your existing verification link or sign in again.",
        mail_unknown:"Email delivery is not confirmed. Check your inbox before requesting again.",
        already_verified:"Email is already verified. Choose Check verification.",
        sign_in_again:"Verification window expired. Sign in again.",
        verification_check_failed:"Could not check your account. Use an existing verification link or sign in again."
      })[result]||"Email delivery is not confirmed. Check your inbox before requesting again.";
      if(result==="mail_unavailable"&&!defaultSend.hidden){mailAttempted=false;defaultSend.disabled=false;status.textContent="ChatTPG verification email is unavailable. You can explicitly request a Firebase email instead."; }
      if(result==="sign_in_again")restore(status.textContent);
    }catch{if(pending)status.textContent="Email delivery is not confirmed. Check your inbox before requesting again.";}
    finally{checking=false;check.disabled=cancel.disabled=false;send.disabled=true;}
  });
  defaultSend.addEventListener("click",async()=>{
    if(!pending||checking||mailAttempted||!signupAvailable)return;
    checking=true;mailAttempted=true;defaultSend.disabled=send.disabled=check.disabled=cancel.disabled=true;status.textContent="Requesting verification email…";
    instructions.textContent="Check your verification email, then return here.";
    try{
      const result=await flow.sendDefaultVerification();
      if(pending)status.textContent=result==="mail_accepted"?"Firebase verification email requested. Check your inbox.":result==="already_verified"?"Email is already verified. Choose Check verification.":"Email delivery is not confirmed. Check your inbox before requesting again.";
    }catch{if(pending)status.textContent="Email delivery is not confirmed. Check your inbox before requesting again.";}
    finally{checking=false;check.disabled=cancel.disabled=false;}
  });
  check.addEventListener("click",verify);
  cancel.addEventListener("click",async()=>{clearConnectorIntent();try{await flow.cancelVerification();}catch{}restore("Verification check cancelled. Sign in again.");});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden&&autoCheck)void verify();});
  window.addEventListener("focus",()=>{if(autoCheck)void verify();});
  window.addEventListener("pagehide",()=>{clearResetTimer();flow.cancelOnboarding?.();clearPhoneUI();clearQR();profileForm.reset();hidePassword();form.elements.password.value="";form.elements.email.value="";void flow.cancelVerification().catch(()=>{});});
  window.addEventListener("pageshow",event=>{if(event.persisted&&selectedMethod==="email")location.reload();});
  const returnGuestMethods=()=>{
    if(checking||form.getAttribute("aria-busy")==="true")return;
    hidePassword();form.elements.password.value=form.elements.email.value="";
    try{
      for(const key of ["oxygen.auth.method.v1","oxygen.auth.google-handoff.v1","oxygen.auth.email-handoff.v1"])sessionStorage.removeItem(key);
      sessionStorage.setItem("oxygen.auth.return-picker.v1",JSON.stringify({signup:signupMode,issuedAt:Date.now()}));
    }catch{}
    if(authEntry==="protected"&&ownAuthViewRoute){
      try{sessionStorage.removeItem("oxygen.auth.return-picker.v1");history.replaceState({oxygenAuthEntry:"protected"},"",location.href);}catch{}
      location.reload();
    }else location.replace("/oxygen-app/");
  };
  const returningGoogle=useRedirect&&flow.hasGoogleRedirect();
  if(returningGoogle&&!qrPhone&&ownAuthViewRoute){
    try{
      const key="oxygen.auth.redirect-view.v1",raw=sessionStorage.getItem(key);sessionStorage.removeItem(key);
      if(raw){const v=JSON.parse(raw),age=Date.now()-v.issuedAt;
        if(Object.keys(v).sort().join(",")==="entry,issuedAt,signup"&&["guest","protected"].includes(v.entry)&&
           v.signup===(location.hash==="#signup")&&Number.isSafeInteger(v.issuedAt)&&age>=0&&age<=600000)authEntry=v.entry;}
    }catch{}
    selectedMethod="google";rememberAuthView("google");
  }else{try{sessionStorage.removeItem("oxygen.auth.redirect-view.v1");}catch{}}
  const googleOnly=selectedMethod==="google"&&!google.hidden&&!qrPhone;
  if(googleOnly){
    // Returning from a cancelled reviewed provider attempt must also keep
    // this same purpose-specific Google surface, not reveal other fields.
    for(const item of form.querySelectorAll(".provider-list > button:not(#google-login),.auth-divider,#auth-email-mode,.auth-field,#auth-provider-availability,#auth-unavailable-info,#signup-notice,.auth-links > *,button[type=submit]"))item.hidden=true;
    form.elements.email.disabled=form.elements.password.disabled=true;
    const others=document.createElement("button");others.type="button";others.textContent="Other sign-in methods";
    form.querySelector(".auth-links").append(others);others.onclick=returnGuestMethods;
  }
  if(returningGoogle){
    status.textContent="Finishing Google sign-in…";
    let result;
    try {result=await flow.finishGoogleRedirect();}
    catch(error){form.hidden=false;offerPopup();showLoginFailure(status,error,"google");}
    if(result==="onboarding_required")showSetup();
    else if(result==="signed_in_for_qr")showPhoneReady();
    else if(result==="no_redirect"){form.hidden=false;offerPopup();status.textContent="Choose a sign-in method to continue.";}
  }else{
    if(googleOnly){
      if(explicitGoogleHandoff&&useRedirect&&config.googleRedirectEnabled===true&&config.expectedOrigin===location.origin){
        // The guest click already selected Google. The secure auth route
        // remains in place to run Firebase's reviewed redirect implementation.
        document.title="Connecting to Google · ChatTPG";
        await launchGoogle(true);
        document.title=signupMode?"Create your ChatTPG account":"Log in to ChatTPG";
        form.hidden=false;
      }else{form.hidden=false;status.textContent="Continue with Google to sign in to your ChatTPG account.";}
      google.focus({preventScroll:false});
    }else {
    form.hidden=false;status.textContent="";
    // Protected feature/direct auth is a different entry surface: display
    // genuine method options and the address first, not a raw password form.
    // A guest email selection skips those repeated provider choices.
    if(selectedMethod==="email"||selectedMethod==="reset"||(!selectedMethod&&ownAuthViewRoute&&!qrPhone)){
      const email=form.elements.email, password=form.elements.password, field=password.closest(".auth-field");
      const submit=form.querySelector("button[type=submit]"), submitLabel=submit.textContent;
      const passwordHelp=document.querySelector("#auth-password-help");
      let step=1;
      const change=document.createElement("button");change.type="button";change.textContent="Change email";change.className="auth-edit-address";change.hidden=true;
      // Place the explicit edit beside the read-only address on the owned
      // password screen, not among unrelated footer actions.
      email.closest(".auth-field").insertBefore(change,email);
      const others=document.createElement("button");others.type="button";others.textContent="Other sign-in methods";
      form.querySelector(".auth-links").prepend(others);
      const gateChoices=authEntry==="protected";
      const choices=[...form.querySelectorAll(".provider-list,.auth-divider,#auth-provider-availability,#auth-unavailable-info")].map(node=>({node,hidden:node.hidden}));
      const toggleChoices=show=>choices.forEach(({node,hidden})=>node.hidden=!show||hidden);
      // Layout state only. The initial protected gate offers actual methods
      // and clearly labelled availability information in one readable list.
      // Keep the separate password, QR approval and provider-return screens
      // untouched; moving info controls never enables a provider.
      const mode=form.querySelector("#auth-email-mode"),appleInfo=form.querySelector("#apple-unavailable"),phoneInfo=form.querySelector("#phone-unavailable");
      const protectedChoices=show=>{
        if(!gateChoices)return;
        form.toggleAttribute("data-protected-choices",show);
        mode.hidden=show;
        if(show){
          providerAvailability.hidden=true; // each visible info row already states availability
          if([google,apple,phone,qr].some(button=>!button.hidden)){
            apple.after(appleInfo);phone.after(phoneInfo);
            unavailableInfo.hidden=true;
          }
        }else unavailableInfo.append(appleInfo,phoneInfo);
      };
      const first=(focus=true)=>{
        step=1;form.removeAttribute("data-owned-password");email.readOnly=false;password.value="";hidePassword();password.disabled=true;field.hidden=true;
        toggleChoices(gateChoices);protectedChoices(gateChoices);others.hidden=gateChoices;change.hidden=true;submit.textContent="Continue with email";
        status.textContent="";if(focus)email.focus();
      };
      const second=()=>{
        step=2;form.setAttribute("data-owned-password","");email.readOnly=true;field.hidden=false;password.disabled=false;change.hidden=false;
        protectedChoices(false);toggleChoices(false);others.hidden=false;submit.textContent=submitLabel;
        // Focus, the account-purpose heading, field label and credential
        // warning provide the instruction without a duplicate status box.
        // Real authentication errors/progress still populate the live status.
        status.textContent="";
        password.setAttribute("aria-describedby",passwordHelp.id);password.focus();
      };
      change.onclick=()=>first();
      others.onclick=gateChoices?()=>{if(checking)return;email.value="";first();}:returnGuestMethods;
      form.addEventListener("submit",event=>{
        if(step!==1)return;
        event.preventDefault();event.stopImmediatePropagation();
        if(!email.reportValidity())return;
        second();
      },true);
      // Display a validated address from the immediate own navigation only;
      // the separate password submit still performs the genuine Firebase auth.
      if(handedEmail!==null&&config.expectedOrigin===location.origin){
        email.value=handedEmail;handedEmail=null;
        if(email.validity.valid)second();else{email.value="";first();}
      }else if(selectedMethod==="reset"&&!signupMode){
        first(true);
        status.textContent="Enter your email address, then choose Forgot password? to request a reset link.";
      }else first(!gateChoices);
    }
    const target=selectedMethod==="google"?document.querySelector("#google-login"):selectedMethod==="qr"?document.querySelector("#qr-login"):selectedMethod==="apple"?document.querySelector("#apple-login"):selectedMethod==="phone"?document.querySelector("#phone-login"):null;
    if(target&&!target.hidden&&!target.disabled)target.focus({preventScroll:false});
    }
  }
} catch { status.textContent="ChatTPG sign-in is unavailable right now."; }
