"use strict";
function resizePrompt() {
  prompt.style.height = "auto";
  prompt.style.height = Math.min(148,prompt.scrollHeight) + "px";
}
function controls() {
  const typing = !!prompt.value.trim() || !!photo;
  const showSend = typing || search || historyTurns.length > 0;
  $("send").hidden = !showSend || !!request;
  $("send").disabled = !typing || !!request;
  $("voice").hidden = showSend || !!request;
  $("stop").hidden = !request;
  resizePrompt();
  if(document.body.dataset.guestAuth){
    let counter=$("guest-prompt-limit");
    if(!counter){
      counter=document.createElement("p");counter.id="guest-prompt-limit";counter.setAttribute("role","status");
      counter.hidden=true;$("composer").after(counter);
    }
    const max=prompt.maxLength,n=prompt.value.length,near=max>0&&n>=max-50;
    counter.hidden=!near;
    const text=near?uiText(n>=max?"Message limit reached":"Message length")+" · "+n+" / "+max:"";
    if(counter.textContent!==text)counter.textContent=text;
  }
}
function guestDefaultPlaceholder(){return document.body.dataset.guestAuth?"Ask ChatTPG":"Ask anything";}
function guestSearchPlaceholder() {
  return document.body.dataset.guestSearch==="tavily-basic" ? "Search the web" : "Search preview (not connected)";
}
function setSearch(on, moveFocus = true) {
  search = on;
  $("composer").classList.toggle("search-preview", on);
  $("search-chip").hidden = !on;
  $("search-mode").setAttribute("aria-checked",String(on));
  prompt.placeholder = uiText(on ? guestSearchPlaceholder() : guestDefaultPlaceholder());
  setMenu(false);
  controls();
  if (!request) say(on ? (document.body.dataset.guestSearch==="tavily-basic"
    ? uiText("Web search")
    : "Web search is not connected. No lookup will be made.") : "", on && document.body.dataset.guestSearch==="tavily-basic");
  if (moveFocus) prompt.focus({preventScroll:true});
}
$("search-mode").onclick = () => setSearch(!search);
$("search-chip").onclick = () => setSearch(false);
$("attach").onclick = () => {
  setMenu(false,true);
  $("photo-input").click();
};
let photoSelectionVersion = 0;
function clearPhoto() {
  photoSelectionVersion++;
  if (photo) URL.revokeObjectURL(photo);
  photo = null;
  $("photo-preview").removeAttribute("src");
  $("photo-input").value = "";
  $("attachment").hidden = true;
  controls();
}
$("remove-photo").onclick = () => { clearPhoto(); say(""); prompt.focus({preventScroll:true}); };
$("view-photo").onclick = () => { if (photo) openDialog("preview"); };
async function chooseChatPhoto(files) {
  const version = ++photoSelectionVersion;
  const file = files.length === 1 ? files[0] : null;
  if (!file || !/^image\//.test(file.type) || !file.size || file.size > 8 * 1024 * 1024) {
    say("Choose one image up to 8 MB. Any existing photo was kept.");
    return;
  }
  const url = URL.createObjectURL(file);
  try {
    const check = new Image();
    check.src = url;
    await check.decode();
  } catch {
    URL.revokeObjectURL(url);
    if (version === photoSelectionVersion) say("This image could not be opened. Any existing photo was kept.");
    return;
  }
  // A newer selection, Remove or New Chat owns the current draft.
  if (version !== photoSelectionVersion) { URL.revokeObjectURL(url); return; }
  if (photo) URL.revokeObjectURL(photo);
  photo = url;
  $("photo-preview").src = url;
  $("photo-name").textContent = file.name;
  $("attachment").hidden = false;
  say("Your photo stays in this tab and is not uploaded or analyzed.");
  controls();
}
$("photo-input").onchange = () => {
  const files = Array.from($("photo-input").files || []);
  $("photo-input").value = "";
  if (files.length) void chooseChatPhoto(files);
};
$("composer").addEventListener("dragover", event => {
  if (Array.from(event.dataTransfer?.types || []).includes("Files")) {
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  }
});
$("composer").addEventListener("drop", event => {
  const files = Array.from(event.dataTransfer?.files || []);
  if (!files.length) return;
  event.preventDefault();
  void chooseChatPhoto(files);
});
prompt.addEventListener("paste", event => {
  const files = Array.from(event.clipboardData?.files || []);
  if (!files.length) return;
  event.preventDefault();
  void chooseChatPhoto(files);
});
prompt.addEventListener("input", () => {
  if (request) request.focusReply = false;
  controls();
});
prompt.addEventListener("blur", () => {
  if (request) request.focusReply = false;
});
prompt.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault(); $("composer").requestSubmit();
  }
});
function nearConversationEnd() {
  return messages.scrollHeight - messages.scrollTop - messages.clientHeight <= 72;
}
function updateScrollLatest() {
  const button = $("scroll-latest");
  const hide = messages.hidden || chat.hidden || !chat.classList.contains("has-messages") || nearConversationEnd();
  if (hide && document.activeElement === button && !messages.hidden && !chat.hidden) messages.focus({preventScroll:true});
  button.hidden = hide;
}
messages.addEventListener("scroll",() => {
  if (request && !nearConversationEnd()) request.focusReply = false;
  updateScrollLatest();
},{passive:true});
messages.addEventListener("wheel", event => {
  if (request && event.deltaY < 0) request.focusReply = false;
},{passive:true});
document.addEventListener("pointerdown", event => {
  if (request && !$("composer").contains(event.target)) request.focusReply = false;
},true);
window.addEventListener("resize",updateScrollLatest);
// A long reply can grow the log while the scroll position stays unchanged.
let latestLayoutFrame = 0;
function queueScrollLatest() {
  if (latestLayoutFrame) return;
  latestLayoutFrame = requestAnimationFrame(() => {
    latestLayoutFrame = 0;
    updateScrollLatest();
  });
}
new MutationObserver(queueScrollLatest).observe(messages,{childList:true,subtree:true,characterData:true});
if (typeof ResizeObserver === "function") {
  let previousLogHeight = 0;
  new ResizeObserver(() => {
    const height = messages.clientHeight;
    // If opening the keyboard shrinks the chat viewport, only follow the
    // bottom when the reader was already near the bottom at the prior height.
    if (height && previousLogHeight > height &&
        messages.scrollHeight - messages.scrollTop - previousLogHeight <= 72) {
      messages.scrollTop = messages.scrollHeight;
    }
    previousLogHeight = height;
    queueScrollLatest();
  }).observe(messages);
}
$("scroll-latest").onclick = () => {
  messages.scrollTop = messages.scrollHeight;
  messages.focus({preventScroll:true});
  updateScrollLatest();
};
let guestConversationTitle;
function updateGuestConversationTitle(message) {
  if(!document.body.dataset.guestAuth)return;
  if(!guestConversationTitle){
    guestConversationTitle=document.createElement("h1");
    guestConversationTitle.id="guest-conversation-title";guestConversationTitle.dir="auto";
    // The first prompt remains visible in its message bubble. Preserve the
    // meaningful conversation heading for assistive tech, not as a duplicate
    // copy above the message or an invented summary.
    guestConversationTitle.classList.add("sr-only");
    guestConversationTitle.hidden=true;
    messages.before(guestConversationTitle);
  }
  if(message===null){
    guestConversationTitle.hidden=true;guestConversationTitle.textContent="";
    messages.removeAttribute("aria-labelledby");messages.setAttribute("aria-label","Conversation");
  }else if(guestConversationTitle.hidden && message.trim()){
    const words=Array.from(message.trim().replace(/\s+/gu," ")), label=words.slice(0,80).join("")+(words.length>80?"…":"");
    guestConversationTitle.textContent=label;guestConversationTitle.hidden=false;
    messages.setAttribute("aria-labelledby",guestConversationTitle.id);messages.removeAttribute("aria-label");
  }
}
function addMessage(role, text, sources=[]) {
  const keepLatest = nearConversationEnd();
  const article = document.createElement("article");
  article.className = "message " + role;
  if (role === "assistant") {
    const heading = document.createElement("b");
    heading.setAttribute("role","heading");
    heading.setAttribute("aria-level",document.body.dataset.guestAuth?"2":"4");
    heading.tabIndex = -1;
    if(document.body.dataset.guestAuth){
      // Identify the response for assistive technology without repeating the app brand.
      heading.textContent="Assistant reply";heading.className="guest-response-label sr-only";
    }else{
      const image = document.createElement("img");
      image.src = "./assets/oxygen-mark.svg"; image.alt = "";
      heading.append(image,uiText("ChatTPG · Demo reply"));
    }
    article.append(heading);
  }
  const body = document.createElement("div");
  body.className = "message-text"; body.textContent = text; body.dir = "auto";
  if(document.body.dataset.guestAuth && role==="assistant")body.tabIndex=-1;
  if(role==="user")updateGuestConversationTitle(text);
  article.append(body);
  if (role === "assistant" && text) article.append(previewReplyActions(text));
  else if (role === "user") article.append(previewOwnCopy(text));
  messages.append(article);
  if (keepLatest) messages.scrollTop = messages.scrollHeight;
  updateScrollLatest();
  return article;
}
let retryTurn = null;

