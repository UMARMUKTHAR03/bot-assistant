"use strict";
// The standalone visual demo has its own routes. The unified application
// uses fixed same-origin destinations, never a catalog-supplied return URL.
function guestAuthTarget(hash) {
  const mode=document.body.dataset.guestAuth;
  if (!mode || !/^#(?:login|signup)(?:\?|$)/.test(hash)) return null;
  return "/auth/firebase/login" + (mode==="signup" && /^#signup(?:\?|$)/.test(hash) ? "#signup" : "");
}
// The intent is only a first-party destination hint, never authority to
// connect an account, redirect to a third party, or handle a provider secret.
const connectorIntentKey = "oxygen:connector-intent:v1";
const connectorIntentSlugs = new Set(["google-drive","gmail","google-calendar","outlook","github"]);
function clearGuestConnectorIntent() {
  try {sessionStorage.removeItem(connectorIntentKey);} catch {}
}
function bindGuestConnectorIntent(link,provider) {
  if(!document.body.dataset.guestAuth || !connectorIntentSlugs.has(provider) ||
     !window.oxygenPluginDirectory.some(item=>item.id===provider&&item.group==="Connectors"))return;
  link.addEventListener("click",event=>{
    if(!inPage(event) || event.defaultPrevented || link.hidden)return;
    try {sessionStorage.setItem(connectorIntentKey,JSON.stringify({provider,expiresAt:Date.now()+10*60*1000}));} catch {}
  });
}
function buttonLink(text, href, primary=false) {
  const a = document.createElement("a");
  a.href = guestAuthTarget(href) || href;
  if (document.body.dataset.guestAuth==="login" && /^#signup(?:\?|$)/.test(href)) a.hidden=true;
  a.textContent = uiText(text); a.className = primary ? "pill primary" : "pill";
  return a;
}
const dialogData = {
  files:["clip","Add files","Try the demo sign-in flow. This preview does not upload or read documents."],
  create:["create","Create an image","Try the demo sign-in flow. No image is generated in this preview."],
  research:["research","Deep research","Deep research requires sign-in. You can try the demo sign-in flow here, but this preview does not browse or create a research report."],
  voice:["voice","Talk to ChatTPG","Try the demo sign-in flow. This preview does not start a call or use your microphone."],
  photo:["image","Use this photo","The photo stays in this tab. This preview does not upload or analyze it."],
  preview:["image","Photo preview","This photo has not been uploaded. This preview does not analyze it."],
  dictation:["mic","Dictate a message","Dictation in this preview inserts sample text. It does not access your microphone."]
};
function openDialog(key, options = {}) {
  const [glyph, title, text] = dialogData[key] || [];
  presentDialog({
    glyph, title, text, requiresAccount: key !== "dictation",
    photoUrl: key === "preview" ? photo : null,
    photoLabel: $("photo-name").textContent,
    ...options
  });
}
function presentDialog({glyph, title, text, requiresAccount = true, photoUrl = null, photoLabel = "", view = "", plugin = "", mark = null, beforeAuth}) {
  if (mark) $("dialog-icon").replaceChildren(mark);
  else $("dialog-icon").innerHTML = icon(glyph);
  $("dialog-title").textContent = uiText(title);
  $("dialog-description").textContent = uiText(text);
  const preview = $("dialog-photo");
  preview.hidden = !photoUrl;
  if (!preview.hidden) {
    preview.src = photoUrl;
    preview.alt = photoLabel;
  } else {
    preview.removeAttribute("src");
  }
  const actions = $("dialog-actions");
  actions.replaceChildren();
  if (requiresAccount) {
    const params = new URLSearchParams();
    if (view) params.set("view",view);
    if (plugin) params.set("plugin",plugin);
    const query = params.size ? "?" + params : "";
    const login = buttonLink(plugin && !document.body.dataset.guestAuth ? "Log in to set up" : "Log in","#login" + query,true);
    const signup = buttonLink("Sign up for free","#signup" + query);
    if (beforeAuth) for (const link of [login,signup]) link.addEventListener("click",beforeAuth);
    for (const link of [login,signup]) bindGuestConnectorIntent(link,plugin);
    actions.append(login,signup);
  } else {
    const button = document.createElement("button");
    button.className = "pill primary";
    button.textContent = uiText("Got it");
    button.onclick = () => modal.close();
    actions.append(button);
  }
  if (!modal.open) modal.showModal();
}
modal.addEventListener("close", () => {
  $("dialog-photo").removeAttribute("src");
  $("dialog-photo").hidden = true;
});
function keepGuestToolVisible(element) {
  const menu = $("tools-menu");
  if (!element || !menu.contains(element)) return;
  const viewport = menu.getBoundingClientRect();
  const row = element.getBoundingClientRect();
  const top = viewport.top+menu.clientTop;
  const bottom = top+menu.clientHeight;
  if (row.top < top) menu.scrollTop -= top-row.top;
  else if (row.bottom > bottom) menu.scrollTop += row.bottom-bottom;
}
function placeGuestTools() {
  const menu = $("tools-menu");
  if (menu.hidden) return;
  const vv = window.visualViewport;
  const stage = $("stage").getBoundingClientRect();
  const trigger = $("more").getBoundingClientRect();
  const composer = $("composer").getBoundingClientRect();
  const unified = Boolean(document.body.dataset.guestAuth);
  const anchor = unified ? composer : trigger;
  const gutter = 6, gap = 8;
  const viewLeft = vv?.offsetLeft ?? 0;
  const viewTop = vv?.offsetTop ?? 0;
  const viewRight = viewLeft+(vv?.width ?? document.documentElement.clientWidth);
  const viewBottom = viewTop+(vv?.height ?? document.documentElement.clientHeight);
  const minX = Math.ceil(Math.max(stage.left,viewLeft)+gutter);
  const maxX = Math.floor(Math.min(stage.right,viewRight)-gutter);
  const minY = Math.ceil(Math.max(stage.top,viewTop)+gutter);
  const maxY = Math.floor(Math.min(stage.bottom,viewBottom)-gutter);
  const width = Math.min(unified ? Math.round(composer.width) : 244,Math.max(1,maxX-minX));
  menu.style.width = width+"px";
  menu.style.left = Math.max(minX,Math.min(anchor.left,maxX-width))+"px";
  const full = menu.scrollHeight + 2*menu.clientTop;
  const upper = Math.min(maxY,Math.max(minY,Math.floor(anchor.top-gap)));
  const lower = Math.min(maxY,Math.max(minY,Math.ceil(anchor.bottom+gap)));
  const above = upper-minY, below = maxY-lower;
  // Keep the centered home panel aligned below the full composer when
  // three rows fit; for a lower thread composer or short touch viewport,
  // allow the panel to flip and scroll rather than disappear off screen.
  const homeBelow = unified && !chat.classList.contains("has-messages") && below>=150;
  const preferAbove = !homeBelow && full>below && (full<=above || above>=below);
  const anchoredRoom = preferAbove ? above : below;
  const overlay = anchoredRoom<54;
  const room = Math.max(1,overlay ? maxY-minY : anchoredRoom);
  menu.style.maxHeight = room+"px";
  const height = Math.min(full,room);
  menu.style.top = (overlay ? maxY-height : preferAbove ? upper-height : lower)+"px";
  keepGuestToolVisible(document.activeElement);
}
let toolsPlacementFrame = 0;
function scheduleGuestToolPlacement() {
  if ($("tools-menu").hidden || toolsPlacementFrame) return;
  toolsPlacementFrame=requestAnimationFrame(()=>{toolsPlacementFrame=0;placeGuestTools();});
}
window.addEventListener("resize",scheduleGuestToolPlacement,{passive:true});
window.visualViewport?.addEventListener("resize",scheduleGuestToolPlacement,{passive:true});
window.visualViewport?.addEventListener("scroll",scheduleGuestToolPlacement,{passive:true});
$("stage").addEventListener("scroll",scheduleGuestToolPlacement,{passive:true});
$("tools-menu").addEventListener("focusin",event=>keepGuestToolVisible(event.target));

function setMenu(show, focus=false) {
  $("tools-menu").hidden = !show;
  $("more").setAttribute("aria-expanded", String(show));
  if (show) {
    $("tools-menu").scrollTop = 0;
    placeGuestTools();
  }
  if (focus) (show ? $("attach") : $("more")).focus({preventScroll:true});
}
$("more").onclick = () => setMenu($("tools-menu").hidden,true);
$("more").addEventListener("keydown", e => { if (e.key === "ArrowDown") { e.preventDefault(); setMenu(true,true); } });
$("tools-menu").addEventListener("keydown", e => {
  const items=[...$("tools-menu").querySelectorAll("button:not(:disabled),a[href]")].filter(item=>!item.closest("[hidden],[inert]") && item.getClientRects().length);
  const current=items.indexOf(document.activeElement);
  if (!items.length || !["ArrowDown","ArrowUp","Home","End"].includes(e.key)) return;
  e.preventDefault();
  const next = e.key === "Home" ? 0 : e.key === "End" ? items.length-1 : (current+items.length+(e.key === "ArrowDown" ? 1 : -1)) % items.length;
  items[next].focus({preventScroll:true});
  keepGuestToolVisible(items[next]);
});
document.addEventListener("pointerdown", e => {
  if (!$("tools-menu").hidden && !e.target.closest(".tools-root")) setMenu(false);
  const details = $("image-tools");
  if (details?.open && !details.contains(e.target)) details.open = false;
});
document.addEventListener("focusin", e => { if (!$("tools-menu").hidden && !e.target.closest(".tools-root")) setMenu(false); });
document.addEventListener("keydown", e => {
  if (e.key !== "Escape" || modal.open || document.querySelector("dialog[open]")) return;
  if (!$("tools-menu").hidden) setMenu(false,true);
  else if ($("image-tools")?.open) { $("image-tools").open = false; $("image-plus").focus(); }
  else if (closeSidebarResearch(true)) return;
  else if (mobile.matches && document.body.classList.contains("mobile-open")) setSidebar(false);
  else if (recognition) cancelDictation("Dictation canceled.");
});
document.querySelectorAll("[data-dialog]").forEach(button => button.onclick = () => {
  if (button.closest("#tools-menu")) {
    setMenu(false,true);
    if (!demoAccount) return openGuestAuth("#login",$("more"));
  }
  openDialog(button.dataset.dialog);
});
