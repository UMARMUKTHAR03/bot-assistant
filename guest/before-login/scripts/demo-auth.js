"use strict";
let previewDraft = "", demoAccount = false;
const demoAccountActions = $("demo-account-actions");
const demoSidebarAccount = $("demo-sidebar-account");
const initialAccountActions = demoAccountActions.innerHTML;
const initialSidebarAccount = demoSidebarAccount.innerHTML;

function demoReply(message, prior, searching) {
  if (searching) return "Search mode demonstration only. This preview did not search the web or fetch live information. Turn off Search to try a sample chat reply.";
  if (/^what can you do\??$/i.test(message) || message === oxygenDictionary["What can you do?"]) return "I can demonstrate a guest chat, the photo picker, plugin browsing, settings, and the demo sign-in flow. No real model or account is connected.";
  if (/^(hi|hello|hey|vanakkam|வணக்கம்|சலாம்)[!. ]*$/i.test(message)) return "Hi! You’re using the ChatTPG preview. Send another message to try a follow-up.";
  if (prior.length) return "This sample reply represents a follow-up in the same chat. The messages stay in this tab; this is not an AI-generated answer.";
  return "This is a sample ChatTPG reply. The message was not sent to a model. Try “Hi” or “What can you do?” to explore the preview.";
}
function setDemoState(signed) {
  demoAccount = signed;
  $("welcome").dataset.oxygenText=signed?"Welcome to your workspace":"Where should we begin?";
  $("welcome").textContent=uiText($("welcome").dataset.oxygenText);
  if (signed) {
    const user = document.createElement("span");
    user.className = "demo-user"; user.textContent = "Demo account";
    const signOut = document.createElement("button");
    signOut.type = "button"; signOut.className = "pill"; signOut.textContent = "Return to guest";
    signOut.onclick = () => { setDemoState(false); clearGuestChat(); navigate(""); prompt.focus(); };
    demoAccountActions.replaceChildren(user,signOut);
    const heading = document.createElement("h2");
    heading.textContent = "Demo workspace";
    const copy = document.createElement("p");
    copy.textContent = "No account, live data or service connections.";
    demoSidebarAccount.replaceChildren(heading,copy,signOut.cloneNode(true));
    demoSidebarAccount.lastElementChild.onclick = signOut.onclick;
  } else {
    demoAccountActions.innerHTML = initialAccountActions;
    demoSidebarAccount.innerHTML = initialSidebarAccount;
    applyOxygenLocale();
  }
}
const authMethods = Object.freeze({
  Google: ["Google sign-in demo","ChatTPG did not open Google or use a Google account."],
  Apple: ["Apple sign-in demo","ChatTPG did not open Apple or use an Apple account."],
  phone: ["Phone sign-in demo","No phone number is requested and no SMS is sent."],
  qr: ["QR sign-in demo","No code is generated. This preview is not connected to any other device."],
  email: ["Demo email selected","This reserved sample address only illustrates the next step. No email or verification code is sent."]
});
let authMethodReturnFocus = null;
function selectAuthMethod(method, trigger = null) {
  authMethodReturnFocus = method ? trigger : null;
  $("demo-auth-choice").hidden = !!method;
  $("demo-auth-step").hidden = !method;
  if (method) {
    const [heading,description] = authMethods[method];
    $("demo-step-title").textContent = uiText(heading);
    $("demo-step-copy").textContent = uiText(description);
    $("demo-step-title").focus();
  }
}
document.querySelectorAll("[data-demo-method]").forEach(control => {
  control.onclick = () => selectAuthMethod(control.dataset.demoMethod, control);
});
$("demo-email-form").onsubmit = (event) => {
  event.preventDefault();
  selectAuthMethod("email", event.submitter || event.currentTarget.querySelector('button[type="submit"]'));
};
$("demo-method-back").onclick = () => {
  const returnFocus = authMethodReturnFocus;
  selectAuthMethod("");
  const fallback = $("demo-auth-choice").querySelector("button");
  (returnFocus?.isConnected ? returnFocus : fallback).focus();
};
const demoAuth = $("demo-auth");
let lastGuestHash = "#home";
function isAuthHash(hash) { return /^#(?:login|signup)(?:\?|$)/.test(hash); }
document.addEventListener("click", event => {
  const anchor = event.target.closest("a[href^='#']");
  if (!anchor || !inPage(event)) return;
  const hash = anchor.getAttribute("href");
  if (!isAuthHash(hash)) return;
  event.preventDefault();
  let origin = anchor;
  if (anchor.closest("#sidebar-research-popover")) origin = researchTrigger();
  openGuestAuth(hash,origin);
});
let guestAuthOrigin = null;
function openGuestAuth(hash,origin) {
  const target=guestAuthTarget(hash);
  if (target) { location.assign(target); return; }
  if (!isAuthHash(location.hash)) guestAuthOrigin = origin;
  if (isAuthHash(location.hash)) {
    history.replaceState(history.state,"",hash);
  } else {
    history.pushState({oxygenPreviewAuth:true},"",hash);
  }
  paintPreviewRoute();
}
function closeAuthPreview(event) {
  event?.preventDefault();
  if (demoAuth.open) demoAuth.close();
  if (history.state?.oxygenPreviewAuth) history.back();
  else {
    const query = new URLSearchParams(location.hash.split("?")[1]);
    const returnHash = query.get("return") || "";
    const route = new URLSearchParams(returnHash.slice(1));
    const isDetail = query.get("view") === "plugins" && returnHash.startsWith("#?") &&
      route.get("panel") === "plugins" && (route.get("category") || "").startsWith("ref:") &&
      referenceTool(route.get("tool"));
    history.replaceState({}, "", isDetail ? returnHash : lastGuestHash);
    paintPreviewRoute();
  }
}
$("demo-auth-close").onclick = closeAuthPreview;
$("demo-return").onclick = closeAuthPreview;
demoAuth.addEventListener("cancel",closeAuthPreview);
demoAuth.addEventListener("click", event => {
  if (event.target !== demoAuth) return;
  const bounds = demoAuth.getBoundingClientRect();
  if (event.clientX < bounds.left || event.clientX > bounds.right ||
      event.clientY < bounds.top || event.clientY > bounds.bottom) closeAuthPreview();
});
function paintPreviewRoute(focus=true) {
  closeSidebarResearch();
  const route = location.hash.slice(1).split("?")[0];
  const auth = route === "login" || route === "signup";
  if (modal.open) modal.close();
  if ($("reply-share").open) $("reply-share").close();
  setMenu(false);
  if (auth) {
    const target=guestAuthTarget(location.hash);
    if (target) { location.replace(target); return; }
    const phoneSheet = window.matchMedia("(max-width:480px) and (orientation:portrait)").matches;
    if (mobile.matches && !(phoneSheet && guestAuthOrigin?.closest("#sidebar"))) setSidebar(false,false);
    if (!demoAuth.open) demoAuth.showModal();
    const title = uiText("Log in or sign up");
    $("demo-auth-title").textContent = title;
    const authView = new URLSearchParams(location.hash.split("?")[1]).get("view");
    const stagedEmail = !!demoAuth.querySelector('a[href="/oxygen-account/login"]');
    const badge = stagedEmail && demoAuth.querySelector(".demo-auth-badge");
    if (badge) badge.textContent = "ChatTPG preview · Email staging";
    $("demo-auth-copy").textContent = stagedEmail
      ? "Use the email links with your designated test account. All other sign-in methods here are demos."
      : uiText(authView === "chat-search"
      ? "Sign in to search saved chats. This preview does not access your account."
      : "Choose a demo method. No account is created or service connected.");
    selectAuthMethod("");
    document.title = title;
    if (focus || demoAuth.open) $(mobile.matches ? "demo-auth-title" : "demo-auth-close").focus({preventScroll:true});
  } else {
    if (demoAuth.open) demoAuth.close();
    lastGuestHash = location.hash || "#home";
    const previousSlot = $("panel").dataset.referenceDetailSlot || modal.dataset.routeSlot || document.activeElement?.closest(".directory-card")?.dataset.slot;
    delete modal.dataset.routeSlot;
    const previousTool = $("panel").dataset.referenceDetailTool || modal.dataset.routeTool || document.activeElement?.closest(".directory-card")?.dataset.tool;
    delete modal.dataset.routeTool;
    const panel = currentPanel();
    const refDetail = panel === "plugins" && currentPluginCategory().startsWith("ref:") && referenceTool(new URLSearchParams(location.hash.slice(1)).get("tool"));
    showPanel(panel,focus && !refDetail);
    if (panel === "plugins") {
      const id = new URLSearchParams(location.hash.slice(1)).get("tool");
      const entry = window.oxygenPluginDirectory.find(t => t.id === id);
      const ref=referenceTool(id);
      if (ref && currentPluginCategory().startsWith("ref:")) presentReferenceTool(ref);
      else if (entry) presentTool(entry);
      else if (previousSlot) document.querySelector('[data-slot="' + CSS.escape(previousSlot) + '"]')?.focus({preventScroll:false});
      else if (previousTool) document.querySelector('.directory-card[data-tool="' + CSS.escape(previousTool) + '"]')?.focus({preventScroll:true});
    }
    if (guestAuthOrigin) {
      const origin = guestAuthOrigin;
      guestAuthOrigin = null;
      requestAnimationFrame(() => {
        if (isAuthHash(location.hash)) return;
        let target = origin.isConnected ? origin : (origin.id && $(origin.id));
        if (!target?.getClientRects().length && origin.id === "mobile-home-signup") {
          const topSignup = demoAccountActions.querySelector('a[href="#signup"]');
          if (topSignup?.getClientRects().length) target = topSignup;
        }
        if ((!target?.getClientRects().length || target.closest("[inert]")) && origin.closest?.("#sidebar")) target = $(mobile.matches ? "open-sidebar" : "rail-open");
        if (target?.getClientRects().length) target.focus({preventScroll:true});
      });
    }
  }
}
$("demo-auth-enter").onclick = () => {
  setDemoState(true);
  clearGuestChat();
  const isImage = new URLSearchParams(location.hash.split("?")[1]).get("view") === "images";
  messages.hidden = false;
  chat.classList.add("has-messages");
  addMessage("assistant","Welcome to your sample ChatTPG workspace. No real account has been created, and no service is connected.");
  if (isImage && previewDraft.trim()) prompt.value = previewDraft.trim();
  previewDraft = "";
  controls();
  navigate("");
  prompt.focus();
};
$("skip-preview").onclick = event => { event.preventDefault(); navigate(""); prompt.focus(); };
const baseNavigate = navigate;
navigate = function(key,category="") {
  if (demoAuth.open) demoAuth.close();
  if ($("reply-share").open) $("reply-share").close();
  setMenu(false);
  baseNavigate(key,category);
  lastGuestHash = location.hash || "#home";
};
// Back and Forward through these hash routes dispatch hashchange. Render each return once.
window.addEventListener("hashchange",() => paintPreviewRoute());
applyOxygenLocale();
paintPreviewRoute(false);
controls();
