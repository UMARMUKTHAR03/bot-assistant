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
}
function setSearch(on, moveFocus = true) {
  search = on;
  $("search-chip").hidden = !on;
  $("search-mode").setAttribute("aria-checked",String(on));
  prompt.placeholder = uiText(on ? "Search the web" : "Ask anything");
  setMenu(false);
  controls();
  if (!request) say(on ? "Web search is not connected. No lookup will be made." : "");
  if (moveFocus) prompt.focus();
}
$("search-mode").onclick = () => setSearch(!search);
$("search-chip").onclick = () => setSearch(false);
$("attach").onclick = () => {
  setMenu(false,true);
  $("photo-input").click();
};
function clearPhoto() {
  if (photo) URL.revokeObjectURL(photo);
  photo = null;
  $("photo-preview").removeAttribute("src");
  $("photo-input").value = "";
  $("attachment").hidden = true;
  controls();
}
$("remove-photo").onclick = () => { clearPhoto(); say(""); prompt.focus(); };
$("view-photo").onclick = () => { if (photo) openDialog("preview"); };
$("photo-input").onchange = () => {
  const file = $("photo-input").files?.[0];
  if (!file) return;
  clearPhoto();
  if (!/^image\//.test(file.type) || file.size > 8 * 1024 * 1024) return say("Choose an image up to 8 MB.");
  photo = URL.createObjectURL(file);
  $("photo-preview").src = photo;
  $("photo-name").textContent = file.name;
  $("attachment").hidden = false;
  say("Your photo stays in this tab and is not uploaded or analyzed.");
  controls();
};
$("photo-preview").onerror = () => { clearPhoto(); say("This image could not be opened in your browser."); };
prompt.addEventListener("input", () => {
  if (request) request.focusFirstReply = false;
  controls();
});
prompt.addEventListener("blur", () => {
  if (request) request.focusFirstReply = false;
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
messages.addEventListener("scroll",updateScrollLatest,{passive:true});
window.addEventListener("resize",updateScrollLatest);
$("scroll-latest").onclick = () => {
  messages.scrollTop = messages.scrollHeight;
  messages.focus({preventScroll:true});
  updateScrollLatest();
};
function addMessage(role, text, sources=[]) {
  const keepLatest = nearConversationEnd();
  const article = document.createElement("article");
  article.className = "message " + role;
  if (role === "assistant") {
    const heading = document.createElement("b");
    const image = document.createElement("img");
    image.src = "./assets/oxygen-mark.svg"; image.alt = "";
    heading.append(image,uiText("Oxygen · Demo reply")); article.append(heading);
  }
  const body = document.createElement("div");
  body.className = "message-text"; body.textContent = text; body.dir = "auto";
  article.append(body);
  if (role === "assistant" && text) article.append(previewReplyActions(text));
  else if (role === "user") article.append(previewOwnCopy(text,article));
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
    heading.append("Oxygen");
  }
  turn.article.querySelector(".message-text").textContent = notice;
  retryTurn = turn;
  $("retry-sample").hidden = false;
  controls(); say(notice);
}

function sendMessage(message) {
  if (request || (!message && !photo)) return;
  if (photo) return openDialog("photo");
  prompt.value = "";
  messages.hidden = false;
  chat.classList.add("has-messages");
  addMessage("user",message);
  const article = addMessage("assistant","");
  const focusFirstReply = messages.childElementCount === 2 && !search;
  prompt.focus();
  displaySample({message,search,article,timer:0,focusFirstReply});
}

$("retry-sample").onclick = () => {
  if (!retryTurn || request) return;
  displaySample(retryTurn);
  prompt.focus();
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
  chat.classList.remove("has-messages");
  setSearch(false,false);
  controls();
  updateScrollLatest();
}
function newChat() {
  clearGuestChat();
  if (mobile.matches) setSidebar(false,false);
  navigate(""); prompt.focus();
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
