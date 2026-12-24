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
let authChooserTrigger = null;
for (const link of document.querySelectorAll("#demo-account-actions a[href], #demo-sidebar-account a.pill[href]")) {
  link.setAttribute("aria-haspopup","dialog");
  link.setAttribute("aria-controls","info");
  link.addEventListener("click",event=>{
    if (!inPage(event) || event.defaultPrevented || link.hidden || !document.body.dataset.guestAuth) return;
    event.preventDefault();
    authChooserTrigger=link;
    const mark=document.createElement("img");
    mark.src="./assets/oxygen-mark.svg"; mark.alt=""; mark.width=24; mark.height=24;
    modal.classList.add("guest-auth-chooser");
    modal.setAttribute("aria-describedby","dialog-description");
    presentDialog({title:document.body.dataset.guestAuth==="signup" ? "Log in or sign up" : "Log in to Oxygen",
      text:"Continue to your Oxygen account. Oxygen is an independent service.",mark});
  });
}
modal.addEventListener("close",()=>{
  if(!authChooserTrigger) return;
  const previous=authChooserTrigger; authChooserTrigger=null;
  modal.classList.remove("guest-auth-chooser");
  modal.removeAttribute("aria-describedby");
  if(previous.isConnected && previous.getClientRects().length) previous.focus({preventScroll:true});
});
window.addEventListener("hashchange",()=>paintPreviewRoute());
applyOxygenLocale();
paintPreviewRoute(false);
controls();