function displaySample(turn) {
  // Fail closed even if the optional same-origin chat adapter failed to load.
  const notice = turn.search ? "Web search is not connected. No lookup was made."
    : "Local Qwen3.5 4B is not connected. No AI reply was generated.";
  const heading = turn.article.querySelector("b");
  if (heading) {
    const mark = heading.querySelector("img");
    heading.replaceChildren();
    if (mark) heading.append(mark);
    heading.append(document.body.dataset.guestAuth?"Assistant reply":"ChatTPG");
  }
  turn.article.querySelector(".message-text").textContent = notice;
  retryTurn = turn;
  $("retry-sample").hidden = false;
  controls(); say(notice);
}

function desktopReplyFocus() {
  return !mobile.matches && window.matchMedia("(hover:hover) and (pointer:fine)").matches;
}
function mayFocusReply(turn, heading) {
  if (!turn.focusReply || !desktopReplyFocus() || chat.hidden || messages.hidden ||
      document.activeElement !== prompt || prompt.value || !heading.isConnected ||
      !nearConversationEnd() || document.querySelector("dialog[open]")) return false;
  // Don't focus an off-screen target or pull a reader away from older replies.
  const reply = heading.getBoundingClientRect(), log = messages.getBoundingClientRect();
  return reply.height > 0 && reply.top >= log.top - 1 && reply.bottom <= log.bottom + 1;
}

