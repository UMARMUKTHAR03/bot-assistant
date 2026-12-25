"use strict";
const researchPopover=$("sidebar-research-popover");
const researchFinePointer=matchMedia("(hover:hover) and (pointer:fine)");
let researchMode=null,researchShowTimer=0,researchHideTimer=0;
function cancelResearchTimers() {
  clearTimeout(researchShowTimer);clearTimeout(researchHideTimer);
  researchShowTimer=researchHideTimer=0;
}
function researchTrigger() {
  return document.querySelector('[data-sidebar-research][aria-expanded="true"]');
}
function closeSidebarResearch(restoreFocus=false) {
  const popover=researchPopover;
  cancelResearchTimers();researchMode=null;
  if (popover.hidden) return false;
  const trigger=researchTrigger();
  popover.hidden=true;
  trigger?.setAttribute("aria-expanded","false");
  if (restoreFocus) trigger?.focus({preventScroll:true});
  return true;
}
function placeSidebarResearch() {
  const anchor=researchTrigger(), popover=$("sidebar-research-popover");
  if (!anchor || popover.hidden) return;
  const a=anchor.getBoundingClientRect(), vv=window.visualViewport;
  const leftOrigin=vv?.offsetLeft ?? 0, topOrigin=vv?.offsetTop ?? 0;
  const left=Math.ceil(leftOrigin+8), top=Math.ceil(topOrigin+8);
  const right=Math.floor(leftOrigin+(vv?.width ?? document.documentElement.clientWidth)-8);
  const bottom=Math.floor(topOrigin+(vv?.height ?? document.documentElement.clientHeight)-8);
  const w=Math.max(1,Math.min(document.body.dataset.guestAuth?340:306,right-left)), maxHeight=Math.max(1,bottom-top);
  popover.style.width=w+"px";
  popover.style.maxHeight=maxHeight+"px";
  const height=popover.getBoundingClientRect().height;
  const preferredX=mobile.matches ? a.left+8 : a.right+8;
  const preferredY=mobile.matches ? a.bottom+6 : a.top-(document.body.dataset.guestAuth?10:0);
  popover.style.left=Math.max(left,Math.min(preferredX,right-w))+"px";
  popover.style.top=Math.max(top,Math.min(preferredY,bottom-height))+"px";
}
function openSidebarResearch(trigger,mode="explicit") {
  cancelResearchTimers();
  if (trigger===researchTrigger()) {
    // A deliberate click after a hover preview pins the card, rather than
    // unexpectedly dismissing what the person has just opened.
    if (mode==="hover") return;
    if (researchMode==="explicit") { closeSidebarResearch(true); return; }
    researchMode="explicit";trigger.focus({preventScroll:true});return;
  }
  closeSidebarResearch();researchMode=mode;
  trigger.setAttribute("aria-expanded","true");
  researchPopover.hidden=false;
  placeSidebarResearch();
  if (mode==="hover") return; // hovering never steals keyboard focus
  if (mobile.matches) researchPopover.querySelector("button:not([hidden]),a[href]").focus({preventScroll:true});
  else trigger.focus({preventScroll:true});
}
function canPreviewResearch(trigger) {
  return Boolean(document.body.dataset.guestAuth && researchFinePointer.matches && !mobile.matches &&
    trigger.getClientRects().length && !trigger.closest("[inert]") && !document.querySelector("dialog[open]"));
}
function leaveResearchPreview() {
  clearTimeout(researchShowTimer);researchShowTimer=0;
  clearTimeout(researchHideTimer);
  if(researchMode!=="hover")return;
  researchHideTimer=setTimeout(()=>{
    if(researchMode==="hover"&&!researchPopover.matches(":hover")&&!researchTrigger()?.matches(":hover")) closeSidebarResearch();
  },250);
}
for(const trigger of document.querySelectorAll("button[data-sidebar-research]")) {
  trigger.addEventListener("pointerenter",event=>{
    if(event.pointerType!=="mouse" || !canPreviewResearch(trigger) || researchMode==="explicit")return;
    cancelResearchTimers();
    researchShowTimer=setTimeout(()=>{
      if(canPreviewResearch(trigger)&&trigger.matches(":hover")&&researchMode!=="explicit")openSidebarResearch(trigger,"hover");
    },180);
  });
  trigger.addEventListener("pointerleave",leaveResearchPreview);
}
researchPopover.addEventListener("pointerenter",()=>{clearTimeout(researchHideTimer);researchHideTimer=0;});
researchPopover.addEventListener("pointerleave",leaveResearchPreview);
researchFinePointer.addEventListener("change",()=>{if(researchMode==="hover")closeSidebarResearch();});
document.addEventListener("click",event=>{
  const trigger=event.target.closest("button[data-sidebar-research]");
  if (trigger) openSidebarResearch(trigger);
});
document.addEventListener("pointerdown",event=>{
  if (!event.target.closest("#sidebar-research-popover,[data-sidebar-research]")) closeSidebarResearch();
});
document.addEventListener("focusin",event=>{
  if (!event.target.closest("#sidebar-research-popover,[data-sidebar-research]")) closeSidebarResearch();
  else if(researchMode==="hover"&&researchPopover.contains(event.target)){researchMode="explicit";cancelResearchTimers();}
});
document.addEventListener("keydown",event=>{
  const trigger=researchTrigger();
  if (mobile.matches || !trigger || event.target!==trigger || event.shiftKey ||
      event.ctrlKey || event.metaKey || event.altKey || !["Tab","ArrowDown"].includes(event.key)) return;
  const link=$("sidebar-research-popover").querySelector("button:not([hidden]),a[href]");
  if (!link) return;
  event.preventDefault();
  link.focus({preventScroll:true});
});
$("sidebar-research-popover").addEventListener("keydown",event=>{
  if (event.key!=="Tab") return;
  const links=[...$("sidebar-research-popover").querySelectorAll("button:not([hidden]):not([disabled]),a[href]")];
  const edge=event.shiftKey?links[0]:links.at(-1);
  if (document.activeElement!==edge) return;
  const trigger=researchTrigger();
  if(!trigger) return;
  event.preventDefault();
  if (event.shiftKey && !mobile.matches) {
    trigger.focus({preventScroll:true});
    return;
  }
  const nav=trigger.closest("nav");
  const items=[...nav.querySelectorAll("a[href],button:not([disabled])")];
  const i=items.indexOf(trigger);
  closeSidebarResearch();
  (items[i+(event.shiftKey?-1:1)] || trigger).focus();
});
window.addEventListener("resize",placeSidebarResearch,{passive:true});
window.visualViewport?.addEventListener("resize",placeSidebarResearch,{passive:true});
window.visualViewport?.addEventListener("scroll",placeSidebarResearch,{passive:true});
document.addEventListener("scroll",event=>{
  if (event.target===$("sidebar")) placeSidebarResearch();
},true);


