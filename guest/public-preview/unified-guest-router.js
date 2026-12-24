"use strict";
// The single-host guest build has one real Oxygen auth flow and no simulated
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
  const panel=currentPanel();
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
$("skip-preview").onclick=e=>{e.preventDefault();navigate("");prompt.focus();};
const originalGuestNavigate=navigate;
navigate=function(key,category="") {
  if ($("reply-share").open) $("reply-share").close();
  setMenu(false);
  originalGuestNavigate(key,category);
};
// Only account CTAs open the compact chooser. Feature gates and connector
// links keep their existing fixed auth routes and intent behavior. The chooser
// never receives credentials; its links lead to Oxygen's actual auth page.
let authChooserTrigger = null, chooserVersion=0;
const authMethodKey="oxygen.auth.method.v1";
function clearAuthMethod(){try{sessionStorage.removeItem(authMethodKey);}catch{}}
function chooserMark(){const mark=document.createElement("img");mark.src="./assets/oxygen-mark.svg";mark.alt="";mark.width=24;mark.height=24;return mark;}
function paintAuthChoices(focus=false){
  ++chooserVersion;clearAuthMethod();
  presentDialog({title:document.body.dataset.guestAuth==="signup"?"Log in or sign up":"Log in to Chat TPG",
    text:"Chat TPG is independent, not an OpenAI service.",mark:chooserMark()});
  const links=[...$("dialog-actions").querySelectorAll("a[href]")];
  for(const link of links)link.addEventListener("click",event=>{
    if(!inPage(event)||link.hidden||event.defaultPrevented)return;
    event.preventDefault();paintMethods(link.hash==="#signup");
  });
  if(focus)links.find(link=>!link.hidden)?.focus();
}
async function paintMethods(signup){
  const version=++chooserVersion;clearAuthMethod();
  const actions=$("dialog-actions"), title=$("dialog-title"), description=$("dialog-description");
  title.textContent=signup?"Create your Chat TPG account":"Log in to Chat TPG";
  description.textContent="Choose a sign-in method. Chat TPG is independent, not an OpenAI service.";
  actions.replaceChildren();
  const status=document.createElement("p");status.className="auth-method-status";status.setAttribute("role","status");
  status.textContent="Checking available sign-in methods…";
  const methodLinks={};
  for(const [method,label] of [["google","Continue with Google"],["qr","Continue with QR code"],["apple","Continue with Apple"],["phone","Continue with phone"],["email","Continue with email"]]){
    const item=document.createElement("button");item.type="button";item.className="pill";item.textContent=label;item.dataset.authMethod=method;
    item.setAttribute("aria-disabled","true");
    item.onclick=()=>{
      status.textContent=(method==="apple"||method==="phone")?"Service unavailable. Choose another sign-in method.":"This method is unavailable right now.";
    };
    actions.append(item);methodLinks[method]=item;
  }
  actions.append(status);
  const back=document.createElement("button");back.type="button";back.className="pill auth-method-back";back.textContent="Back";back.onclick=()=>paintAuthChoices(true);actions.append(back);
  back.focus();
  try{
    const res=await fetch("/auth/firebase/config",{credentials:"same-origin",cache:"no-store",redirect:"error"});
    if(!res.ok)throw new Error();
    const config=await res.json();
    if(version!==chooserVersion||!modal.open||!authChooserTrigger)return;
    const enabled=config.enabled===true&&(!signup||config.signupEnabled===true);
    const available={google:enabled&&config.googleEnabled===true,qr:enabled&&config.qrEnabled===true,email:enabled};
    const target=guestAuthTarget(signup?"#signup":"#login");
    for(const method of ["google","qr","email"]){
      if(!available[method]||!target)continue;
      const link=document.createElement("a");link.className="pill";link.href=target;link.dataset.authMethod=method;
      link.textContent=methodLinks[method].textContent;
      link.addEventListener("click",event=>{
        if(!inPage(event)||event.defaultPrevented)return;
        try{sessionStorage.setItem(authMethodKey,JSON.stringify({method,signup,expiresAt:Date.now()+120000}));}catch{}
      });
      methodLinks[method].replaceWith(link);
    }
    status.textContent=enabled?"Continue on the secure account page.":"Sign-in is currently unavailable.";
  }catch{if(version===chooserVersion&&modal.open)status.textContent="Sign-in availability could not be checked. Try again.";}
}
for (const link of document.querySelectorAll("#demo-account-actions a[href], #demo-sidebar-account a.pill[href]")) {
  link.setAttribute("aria-haspopup","dialog");
  link.setAttribute("aria-controls","info");
  link.addEventListener("click",event=>{
    if (!inPage(event) || event.defaultPrevented || link.hidden || !document.body.dataset.guestAuth) return;
    event.preventDefault();
    authChooserTrigger=link;
    modal.classList.add("guest-auth-chooser");
    modal.setAttribute("aria-describedby","dialog-description");
    paintAuthChoices();
  });
}
modal.addEventListener("close",()=>{
  if(!authChooserTrigger) return;
  ++chooserVersion;clearAuthMethod();const previous=authChooserTrigger;authChooserTrigger=null;
  modal.classList.remove("guest-auth-chooser");
  modal.removeAttribute("aria-describedby");
  if(previous.isConnected && previous.getClientRects().length) previous.focus({preventScroll:true});
});
window.addEventListener("hashchange",()=>paintPreviewRoute());
applyOxygenLocale();
paintPreviewRoute(false);
controls();
