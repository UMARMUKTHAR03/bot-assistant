"use strict";
function cardAction(kind, box) {
  if (!kind) return;
  const links = {home:["Try guest chat","#home"],login:["Log in","#login"],signup:["Sign up for free","#signup"],previewHelp:["Preview help","#?panel=help"],previewSettings:["Preview settings","#?panel=settings"],previewData:["Learn more about preview data","#?panel=data-use"]};
  const a = buttonLink(...links[kind]);
  if (kind === "home") a.onclick = (event) => { if (inPage(event)) { event.preventDefault(); navigate(""); prompt.focus(); } };
  box.append(a);
}
function inPage(event) { return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey; }
function panelCard([label,text,kind], localize=false) {
  const box = document.createElement("section"); box.className = "panel-card";
  const heading = textNode("h2",localize ? uiText(label) : label);
  const p = textNode("p",localize ? uiText(text) : text);
  box.append(heading,p); cardAction(kind,box);
  return box;
}
function guestHelp(panel, baseCards) {
  const lookup = document.createElement("form");
  lookup.className = "guest-help-filter";
  lookup.setAttribute("role","search");
  lookup.setAttribute("aria-label",uiText("Oxygen Help"));
  const label = textNode("label",uiText("Search help topics"));
  label.htmlFor = "guest-help-search";
  const input = document.createElement("input");
  input.type = "search"; input.id = label.htmlFor; input.maxLength = 120;
  input.dir = "auto"; input.autocomplete = "off";
  input.setAttribute("aria-describedby","guest-help-note");
  input.setAttribute("aria-controls","guest-help-results");
  const clear = textNode("button",uiText("Clear search")); clear.type = "button"; clear.className = "pill";
  const row = document.createElement("div"); row.className = "guest-help-search-row";
  row.append(input,clear); lookup.append(label,row);
  const note = textNode("p",uiText("Only the topics on this page are searched. Your search is not sent anywhere."));
  note.id = "guest-help-note";
  const status = textNode("p",""); status.setAttribute("role","status"); status.setAttribute("aria-atomic","true");
  const results = document.createElement("section"); results.id = "guest-help-results";
  results.setAttribute("aria-label",uiText("Help topics"));
  const topics = baseCards.slice();
  // The guest composer is identifiable even when a direct Help URL renders before public scripts.
  if ($("composer")?.classList.contains("public-guest-composer")) topics[0] = ["Try Chat","Type a question and press Send for a limited public AI reply.","home"];
  topics[1] = ["Preview settings","Change your appearance or interface language, or clear guest chat. System follows your device’s light or dark theme.","previewSettings"];
  topics[2] = ["Preview data","See what stays in this tab and what is sent for processing.","previewData"];
  if ($("public-mic") || $("mic-inline")) topics.push([
    "Mic and dictation","If dictation is available, it turns a recording into editable text. Review it before sending a Chat message."
  ]);
  topics.push(["Web search","Web search is not available in this preview. Choosing it in the composer does not look anything up."]);
  const normalize = (value) => value.normalize("NFKC").toLocaleLowerCase();
  const items = topics.map((topic) => {
    const box = panelCard(topic,true);
    results.append(box);
    return {box, keywords:normalize(topic.slice(0,2).concat(topic.slice(0,2).map(uiText)).join(" "))};
  });
  function filter() {
    const words = normalize(input.value.trim()).split(/\s+/u).filter(Boolean);
    let count = 0;
    for (const item of items) {
      item.box.hidden = !words.every(word => item.keywords.includes(word));
      if (!item.box.hidden) count++;
    }
    clear.disabled = !input.value;
    status.textContent = !words.length ? uiText("Showing all help topics.") : !count ? uiText("No matching help topics. Try fewer words or clear your search.") :
      count === 1 ? uiText("1 matching help topic.") : uiText("{count} matching help topics.").replace("{count}",String(count));
  }
  function reset() { input.value = ""; filter(); input.focus({preventScroll:true}); }
  lookup.addEventListener("submit",event=>{event.preventDefault();filter();});
  clear.addEventListener("click",reset);
  input.addEventListener("input",filter);
  input.addEventListener("keydown",event=>{
    if (event.key === "Escape" && input.value) { event.preventDefault(); reset(); }
  });
  panel.append(lookup,note,status,results); filter();
}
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
  else if (key === "help") guestHelp($("panel"),panel.cards);
  else panel.cards.forEach(card => $("panel").append(panelCard(card)));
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
