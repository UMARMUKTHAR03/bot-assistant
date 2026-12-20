"use strict";
function cardAction(kind, box) {
  if (!kind) return;
  const links = {home:["Try guest chat","#home"],login:["Log in","#login"],signup:["Sign up for free","#signup"],previewHelp:["Preview help","#?panel=help"],previewSettings:["Preview settings","#?panel=settings"],previewData:["Learn more about preview data","#?panel=data-use"]};
  const a = buttonLink(...links[kind]);
  if (kind === "home") a.onclick = (event) => { if (inPage(event)) { event.preventDefault(); navigate(""); prompt.focus(); } };
  box.append(a);
}
function inPage(event) { return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey; }
function showPanel(key, focus=true) {
  const category = key === "plugins" ? currentPluginCategory() : "";
  const reference = category.startsWith("ref:");
  const topic=reference?referenceTopics.get(category.slice(4)):null;
  const panel = reference ? {
    title:topic?.name || "Plugins",
    intro:"A partial record of what the signed-out reference showed. Listing a tool here does not make it available in Oxygen."
  } : category ? pluginCategories[category] : Object.hasOwn(panels,key) ? panels[key] : null;
  cancelDictation();
  $("stage").scrollTop = 0;
  $("panel").classList.remove("plugin-detail-page");
  delete $("panel").dataset.referenceDetailSlot;
  delete $("panel").dataset.referenceDetailTool;
  $("panel").replaceChildren(); $("panel").hidden = !panel; chat.hidden = !!panel;
  updateScrollLatest();
  $("panel").classList.toggle("plugin-page",key === "plugins");
  const isCatalogOverview=key==="plugins" && category==="ref:all" && !referenceRoute().query;
  $("panel").classList.toggle("plugin-reference-overview",isCatalogOverview);
  $("panel").classList.toggle("images-page",key === "images");
  document.querySelectorAll(".nav-item[data-panel], #iphone-drawer-settings").forEach(link => {
    if (link.dataset.panel === key) link.setAttribute("aria-current","page");
    else link.removeAttribute("aria-current");
  });
  document.title = panel ? `${uiText(panel.title)} · ${oxygenLocale()==="en"?"Oxygen Preview":uiText("Oxygen preview")}` : (oxygenLocale()==="en"?"Oxygen Preview":uiText("Oxygen preview"));
  if (!panel) return;
  const back = document.createElement("a");
  const backToCatalog = reference && (topic || referenceRoute().query);
  back.href = backToCatalog ? referencePath("all") : category && !reference ? pluginPath() : "#home";
  back.className = "back-link"; back.innerHTML = icon("back");
  back.append(" "+uiText(backToCatalog || (category && !reference) ? "Back to Plugins" : "Back to chat"));
  back.onclick = event => {
    if (!inPage(event)) return;
    event.preventDefault();
    if (backToCatalog) goReference(referencePath("all"));
    else if (category && !reference) navigate("plugins");
    else { navigate(""); prompt.focus(); }
  };
  const title = document.createElement("h1"); title.id = "panel-title"; title.tabIndex = -1; title.textContent = uiText(panel.title);
  const intro = document.createElement("p");
  intro.textContent = uiText(isCatalogOverview ? "Browse plugins seen in the signed-out reference." : panel.intro);
  if (key === "plugins") {
    const header=document.createElement("header"), copy=document.createElement("div");
    header.className="plugin-page-header"; copy.className="plugin-page-heading";
    copy.append(title,intro); header.append(copy); $("panel").append(back,header);
  } else $("panel").append(back,title,intro);
  if (key === "settings") guestSettings($("panel"));
  else if (key === "images") imageComposer($("panel"));
  else if (key === "plugins") pluginDirectory($("panel"),category);
  else panel.cards.forEach(([label,text,kind]) => {
    const box = document.createElement("section"); box.className = "panel-card";
    const heading = document.createElement("h2"); heading.textContent = label;
    const p = document.createElement("p"); p.textContent = text;
    box.append(heading,p); cardAction(kind,box); $("panel").append(box);
  });
  if (focus) {
    const settingFocus = key === "settings" && history.state?.oxygenGuestSettingsReturn === "privacy" ? $("guest-settings-privacy") : null;
    (settingFocus || title).focus();
  }
}
function navigate(key, category = "") {
  closeSidebarResearch();
  const url = key === "plugins" ? pluginPath(category) : key ? "#?panel=" + encodeURIComponent(key) : "#home";
  if (url !== location.hash) history.pushState({}, "", url);
  if (mobile.matches && document.body.classList.contains("mobile-open")) setSidebar(false, false);
  showPanel(key);
}
function followPanelLink(link, event) {
  if (!inPage(event)) return;
  event.preventDefault();
  const params = new URLSearchParams(link.hash.slice(1));
  navigate(link.dataset.panel,params.get("category") || "");
}
document.querySelectorAll("a[data-panel]").forEach(link => link.addEventListener("click",event => followPanelLink(link,event)));
function currentPanel() { return new URLSearchParams(location.hash.slice(1)).get("panel") || ""; }
function currentPluginCategory() {
  const value = new URLSearchParams(location.hash.slice(1)).get("category");
  if (value==="ref:all" || (value?.startsWith("ref:") && referenceTopics.has(value.slice(4)))) return value;
  return Object.hasOwn(pluginCategories,value) ? value : "";
}