function say(text, announceOnly = false) {
  const status=$("status");
  status.classList.toggle("sr-only",Boolean(announceOnly));
  status.textContent = uiText(text);
  status.hidden = !text;
}
function setSidebar(open, moveFocus = true) {
  closeSidebarResearch();
  if (mobile.matches) document.body.classList.toggle("mobile-open", open);
  else desktopOpen = open;
  document.body.classList.toggle("sidebar-closed", !desktopOpen);
  const visible = mobile.matches ? document.body.classList.contains("mobile-open") : desktopOpen;
  $("open-sidebar").setAttribute("aria-expanded", String(visible));
  $("sidebar").inert = !visible;
  $("skip-preview").inert = mobile.matches && visible;
  $("dismiss-sidebar").hidden = !mobile.matches || !visible;
  $("stage").inert = mobile.matches && visible;
  document.querySelector(".topbar").inert = mobile.matches && visible;
  document.querySelector(".footer").inert = mobile.matches && visible;
  const collapsedDesktop = !mobile.matches && !visible;
  $("collapsed-rail").hidden = !collapsedDesktop;
  if (moveFocus) $(visible ? "close-sidebar" : collapsedDesktop ? "rail-open" : "open-sidebar").focus();
}
function sidebarOwnsFocus(node) {
  return $("sidebar").contains(node) || $("collapsed-rail").contains(node) || node === $("open-sidebar") || node === $("dismiss-sidebar");
}
let sidebarHadFocus = false;
document.addEventListener("focusin", event => {
  if (event.target !== document.body) sidebarHadFocus = sidebarOwnsFocus(event.target);
});
document.addEventListener("pointerdown", event => {
  if (event.target instanceof Node && !sidebarOwnsFocus(event.target)) sidebarHadFocus = false;
}, true);
// Start wide signed-out desktops on the icon rail. Tablets keep the expanded
// sidebar, phones use their drawer, and neither overrides an explicit choice.
const publicHome = $("composer").classList.contains("public-guest-composer");
const wideDesktop = matchMedia("(min-width:1025px) and (pointer:fine)");
const sidebarKey = "oxygen-guest-desktop-sidebar";
let chosenDesktopOpen = null;
if (publicHome) {
  try {
    const saved = localStorage.getItem(sidebarKey);
    if (saved === "open" || saved === "closed") chosenDesktopOpen = saved === "open";
  } catch {}
}
const preferredDesktopOpen = () => chosenDesktopOpen ?? !(publicHome && wideDesktop.matches);
function sidebarToggle(open) {
  if (!mobile.matches) {
    chosenDesktopOpen = open;
    if (publicHome) {
      try { localStorage.setItem(sidebarKey,open ? "open" : "closed"); } catch {}
    }
  }
  setSidebar(open);
}
setSidebar(!mobile.matches && preferredDesktopOpen(),false);
function refreshSidebarLayout() {
  document.body.classList.remove("mobile-open");
  const focused = document.activeElement;
  // The media query can hide the old trigger before this callback, resetting focus to body.
  const moveFocus = sidebarOwnsFocus(focused) || (focused === document.body && sidebarHadFocus);
  setSidebar(!mobile.matches && preferredDesktopOpen(),moveFocus);
}
mobile.addEventListener("change",refreshSidebarLayout);
wideDesktop.addEventListener("change",refreshSidebarLayout);
$("open-sidebar").onclick = $("rail-open").onclick = () => sidebarToggle(true);
$("close-sidebar").onclick = $("dismiss-sidebar").onclick = () => sidebarToggle(false);
