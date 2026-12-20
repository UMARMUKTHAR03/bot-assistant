"use strict";
(() => {
  const origin = document.querySelector('meta[name="oxygen-whisper-mic-origin"]')?.content;
  const mic = document.querySelector("#dictate"), field = document.querySelector("#prompt");
  if (!mic || !field) return;
  if (!window.isSecureContext || origin !== location.origin) {
    mic.addEventListener("click", e => {
      e.preventDefault(); e.stopImmediatePropagation();
      if (typeof say === "function") say("The Whisper microphone backend is not connected. You can still type.");
    }, true);
    return;
  }

  const base = "/oxygen/whisper/", worklet = new URL("whisper-mic-worklet.js", document.currentScript.src);
  if (worklet.origin !== origin) return;
  const maxFrames = 45; // 14.4 s of mono 16 kHz audio; never send an oversized tail.
  let active = null;

  function el(tag, text, id) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (id) node.id = "oxygen-whisper-" + id;
    return node;
  }
  function button(text, id) {
    const node = el("button", text, id);
    node.type = "button"; node.className = "pill"; return node;
  }
  function announce(text) { if (text && typeof say === "function") say(text); }
  async function request(s, op, body, timeout = 30000) {
    const ctrl = new AbortController();
    const abort = () => ctrl.abort();
    if (op !== "cancel") {
      if (s.ctrl.signal.aborted) ctrl.abort();
      s.ctrl.signal.addEventListener("abort", abort, {once:true});
    }
    const timer = setTimeout(abort, timeout);
    try {
      const headers = {"X-Oxygen-Mic":s.id, "X-Oxygen-Language":s.lang};
      if (body) headers["Content-Type"] = "application/octet-stream";
      const r = await fetch(base + op, {method:"POST", mode:"same-origin", credentials:"same-origin",
        headers, body, signal:ctrl.signal, redirect:"error", cache:"no-store", keepalive:op === "cancel"});
      const data = await r.json();
      if (!r.ok) throw Error(typeof data.error === "string" ? data.error : "Whisper did not accept this request.");
      return {status:r.status, data};
    } finally {
      clearTimeout(timer); s.ctrl.signal.removeEventListener("abort", abort);
    }
  }
  function release(s) {
    clearTimeout(s.stopTimer); clearTimeout(s.flushTimer);
    if (s.media) { s.media.getTracks().forEach(t => t.stop()); s.media = null; }
    if (s.node) { s.node.port.onmessage = null; s.node.disconnect(); s.node = null; }
    if (s.ctx && s.ctx.state !== "closed") void s.ctx.close().catch(() => {});
    s.ctx = null;
  }
  function remoteCancel(s) {
    if (!s.startSent || s.remoteEnded) return;
    s.remoteEnded = true;
    void request(s, "cancel", undefined, 4000).catch(() => {});
  }
  function close(s, notice) {
    if (active !== s) return;
    active = null; s.ctrl.abort(); release(s); remoteCancel(s);
    s.dlg.close(); s.dlg.remove(); mic.setAttribute("aria-pressed", "false");
    field.focus(); announce(notice);
  }
  function open() {
    if (active) return;
    const dlg = el("dialog", "", "mic");
    if (!window.crypto?.randomUUID || !window.AbortController || !dlg.showModal) {
      announce("This browser does not support secure Whisper dictation. You can still type."); return;
    }
    const s = {id:crypto.randomUUID(), lang:"auto", ctrl:new AbortController(), phase:"ready",
      frames:0, serial:Promise.resolve(), dlg};
    active = s;
    dlg.setAttribute("aria-labelledby","oxygen-whisper-title");
    dlg.style.cssText = "box-sizing:border-box;max-width:min(92vw,29rem);max-height:85vh;overflow:auto;padding:22px;border:1px solid var(--line);border-radius:18px;color:var(--text);background:var(--bg)";
    const title = el("h2", "Microphone dictation", "title");
    const note = el("p", "Whisper turns your voice into text, not an AI reply. Start sends audio to this site's speech server for up to 14 seconds. Nothing is added to your message until you confirm.");
    const label = el("label", "Spoken language"); label.htmlFor = "oxygen-whisper-language";
    const lang = el("select", "", "language");
    for (const [id, name] of [["auto","Auto-detect"],["ta","Tamil"],["te","Telugu"],["en","English"],["hi","Hindi"],["ar","Arabic"],["fr","French"],["es","Spanish"],["ja","Japanese"],["zh","Chinese"]]) {
      const opt = el("option", name); opt.value = id; lang.append(opt);
    }
    const status = el("p", "Choose Start when you are ready.", "status"); status.setAttribute("role","status");
    const transcript = el("p", "", "text"); transcript.dir = "auto";
    const start = button("Start", "start"), stop = button("Stop","stop");
    const confirm = button("Confirm","confirm"), cancel = button("Cancel","cancel");
    start.disabled = true; stop.disabled = true; confirm.hidden = true;
    const actions = el("div"); actions.style.cssText = "display:flex;flex-wrap:wrap;gap:8px";
    actions.append(start, stop, confirm, cancel);
    dlg.append(title,note,label,lang,status,transcript,actions); document.body.append(dlg); dlg.showModal();
    status.textContent = "Checking the Whisper server…";
    fetch(base+"status",{credentials:"same-origin",cache:"no-store",redirect:"error",signal:s.ctrl.signal})
      .then(async r=>r.ok && (await r.json()).ready === true)
      .then(ok=>{if(active!==s)return;
        status.textContent=ok?"Choose Start when you are ready.":"Whisper is not ready. Microphone access has not been requested.";
        start.disabled=!ok;
      }).catch(()=>{if(active===s)status.textContent="Whisper is unavailable. Microphone access has not been requested.";});


    function fail(err) {
      if (active !== s || s.phase === "error") return;
      s.phase = "error"; s.ctrl.abort(); release(s); remoteCancel(s);
      mic.setAttribute("aria-pressed","false"); stop.disabled = true; confirm.hidden = true;
      status.textContent = err?.name === "NotAllowedError" ? "Microphone access was not allowed. Your draft is unchanged."
        : err?.name === "AbortError" ? "The speech server did not respond in time. Your draft is unchanged."
        : err?.message || "Microphone unavailable. Your draft is unchanged.";
      cancel.focus();
    }
    function enqueue(body) {
      if (!["recording","stopping"].includes(s.phase) || s.frames >= maxFrames) return;
      if (body.byteLength !== 10240) { fail(Error("Unexpected microphone frame size.")); return; }
      s.frames++;
      s.serial = s.serial.then(async () => {
        if (active !== s || !["recording","stopping"].includes(s.phase)) return;
        const {data} = await request(s, "chunk", body);
        if (active !== s || !["recording","stopping"].includes(s.phase)) return;
        if (typeof data.partial === "string" && data.partial) transcript.textContent = data.partial;
        if (Number.isFinite(data.samples)) transcript.dataset.samples = String(data.samples);
      }).catch(fail);
      if (s.frames >= maxFrames) stopCapture();
    }
    async function finish() {
      if (active !== s || s.phase !== "stopping" || s.finishing) return;
      s.finishing = true; release(s); await s.serial;
      if (active !== s || s.phase !== "stopping") return;
      if (!s.frames) { fail(Error("No microphone audio was received. Try again.")); return; }
      const deadline = Date.now() + 180000;
      try {
        while (active === s && s.phase === "stopping" && Date.now() < deadline) {
          const {status:code,data} = await request(s, "finish", undefined, Math.min(30000, deadline - Date.now()));
          if (active !== s || s.phase !== "stopping") return;
          if (code === 202 && data.pending === true) {
            status.textContent = "Transcribing… You can cancel while you wait.";
            await new Promise(resolve => setTimeout(resolve, 1000)); continue;
          }
          if (code !== 200 || typeof data.final !== "string" || !Number.isFinite(data.samples)) throw Error("Unexpected final transcript response.");
          s.remoteEnded = true; s.final = data.final.trim(); s.phase = "review";
          transcript.textContent = s.final; transcript.dataset.samples = String(data.samples);
          status.textContent = s.final ? "Confirm to add this text to your draft, then edit it before sending." : "No speech recognized. Your draft is unchanged.";
          confirm.hidden = !s.final; (s.final ? confirm : cancel).focus(); return;
        }
        if (active === s) fail(Error("Timed out waiting for Whisper. Your draft is unchanged."));
      } catch (e) { fail(e); }
    }
    function stopCapture() {
      if (active !== s || s.phase !== "recording") return;
      s.phase = "stopping"; stop.disabled = true; clearTimeout(s.stopTimer);
      mic.setAttribute("aria-pressed","false"); status.textContent = "Finishing your recording…";
      s.node.port.postMessage("flush"); s.flushTimer = setTimeout(() => fail(Error("Microphone capture did not finish.")), 2500);
    }
    start.onclick = async () => {
      if (active !== s || s.phase !== "ready") return;
      lang.disabled = start.disabled = true; s.lang = lang.value; s.phase = "starting";
      const Audio = window.AudioContext || window.webkitAudioContext;
      if (!Audio || !window.AudioWorkletNode || !navigator.mediaDevices?.getUserMedia) {
        fail(Error("This browser does not support secure microphone capture. You can still type.")); return;
      }
      try {
        status.textContent = "Waiting for microphone permission…";
        s.ctx = new Audio(); const ctx = s.ctx;
        if (!ctx.audioWorklet || !Number.isFinite(ctx.sampleRate) || ctx.sampleRate < 16000) throw Error("A microphone sample rate of at least 16 kHz is required.");
        const resumed=ctx.resume().then(()=>true,()=>false);
        const media=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1},video:false});
        if (active !== s) { media.getTracks().forEach(t => t.stop()); return; }
        s.media = media;
        media.getAudioTracks().forEach(t => {
          t.enabled = false;
          t.addEventListener('ended', () => close(s, 'Microphone access ended. Your draft is unchanged.'), {once:true});
        });
        if (!(await resumed)) throw Error("The browser could not start audio capture.");
        if(active!==s)return;
        await ctx.audioWorklet.addModule(worklet.href); if (active !== s) return;
        status.textContent = "Connecting to Whisper…"; s.startSent = true;
        const {data} = await request(s,"start");
        if (active !== s) return;
        if (data.recording !== true) throw Error("The Whisper server did not start a session.");
        const node = s.node = new AudioWorkletNode(ctx, "oxygen-whisper-pcm", {numberOfInputs:1,numberOfOutputs:1});
        node.onprocessorerror = () => fail(Error("The microphone stopped unexpectedly."));
        node.port.onmessage = ({data}) => {
          if (active !== s) return;
          if (data === "flushed") { void finish(); return; }
          if (data instanceof ArrayBuffer) enqueue(data);
        };
        const muted = ctx.createGain(); muted.gain.value = 0;
        ctx.createMediaStreamSource(media).connect(node).connect(muted).connect(ctx.destination);
        s.phase = "recording"; media.getAudioTracks().forEach(t => { t.enabled = true; });
        mic.setAttribute("aria-pressed","true"); status.textContent = "Listening… Interim text appears when available.";
        stop.disabled = false; stop.focus(); s.stopTimer = setTimeout(stopCapture, 14500);
      } catch (e) { fail(e); }
    };
    stop.onclick = stopCapture;
    cancel.onclick = () => close(s, "Dictation canceled.");
    confirm.onclick = () => {
      if (active !== s || s.phase !== "review" || !s.final) return;
      const old = field.value, next = old + (old && !/\s$/.test(old) ? " " : "") + s.final;
      if (field.maxLength >= 0 && next.length > field.maxLength) {
        status.textContent = "The transcript would exceed the message length limit. Your draft is unchanged."; return;
      }
      field.value = next; field.dispatchEvent(new Event("input", {bubbles:true}));
      close(s, "Transcript added to your draft. Nothing was sent.");
    };
    dlg.addEventListener("cancel", e => {e.preventDefault(); close(s, "Dictation canceled.");});
    dlg.addEventListener("close", () => { if (active === s) close(s, "Dictation canceled."); });
  }
  // The static page has its own demo onclick. Intercept only on the opt-in service.
  mic.addEventListener("click", e => { e.preventDefault(); e.stopImmediatePropagation(); open(); }, true);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && active && (['starting','recording'].includes(active.phase) ||
        (active.phase === 'stopping' && active.media))) {
      close(active, 'Dictation canceled when the page was hidden. Your draft is unchanged.');
    }
  });
  window.addEventListener("pagehide", () => { if (active) close(active, ""); });
})();
