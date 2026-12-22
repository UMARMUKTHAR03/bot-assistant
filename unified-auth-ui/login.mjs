import {createOxygenFirebaseBridge} from "/auth/firebase/bridge.mjs";
import {mountNativeFirebaseForm} from "/auth/firebase/flow.mjs";
const form=document.querySelector("form"), status=document.querySelector("#status");
try {
  const response=await fetch("/auth/firebase/config",{credentials:"same-origin",cache:"no-store",redirect:"error"});
  if (!response.ok) throw new Error("Configuration unavailable");
  const config=await response.json(), flow=createOxygenFirebaseBridge(config);
  const signupMode=location.hash==="#signup" && typeof flow?.signup==="function";
  if(signupMode){document.querySelector("#auth-title").textContent="Create your Oxygen account";const login=document.querySelector("#return-login");login.hidden=false;
    login.addEventListener("click",event=>{event.preventDefault();history.replaceState(null,"","/auth/firebase/login");location.reload();});
    form.querySelector("button").textContent="Create account";form.setAttribute("aria-label","Create your Oxygen account");}
  if (!mountNativeFirebaseForm({form,email:form.elements.email,password:form.elements.password,
       submit:form.querySelector("button"),status,flow,signupMode})) throw new Error("Sign-in disabled");
  const panel=document.querySelector("#verification-return"), check=document.querySelector("#check-verification"), cancel=document.querySelector("#cancel-verification"), send=document.querySelector("#send-verification"), instructions=document.querySelector("#verification-instructions");
  const create=document.querySelector("#create-account"), resetPassword=document.querySelector("#reset-password"), defaultSend=document.querySelector("#send-default-verification"), setup=document.querySelector("#first-profile"), profileForm=document.querySelector("#profile-form");
  let pending=false, checking=false, timer=null, mailAttempted=false, setupTimer=null;
  const signupAvailable=typeof flow.signup==="function";
  create.hidden=!signupAvailable||signupMode;
  resetPassword.hidden=signupMode||typeof flow.resetPassword!=="function";
  resetPassword.addEventListener("click",async()=>{
    if(typeof flow.resetPassword!=="function"||checking||resetPassword.disabled)return;
    const input=form.elements.email;
    form.elements.password.value="";
    if(!input.value.trim()||!input.validity.valid){status.textContent="Enter a valid email address to request a password reset.";input.focus();return;}
    checking=true;resetPassword.disabled=true;
    try{await flow.resetPassword(input.value.trim());}
    catch{/* Do not disclose account status or provider errors. */}
    finally{
      status.textContent="If an eligible account exists, check its inbox for password reset instructions. Please wait before requesting again.";
      checking=false;setTimeout(()=>{resetPassword.disabled=false;},60000);
    }
  });
  const showSetup=()=>{
    pending=false;clearTimeout(timer);panel.hidden=true;form.hidden=true;setup.hidden=false;profileForm.reset();
    status.textContent="Complete your first-time setup.";
    setupTimer=setTimeout(()=>{flow.cancelOnboarding?.();setup.hidden=true;profileForm.reset();restore("Sign in again to continue.");},240000);
    profileForm.elements.name.focus();
  };
  form.addEventListener("oxygen:setup",showSetup);
  const google=document.querySelector("#google-login");
  google.hidden=typeof flow.googleLogin!=="function";
  google.addEventListener("click",async()=>{
    if(checking||google.disabled||typeof flow.googleLogin!=="function")return;
    checking=true;google.disabled=true;form.elements.password.value="";
    try{const result=await flow.googleLogin();if(result==="onboarding_required")showSetup();}
    catch{status.textContent="Google sign-in was not completed. Try again or use your original sign-in method.";}
    finally{checking=false;google.disabled=false;}
  });
  const apple=document.querySelector("#apple-login");
  apple.hidden=false;
  apple.addEventListener("click",async()=>{
    if(typeof flow.appleLogin!=="function"){status.textContent="Apple sign-in is not available yet. Choose another sign-in option.";return;}
    if(checking||apple.disabled)return;
    checking=true;apple.disabled=true;form.elements.password.value="";
    try{const result=await flow.appleLogin();if(result==="onboarding_required")showSetup();}
    catch{status.textContent="Apple sign-in was not completed. Try again or use your original sign-in method.";}
    finally{checking=false;apple.disabled=false;}
  });
  const phone=document.querySelector("#phone-login"), phonePanel=document.querySelector("#phone-panel"), codePanel=document.querySelector("#phone-code-panel"), number=document.querySelector("#phone-number"), code=document.querySelector("#phone-code"), requestCode=document.querySelector("#phone-request"), confirmCode=document.querySelector("#phone-confirm");
  phone.hidden=false;
  const clearPhoneUI=()=>{flow.cancelPhone?.();phonePanel.hidden=true;codePanel.hidden=true;number.value=code.value="";};
  phone.addEventListener("click",()=>{if(typeof flow.requestPhoneCode!=="function"){status.textContent="Phone OTP is not available yet. Choose another sign-in option.";return;}if(checking||phone.hidden)return;form.hidden=true;form.elements.password.value="";phonePanel.hidden=false;status.textContent="Requesting a code sends your number to Google Firebase for sign-in and abuse prevention. Google may store it. Text-message rates may apply.";number.focus();});
  document.querySelector("#phone-cancel").addEventListener("click",()=>{if(checking)return;clearPhoneUI();restore("Phone sign-in cancelled.");});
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
  qr.hidden=false;
  let qrGrant=null,qrTimer=null,qrExpiry=0,qrPolling=false;
  const qrRequest=async(path,payload)=>fetch("/auth/qr/"+path,{method:"POST",credentials:"same-origin",mode:"same-origin",cache:"no-store",redirect:"error",headers:{"Content-Type":"application/json","X-Oxygen-Auth":"1"},body:JSON.stringify(payload)});
  const clearQR=()=>{const old=qrGrant;qrGrant=null;clearTimeout(qrTimer);qrTimer=null;qrPanel.hidden=true;qrImage.removeAttribute("src");qrCode.textContent="";return old;};
  const pollQR=async()=>{
    const current=qrGrant;if(!current||qrPolling)return;
    if(Date.now()>=qrExpiry){clearQR();restore("QR sign-in expired. Request a new code.");return;}
    qrPolling=true;
    try{
      const response=await qrRequest("redeem",current);
      if(qrGrant!==current)return;
      const data=await response.json();
      if(response.ok&&data.state==="approved"){clearQR();location.replace("/");return;}
      if(!response.ok||data.state!=="pending"){clearQR();restore("QR sign-in ended. Request a new code.");return;}
      qrTimer=setTimeout(pollQR,3000);
    }catch{if(qrGrant===current){clearQR();restore("QR sign-in was not confirmed.");}}
    finally{qrPolling=false;}
  };
  qr.addEventListener("click",async()=>{
    if(config.qrEnabled!==true){status.textContent="QR sign-in is not available yet.";return;}
    if(checking||qrGrant)return;checking=true;qr.disabled=true;
    try{
      const response=await qrRequest("create",{}),data=await response.json();
      if(!response.ok||!/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(data.image)||!/^\d{8}$/.test(data.code))throw Error();
      form.elements.password.value="";qrGrant={ticket:data.ticket,secret:data.secret};qrExpiry=Date.now()+data.expiresIn*1000;
      qrImage.src=data.image;qrCode.textContent=data.code;form.hidden=true;qrPanel.hidden=false;status.textContent="Waiting for explicit approval on your signed-in device.";
      qrTimer=setTimeout(pollQR,3000);
    }catch{clearQR();restore("Could not start QR sign-in.");}
    finally{checking=false;qr.disabled=false;}
  });
  qrCancel.addEventListener("click",async()=>{
    // No cancel versus in-flight redeem race: disable while polling and offer a retry.
    if(qrPolling){status.textContent="Checking approval. Try cancel again in a moment.";return;}
    const grant=clearQR();if(grant){try{await qrRequest("cancel",grant);}catch{}}
    restore("QR sign-in cancelled.");
  });
  create.addEventListener("click",async()=>{
    if(!signupAvailable||checking||!form.reportValidity())return;
    checking=true;create.disabled=true;
    try{
      const result=await flow.signup(form.elements.email.value.trim(),form.elements.password.value);
      if(result==="verification_pending")form.dispatchEvent(new Event("oxygen:verification-pending"));
      else if(result==="onboarding_required")showSetup();
      else if(result!=="signed_in")status.textContent="Verify your email before continuing.";
    }catch{status.textContent="Could not create this account. If it already exists, sign in instead.";}
    finally{form.elements.password.value="";create.disabled=false;checking=false;}
  });
  profileForm.addEventListener("submit",async event=>{
    event.preventDefault();if(checking||!profileForm.reportValidity())return;
    checking=true;
    try{
      const result=await flow.finishOnboarding({name:profileForm.elements.name.value,birthday:profileForm.elements.birthday.value,acknowledged:profileForm.elements.acknowledged.checked});
      if(result==="invalid_setup")status.textContent="Check your name, date of birth and confirmation.";
      else if(result==="sign_in_again"){setup.hidden=true;profileForm.reset();restore("Sign in again to continue.");}
      else if(result==="signed_in")profileForm.reset();
    }catch{status.textContent="Could not confirm your profile. Sign in again if needed.";}
    finally{checking=false;}
  });
  document.querySelector("#cancel-profile").addEventListener("click",()=>{
    if(checking)return;clearTimeout(setupTimer);flow.cancelOnboarding?.();setup.hidden=true;profileForm.reset();restore("Setup cancelled. Sign in again.");
  });
  const restore=(message)=>{pending=false;clearTimeout(timer);panel.hidden=true;send.hidden=true;defaultSend.hidden=true;form.hidden=false;status.textContent=message;};
  form.addEventListener("oxygen:verification-pending",()=>{
    pending=true;mailAttempted=false;instructions.textContent="Verify using your existing email link, then return to this tab. No new email was sent.";form.hidden=true;panel.hidden=false;send.hidden=typeof flow.sendVerificationEmail!=="function";send.disabled=false;defaultSend.hidden=typeof flow.sendDefaultVerification!=="function";defaultSend.disabled=false;status.textContent="Waiting for email verification.";if(!send.hidden&&!defaultSend.hidden)instructions.textContent="Choose Oxygen or Firebase verification email, or use an existing link. Return here to check verification.";
    check.focus();
    timer=setTimeout(()=>{void flow.cancelVerification().catch(()=>{});restore("Verification window expired. Sign in again.");},240000);
  });
  async function verify(){
    if(!pending||checking)return;
    checking=true;check.disabled=true;cancel.disabled=true;send.disabled=true;
    try{
      const result=await flow.checkVerification();
      if(result==="verification_pending")status.textContent="Email is not verified yet. Try again when ready.";
      else if(result==="onboarding_required")showSetup();
      else if(result!=="signed_in")restore("Sign in again to continue.");
    }catch{restore("Could not confirm this account. Sign in again.");}
    finally{checking=false;check.disabled=false;cancel.disabled=false;send.disabled=defaultSend.disabled=mailAttempted;}
  }
  send.addEventListener("click",async()=>{
    if(!pending||checking||mailAttempted||typeof flow.sendVerificationEmail!=="function")return;
    checking=true;mailAttempted=true;defaultSend.disabled=true;instructions.textContent="Use your verification email, then return here. Check your inbox before requesting another email.";send.disabled=check.disabled=cancel.disabled=true;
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
      if(result==="mail_unavailable"&&!defaultSend.hidden){mailAttempted=false;defaultSend.disabled=false;status.textContent="Oxygen verification email is unavailable. You can explicitly request a Firebase email instead."; }
      if(result==="sign_in_again")restore(status.textContent);
    }catch{if(pending)status.textContent="Email delivery is not confirmed. Check your inbox before requesting again.";}
    finally{checking=false;check.disabled=cancel.disabled=false;send.disabled=true;}
  });
  defaultSend.addEventListener("click",async()=>{
    if(!pending||checking||mailAttempted||!signupAvailable)return;
    checking=true;mailAttempted=true;defaultSend.disabled=send.disabled=check.disabled=cancel.disabled=true;
    instructions.textContent="Check your verification email, then return here.";
    try{
      const result=await flow.sendDefaultVerification();
      if(pending)status.textContent=result==="mail_accepted"?"Firebase verification email requested. Check your inbox.":result==="already_verified"?"Email is already verified. Choose Check verification.":"Email delivery is not confirmed. Check your inbox before requesting again.";
    }catch{if(pending)status.textContent="Email delivery is not confirmed. Check your inbox before requesting again.";}
    finally{checking=false;check.disabled=cancel.disabled=false;}
  });
  check.addEventListener("click",verify);
  cancel.addEventListener("click",async()=>{try{await flow.cancelVerification();}catch{}restore("Verification check cancelled. Sign in again.");});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)void verify();});
  window.addEventListener("focus",()=>void verify());
  window.addEventListener("pagehide",()=>{flow.cancelOnboarding?.();clearPhoneUI();clearQR();profileForm.reset();void flow.cancelVerification().catch(()=>{});});
  form.hidden=false;status.textContent="";
} catch { status.textContent="Oxygen sign-in is unavailable right now."; }
