"use strict";
const shareBox = $("reply-share");
const shareText = $("reply-share-text");
const shareStatus = $("reply-share-status");
const messageActions = Object.freeze({
  copy:'<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
  good:'<path d="M7 10v10m0-10 4-7c1-1 3 0 3 2l-1 5h5a2 2 0 0 1 2 3l-2 6a2 2 0 0 1-2 1H4v-9a1 1 0 0 1 1-1z"/>',
  bad:'<path d="M7 14V4m0 10 4 7c1 1 3 0 3-2l-1-5h5a2 2 0 0 0 2-3l-2-6a2 2 0 0 0-2-1H4v9a1 1 0 0 0 1 1z"/>',
  share:'<path d="M12 15V3m-4 4 4-4 4 4M7 11H6a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-6a2 2 0 0 0-2-2h-1"/>'
});
function revealReplyText(text, copyOnly=false, userMessage=false) {
  shareText.value = text;
  shareBox.dataset.kind = userMessage ? "message" : "reply";
  $("reply-share-download").hidden = userMessage;
  $("reply-share-help").textContent = userMessage
    ? "Only your selected message is included. Nothing is shared or sent."
    : "Copy or download only this reply as text. ChatTPG does not publish your chat or create a public link.";
  $("reply-share-title").textContent = copyOnly ? (userMessage ? "Copy message" : "Copy reply") : "Share reply";
  shareStatus.textContent = copyOnly ? "Automatic copy is blocked. Select and copy this text." : "";
  shareBox.showModal();
  if (copyOnly) { shareText.focus(); shareText.select(); }
  else $("reply-share-copy").focus();
}
async function copyReplyText(text) {
  try {
    if (!navigator.clipboard?.writeText) return false;
    await navigator.clipboard.writeText(text);
    return true;
  } catch { return false; }
}
function previewOwnCopy(text) {
  const row = document.createElement("div");
  row.className = "own-message-copy";
  const live = document.createElement("span");
  live.className = "sr-only";
  live.setAttribute("role","status");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "icon-button reply-action";
  button.title = "Copy message";
  button.setAttribute("aria-label","Copy message");
  button.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + messageActions.copy + '</svg>';
  button.onclick = async () => {
    live.textContent = "";
    if (await copyReplyText(text)) live.textContent = "Message copied";
    else if (button.isConnected && !document.querySelector("dialog[open]")) revealReplyText(text,true,true);
  };
  row.append(button,live);
  return row;
}
function previewReplyActions(text) {
  const row = document.createElement("div");
  row.className = "reply-actions";
  row.setAttribute("role","group");
  row.setAttribute("aria-label","Actions for ChatTPG reply");
  const live = document.createElement("span");
  live.className = "reply-action-status";
  live.setAttribute("role","status");
  let rating = null;
  const ratingButtons = new Map();
  const labels = {copy:"Copy response",good:"Good response",bad:"Bad response",share:"Share"};
  for (const [action, path] of Object.entries(messageActions)) {
    const label = labels[action];
    const button = document.createElement("button");
    button.type = "button";
    button.className = "icon-button reply-action";
    button.title = label;
    button.setAttribute("aria-label",label);
    button.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + path + '</svg>';
    if (action === "good" || action === "bad") {
      button.setAttribute("aria-pressed","false");
      button.setAttribute("aria-description","This selection stays in this tab and is not sent.");
      ratingButtons.set(action,button);
    } else if (action === "share") {
      button.title = "Copy or download reply text";
      button.setAttribute("aria-haspopup","dialog");
      button.setAttribute("aria-controls","reply-share");
      button.setAttribute("aria-description","Copy or download reply text. No public link is created.");
    }
    button.onclick = async () => {
      if (ratingButtons.has(action)) {
        rating = rating === action ? null : action;
        for (const [key, control] of ratingButtons) control.setAttribute("aria-pressed",String(key === rating));
        live.textContent = rating ? "Feedback selected only in this tab. Nothing was sent." : "Local feedback cleared.";
      } else if (action === "share") revealReplyText(text);
      else {
        live.textContent = "";
        if (await copyReplyText(text)) live.textContent = "Reply copied";
        else if (button.isConnected && !document.querySelector("dialog[open]")) revealReplyText(text,true);
      }
    };
    row.append(button);
  }
  row.append(live);
  return row;
}
$("reply-share-copy").onclick = async () => {
  if (await copyReplyText(shareText.value)) shareStatus.textContent = shareBox.dataset.kind === "message" ? "Message copied" : "Reply copied";
  else {
    shareText.focus(); shareText.select();
    shareStatus.textContent = "Clipboard access is blocked. Use your browser’s Copy command on the selected text.";
  }
};
$("reply-share-download").onclick = () => {
  const url = URL.createObjectURL(new Blob([shareText.value],{type:"text/plain;charset=utf-8"}));
  const link = document.createElement("a");
  link.href = url; link.download = document.body.dataset.guestAuth ? "ChatTPG-reply.txt" : "oxygen-demo-reply.txt";
  link.click(); setTimeout(() => URL.revokeObjectURL(url),1000);
  shareStatus.textContent = "Reply text download requested.";
};
shareBox.addEventListener("close", () => { shareStatus.textContent = ""; shareText.value = ""; });

document.addEventListener("keydown", event => {
  if (event.key !== "Tab" || !mobile.matches || !document.body.classList.contains("mobile-open") ||
      document.querySelector("dialog[open]") || !$("sidebar-research-popover").hidden) return;
  const drawer = $("sidebar");
  const items = [...drawer.querySelectorAll("a[href],button:not([disabled])")].filter(node => node.getClientRects().length);
  const first = items[0], last = items.at(-1);
  if (!first) return;
  if (!drawer.contains(document.activeElement) || (event.shiftKey && document.activeElement === first) ||
      (!event.shiftKey && document.activeElement === last)) {
    event.preventDefault(); (event.shiftKey ? last : first).focus();
  }
});
for (const brand of document.querySelectorAll(".layout .brand")) {
  brand.addEventListener("click",event => {
    if (!inPage(event)) return;
    event.preventDefault(); navigate(""); prompt.focus();
  });
}

const railShortcuts = $("rail-shortcuts");
for (const original of document.querySelectorAll("#sidebar nav > .nav-item")) {
  const label = original.querySelector("[data-oxygen-text]")?.dataset.oxygenText || original.textContent.trim();
  const shortcut = original.cloneNode(false);
  shortcut.removeAttribute("id");
  shortcut.dataset.oxygenAria=shortcut.dataset.oxygenTitle=label;
  shortcut.setAttribute("aria-label",uiText(label));
  shortcut.title = uiText(label);
  const glyph = original.querySelector("i").cloneNode(true);
  glyph.setAttribute("aria-hidden","true");
  shortcut.append(glyph);
  shortcut.addEventListener("click",event => {
    if (original.id === "new-chat") return newChat();
    if (original.dataset.panel) followPanelLink(shortcut,event);
  });
  railShortcuts.append(shortcut);
}
