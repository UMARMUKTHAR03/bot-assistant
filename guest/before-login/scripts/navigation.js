"use strict";
function cardAction(kind, box) {
  if (!kind) return;
  const links = {home:["Try guest chat","#home"],login:["Log in","#login"],signup:["Sign up for free","#signup"],previewHelp:["Preview help","#?panel=help"],previewSettings:["Preview settings","#?panel=settings"],previewData:["Learn more about preview data","#?panel=data-use"],privacy:["Privacy","#?panel=privacy"]};
  if(document.body.dataset.guestAuth){links.previewHelp[0]="Help";links.previewSettings[0]="Settings";links.previewData[0]="Data use";}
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
  lookup.setAttribute("aria-label",uiText("ChatTPG Help"));
  const label = textNode("label",uiText("Search help topics"));
  label.htmlFor = "guest-help-search";
  const input = document.createElement("input");
  input.type = "search"; input.id = label.htmlFor; input.maxLength = 120;
  if(document.body.dataset.guestAuth){label.classList.add("sr-only");input.placeholder=uiText("Search help topics");}
  input.dir = "auto"; input.autocomplete = "off";
  input.setAttribute("aria-describedby","guest-help-note");
  input.setAttribute("aria-controls","guest-help-results");
  const clear = textNode("button",uiText("Clear search")); clear.type = "button"; clear.className = "pill";
  const row = document.createElement("div"); row.className = "guest-help-search-row";
  row.append(input,clear); lookup.append(label,row);
  const note = textNode("p",uiText("Only the topics on this page are searched. Your search is not sent anywhere."));
  note.id = "guest-help-note";
  const status = textNode("p",""); status.setAttribute("role","status"); status.setAttribute("aria-atomic","true");
  status.classList.add("guest-help-search-status");
  const results = document.createElement("section"); results.id = "guest-help-results";
  results.setAttribute("aria-label",uiText("Help topics"));
  const topics = baseCards.slice();
  // The guest composer is identifiable even when a direct Help URL renders before public scripts.
  if ($("composer")?.classList.contains("public-guest-composer")) topics[0] = ["Try Chat","Type a question and press Send for a limited public AI reply.","home"];
  topics[1] = ["Preview settings","Change your appearance or interface language, or clear guest chat. System uses ChatTPG’s light appearance.","previewSettings"];
  topics[2] = ["Preview data","See what stays in this tab and what is sent for processing.","previewData"];
  if ($("public-mic") || $("mic-inline")) topics.push([
    "Mic and dictation","If dictation is available, it turns a recording into editable text. Review it before sending a Chat message."
  ]);
  if (!document.body.dataset.guestAuth) topics.push(["Web search",document.body.dataset.guestSearch==="tavily-basic"?"Choose Web search, then send only your query to Tavily. Review the linked source before relying on its excerpt.":"Web search is not available in this preview. Choosing it in the composer does not look anything up."]);
  if (document.body.dataset.guestAuth) {
    topics.push(...unifiedGuestTools(),["Account settings","Sign in to your ChatTPG account. Browsing the plugin directory does not connect a service.","login"]);
  }
  if(document.body.dataset.guestAuth){
    topics[0]=["Chat","Ask a question. Shift + Enter starts a new line.","home"];
    topics[1]=["Settings","Change appearance, language or clear this tab’s chat.","previewSettings"];
    topics[2]=["Privacy","See what stays in this tab and what is sent.","privacy"];
  }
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
    status.toggleAttribute("data-empty",!words.length);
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
// The unified shell is built with optional features; its local Help must not
// advertise live providers merely because the corresponding controls exist.
function unifiedGuestTools() {
  const flags=document.body.dataset;
  return [
    ["Web search",flags.guestSearch==="tavily-basic" ? "Choose Web search and press Send to send only your query to Tavily. Results are excerpts, not verified facts." : "Web search is off. No web lookup runs."],
    ["Images",flags.guestImages==="cloudflare-free" ? "Generate sends the description to Cloudflare Workers AI. Your chat history and photos are not included." : "Image generation is off. No image request is sent."],
    ["Files",flags.guestFiles==="bounded" ? "Choosing a supported file previews it here. Upload and parse sends it to ChatTPG only when you select that action." : "File selection is local. Upload and parse is off."],
    ["Deep research",flags.guestResearch==="brief" ? ("Run sends the question to Tavily for up to two searches. The brief contains excerpts, not verified full pages. "+(flags.guestSynthesis==="groq-snippets" ? "A separate opt-in shares the question and excerpts with Groq for a summary." : "Model summaries are off.")) : "Research briefs are off. No sources are requested."],
  ];
}
function guestVoicePrivacyText(){
  return "Voice opens without recording. Tap to talk starts the microphone in the visible dialog. After speech and a pause, or when you choose Finish & reply, the recording goes to Groq for transcription and the text with up to two recent voice turns goes for a reply. Listening can resume after a reply while Voice stays active. Mute, End or closing the dialog stops listening. Voice pauses after four completed turns or five minutes; earlier submissions cannot be recalled.";
}
function unifiedGuestPanel(key) {
  if (!document.body.dataset.guestAuth) return null;
  if (key==="help") return {...panels.help,intro:"Browse help for ChatTPG. These topics are local guidance, not live support."};
  if (key==="images") return {...panels.images,intro:"Start with an image description."};
  if (key==="plans") return {title:"Plans and pricing",intro:"ChatTPG is free to use here. It does not sell subscriptions or take payments.",cards:[
    ["Guest access","Chat without an account. Usage limits apply.","home"],
    ["ChatTPG account","Sign in to keep and revisit conversations in your workspace.","login"],
    ["Available tools","Browse what is actually available here and how it works.","previewHelp"]
  ]};
  if (key==="research") return {title:"Deep research",intro:unifiedGuestTools().at(-1)[1],cards:[
    ["ChatTPG Help","See how the guest tools work before sharing a question.","previewHelp"]
  ]};
  if (key==="privacy") return {title:"Guest privacy",intro:"Your choices, local browser storage, and what this signed-out page does not access.",cards:[
    ["Local-only until you act","Drafts, starter text, and settings stay inside your browser tab unless you explicitly send a message, search query, image prompt, file parse, dictation recording (or optional live draft clips if enabled), or voice recording (after speech and a pause or Finish & reply; listening can resume while Voice stays active, and Mute, End, or closing stops it). Do not share confidential or personal information."],
    ["Browser storage & retention","Appearance and interface language are saved locally in this browser. New chat, refresh, or Clear guest chat removes this tab’s conversation, though data already sent to a processor cannot be recalled."],
    ["What is not accessed here","Signed-out guest mode never opens account chat history, connects external OAuth tools, runs ads tracking, or exposes a fake model-training switch."],
    ["Per-feature processors",unifiedGuestTools().at(-1)[1]+" See Data use for the breakdown of Groq, Tavily, Cloudflare Workers AI, ChatTPG QR handoff, and Firebase Auth processing.","previewData"],
    ["Independent project & terms","ChatTPG is independent, not an OpenAI service. External provider requests are governed by those providers’ own privacy policies; no provider retention or deletion guarantee is made here."]
  ]};
  if (key==="data-use") return {title:"How ChatTPG uses guest data",intro:"Processor-by-processor breakdown: what is sent, to whom, and only when you trigger each action.",cards:[
    ["Guest text · Groq","Pressing Send shares your message and up to two recent completed chat turns with Groq. Typing alone stays in this tab."],
    ["Mic and dictation · Groq","Starting dictation requests microphone access. Stop to transcribe sends your recording to Groq; enabling optional live draft sends short clips while recording. Review transcripts before sending a chat message."],
    ["Voice · Groq",guestVoicePrivacyText()],
    ["Sign-in · Firebase & ChatTPG QR","Opening the login dialog checks sign-in availability only. Google sign-in and email/password authentication use Firebase Auth. QR sign-in uses a ChatTPG-owned same-origin ticket approved by an already-signed-in device backed by verified Firebase authentication; the ticket is not placed in login URLs or browser storage."],
    ["Browser preferences · Local only","Appearance and interface language are stored in this browser’s local storage and are not sent to any third-party service."],
    ...unifiedGuestTools()
  ]};
  return null;
}
function showPanel(key, focus=true) {
  const category = key === "plugins" ? currentPluginCategory() : "";
  const reference = category.startsWith("ref:");
  const topic=reference?referenceTopics.get(category.slice(4)):null;
  const panel = reference ? {
    title:topic?.name || "Plugins",
    intro:"A partial record of what the signed-out reference showed. Listing a tool here does not make it available in ChatTPG."
  } : category ? pluginCategories[category] : Object.hasOwn(panels,key) ? (unifiedGuestPanel(key) || panels[key]) : null;
  cancelDictation();
  $("stage").scrollTop = 0;
  $("panel").classList.remove("plugin-detail-page");
  delete $("panel").dataset.referenceDetailSlot;
  delete $("panel").dataset.referenceDetailTool;
  $("panel").replaceChildren(); $("panel").hidden = !panel; chat.hidden = !!panel;
  if(document.body.dataset.guestAuth){
    const skip=$("skip-preview"), label=skip.querySelector("[data-oxygen-text]");
    skip.href=panel?"#panel-title":"#prompt";
    label.dataset.oxygenText=panel?"Skip to content":"Skip to chat";
    label.textContent=uiText(label.dataset.oxygenText);
  }
  updateScrollLatest();
  $("panel").classList.toggle("plugin-page",key === "plugins");
  const isCatalogOverview=key==="plugins" && category==="ref:all" && !referenceRoute().query;
  $("panel").classList.toggle("plugin-reference-overview",isCatalogOverview);
  $("panel").classList.toggle("images-page",key === "images");
  const ownGuestSettings=key==="settings"&&Boolean(document.body.dataset.guestAuth);
  $("panel").classList.toggle("guest-settings-page",ownGuestSettings);
  const ownGuestHelp=key==="help"&&Boolean(document.body.dataset.guestAuth);
  $("panel").classList.toggle("guest-help-page",ownGuestHelp);
  const ownGuestPlans=key==="plans"&&Boolean(document.body.dataset.guestAuth);
  const ownGuestImages=key==="images"&&Boolean(document.body.dataset.guestAuth);
  $("panel").classList.toggle("guest-plans-page",ownGuestPlans);
  document.querySelectorAll(".nav-item[data-panel], #iphone-drawer-settings").forEach(link => {
    if (link.dataset.panel === key) link.setAttribute("aria-current","page");
    else link.removeAttribute("aria-current");
  });
  const brand=document.body.dataset.guestAuth?"ChatTPG":uiText("ChatTPG preview");
  document.title=panel ? uiText(panel.title)+" · "+brand : document.body.dataset.guestAuth?"ChatTPG · Guest chat":brand;
  if (!panel) {
    // Settings may change the placeholder's wrapping while chat is hidden.
    // Measure only after the guest composer is visible again; preserve the
    // current draft, focus and sending state.
    if(document.body.dataset.guestAuth)resizePrompt();
    return;
  }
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
  intro.textContent = uiText(isCatalogOverview ? "Explore tools and services in the saved directory." : panel.intro);
  if (key === "plugins") {
    const header=document.createElement("header"), copy=document.createElement("div");
    header.className="plugin-page-header"; copy.className="plugin-page-heading";
    copy.append(title,intro); header.append(copy); $("panel").append(back,header);
  } else if(ownGuestSettings){
    const header=document.createElement("header"),backLabel=document.createElement("span");
    header.className="guest-settings-header";
    back.classList.add("guest-settings-back");
    back.setAttribute("aria-label",uiText("Back to chat"));
    backLabel.className="guest-settings-back-label";backLabel.textContent=uiText("Back to chat");
    back.innerHTML=icon("back");back.append(backLabel);
    intro.className="guest-settings-intro";
    header.append(title,back);$("panel").append(header,intro);
  } else if(ownGuestHelp||ownGuestPlans||ownGuestImages){
    const header=document.createElement("header");header.className="guest-destination-header";
    if(ownGuestPlans||ownGuestImages){
      back.setAttribute("aria-label",uiText("Back to chat"));
      back.innerHTML=icon("back");const label=textNode("span",uiText("Back to chat"));label.className="guest-destination-back-label";back.append(label);
    }
    header.append(title,back);intro.className="guest-destination-intro";
    $("panel").append(header,intro);
  } else $("panel").append(back,title,intro);
  if (key === "settings") guestSettings($("panel"));
  else if (key === "images") imageComposer($("panel"));
  else if (key === "plugins") pluginDirectory($("panel"),category);
  else if (key === "help") guestHelp($("panel"),panel.cards);
  else if(ownGuestPlans){
    // Two actual access modes, not invented paid products or billing tiers.
    const grid=document.createElement("div");grid.className="guest-plans-grid";
    grid.append(...panel.cards.slice(0,2).map(card=>panelCard(card)));
    const support=panelCard(panel.cards[2]);support.classList.add("guest-plans-support");
    $("panel").append(grid,support);
  }else panel.cards.forEach(card => $("panel").append(panelCard(card)));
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
