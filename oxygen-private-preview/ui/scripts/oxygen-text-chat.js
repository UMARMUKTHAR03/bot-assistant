"use strict";
(() => {
  let connected=false, csrf;
  const cloud=true, model="qwen/qwen3.8-27b";
  const retry=$("retry-sample"), stop=$("stop"), originRoute="/oxygen/pilot/";
  let consent = null;
  const consentError = "Allow Groq for this tab before sending a chat. Your text has not been sent.";
  const none = cloud ? "Groq chat is unavailable. No completed reply was generated."
    : "Local Qwen3.5 4B is not connected. No AI reply was generated.";
  let active = null, saved = null;

  function labels() {
    const disclosure = $("landing-disclosure")?.querySelector("span");
    if (disclosure) {
      disclosure.removeAttribute("data-oxygen-text");
      disclosure.textContent = connected
        ? (cloud ? "Optional Groq cloud chat uses Qwen 3.8 27B. Only the current test message is sent to Groq; no chat history or files. Microphone recordings require their own Send action."
                 : "Text chat uses a local Qwen3.5 4B model. This preview does not save chats or search the web.")
        : "Live AI chat needs a connected local model. No messages are sent.";
    }
    retry.removeAttribute("data-oxygen-text"); retry.textContent = "Retry response";
    stop.removeAttribute("data-oxygen-label"); stop.removeAttribute("data-oxygen-text");
    stop.title = "Stop response"; stop.setAttribute("aria-label", stop.title);
  }
  labels();
  if (cloud) {
    const label = document.createElement("label");
    consent = document.createElement("input");
    consent.type = "checkbox"; consent.autocomplete = "off"; consent.checked = false;
    label.append(consent, " Allow this test message to be sent to Groq (Qwen 3.8 27B).");
    label.style.cssText = "display:block;font-size:.85rem;margin:.5em .25em";
    $("composer").after(label);
    consent.addEventListener("change", () => {
      if (!consent.checked && active) markStopped("Groq chat stopped. Already-sent text cannot be recalled.",true);
    });
    const baseSend = sendMessage;
    sendMessage = function (text) {
      if ($("pilot-mic-dialog")?.open && !$("mic-stop")?.disabled) { say("Stop recording before sending a Chat message."); return; }
      if (!consent.checked) { say(consentError); consent.focus(); return; }
      if (!connected) { say(none); return; }
      if ([...text].length > 500) { say("Use a test message of 500 characters or fewer."); return; }
      return baseSend(text);
    };
  }
  async function send(op, data, signal) {
    const headers = {"Content-Type":"application/json"};
    headers["X-Oxygen-Pilot-CSRF"] = csrf;
    if (op === "typed-chat" && consent?.checked) headers["X-Oxygen-Pilot"] = "typed-test-message";
    return fetch(originRoute + op, {method:"POST", headers,
      body:JSON.stringify(data), cache:"no-store", credentials:"same-origin", mode:"same-origin",
      redirect:"error", signal, keepalive:op === "cancel"});
  }
  function cancel(t) {
    if (!t?.id) return;
    if (!t.issued) { t.controller.abort(); return; }
    // Ask the model to stop before closing the stream so the active turn can acknowledge it.
    const timer = setTimeout(() => t.controller.abort(), 1500);
    void send("cancel",{id:t.id}).then(async r => {
      if (!r.ok) return;
      const data = await r.json();
      if (t.article.dataset.stopState === "requested" && t.article.dataset.stopTurn === t.id)
        t.article.dataset.stopState = data.stopped ? "acknowledged" : "not-active";
    }).catch(() => {}).finally(() => {
      clearTimeout(timer); t.controller.abort();
    });
  }
  async function streamReply(response, turn) {
    if (!response.ok) {
      const data = await response.json();
      throw Error(typeof data.error === "string" ? data.error : none);
    }
    if (!response.body || !/^application\/x-ndjson\b/.test(response.headers.get("Content-Type") || ""))
      throw Error("The local model did not return a live stream.");
    const reader = response.body.getReader(), decoder = new TextDecoder("utf-8", {fatal:true});
    let pending = "", text = "", final = null, size = 0;
    try {
      for (;;) {
        const item = await reader.read();
        if (active !== turn) return null;
        size += item.value?.byteLength || 0;
        if (size > 131072) throw Error("The local stream exceeded its limit.");
        pending += decoder.decode(item.value, {stream:!item.done});
        let newline;
        while ((newline = pending.indexOf("\n")) >= 0) {
          const line = pending.slice(0, newline); pending = pending.slice(newline + 1);
          if (!line || line.length > 32000 || final) throw Error("Invalid data in the local stream.");
          const data = JSON.parse(line);
          if (typeof data.error === "string") throw Error(data.error);
          if (typeof data.delta === "string" && data.delta) {
            if (!text) say("Oxygen is responding…");
            text += data.delta;
            if (text.length > 12000) throw Error("The local response exceeded its limit.");
            const follow = nearConversationEnd();
            turn.body.textContent = text;
            if (follow) messages.scrollTop = messages.scrollHeight;
          } else if (data.done?.model === model && data.done.reply === text.trim() && text.trim()) {
            final = data.done;
          } else {
            throw Error("Invalid data in the local stream.");
          }
        }
        if (item.done) break;
        if (pending.length > 32000) throw Error("Invalid data in the local stream.");
      }
      if (pending || !final) throw Error("The connection ended before the model finished. You can retry.");
      return final;
    } finally {
      void reader.cancel().catch(() => {});
    }
  }
  function markStopped(notice, save) {
    const turn = active;
    if (!turn) return;
    active = request = null; clearTimeout(turn.timeout);
    turn.article.removeAttribute("aria-busy");
    if (turn.issued) {
      turn.article.dataset.stopState = "requested";
      turn.article.dataset.stopTurn = turn.id;
    }
    cancel(turn);
    if (save) {
      saved = turn; retry.hidden = false; turn.body.textContent = notice; say(notice);
    }
    const focused = document.activeElement === stop;
    controls(); updateScrollLatest();
    if (focused && save) retry.focus({preventScroll:true});
  }
  const clearChat = clearGuestChat;
  clearGuestChat = function () {
    markStopped("", false); saved = null;
    clearChat(); labels();
  };
  const baseSearch = setSearch;
  setSearch = function(on, focus = true) {
    baseSearch(on, focus);
    if (on) say("Web search is not connected. No lookup will be made.");
  };
  function replaceHeading(article) {
    const b = article.querySelector("b");
    if (!b) return;
    const mark = b.querySelector("img"); b.replaceChildren();
    if (mark) b.append(mark);
    b.append("Oxygen");
  }
  async function complete(template) {
    const t = {...template, body:template.article.querySelector(".message-text"), issued:false, id:null};
    
    t.body.textContent = ""; delete t.article.dataset.stopState; delete t.article.dataset.stopTurn; replaceHeading(t.article);
    active = request = t; saved = retryTurn = null;
    retry.hidden = true; t.article.setAttribute("aria-busy","true");
    controls(); say("Oxygen is preparing a response…");
    let finished = false;
    try {
      if (t.search) throw Error("Web search is not connected. No lookup was made.");
      if (!connected) throw Error(none);
      if (cloud && !consent?.checked) throw Error(consentError);
      if ([...t.message].length > 500) throw Error("This message is too long for the local model.");
      t.id = crypto.randomUUID(); t.controller = new AbortController(); t.issued = true;
      t.timeout = setTimeout(() => {
        if (active === t) markStopped("The local model took too long. You can retry.", true);
      }, 99000);
      const r = await send("typed-chat",{id:t.id,message:t.message},t.controller.signal);
      const data = await streamReply(r,t);
      if (active !== t || !data) return;
      const follow = nearConversationEnd();
      t.body.textContent = data.reply;
      t.article.append(previewReplyActions(data.reply));
      historyTurns = [...historyTurns.slice(-6),{role:"user",content:t.message},{role:"assistant",content:data.reply}];
      finished = true; say("");
      if (follow) messages.scrollTop = messages.scrollHeight;
    } catch (e) {
      if (active !== t) return;
      t.body.textContent = e instanceof TypeError || e instanceof SyntaxError ? none : e.message || none;
      saved = t; retry.hidden = false; say("No response. Retry is available.");
    } finally {
      clearTimeout(t.timeout);
      if (active === t) consent.checked=false;
      if (active === t) {
        const focused = document.activeElement === stop;
        active = request = null; t.article.removeAttribute("aria-busy");
        controls(); updateScrollLatest();
        if (focused) (finished ? prompt : retry).focus({preventScroll:true});
      }
    }
  }
  displaySample = t => { void complete(t); };
  stop.onclick = () => markStopped("Response stopped.", true);
  retry.onclick = () => { if (saved && !active) { void complete(saved); prompt.focus(); } };
  prompt.addEventListener("input",()=>{consent.checked=false;});
  if (window.isSecureContext && typeof crypto.randomUUID==="function"){
    fetch(originRoute+"catalog",{cache:"no-store",credentials:"same-origin",mode:"same-origin",redirect:"error"})
      .then(async res=>{if(!res.ok)throw Error();return res.json();}).then(data=>{
        if(!data.typedChat||typeof data.csrf!=="string")throw Error();
        csrf=data.csrf;connected=true;labels();
        if(Array.isArray(data.liveMic)) document.dispatchEvent(new CustomEvent("oxygen-mic-ready",{detail:{languages:data.liveMic,csrf:data.csrf,interim:data.interimMic===true,limits:data.micLimits}}));
      }).catch(()=>say("Private Groq Chat is not connected."));
  }
  window.addEventListener("pagehide",() => markStopped("", false));
})();