function sendMessage(message) {
  if (request || (!message && !photo)) return;
  if (photo) return openDialog("photo");
  prompt.value = "";
  messages.hidden = false;
  chat.classList.add("has-messages");
  addMessage("user",message);
  const article = addMessage("assistant","");
  const touchSend = $("composer").classList.contains("public-guest-composer") &&
    (mobile.matches || window.matchMedia("(pointer:coarse)").matches);
  const focusReply = !touchSend && !search && desktopReplyFocus();
  if (touchSend) {
    // Dismiss a mobile keyboard in the trusted Send event, not when the reply
    // arrives. A user who reopens the field while waiting keeps their focus.
    prompt.blur();
    messages.focus({preventScroll:true});
  } else prompt.focus({preventScroll:true});
  displaySample({message,search,article,timer:0,focusReply});
}

$("retry-sample").onclick = () => {
  if (!retryTurn || request) return;
  retryTurn.focusReply = false;
  displaySample(retryTurn);
  prompt.focus({preventScroll:true});
};
$("composer").onsubmit = (event) => { event.preventDefault(); sendMessage(prompt.value.trim()); };
$("starter").onclick = () => sendMessage(uiText("What can you do?"));
function clearGuestChat() {
  clearTimeout(request?.timer);
  request = retryTurn = null;
  $("retry-sample").hidden = true;
  cancelDictation();
  historyTurns = [];
  prompt.value = "";
  clearPhoto();
  messages.replaceChildren(); messages.hidden = true;
  updateGuestConversationTitle(null);
  chat.classList.remove("has-messages");
  setSearch(false,false);
  controls();
  updateScrollLatest();
}
function newChat() {
  clearGuestChat();
  if (mobile.matches) setSidebar(false,false);
  navigate(""); prompt.focus({preventScroll:true});
}
$("new-chat").onclick = newChat;
$("iphone-drawer-chat").onclick = newChat;
function cancelDictation(message = "") {
  if (!recognition) return;
  const active = recognition;
  recognition = null;
  active.speech.abort();
  active.button.setAttribute("aria-pressed","false");
  if (message) { active.announce(message); active.field.focus(); }
}
function startDictation(_field,button,announce) {
  button.setAttribute('aria-pressed','false');
  announce('The Whisper microphone backend is not connected. You can still type.');
}
$("dictate").onclick = () => startDictation(prompt,$("dictate"),say,controls);
