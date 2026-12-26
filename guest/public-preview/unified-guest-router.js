"use strict";
// The single-host guest build has one real ChatTPG auth flow and no simulated
// credentials, demo session or local copy of an identity provider’s sign-in.
const demoAccount = false; // Shared tool menu: a public guest is not authenticated.
// Returning to the guest app means the previous intended auth handoff was
// abandoned. The same-tab successful auth path goes to the signed-in receiver,
// not this guest document.
clearGuestConnectorIntent();
window.addEventListener("pageshow",event=>{if(event.persisted)clearGuestConnectorIntent();});
function openGuestAuth(hash) {
  const target=guestAuthTarget(hash);
  if (target) location.assign(target);
}
function paintPreviewRoute(focus=true) {
  closeSidebarResearch();
  const target=guestAuthTarget(location.hash);
  if (target) { location.replace(target); return; }
  if (modal.open) modal.close();
  if ($("reply-share").open) $("reply-share").close();
  setMenu(false);
  const panelEl=$("panel");
  const slot=panelEl.dataset.referenceDetailSlot || modal.dataset.routeSlot || document.activeElement?.closest(".directory-card")?.dataset.slot;
  const tool=panelEl.dataset.referenceDetailTool || modal.dataset.routeTool || document.activeElement?.closest(".directory-card")?.dataset.tool;
  delete modal.dataset.routeSlot;
  delete modal.dataset.routeTool;
  let panel=currentPanel();
  if(panel&&!Object.hasOwn(panels,panel)){
    // Unknown public panel names only: keep all valid feature, connector and
    // auth/deep-link paths untouched and do not add a broken history entry.
    history.replaceState(null,"","#home");panel="";
  }
  const id=new URLSearchParams(location.hash.slice(1)).get("tool");
  const ref=panel==="plugins" && currentPluginCategory().startsWith("ref:") && referenceTool(id);
  showPanel(panel,focus && !ref);
  if (panel!=="plugins") return;
  const entry=window.oxygenPluginDirectory.find(t=>t.id===id);
  if (ref) presentReferenceTool(ref);
  else if (entry) presentTool(entry);
  else if (slot) document.querySelector('[data-slot="'+CSS.escape(slot)+'"]')?.focus({preventScroll:false});
  else if (tool) document.querySelector('.directory-card[data-tool="'+CSS.escape(tool)+'"]')?.focus({preventScroll:true});
}
$("skip-preview").onclick=e=>{
  e.preventDefault();
  if(!$("panel").hidden){
    const heading=$("panel-title");
    if(heading)heading.focus();
  }else prompt.focus();
};
const originalGuestNavigate=navigate;
navigate=function(key,category="") {
  if ($("reply-share").open) $("reply-share").close();
  setMenu(false);
  originalGuestNavigate(key,category);
};
// Only account CTAs open the compact chooser. Feature gates and connector
// links keep their existing fixed auth routes and intent behavior. The chooser
// never receives credentials; its links lead to ChatTPG's actual auth page.
let authChooserTrigger = null, chooserVersion=0, guestTitleBeforeAuth="", skipAuthFocusRestore=false;
const authMethodKey="oxygen.auth.method.v1",googleHandoffKey="oxygen.auth.google-handoff.v1",emailHandoffKey="oxygen.auth.email-handoff.v1";
function clearAuthMethod(){try{sessionStorage.removeItem(authMethodKey);sessionStorage.removeItem(googleHandoffKey);sessionStorage.removeItem(emailHandoffKey);}catch{}}
function chooserMark(){const mark=document.createElement("img");mark.src="./assets/oxygen-mark.svg";mark.alt="";mark.width=24;mark.height=24;return mark;}
function guestAuthDescription(signup){
  return (signup?"Create an account to save your chats. ":"Continue to your workspace. ")+"ChatTPG is independent, not an OpenAI service.";
}
function clearAuthModalExtras(){
  $("auth-modal-links")?.remove();
  $("auth-modal-footer")?.remove();
}
function paintAuthChoices(signup=false){
  skipAuthFocusRestore=false;
  $("dialog-title").removeAttribute("tabindex");
  clearAuthModalExtras();
  presentDialog({title:signup?"Create your ChatTPG account":"Log in to ChatTPG",
    text:guestAuthDescription(signup),mark:chooserMark(),requiresAccount:false});
  paintMethods(signup);
}
// Fixed, local artwork; use the existing reviewed Google mark only on the
// configured Google action. Other marks describe the method, not a vendor.
const googleArtPath="/auth/firebase/art/google-g.png";
function paintGoogleMark(badge){
  // Link availability comes from the server, not from completion of an image
  // request. Until the official same-origin PNG is decoded, keep a neutral
  // sign-in arrow visible (also useful when the request is slow or fails).
  badge.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12h13m-5-5 5 5-5 5m5-15h3v20h-3"/></svg>';
  const image=new Image(20,20);image.alt="";image.src=googleArtPath;
  image.decode().then(()=>badge.replaceChildren(image)).catch(()=>{});
}
function methodContent(item, method, label, available=false, checking=false){
  const badge=document.createElement("span");badge.className="auth-method-icon";badge.setAttribute("aria-hidden","true");
  if(method==="google"&&available){
    paintGoogleMark(badge);
  }else{
    const glyph={google:'<circle cx="12" cy="12" r="9"/><path d="M8 12h8m-4-4v8"/>',qr:icons.qr,
      apple:'<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4m-4 4v2"/>',
      phone:icons.phone,email:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/>'}[method];
    badge.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+glyph+'</svg>';
  }
  const text=document.createElement("span");text.className="auth-method-label";text.textContent=label;
  item.replaceChildren(badge,text);
  if(!available&&!checking){
    const note=document.createElement("small");note.className="auth-method-unavailable";note.textContent="Unavailable";note.setAttribute("aria-hidden","true");item.append(note);
    item.setAttribute("aria-label",label+", unavailable");
    item.dataset.unavailable="true";
    // Apple and phone have a meaningful info action even when not configured.
    // Keep these buttons keyboard/click accessible; never start provider auth.
    if(method==="apple"||method==="phone")item.removeAttribute("aria-disabled");
  }
}
// Same-page, first-party QR handoff. The server creates the challenge and
// decides whether a directly authenticated phone approved it. Neither the
// QR fragment nor the redemption secret is persisted or used as a login token.
let guestQR=null;
const guestQRPost=async(op,payload)=>{
  const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),10000);
  try{
    const response=await fetch("/auth/qr/"+op,{method:"POST",mode:"same-origin",credentials:"same-origin",
      referrerPolicy:"same-origin",referrer:"/",redirect:"error",cache:"no-store",signal:controller.signal,
      headers:{"Content-Type":"application/json","X-Oxygen-Auth":"1"},body:JSON.stringify(payload)});
    return {ok:response.ok,status:response.status,data:await response.json()};
  }finally{clearTimeout(timeout);}
};
function guestQRStopClock(run){clearTimeout(run.poll);clearInterval(run.clock);run.poll=run.clock=null;}
function guestQRActive(run){return guestQR===run&&modal.open&&authChooserTrigger!==null;}
function guestQREnded(run,message){
  guestQRStopClock(run);run.grant=null;run.picture.removeAttribute("src");run.code.textContent="";run.details.hidden=true;
  if(!guestQRActive(run))return;
  run.status.textContent=message;run.restart.hidden=false;run.restart.focus();
}
function guestQRBusy(run){run.status.textContent="Checking this QR request. Try again in a moment.";}
// No visible close/back operation while approval redemption is in flight:
// a server completion may already have issued a legitimate session cookie.
async function leaveGuestQR(toMethods){
  const run=guestQR;if(!run)return;
  if(run.busy){guestQRBusy(run);return;}
  guestQRStopClock(run);
  run.busy=true;const grant=run.grant;
  if(grant){
    run.status.textContent="Cancelling QR sign-in…";
    try{
      if(!(await guestQRPost("cancel",grant)).ok)throw Error();
    }catch{
      run.busy=false;guestQREnded(run,"Stopped watching this request. Cancellation was not confirmed. Do not approve the old code; choose Back to leave this screen.");return;
    }
  }
  run.grant=null;run.picture.removeAttribute("src");run.code.textContent="";
  if(!guestQRActive(run))return;
  guestQR=null;modal.classList.remove("guest-qr-mode");
  if(toMethods){
    document.title=run.signup?"Create your ChatTPG account":"Log in to ChatTPG";
    paintMethods(run.signup);
  }else modal.close();
}
async function guestQRPoll(run){
  if(!guestQRActive(run)||!run.grant||run.busy)return;
  if(Date.now()>=run.expires){guestQREnded(run,"This QR code expired. Stay signed in on your phone and get a new code.");return;}
  run.busy=true;
  try{
    const result=await guestQRPost("redeem",run.grant);
    if(!guestQRActive(run))return;
    if(result.ok&&result.data?.state==="approved"){
      guestQRStopClock(run);run.grant=null;run.picture.removeAttribute("src");run.code.textContent="";
      run.status.textContent="Approval confirmed. Opening ChatTPG…";location.replace("/");return;
    }
    if(!result.ok||result.data?.state!=="pending"){
      guestQREnded(run,"This QR request ended. Get a new QR code to start again.");return;
    }
    run.status.textContent="Waiting for explicit approval from your signed-in phone.";
    run.poll=setTimeout(()=>guestQRPoll(run),3000);
  }catch{
    if(guestQRActive(run))guestQREnded(run,"QR approval could not be confirmed. Check your connection; do not approve the old request.");
  }finally{run.busy=false;}
}
async function guestQRCreate(run) {
  if(!guestQRActive(run)||run.busy)return;
  run.busy=true;run.restart.hidden=true;run.details.hidden=true;run.status.textContent="Creating your ChatTPG QR code…";
  try{
    const result=await guestQRPost("create",{}),d=result.data;
    if(!result.ok||!Number.isInteger(d?.expiresIn)||d.expiresIn<1||d.expiresIn>120||
      !/^[A-Za-z0-9_-]{32}$/.test(d?.ticket)||!/^[A-Za-z0-9_-]{43}$/.test(d?.secret)||
      !/^\d{8}$/.test(d?.code)||typeof d.image!=="string"||d.image.length>180000||
      !/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(d.image))throw Error();
    const grant={ticket:d.ticket,secret:d.secret};
    if(!guestQRActive(run)){void guestQRPost("cancel",grant).catch(()=>{});return;}
    run.grant=grant;run.expires=Date.now()+d.expiresIn*1000;
    const update=()=>{const remaining=Math.max(0,Math.ceil((run.expires-Date.now())/1000));run.timer.textContent=Math.floor(remaining/60)+":"+String(remaining%60).padStart(2,"0");};
    update();run.clock=setInterval(update,1000);run.picture.src=d.image;run.code.textContent=d.code;run.details.hidden=false;
    run.status.textContent="Waiting for explicit approval from your signed-in phone.";
    run.poll=setTimeout(()=>guestQRPoll(run),3000);
  }catch{
    if(guestQRActive(run))guestQREnded(run,"Could not create a QR code. If already signed in on this browser, use a separate signed-out browser. Otherwise wait and try again.");
  }finally{run.busy=false;}
}
function showGuestQR(signup){
  if(guestQR||!modal.open||!authChooserTrigger)return;
  ++chooserVersion;clearAuthMethod();clearAuthModalExtras();modal.classList.add("guest-qr-mode");
  $("dialog-title").textContent="Sign in to ChatTPG with QR code";
  document.title="QR sign-in · ChatTPG";
  // Retain the visibly independent first-party identity above the QR panel.
  const actions=$("dialog-actions");actions.replaceChildren();
  const element=(tag,id,copy)=>{const e=document.createElement(tag);if(id)e.id=id;if(copy)e.textContent=copy;return e;};
  const explanation=element("p","guest-qr-explanation","Scan with your phone. Check the ChatTPG account and comparison code on both devices, then explicitly approve only a request you started.");
  const details=element("section","guest-qr-details");details.hidden=true;
  const picture=element("img","guest-qr-picture");picture.alt="ChatTPG QR code for approving this sign-in";picture.width=208;picture.height=208;
  const codeLine=element("p",null,"Comparison code: "),code=element("strong","guest-qr-code");codeLine.append(code);
  const timeLine=element("p",null,"Time left: "),timer=element("span","guest-qr-time");timer.setAttribute("role","timer");timer.setAttribute("aria-live","off");timeLine.append(timer);
  details.append(picture,codeLine,timeLine);
  const status=element("p","guest-qr-status");status.setAttribute("role","status");status.className="auth-method-status";
  const restart=element("button","guest-qr-restart","Get a new QR code");restart.type="button";restart.className="pill";restart.hidden=true;
  const back=element("button","guest-qr-back","Cancel QR sign-in and go back");back.type="button";back.className="pill auth-method-back";
  const run={signup,details,picture,code,timer,status,restart,grant:null,busy:false,poll:null,clock:null,expires:0};
  guestQR=run;restart.onclick=()=>guestQRCreate(run);back.onclick=()=>leaveGuestQR(true);
  actions.append(explanation,details,status,restart,back);$("dialog-title").focus();void guestQRCreate(run);
}
modal.querySelector(".dialog-close").addEventListener("submit",event=>{
  if(guestQR){event.preventDefault();void leaveGuestQR(false);}
});
modal.addEventListener("cancel",event=>{
  if(guestQR){event.preventDefault();void leaveGuestQR(false);}
});
// On a page navigation, stop polling; unmatched/abandoned server grants expire.
window.addEventListener("pagehide",()=>{
  const email=document.getElementById("guest-auth-email");if(email)email.value="";
  if(guestQR){guestQRStopClock(guestQR);guestQR.picture.removeAttribute("src");guestQR.code.textContent="";guestQR=null;}
});
window.addEventListener("pageshow",event=>{
  if(event.persisted&&modal.open&&modal.classList.contains("guest-auth-chooser"))modal.close();
});
// Address-only guest form. No password, OTP, account lookup or provider call
// occurs here. The actual credential flow remains on ChatTPG's auth document.
function guestEmailEntry(signup,target,status){
  const entry=document.createElement("form");entry.className="guest-email-entry";entry.dataset.authMethod="email";
  entry.setAttribute("aria-label","Continue with your ChatTPG email");entry.noValidate=true;
  const divider=document.createElement("div");divider.className="guest-email-divider";divider.textContent="OR";
  divider.setAttribute("aria-hidden","true");
  const label=document.createElement("label");label.htmlFor="guest-auth-email";label.textContent="Email address for ChatTPG";
  const email=document.createElement("input");email.id=label.htmlFor;email.type="email";email.required=true;
  email.maxLength=254;email.autocomplete="email";email.autocapitalize="none";email.spellcheck=false;email.placeholder="you@example.com";
  // No field name: even if script handling failed, there is no address to serialize.
  const send=document.createElement("button");send.type="submit";send.className="pill primary guest-email-continue";
  send.textContent="Continue";send.setAttribute("aria-label","Continue with email");
  entry.append(divider,label,email,send);
  email.addEventListener("input",()=>{email.removeAttribute("aria-invalid");status.textContent="";delete status.dataset.emailValidation;});
  entry.addEventListener("submit",event=>{
    event.preventDefault();
    const address=email.value.trim();
    if(!address||address.length>254||!/^[\x21-\x7e]+$/.test(address)||!/^\S+@[^\s@]+\.[^\s@]+$/.test(address)||!email.validity.valid){
      email.setAttribute("aria-invalid","true");status.dataset.emailValidation="true";
      status.textContent="Enter a valid email address for your ChatTPG account.";email.focus();return;
    }
    const dest=new URL(target,location.origin);
    if(dest.origin!==location.origin||dest.pathname!=="/auth/firebase/login"||dest.search||dest.hash!==(signup?"#signup":"")){
      status.textContent="This sign-in route is unavailable.";return;
    }
    clearAuthMethod();
    try{
      sessionStorage.setItem(authMethodKey,JSON.stringify({method:"email",signup,expiresAt:Date.now()+120000}));
      if(event.isTrusted){
        const value=JSON.stringify({address,signup,issuedAt:Date.now()});
        sessionStorage.setItem(emailHandoffKey,value);
        setTimeout(()=>{try{if(sessionStorage.getItem(emailHandoffKey)===value)sessionStorage.removeItem(emailHandoffKey);}catch{}},30000);
      }
    }catch{}
    // Forward only an origin referrer to the exact first-party auth route;
    // the address is never a navigation parameter or a form submission.
    email.value="";send.disabled=true;
    const next=document.createElement("a");next.href=dest.href;next.referrerPolicy="origin";next.hidden=true;
    document.body.append(next);next.click();next.remove();
  });
  return {entry,input:email};
}
async function paintMethods(signup){
  const version=++chooserVersion;clearAuthMethod();
  const actions=$("dialog-actions"), title=$("dialog-title"), description=$("dialog-description");
  title.textContent=signup?"Create your ChatTPG account":"Log in to ChatTPG";
  description.textContent=guestAuthDescription(signup);
  actions.replaceChildren();
  const status=document.createElement("p");status.className="auth-method-status";status.setAttribute("role","status");
  status.textContent="Checking available sign-in methods…";
  const methodLinks={},labels={google:"Continue with Google",apple:"Continue with Apple",phone:"Continue with phone",qr:"Continue with QR code",email:"Continue with email"};
  for(const [method,label] of Object.entries(labels)){
    const item=document.createElement("button");item.type="button";item.className="pill";item.dataset.authMethod=method;
    methodContent(item,method,label,false,true);
    item.setAttribute("aria-disabled","true");
    item.onclick=()=>{
      status.textContent=item.dataset.unavailable==="true"
        ? (method==="apple"?"Apple sign-in":method==="phone"?"Phone verification code sign-in":labels[method])+" — Service unavailable right now. Choose another sign-in method."
        : "Checking available sign-in methods…";
    };
    actions.append(item);methodLinks[method]=item;
  }
  actions.append(status);
  const back=document.createElement("button");back.type="button";back.className="pill auth-method-back";back.textContent="Back";back.onclick=()=>modal.close();actions.append(back);
  clearAuthModalExtras();
  const authFooter=document.createElement("footer");authFooter.id="auth-modal-footer";authFooter.className="auth-modal-footer";
  const firebaseNote=document.createElement("span");firebaseNote.textContent=uiText("Sign-in provided by Firebase.");
  const legalRow=document.createElement("span");legalRow.className="auth-modal-legal";
  for(const [label,panelKey] of [["Terms","terms"],["Privacy","privacy"],["Data use","data-use"]]){
    const link=document.createElement("a");link.href="#?panel="+panelKey;link.textContent=uiText(label);
    link.onclick=event=>{
      if(!inPage(event))return;
      event.preventDefault();
      skipAuthFocusRestore=true;
      modal.close();
      navigate(panelKey);
    };
    legalRow.append(link);
  }
  authFooter.append(firebaseNote,legalRow);
  actions.after(authFooter);
  title.tabIndex=-1;
  // Start with the safe dismissal control, not a provider. Availability
  // hydration must not steal focus or trigger any authentication.
  modal.querySelector(".dialog-close button").focus({preventScroll:true});
  try{
    const res=await fetch("/auth/firebase/config",{credentials:"same-origin",cache:"no-store",redirect:"error"});
    if(!res.ok)throw new Error();
    const config=await res.json();
    if(version!==chooserVersion||!modal.open||!authChooserTrigger)return;
    const enabled=config.expectedOrigin===location.origin&&config.enabled===true&&(!signup||config.signupEnabled===true);
    const available={google:enabled&&config.googleEnabled===true,qr:enabled&&config.qrEnabled===true,apple:enabled&&config.appleEnabled===true,phone:enabled&&config.phoneEnabled===true,email:enabled};
    const target=guestAuthTarget(signup?"#signup":"#login");
    for(const method of Object.keys(labels)){
      if(!available[method]||!target)continue;
      if(method==="qr"){
        const item=methodLinks[method];item.removeAttribute("aria-disabled");delete item.dataset.unavailable;
        methodContent(item,method,labels[method],true);item.onclick=()=>showGuestQR(signup);
        continue;
      }
      if(method==="email"){
        const {entry,input}=guestEmailEntry(signup,target,status);
        const focused=document.activeElement===methodLinks[method];
        methodLinks[method].replaceWith(entry);
        if(focused)input.focus({preventScroll:true});
        continue;
      }
      const link=document.createElement("a");link.className="pill";link.href=target;link.dataset.authMethod=method;
      methodContent(link,method,labels[method],true);
      // The auth document may run the already-reviewed redirect mode only
      // after a trusted click on this exact first-party Google action. Share
      // origin, never the referring page path, with this one own-route handoff.
      const reviewedGoogle=method==="google"&&enabled&&config.googleRedirectEnabled===true;
      if(reviewedGoogle)link.referrerPolicy="origin";
      link.addEventListener("click",event=>{
        if(!inPage(event)||event.defaultPrevented)return;
        try{
          sessionStorage.removeItem(googleHandoffKey);sessionStorage.removeItem(emailHandoffKey);
          sessionStorage.setItem(authMethodKey,JSON.stringify({method,signup,expiresAt:Date.now()+120000}));
          if(reviewedGoogle&&event.isTrusted&&(!navigator.userActivation||navigator.userActivation.isActive))
            sessionStorage.setItem(googleHandoffKey,JSON.stringify({issuedAt:Date.now(),signup}));
        }catch{}
      });
      const focused=document.activeElement===methodLinks[method];
      methodLinks[method].replaceWith(link);
      if(focused)link.focus({preventScroll:true});
    }
    for(const method of Object.keys(methodLinks)){
      if(methodLinks[method].isConnected&&!(method==="qr"&&available.qr&&target))methodContent(methodLinks[method],method,labels[method]);
    }
    status.textContent=enabled?"":"Sign-in is currently unavailable.";
    if(enabled&&target&&version===chooserVersion&&modal.open&&authChooserTrigger){
      const modeLinks=document.createElement("nav");modeLinks.id="auth-modal-links";modeLinks.className="auth-modal-links";
      modeLinks.setAttribute("aria-label","Account options");
      if(signup){
        const toLogin=document.createElement("button");toLogin.type="button";toLogin.className="auth-modal-link";
        toLogin.dataset.authMode="login";toLogin.textContent=uiText("Already have an account? Log in");
        toLogin.onclick=()=>{document.title="Log in to ChatTPG";paintAuthChoices(false);};
        modeLinks.append(toLogin);
      }else{
        if(config.signupEnabled===true&&document.body.dataset.guestAuth==="signup"){
          const toSignup=document.createElement("button");toSignup.type="button";toSignup.className="auth-modal-link";
          toSignup.dataset.authMode="signup";toSignup.textContent=uiText("Create account");
          toSignup.onclick=()=>{document.title="Create your ChatTPG account";paintAuthChoices(true);};
          modeLinks.append(toSignup);
        }
        const loginHref=guestAuthTarget("#login");
        if(loginHref){
          const forgot=document.createElement("a");forgot.className="auth-modal-link";forgot.href=loginHref;
          forgot.dataset.authReset="true";forgot.textContent=uiText("Forgot password?");
          forgot.addEventListener("click",event=>{
            if(!inPage(event)||event.defaultPrevented)return;
            clearAuthMethod();
            try{sessionStorage.setItem(authMethodKey,JSON.stringify({method:"reset",signup:false,expiresAt:Date.now()+120000}));}catch{}
          });
          modeLinks.append(forgot);
        }
      }
      if(modeLinks.childElementCount)actions.after(modeLinks);
    }
  }catch{if(version===chooserVersion&&modal.open){
    for(const method of Object.keys(methodLinks))methodContent(methodLinks[method],method,labels[method]);
    status.textContent="Sign-in availability could not be checked. Try again.";
  }}
}
for (const link of document.querySelectorAll("#demo-account-actions a[href], #demo-sidebar-account a.pill[href]")) {
  link.setAttribute("aria-haspopup","dialog");
  link.setAttribute("aria-controls","info");
  link.addEventListener("click",event=>{
    if (!inPage(event) || event.defaultPrevented || link.hidden || !document.body.dataset.guestAuth) return;
    event.preventDefault();
    if(!authChooserTrigger||!guestTitleBeforeAuth)guestTitleBeforeAuth=document.title;
    authChooserTrigger=link;
    modal.classList.add("guest-auth-chooser");
    modal.setAttribute("aria-describedby","dialog-description");
    const signup=link.hash==="#signup" || link.hasAttribute("data-signup-gate");
    document.title=signup?"Create your ChatTPG account":"Log in to ChatTPG";
    paintAuthChoices(signup);
  });
}
modal.addEventListener("close",()=>{
  if(!authChooserTrigger||modal.open)return;
  // Closing the chooser discards the address immediately, even while the
  // closed dialog's DOM remains present until its next render.
  const email=document.getElementById("guest-auth-email");if(email)email.value="";
  if(guestQR){const run=guestQR;guestQR=null;guestQRStopClock(run);run.picture.removeAttribute("src");run.code.textContent="";
    if(run.grant&&!run.busy)void guestQRPost("cancel",run.grant).catch(()=>{});
  }
  modal.classList.remove("guest-qr-mode");
  clearAuthModalExtras();
  const skipRestore=skipAuthFocusRestore;skipAuthFocusRestore=false;
  ++chooserVersion;clearAuthMethod();const previous=authChooserTrigger;authChooserTrigger=null;
  if(!skipRestore && guestTitleBeforeAuth)document.title=guestTitleBeforeAuth;guestTitleBeforeAuth="";
  modal.classList.remove("guest-auth-chooser");
  modal.removeAttribute("aria-describedby");
  if(skipRestore)return;
  if(previous.isConnected && previous.getClientRects().length) previous.focus({preventScroll:true});
  else {
    const fallback=document.querySelector("#demo-account-actions a[href='/auth/firebase/login']:not([hidden]), #open-sidebar:not([hidden])");
    if(fallback && fallback.getClientRects().length) fallback.focus({preventScroll:true});
  }
});
window.addEventListener("hashchange",()=>paintPreviewRoute());
applyOxygenLocale();
paintPreviewRoute(false);
controls();
// The early head listener holds only a deliberate guest account CTA click,
// not credentials or provider authority. Once the real chooser is ready,
// prefer the most recent explicit choice over an older return hint.
const earlyAccountChoice=window.chatTPGGuestAuthStartup?.take();
let returnSignup=null;
try{
  const key="oxygen.auth.return-picker.v1",raw=sessionStorage.getItem(key);sessionStorage.removeItem(key);
  if(raw){
    const v=JSON.parse(raw),age=Date.now()-v.issuedAt;
    if(Object.keys(v).sort().join(",")==="issuedAt,signup"&&typeof v.signup==="boolean"&&Number.isSafeInteger(v.issuedAt)&&age>=0&&age<=30000)
      returnSignup=v.signup;
  }
}catch{}
if(!earlyAccountChoice?.cancelled&&(earlyAccountChoice||returnSignup!==null)){
  const signup=(earlyAccountChoice?.signup??returnSignup)&&document.body.dataset.guestAuth==="signup";
  const visibleLink=earlyAccountChoice?.link;
  const trigger=visibleLink?.isConnected&&!visibleLink.closest("[hidden],[inert]")&&visibleLink.getClientRects().length
    ?visibleLink:document.querySelector(signup?"#demo-account-actions a[href$='#signup']:not([hidden])":"#demo-account-actions a[href='/auth/firebase/login']:not([hidden])");
  trigger?.click(); // opens own methods only; never launches a provider
}
