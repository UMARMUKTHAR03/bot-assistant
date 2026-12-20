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
  if (!request) say(on ? "Web search is simulated in this preview. No browsing is performed." : "");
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
function context(message) {
  const tail = historyTurns.slice(-4);
  const bytes = (value) => new TextEncoder().encode(value).length;
  const budget = Math.min(2000, 5000 - bytes(message));
  while (tail.length && tail.reduce((total, item) => total + bytes(item.content),0) > budget) tail.splice(0,2);
  return tail;
}
let retryTurn = null;

function interruptSample(notice) {
  if (!request) return;
  const turn = request;
  clearTimeout(turn.timer);
  request = null;
  turn.article.removeAttribute("aria-busy");
  const note = textNode("p",uiText(notice));
  note.className = "sample-result status";
  turn.article.append(note);
  retryTurn = turn;
  $("retry-sample").hidden = false;
  const wasOnStop = document.activeElement === $("stop");
  controls();
  say(notice);
  if (wasOnStop) $("retry-sample").focus({preventScroll:true});
}

function displaySample(turn) {
  request = turn;
  retryTurn = null;
  $("retry-sample").hidden = true;
  turn.article.setAttribute("aria-busy","true");
  turn.article.querySelector(".sample-result")?.remove();
  const body = turn.article.querySelector(".message-text");
  body.textContent = "";
  controls();
  say("Showing a local sample reply…");
  try {
    const reply = uiText(demoReply(turn.message,context(turn.message),turn.search));
    if (!reply || !reply.trim()) throw new Error("Empty sample");
    const words = reply.match(/\S+\s*/gu) || [];
    const allAtOnce = demoAccount || matchMedia("(prefers-reduced-motion: reduce)").matches;
    let offset = 0;
    function showWords() {
      if (request !== turn) return;
      const follow = nearConversationEnd();
      const end = allAtOnce ? words.length : Math.min(offset + 2, words.length);
      body.append(document.createTextNode(words.slice(offset,end).join("")));
      offset = end;
      if (offset === words.length) {
        turn.article.append(previewReplyActions(reply));
        turn.article.removeAttribute("aria-busy");
        historyTurns = [...historyTurns.slice(-2),{role:"user",content:turn.message},{role:"assistant",content:reply}];
        request = null;
        const wasOnStop = document.activeElement === $("stop");
        controls();
        if (turn.focusFirstReply && follow && document.activeElement === prompt && !prompt.value) {
          const heading = turn.article.querySelector("b");
          if (heading) {
            heading.setAttribute("tabindex","-1");
            heading.focus({preventScroll:true});
          }
        } else if (wasOnStop) prompt.focus({preventScroll:true});
        say("");
      } else {
        turn.timer = setTimeout(showWords,140);
      }
      if (follow) messages.scrollTop = messages.scrollHeight;
      updateScrollLatest();
    }
    showWords();
  } catch {
    interruptSample("Could not display the sample reply.");
  }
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
$("stop").onclick = () => interruptSample("Sample reply stopped.");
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
function startDictation(field,button,announce,refresh) {
  presentDialog({glyph:"mic",title:"Dictation is disabled in this preview",
    text:"This offline demo never requests microphone permission. Add sample text to see how a transcription would appear before sending.",requiresAccount:false});
  const sample = document.createElement("button");
  sample.className = "pill";
  sample.textContent = "Insert sample transcript";
  sample.onclick = () => {
    field.value = (field.value.trimEnd() + " Hello Oxygen").trim().slice(0,field.maxLength);
    modal.close(); refresh(); field.focus();
  };
  $("dialog-actions").prepend(sample);
}
$("dictate").onclick = () => startDictation(prompt,$("dictate"),say,controls);
