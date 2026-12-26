"use strict";
const panels = {
  research:{title:"Deep research",intro:"Explore a topic with a longer, source-based brief.",cards:[["Try the workspace path","This preview shows where research starts. It does not make searches, generate a brief or retrieve sources. Open the demo workspace without signing into any service.","login"]]},
  images:{title:"Images",intro:"Describe the image you want to create."},
  plugins:{title:"Plugins",intro:"Find the tools and read-only connectors available in ChatTPG."},
  plans:{title:"Plans and pricing",intro:"This demo is free to try. It does not sell subscriptions or accept payment.",cards:[["Guest access","Try a simulated chat and a search-mode demonstration without an account.","home"],["What is included","This preview uses sample replies and simulated search.","previewHelp"]]},
  help:{title:"Help",intro:"Help with the ChatTPG preview. This is not a live support channel.",cards:[["Try chatting","Type a question and send it. Shift + Enter adds a new line on desktop.","home"],["Preview settings","Manage appearance, language and this tab’s sample conversation.","previewSettings"],["Preview data","See what this preview stores in your browser.","previewData"]]},
  settings:{title:"Settings",intro:"Manage guest preferences for this browser."},
  terms:{title:"ChatTPG demo terms",intro:"Use this demo for general assistance and experimentation.",cards:[["Check important information","The assistant can be wrong. Do not rely on it for urgent, medical, legal, or financial decisions."],["Demo limits","Guest access is limited. Availability and supported features can change. The ChatTPG code is covered by its project license."],["Third-party marks","The GitHub mark is a trademark of GitHub, Inc. Google Drive is a trademark of Google LLC. The marks identify compatible services; they do not indicate endorsement."]]},
  "data-use":{title:"How this preview uses data",intro:"These details apply to this offline ChatTPG preview, not an account or live service.",cards:[["Messages and photos","Demo messages stay in this tab. Browser-selected photos are previewed locally and are not uploaded or analyzed."],["Settings","Appearance and the sample dictation preference may be saved in this browser. Clear guest chat does not erase these preferences."],["Training and live services","No prompts are sent to a model. This preview does not train a model or fetch web results."]]},
  privacy:{title:"Guest privacy",intro:"What happens when you use ChatTPG without an account.",cards:[["Guest messages","This preview returns built-in examples in this tab. Nothing is sent to a model or written to an account. New chat and refresh clear this guest conversation."],["Photos and preferences","A guest photo stays in the page for preview. Appearance can be saved in your browser. Microphone access is disabled in this preview."],["Web search","Search mode here is a UI demo. It does not access the web or contact any source."]]}
};
const oxygenLocaleKey="oxygen-preview-interface-language";
const oxygenLocalChoices=[["en","English"],["ta","தமிழ் (Tamil)"],["auto","Browser language (English or Tamil)"]];
function normalizedOxygenPreference(value) {
  return oxygenLocalChoices.some(([key])=>key===value) ? value : "en";
}
let oxygenPreference="en";
try { oxygenPreference=normalizedOxygenPreference(localStorage.getItem(oxygenLocaleKey)); } catch {}
function oxygenLocale() {
  return oxygenPreference==="auto" ? (/^ta(?:-|$)/i.test(navigator.language || "") ? "ta" : "en") : oxygenPreference;
}
function uiText(value) {
  return oxygenLocale()==="ta" && Object.hasOwn(oxygenDictionary,value) ? oxygenDictionary[value] : value;
}
function applyOxygenLocale() {
  document.documentElement.lang=oxygenLocale();
  for(const node of document.querySelectorAll("[data-oxygen-text]")) node.textContent=uiText(node.dataset.oxygenText);
  for(const node of document.querySelectorAll("[aria-label],[title]")) {
    for (const [attr,data] of [["aria-label","oxygenAria"],["title","oxygenTitle"]]) {
      const original=node.dataset[data] || node.getAttribute(attr);
      if(original && Object.hasOwn(oxygenDictionary,original)) {
        node.dataset[data]=original;
        node.setAttribute(attr,uiText(original));
      }
    }
  }
  $("prompt").placeholder=uiText(search?guestSearchPlaceholder():guestDefaultPlaceholder());
  const demoAddress=$("demo-address");
  if(demoAddress) demoAddress.placeholder=uiText("Email address (demo only)");
}
function setOxygenLocale(value, reset=false) {
  oxygenPreference=normalizedOxygenPreference(value);
  let saved=true;
  try {
    if(reset) localStorage.removeItem(oxygenLocaleKey);
    else localStorage.setItem(oxygenLocaleKey,oxygenPreference);
  } catch { saved=false; }
  if(guestSettingsCompact.matches)guestSettingsMoreOpen=true;
  applyOxygenLocale();
  showPanel("settings",false);
  const status=$("guest-interface-status");
  status.textContent=uiText(saved ? "Interface language saved in this browser." :
    "Interface language changed for this tab. Browser storage is unavailable.");
  $("guest-interface-language").focus({preventScroll:true});
}

