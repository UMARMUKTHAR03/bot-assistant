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
// never receives credentials; its links lead to ChatTPG's actual auth page.
let authChooserTrigger = null, chooserVersion=0;
const authMethodKey="oxygen.auth.method.v1";
function clearAuthMethod(){try{sessionStorage.removeItem(authMethodKey);}catch{}}
function chooserMark(){const mark=document.createElement("img");mark.src="./assets/oxygen-mark.svg";mark.alt="";mark.width=24;mark.height=24;return mark;}
function paintAuthChoices(focus=false){
  ++chooserVersion;clearAuthMethod();$("dialog-title").removeAttribute("tabindex");
  presentDialog({title:document.body.dataset.guestAuth==="signup"?"Log in or sign up":"Log in to ChatTPG",
    text:"ChatTPG is independent, not an OpenAI service.",mark:chooserMark()});
  const links=[...$("dialog-actions").querySelectorAll("a[href]")];
  for(const link of links)link.addEventListener("click",event=>{
    if(!inPage(event)||link.hidden||event.defaultPrevented)return;
    event.preventDefault();paintMethods(link.hash==="#signup");
  });
  if(focus)links.find(link=>!link.hidden)?.focus();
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
  }
}
async function paintMethods(signup){
  const version=++chooserVersion;clearAuthMethod();
  const actions=$("dialog-actions"), title=$("dialog-title"), description=$("dialog-description");
  title.textContent=signup?"Create your ChatTPG account":"Log in to ChatTPG";
  description.textContent="ChatTPG is independent, not an OpenAI service.";
  actions.replaceChildren();
  const status=document.createElement("p");status.className="auth-method-status";status.setAttribute("role","status");
  status.textContent="Checking available sign-in methods…";
  const methodLinks={},labels={};
  for(const [method,label] of [["google","Continue with Google"],["qr","Continue with QR code"],["apple","Continue with Apple"],["phone","Continue with phone"],["email","Continue with email"]]){
    const item=document.createElement("button");item.type="button";item.className="pill";item.dataset.authMethod=method;labels[method]=label;
    methodContent(item,method,label,false,true);
    item.setAttribute("aria-disabled","true");
    item.onclick=()=>{
      status.textContent=(method==="apple"||method==="phone")?"Service unavailable. Choose another sign-in method.":"This method is unavailable right now.";
    };
    actions.append(item);methodLinks[method]=item;
  }
  actions.append(status);
  const back=document.createElement("button");back.type="button";back.className="pill auth-method-back";back.textContent="Back";back.onclick=()=>paintAuthChoices(true);actions.append(back);
  title.tabIndex=-1;title.focus();
  try{
    const res=await fetch("/auth/firebase/config",{credentials:"same-origin",cache:"no-store",redirect:"error"});
    if(!res.ok)throw new Error();
    const config=await res.json();
    if(version!==chooserVersion||!modal.open||!authChooserTrigger)return;
    const enabled=config.expectedOrigin===location.origin&&config.enabled===true&&(!signup||config.signupEnabled===true);
    const available={google:enabled&&config.googleEnabled===true,qr:enabled&&config.qrEnabled===true,apple:enabled&&config.appleEnabled===true,phone:enabled&&config.phoneEnabled===true,email:enabled};
    let first=null;
    const target=guestAuthTarget(signup?"#signup":"#login");
    for(const method of ["google","qr","apple","phone","email"]){
      if(!available[method]||!target)continue;
      const link=document.createElement("a");link.className="pill";link.href=target;link.dataset.authMethod=method;
      methodContent(link,method,labels[method],true);
      link.addEventListener("click",event=>{
        if(!inPage(event)||event.defaultPrevented)return;
        try{sessionStorage.setItem(authMethodKey,JSON.stringify({method,signup,expiresAt:Date.now()+120000}));}catch{}
      });
      methodLinks[method].replaceWith(link);first??=link;
    }
    for(const method of Object.keys(methodLinks)){
      if(methodLinks[method].isConnected)methodContent(methodLinks[method],method,labels[method]);
    }
    status.textContent=enabled?"":"Sign-in is currently unavailable.";
    if(document.activeElement===title)(first||back).focus();
  }catch{if(version===chooserVersion&&modal.open){
    for(const method of Object.keys(methodLinks))methodContent(methodLinks[method],method,labels[method]);
    status.textContent="Sign-in availability could not be checked. Try again.";
    if(document.activeElement===title)back.focus();
  }}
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