const oxygenThemeKey = "oxygen-preview-theme";
const oxygenThemes = [["system","System"],["light","Light"],["dark","Dark"],["black","Black"]];
const oxygenDefaultTheme=document.body.dataset.guestAuth ? "light" : "system";
let oxygenThemePreference = oxygenDefaultTheme;
function applyShade(value) {
  oxygenThemePreference = oxygenThemes.some(([key]) => key === value) ? value : oxygenDefaultTheme;
  // System is ChatTPG’s default appearance (light), regardless of OS.
  if(window.chatTPGAppearance)window.chatTPGAppearance.paint(oxygenThemePreference);
  else document.documentElement.dataset.theme = oxygenThemePreference;
}
window.addEventListener("chattpg:appearancechange",event=>{
  applyShade(event.detail.theme);
  const select=document.getElementById("guest-theme");
  if(select)select.value=oxygenThemePreference;
});
const languages = [
  ["","Auto-detect (browser default)"],["en-US","English"],["ta-IN","தமிழ் — Tamil"],
  ["hi-IN","हिन्दी — Hindi"],["te-IN","తెలుగు — Telugu"],["ar-AE","العربية — Arabic"],
  ["fr-FR","Français — French"],["ja-JP","日本語 — Japanese"],["es-ES","Español — Spanish"],
  ["zh-CN","简体中文 — Chinese"]
];
let dictationLanguage = "";
try {
  applyShade(window.chatTPGAppearance ? window.chatTPGAppearance.get() : localStorage.getItem(oxygenThemeKey));
  const saved = localStorage.getItem("oxygen-preview-dictation-language");
  if (languages.some(([value]) => value === saved)) dictationLanguage = saved;
} catch {applyShade(null);}
function savePreference(name, value) {
  try { localStorage.setItem(name,value); return true; } catch { return false; }
}
function textNode(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}
function settingsSelect(id, title, info, options, value, onChange, glyph) {
  const row = document.createElement("section"), label = textNode("label",uiText(title));
  row.className = "settings-row";
  if (glyph) {
    const symbol = document.createElement("span"); symbol.innerHTML = icon(glyph);
    label.className = "settings-label"; label.prepend(symbol.firstElementChild);
  }
  const detail = document.createElement("div"), description = textNode("p",uiText(info)), select = document.createElement("select");
  description.id = id + "-description"; label.htmlFor = id; select.id = id;
  select.setAttribute("aria-describedby",description.id);
  options.forEach(([key,text]) => select.add(new Option(uiText(text),key)));
  select.value = value;
  select.onchange = () => onChange(select.value);
  detail.append(label,description); row.append(detail,select);
  return row;
}
const guestSettingsCompact=matchMedia("(max-width:640px)");
let guestSettingsMoreOpen=false;
guestSettingsCompact.addEventListener("change",()=>{
  const details=$("guest-settings-more");
  if(!details)return;
  details.open=!guestSettingsCompact.matches || guestSettingsMoreOpen || details.contains(document.activeElement);
});
function guestSettings(panel) {
  const feedbackByName=new Map();
  function feedbackFor(name,id){
    const el=textNode("p","");el.className="panel-note settings-feedback";el.id=id;el.setAttribute("role","status");
    feedbackByName.set(name,el);return el;
  }
  function stored(saved, name) {
    const feedback=feedbackByName.get(name);
    if(feedback)feedback.textContent = uiText(saved ? name + " saved in this browser." : name + " applied in this tab. This browser did not allow saving it.");
  }
  function section(id, title, glyph) {
    const block = document.createElement("section");
    block.className="settings-section"; block.setAttribute("aria-labelledby",id);
    const heading = textNode("h2",uiText(title));
    heading.id = id;
    const mark = document.createElement("span"); mark.innerHTML = icon(glyph);
    heading.prepend(mark.firstElementChild);
    block.append(heading);
    return block;
  }
  const general = section("guest-settings-general","General","sidebar-settings");
  const dictationInfo = $("mic-inline")
    ? "Dictation detects the spoken language automatically unless you choose one here. This does not change the interface language."
    : "Dictation preferences do not change the interface. This preview does not use your microphone.";
  general.append(
    settingsSelect("guest-theme","Appearance","System uses ChatTPG’s light appearance. Your choice is saved in this browser.",oxygenThemes,oxygenThemePreference,value => {
      applyShade(value);
      stored(window.chatTPGAppearance ? window.chatTPGAppearance.choose(oxygenThemePreference) : savePreference(oxygenThemeKey,oxygenThemePreference),"Appearance");
    },"device"),
    settingsSelect("guest-interface-language","Interface language","Changes Home and Settings text. Catalog entries, some dialogs, and browser controls may remain in English.",oxygenLocalChoices,oxygenPreference,value=>setOxygenLocale(value),"globe"),
    settingsSelect("guest-language","Dictation language",dictationInfo,languages,dictationLanguage,value => {
      dictationLanguage = value; stored(savePreference("oxygen-preview-dictation-language",value),"Dictation language");
    },"globe")
  );
  for(const [id,name] of [["guest-theme","Appearance"],["guest-language","Dictation language"]]){
    const select=general.querySelector("#"+id), row=select.closest(".settings-row");
    const feedback=feedbackFor(name,id+"-feedback");
    row.firstElementChild.append(feedback);
  }
  const resetLocale=textNode("button",uiText("Reset interface language"));
  resetLocale.type="button";resetLocale.className="pill locale-reset";resetLocale.id="guest-interface-reset";
  resetLocale.onclick=()=>setOxygenLocale("en",true);
  const localeStatus=textNode("p","");
  localeStatus.id="guest-interface-status";localeStatus.className="panel-note settings-feedback";
  localeStatus.setAttribute("role","status");
  general.append(resetLocale,localeStatus);
  const controls = section("guest-settings-data","Data controls","shield");
  const data = document.createElement("div"), action = textNode("button",uiText("Clear guest chat")), status = document.createElement("p");
  data.className = "settings-note"; action.className = "pill"; action.type = "button";
  status.setAttribute("role","status");
  action.onclick = () => { clearGuestChat(); status.textContent = uiText("Guest chat cleared. No real account history exists here."); };
  data.append(textNode("h3",uiText("Guest chat")),textNode("p",uiText(document.body.dataset.guestAuth ? "Clear messages from this tab without changing your saved preferences or account." : "Clear sample messages from this tab. The preview never writes them to an account.")),action,status);
  const about = document.createElement("div");
  about.className = "settings-note";
  const publicText = !!$("composer")?.classList.contains("public-guest-composer");
  const publicMic = !!$("public-mic") && ["final","draft"].includes(document.body.dataset.publicMicMode);
  let processing = "This preview does not send chats to a model or use them for training. There is no training switch here.";
  if (publicText || publicMic) {
    const details = [];
    if (publicText) details.push("Pressing Send shares your message and up to two recent chat turns with Groq. Typing alone does not send your draft.");
    if (publicMic) {
      details.push("Stopping dictation to transcribe shares the recording with Groq. Dictation does not send a Chat message.");
      if (document.body.dataset.publicMicMode === "draft")
        details.push("If you turn on live draft, short clips are sent while you record.");
    }
    details.push("Clearing this tab cannot recall data already sent. ChatTPG has no model-training switch here.");
    processing = details.join(" ");
  }
  if(!document.body.dataset.guestAuth) about.append(textNode("h3",uiText(publicText || publicMic ? "Privacy and model processing" : "Privacy and model training")),textNode("p",uiText(processing)));
  const privacy = buttonLink("Privacy","#?panel=privacy");
  privacy.id="guest-settings-privacy";
  privacy.onclick = event => {
    if (!inPage(event)) return;
    event.preventDefault();
    history.replaceState({...history.state,oxygenGuestSettingsReturn:"privacy"},"",location.href);
    navigate("privacy");
  };
  about.append(privacy); controls.append(data,about);
  panel.append(general,controls);
  const account = document.createElement("section");
  account.className = "settings-note";
  account.append(textNode("h2",uiText("Account settings")),textNode("p",uiText(document.body.dataset.guestAuth ? "Sign in to manage your ChatTPG account. Guest preferences stay in this browser." : "The login preview is a demo. No account settings are connected.")),buttonLink("Log in","#login"));
  const more=document.createElement("details"); more.id="guest-settings-more";
  const summary=textNode("summary",uiText("More settings")); summary.id="guest-settings-more-toggle";
  more.open=!guestSettingsCompact.matches || guestSettingsMoreOpen || history.state?.oxygenGuestSettingsReturn==="privacy";
  summary.addEventListener("click",()=>{if(guestSettingsCompact.matches)guestSettingsMoreOpen=!more.open;});
  if(document.body.dataset.guestAuth){
    // Group the real controls, without hiding Data controls on mobile or
    // inventing model-training/personalisation switches. Only appearance and
    // supported locale preferences are persisted; account settings stay gated.
    const dictation=general.querySelector("#guest-language");
    if(dictation?.disabled)dictation.closest(".settings-row").remove();
    resetLocale.classList.add("guest-language-reset");
    function group(block) {
      const rows=document.createElement("div");rows.className="guest-settings-group";
      rows.append(...[...block.children].slice(1));block.append(rows);return rows;
    }
    function sideAction(row, button, heading, description, notice) {
      const copy=document.createElement("div");copy.className="guest-settings-action-copy";
      copy.append(heading,description);row.classList.add("guest-settings-action-row");
      row.replaceChildren(copy,button);if(notice)row.append(notice);
    }
    sideAction(data,action,data.querySelector("h3"),data.querySelector("p"),status);
    sideAction(about,privacy,textNode("h3",uiText("Privacy and model processing")),textNode("p",uiText("See what stays in this tab and what is sent.")));
    group(general);group(controls);
    account.classList.add("guest-settings-account","guest-settings-action-row");
    const accountCopy=document.createElement("div");accountCopy.className="guest-settings-action-copy";
    accountCopy.append(account.querySelector("h2"),account.querySelector("p"));
    const accountAction=account.querySelector("a");account.replaceChildren(accountCopy,accountAction);
    panel.append(account);
  }else{
    more.append(summary,general.querySelector("#guest-interface-language").closest(".settings-row"),general.querySelector("#guest-language").closest(".settings-row"),resetLocale,localeStatus,controls,account);
    panel.append(more);
  }
}
