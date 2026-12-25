"use strict";
// Isolated guest-only feature adapters (Tasks 5-8: Images, Files, Search, Deep Research).
// Disabled by default: when window.OXYGEN_GUEST_ADAPTERS is unset, no external requests
// are made and every unavailable capability keeps its honest preview/login-required state.
(() => {
  const MAX_FILE_BYTES = 2 * 1024 * 1024;
  const ALLOWED_FILE_EXT = /\.(txt|md|csv|json|pdf)$/i;
  const ALLOWED_IMAGE_MIME = new Set(["image/png", "image/jpeg", "image/webp"]);
  const adapters = () => window.OXYGEN_GUEST_ADAPTERS || {};
  // Exact-Origin is required by ChatTPG. For a same-origin POST, a no-referrer
  // policy can instead serialize Origin as "null". Send at most the site root,
  // never the page path, query, hash, cookies or a cross-origin redirect.
  const guestPostOrigin = Object.freeze({mode:"same-origin",referrerPolicy:"same-origin",referrer:"/"});
  const featureFailure = res => Object.assign(new Error(), {status:res.status,
    reason:res.headers.get("X-Oxygen-Reason"), seconds:publicRetrySeconds(res)});
  function failureText(name, err) {
    // Only display local copy; never display text from an upstream response.
    const again = err.seconds ? " Try again in " + err.seconds + " seconds or later." : " Try again later.";
    if (err.reason === "local_quota") return "ChatTPG guest quota reached for " + name + "." + again;
    if (err.reason === "local_busy") return "ChatTPG is handling another request." + again;
    if (err.reason === "provider_limited") return "The " + name + " provider is limiting requests." + again;
    if (err.reason === "provider_quota") return "The " + name + " provider's quota was reached." + again;
    if (err.reason === "provider_busy") return "The " + name + " provider is busy." + again;
    if (err.status === 429) return name + " quota or capacity limit reached." + again;
    if (err.status === 504) return name + " timed out. You can retry.";
    return name + " unavailable. You can retry later.";
  }
  const filesEndpoint = () => document.body.dataset.guestFiles === "bounded";

  function safeHttpsUrl(raw) {
    try {
      if (typeof raw !== "string" || raw.length > 2048 || !raw.startsWith("https://") || /[\\\s\u0000-\u001f\u007f]/u.test(raw)) return null;
      const u = new URL(raw);
      if (u.protocol !== "https:" || u.username || u.password || u.port || !/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/i.test(u.hostname) || /\.(?:localhost|local|internal|onion|home\.arpa)$/i.test(u.hostname)) return null;
      return u.href;
    } catch {
      return null;
    }
  }

  function renderSourceList(container, sources, isFixture, newsWindow=null) {
    container.replaceChildren();
    if (isFixture) {
      const tag = document.createElement("p");
      tag.className = "panel-note";
      tag.textContent = "Local test fixture results (not live web search).";
      container.append(tag);
    }
    if (!sources.length) {
      const empty = document.createElement("p");
      empty.className = "panel-note";
      empty.textContent = newsWindow
        ? "No matching sources with a date in the requested window. No broader search was run."
        : "No matching sources returned.";
      container.append(empty);
      return;
    }
    const ul = document.createElement("ul");
    ul.className = "guest-search-results";
    for (const s of sources.slice(0, 8)) {
      const href = safeHttpsUrl(s?.url);
      const title = typeof s?.title === "string" ? Array.from(s.title.trim()).slice(0, 200).join("") : "";
      if (!href || !title) continue;
      const li = document.createElement("li");
      li.className = "guest-search-card";
      const header = document.createElement("div");
      header.className = "guest-search-head";
      const a = document.createElement("a");
      a.className = "guest-search-title";
      a.href = href;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = title;
      const domain = document.createElement("span");
      domain.className = "guest-search-domain";
      domain.textContent = new URL(href).hostname.replace(/^www\./i, "");
      header.append(a, domain);
      li.append(header);
      const stamp = typeof s.sourceDate === "string" && /^\d{4}-\d{2}-\d{2}$/.test(s.sourceDate)
        ? Date.parse(s.sourceDate + "T00:00:00Z") : NaN;
      if (Number.isFinite(stamp) && new Date(stamp).toISOString().slice(0,10) === s.sourceDate) {
        const d = document.createElement("time");
        d.dateTime = s.sourceDate;
        d.textContent = s.sourceDate;
        li.append(document.createTextNode(" · Source date (Tavily estimate): "), d);
      }
      if (typeof s.snippet === "string" && s.snippet.trim()) {
        const p = document.createElement("span");
        p.className = "guest-search-snippet";
        p.textContent = Array.from(s.snippet.trim()).slice(0, 500).join("");
        li.append(p);
      }
      ul.append(li);
    }
    container.append(ul);
  }

  // --- Task 6: Safe guest file picker (preview-only by default, max 2 MB) ---
  let guestFile = null;
  let guestFileChip = null;
  const toolsMenu = document.getElementById("tools-menu");
  const composer = document.getElementById("composer");
  if (toolsMenu && composer) {
    const input = document.createElement("input");
    input.type = "file";
    input.id = "guest-file-input";
    input.accept = ".txt,.md,.csv,.json,.pdf";
    input.hidden = true;
    composer.append(input);

    const chip = document.createElement("div");
    chip.id = "guest-file-chip";
    chip.className = "guest-file-card";
    chip.hidden = true;
    const headRow = document.createElement("div");
    headRow.className = "guest-file-head";
    const fileGlyph = document.createElement("i");
    fileGlyph.className = "guest-file-icon";
    fileGlyph.setAttribute("aria-hidden", "true");
    if (typeof icon === "function") fileGlyph.innerHTML = icon("clip");
    const nameEl = document.createElement("span");
    nameEl.id = "guest-file-name";
    const statusEl = document.createElement("span");
    statusEl.id = "guest-file-status";
    statusEl.className = "guest-file-status";
    const rmBtn = document.createElement("button");
    rmBtn.type = "button";
    rmBtn.id = "guest-file-remove";
    rmBtn.className = "icon-button";
    rmBtn.setAttribute("aria-label", "Remove file");
    rmBtn.title = "Remove file";
    if (typeof icon === "function") rmBtn.innerHTML = icon("close");
    else rmBtn.textContent = "×";
    headRow.append(fileGlyph, nameEl, rmBtn);
    const actionsRow = document.createElement("div");
    actionsRow.className = "guest-file-actions";
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.id = "guest-file-cancel";
    cancelBtn.className = "pill";
    cancelBtn.textContent = "Cancel";
    cancelBtn.hidden = true;
    const retryBtn = document.createElement("button");
    retryBtn.type = "button";
    retryBtn.id = "guest-file-retry";
    retryBtn.className = "pill";
    retryBtn.textContent = "Retry";
    retryBtn.hidden = true;
    const submitBtn = document.createElement("button");
    submitBtn.type = "button";
    submitBtn.id = "guest-file-submit";
    submitBtn.className = "pill primary";
    submitBtn.textContent = "Upload and parse";
    submitBtn.hidden = true;
    actionsRow.append(submitBtn, cancelBtn, retryBtn);
    const extracted = document.createElement("details");
    extracted.id = "guest-file-extracted";
    extracted.hidden = true;
    const summary = document.createElement("summary");
    summary.textContent = "Extracted text";
    const preview = document.createElement("pre");
    preview.className = "guest-file-extracted-preview";
    extracted.append(summary, preview);
    chip.append(headRow, statusEl, actionsRow, extracted);
    composer.insertBefore(chip, document.getElementById("prompt"));
    guestFileChip = chip;

    let fileCtrl = null;
    cancelBtn.onclick = () => {
      fileCtrl?.abort();
      fileCtrl = null;
      cancelBtn.hidden = true;
      retryBtn.hidden = !guestFile;
      statusEl.textContent = filesEndpoint() ? "Stopped waiting. An upload already sent cannot be recalled. Draft and photo kept." : "Canceled. Draft and photo kept.";
      if (typeof say === "function") say(statusEl.textContent);
    };

    function resetGuestFile() {
      fileCtrl?.abort();
      fileCtrl = null;
      guestFile = null;
      input.value = "";
      chip.hidden = true;
      cancelBtn.hidden = true;
      retryBtn.hidden = true;
      nameEl.textContent = "";
      statusEl.textContent = "";
      submitBtn.hidden = true;
      preview.textContent = ""; extracted.hidden = true; extracted.open = false;
    }
    rmBtn.onclick = () => {
      resetGuestFile();
      if (typeof say === "function") say("File removed. Draft kept.");
      document.getElementById("prompt")?.focus({ preventScroll: true });
    };

    const clearWithGuestFile = typeof clearGuestChat === "function" ? clearGuestChat : null;
    if (clearWithGuestFile) clearGuestChat = () => { resetGuestFile(); clearWithGuestFile(); };
    window.addEventListener("pagehide", resetGuestFile);

    async function processGuestFile(file) {
      fileCtrl?.abort();
      submitBtn.hidden = true;
      preview.textContent = ""; extracted.hidden = true; extracted.open = false;
      const ctrl = (fileCtrl = new AbortController());
      cancelBtn.hidden = false;
      retryBtn.hidden = true;
      const fn = adapters().files;
      if (typeof fn === "function") {
        statusEl.textContent = "Processing locally…";
        try {
          const res = await fn({ name: file.name, type: file.type, size: file.size });
          if (fileCtrl !== ctrl) return;
          statusEl.textContent = res?.summary || "Processed locally.";
          if (typeof say === "function") say(statusEl.textContent);
        } catch (err) {
          if (fileCtrl !== ctrl) return;
          statusEl.textContent = err?.message || "Could not process file.";
          retryBtn.hidden = false;
          if (typeof say === "function") say(statusEl.textContent);
        } finally {
          if (fileCtrl === ctrl) {
            cancelBtn.hidden = true;
            fileCtrl = null;
          }
        }
        return;
      }
      if (filesEndpoint()) {
        statusEl.textContent = "Uploading to ChatTPG for parsing…";
        try {
          const body = await file.arrayBuffer();
          if (fileCtrl !== ctrl) return;
          const res = await fetch("/v1/files", {
            ...guestPostOrigin,
            method: "POST",
            credentials: "omit",
            redirect: "error",
            headers: {
              "Content-Type": file.type || "application/octet-stream",
              "X-Oxygen-Filename": encodeURIComponent(file.name),
            },
            body,
            signal: ctrl.signal,
          });
          if (fileCtrl !== ctrl) return;
          const data = await res.json().catch(() => ({}));
          // Decoding can finish after cancel, removal, or another file selection.
          if (fileCtrl !== ctrl) return;
          if (!res.ok) {
            statusEl.textContent = data?.error || (res.status === 503 ? "File processing is not enabled." : "Could not parse file.");
            retryBtn.hidden = ![429, 502, 504].includes(res.status);
          } else {
            const extra = data.pagesTotal ? ` · ${data.pagesRead}/${data.pagesTotal} pages` : data.rowsRead ? ` · ${data.rowsRead} rows` : "";
            if (!Number.isSafeInteger(data.charCount) || data.charCount < 0 || data.charCount > 12000) throw new Error("Invalid parser response.");
            // Python reports Unicode code points, not UTF-16 code units.
            if (typeof data.text !== "string" || data.text.length > 2 * data.charCount || Array.from(data.text).length !== data.charCount) throw new Error("Invalid extracted text.");
            preview.textContent = data.text; extracted.hidden = false;
            statusEl.textContent = `Parsed ${data.charCount} chars${extra}${data.truncated ? " (truncated)" : ""}`;
          }
          if (typeof say === "function") say(statusEl.textContent);
        } catch (err) {
          if (fileCtrl !== ctrl) return;
          statusEl.textContent = err?.name === "AbortError" ? "Canceled." : "File parsing unavailable.";
          retryBtn.hidden = false;
          if (typeof say === "function") say(statusEl.textContent);
        } finally {
          if (fileCtrl === ctrl) {
            cancelBtn.hidden = true;
            fileCtrl = null;
          }
        }
        return;
      }
      cancelBtn.hidden = true;
      fileCtrl = null;
      statusEl.textContent = "Preview only · not uploaded";
      if (typeof say === "function") say("File kept in this tab only. It is not uploaded or analyzed.");
    }
    submitBtn.onclick = retryBtn.onclick = () => { if (guestFile) void processGuestFile(guestFile); };

    const filesMenuBtn = toolsMenu.querySelector('button[data-dialog="files"]');
    const loginHeading = toolsMenu.querySelector(".guest-tools-label");
    if (filesMenuBtn) {
      const localBtn = document.createElement("button");
      localBtn.type = "button";
      localBtn.id = "guest-file-pick";
      localBtn.className = "nav-item";
      const pickIcon = document.createElement("i");
      if (typeof icon === "function") pickIcon.innerHTML = icon("clip");
      const pickText = document.createElement("span");
      const rawLabel = filesEndpoint() ? "Add files" : "Preview a document";
      pickText.dataset.oxygenText = rawLabel;
      pickText.textContent = typeof uiText === "function" ? uiText(rawLabel) : rawLabel;
      localBtn.append(pickIcon, pickText);
      localBtn.onclick = () => {
        if (typeof setMenu === "function") setMenu(false, true);
        input.click();
      };
      if (filesEndpoint() && document.body.dataset.guestAuth) filesMenuBtn.hidden=true;
      if (loginHeading) loginHeading.before(localBtn);
      else filesMenuBtn.before(localBtn);
    }
    const privacyMenuLink = document.getElementById("public-data-use");
    if (privacyMenuLink && document.body.dataset.guestAuth) privacyMenuLink.remove(); // Already reachable from the persistent footer.
    else if (privacyMenuLink && toolsMenu.contains(privacyMenuLink)) {
      const privIcon = document.createElement("i");
      if (typeof icon === "function") privIcon.innerHTML = icon("help");
      const privLabel = privacyMenuLink.textContent.trim();
      const privText = document.createElement("span");
      privText.dataset.oxygenText = privLabel;
      privText.textContent = typeof uiText === "function" ? uiText(privLabel) : privLabel;
      privacyMenuLink.replaceChildren(privIcon, privText);
      toolsMenu.append(privacyMenuLink);
    }

    input.onchange = async () => {
      const file = input.files?.[0];
      input.value = "";
      if (!file) return;
      if (!ALLOWED_FILE_EXT.test(file.name) || file.size <= 0 || file.size > MAX_FILE_BYTES) {
        if (typeof say === "function") say("Choose one .txt, .md, .csv, .json, or .pdf file up to 2 MB. Existing draft and attachments were kept.");
        return;
      }
      guestFile = file;
      nameEl.textContent = file.name;
      chip.hidden = false;
      fileCtrl?.abort(); fileCtrl = null;
      cancelBtn.hidden = true; retryBtn.hidden = true;
      preview.textContent = ""; extracted.hidden = true; extracted.open = false;
      if (filesEndpoint() && typeof adapters().files !== "function") {
        submitBtn.hidden = false;
        statusEl.textContent = "Ready to upload for parsing (not sent yet). Do not upload confidential files.";
        return;
      }
      await processGuestFile(file);
    };
  }

  // --- Task 5: Guest Images adapter hook (uses existing #?panel=images form) ---
  const imageEndpoint = document.body.dataset.guestImages === "cloudflare-free";
  const createImage = document.querySelector('#tools-menu [data-dialog="create"]');
  if (imageEndpoint) {
    panels.privacy.cards.push(["Guest image generation","Generate sends only the description to Cloudflare Workers AI. No photos, chat history or account details are sent."]);
    panels["data-use"].cards.push(["Images","Typing stays in this tab. Generate or Retry sends the description to Cloudflare Workers AI; Stop only stops waiting."]);
  }
  if (imageEndpoint && createImage) {
    createImage.onclick = () => { setMenu(false,true); navigate("images"); };
  }
  let imageView = null, imagesLimitedUntil = 0;
  function resetImageView() {
    imageView?.discard();
    imageView = null;
  }
  const clearWithImages = clearGuestChat;
  clearGuestChat = () => { resetImageView(); clearWithImages(); };
  window.addEventListener("pagehide", resetImageView);
  async function fetchImage(req, {signal}) {
    const res = await fetch("/v1/images", {method:"POST", credentials:"omit", redirect:"error",
      ...guestPostOrigin, cache:"no-store",
      headers:{"Content-Type":"application/json"}, body:JSON.stringify(req), signal});
    if (signal.aborted) throw new DOMException("Stopped", "AbortError");
    if (!res.ok) {
      const err = featureFailure(res);
      if (err.seconds && (err.status === 429 || err.reason === "provider_busy")) {
        imagesLimitedUntil = performance.now() + err.seconds * 1000;
      }
      throw err;
    }
    // The ChatTPG handler always sends a bounded, uncompressed JSON body. Also
    // cap the decoded stream, independent of proxy Content-Length/encoding.
    if (!res.body || !res.headers.get("Content-Type")?.toLowerCase().startsWith("application/json")) throw Error();
    const reader = res.body.getReader(), decoder = new TextDecoder();
    let bytes = 0, text = "";
    for (;;) {
      const {value, done} = await reader.read();
      if (done) break;
      if ((bytes += value.byteLength) > 4210688) { await reader.cancel(); throw Error(); }
      text += decoder.decode(value,{stream:true});
    }
    return JSON.parse(text + decoder.decode());
  }
  function wireImagesPanel() {
    if (imageView && (!imageView.form.isConnected || document.getElementById("panel").hidden)) resetImageView();
    const form = document.querySelector(".image-composer");
    if (!form || form.closest("[hidden]") || form.dataset.oxygenImagesWired) return;
    const fn = imageEndpoint ? fetchImage : adapters().images;
    if (typeof fn !== "function") return;
    form.dataset.oxygenImagesWired = "1";
    const note = document.getElementById("image-help");
    note.removeAttribute("data-oxygen-text");
    note.textContent = imageEndpoint
      ? "Only your description is sent to Cloudflare Workers AI."
      : "Local image fixture only. No live generation.";
    const sendBtn = form.querySelector("#image-send");
    sendBtn.title = imageEndpoint ? "Generate image" : "Generate fixture";
    sendBtn.setAttribute("aria-label",sendBtn.title);
    if (imageEndpoint) {
      const ratio = document.getElementById("image-aspect-ratio");
      ratio.value = "auto"; ratio.disabled = true;
      form.querySelector("#image-tools").hidden = true;
    }
    const box = document.createElement("section");
    box.id = "guest-image-output";
    box.className = "panel-card";
    box.hidden = true;
    const st = document.createElement("p");
    st.id = "guest-image-status";
    st.setAttribute("role", "status");
    const stopBtn = document.createElement("button");
    stopBtn.type = "button";
    stopBtn.id = "guest-image-stop";
    stopBtn.className = "pill";
    stopBtn.textContent = "Stop";
    stopBtn.hidden = true;
    const retryBtn = document.createElement("button");
    retryBtn.type = "button";
    retryBtn.id = "guest-image-retry";
    retryBtn.className = "pill";
    retryBtn.textContent = "Retry";
    retryBtn.hidden = true;
    const img = document.createElement("img");
    img.id = "guest-image-preview";
    img.className = "dialog-photo";
    img.alt = "Generated image preview";
    img.hidden = true;
    const dl = document.createElement("a");
    dl.id = "guest-image-download";
    dl.className = "pill";
    dl.textContent = "Download image";
    dl.hidden = true;
    box.append(st, stopBtn, retryBtn, img, dl);
    form.after(box);

    let ctrl = null;
    let lastReq = null, timeout = 0;
    async function run(req) {
      if (ctrl || !form.isConnected || form.closest("[hidden]")) return;
      if (performance.now() < imagesLimitedUntil) {
        box.hidden = false;
        st.textContent = "Wait before the next image request. Try again in " + Math.ceil((imagesLimitedUntil-performance.now())/1000) + " seconds.";
        return;
      }
      lastReq = req;
      const current = ctrl = new AbortController();
      const timer = timeout = setTimeout(() => {
        if (ctrl !== current) return;
        current.abort(); ctrl = null;
        st.textContent = "Image request timed out. You can retry.";
        stopBtn.hidden = true; retryBtn.hidden = false;
      }, 55000);
      box.hidden = false;
      stopBtn.hidden = false;
      retryBtn.hidden = true;
      img.hidden = true;
      dl.hidden = true;
      st.textContent = "Generating image…";
      try {
        const res = await fn(req, { signal: current.signal });
        if (ctrl !== current || current.signal.aborted || !form.isConnected || form.closest("[hidden]")) return;
        if (!res || !ALLOWED_IMAGE_MIME.has(res.mimeType) || typeof res.dataBase64 !== "string" || res.dataBase64.length > 6990508 || !/^[A-Za-z0-9+/=]+$/.test(res.dataBase64)) {
          throw new Error("Invalid generated image response.");
        }
        const dataUrl = `data:${res.mimeType};base64,${res.dataBase64}`;
        const probe = new Image();
        probe.src = dataUrl;
        await probe.decode();
        if (!probe.naturalWidth || Math.max(probe.naturalWidth,probe.naturalHeight) > 2048) throw Error();
        if (ctrl !== current || !form.isConnected || form.closest("[hidden]")) return;
        img.src = dataUrl;
        img.hidden = false;
        dl.href = dataUrl;
        dl.download = "oxygen-guest-image." + (res.mimeType === "image/png" ? "png" : res.mimeType === "image/webp" ? "webp" : "jpg");
        dl.hidden = false;
        st.textContent = res.isFixture ? "Local test fixture image (not live generation)." : "Image ready.";
      } catch (err) {
        if (ctrl !== current) return;
        st.textContent = failureText("Image generation", err);
        retryBtn.hidden = false;
      } finally {
        clearTimeout(timer);
        if (ctrl === current) { stopBtn.hidden = true; ctrl = null; }
      }
    }
    stopBtn.onclick = () => {
      clearTimeout(timeout); ctrl?.abort(); ctrl = null; stopBtn.hidden = true; retryBtn.hidden = !lastReq;
      st.textContent = "Stopped waiting. A description already sent cannot be recalled.";
    };
    imageView = {form, discard() {
      clearTimeout(timeout); ctrl?.abort(); ctrl = null; lastReq = null;
      form.removeEventListener("submit", submit, true);
      img.removeAttribute("src"); dl.removeAttribute("href"); box.remove();
      delete form.dataset.oxygenImagesWired;
    }};
    retryBtn.onclick = () => { if (lastReq) void run(lastReq); };
    function submit(e) {
      const promptVal = document.getElementById("image-description")?.value.trim() || "";
      if (!promptVal) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      void run({ prompt: promptVal, aspectRatio: document.getElementById("image-aspect-ratio")?.value || "auto" });
    }
    form.addEventListener("submit", submit, true);
  }
  const panelEl = document.getElementById("panel");
  if (panelEl) new MutationObserver(wireImagesPanel).observe(panelEl, { childList: true, attributes:true, attributeFilter:["hidden"] });
  wireImagesPanel();

  // --- Task 7: explicit query-only Web Search; no page fetching or synthesis. ---
  const searchEndpoint = document.body.dataset.guestSearch === "tavily-basic";
  const searchNotice = "Send shares only this query with Tavily. No chat history or files are sent.";
  if (searchEndpoint) {
    panels.privacy.cards[2] = ["Web search",searchNotice];
    panels["data-use"].cards[2] = ["Model processing","Chat uses Groq with bounded recent context. Web Search is separate: "+searchNotice];
    panels.plans.cards[1] = ["What is included","Limited guest chat, dictation and opt-in web search.","previewHelp"];
    oxygenDictionary[searchNotice]="அனுப்பு அழுத்தினால் இந்தத் தேடல் மட்டும் Tavily-க்கு அனுப்பப்படும். பழைய உரையாடல்களும் கோப்புகளும் அனுப்பப்படாது.";
    const notice=document.createElement("p");
    notice.className="guest-search-consent";notice.id="guest-search-consent";notice.dataset.oxygenText=searchNotice;
    notice.textContent=uiText(searchNotice);document.getElementById("composer").after(notice);
  }
  let searchUntil = 0, cooldownTimer = 0;
  const retrySearch = $("retry-sample");
  const waitSearch = () => Math.max(0,Math.ceil((searchUntil-performance.now())/1000));
  function syncRetry() {
    clearTimeout(cooldownTimer);
    if (!retryTurn?.search) return;
    retrySearch.disabled = Boolean(waitSearch());
    if (retrySearch.disabled) cooldownTimer = setTimeout(syncRetry, waitSearch()*1000);
  }
  async function fetchSearch(query, signal) {
    const res=await fetch("/v1/search",{...guestPostOrigin,method:"POST",redirect:"error",credentials:"omit",
      cache:"no-store",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({query}),signal});
    if(signal.aborted) throw new DOMException("Stopped","AbortError");
    if(!res.ok) throw featureFailure(res);
    if (!res.body || res.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase()!=="application/json") throw Error();
    const reader=res.body.getReader(), decoder=new TextDecoder();
    let size=0, text="";
    for (;;) {
      const {value,done}=await reader.read();
      if(done)break;
      if((size+=value.byteLength)>65536){await reader.cancel();throw Error();}
      text+=decoder.decode(value,{stream:true});
    }
    return JSON.parse(text+decoder.decode());
  }
  const origDisplaySample=displaySample, origStop=$("stop").onclick, origSetSearch=setSearch, origSend=sendMessage;
  function endSearch(t,msg,canRetry) {
    if(request!==t)return;
    clearTimeout(t.timer);
    request=null; controls();
    const body=t.article.querySelector(".message-text");
    if(msg)body.textContent=msg;
    say(msg);
    retryTurn=canRetry?t:null; retrySearch.hidden=!canRetry; retrySearch.disabled=false;
    if(canRetry)syncRetry();
  }
  function cancelSearch(msg,canRetry=false) {
    const t=request;
    if(!t?.guestSearch)return;
    t.ctrl.abort(); endSearch(t,msg,canRetry);
  }
  $("stop").onclick=e=>{
    if(!request?.guestSearch)return origStop?.call($("stop"),e);
    cancelSearch("Stopped waiting. A query already sent cannot be recalled.",true);
    prompt.focus({preventScroll:true});
  };
  setSearch=(on,focus=true)=>{
    if(!on){
      cancelSearch("Stopped waiting.");
      if(retryTurn?.search){retryTurn=null; retrySearch.hidden=true; retrySearch.disabled=false;}
    }
    origSetSearch(on,focus);

  };
  sendMessage=message=>{
    if(search && searchEndpoint && !photo && (Array.from(message).length>300 || waitSearch())){
      say(waitSearch()?"Search is limited. Try again in "+waitSearch()+" seconds.":"Shorten the query to 300 characters.");
      return;
    }
    return origSend(message);
  };
  const searchClear=clearGuestChat;
  clearGuestChat=()=>{cancelSearch("");return searchClear();};
  const leaveSearch=()=>{if($("chat").hidden)cancelSearch("Stopped waiting.");};
  new MutationObserver(leaveSearch).observe($("chat"),{attributes:true,attributeFilter:["hidden"]});
  window.addEventListener("pagehide",()=>cancelSearch("Stopped waiting."));
  displaySample=async turn=>{
    const fn=searchEndpoint ? (data,opt)=>fetchSearch(data.query,opt.signal) : adapters().search;
    if(!turn?.search || typeof fn!=="function")return origDisplaySample(turn);
    if(!search||request||!turn.article.isConnected||waitSearch())return;
    const ctrl=new AbortController(), t={...turn,guestSearch:true,ctrl};
    request=t;retryTurn=null;retrySearch.disabled=false;retrySearch.hidden=true;controls();
    const body=t.article.querySelector(".message-text");
    t.article.querySelector("b").textContent=document.body.dataset.guestAuth?"Web search":"ChatTPG · Web search";
    const stop=$("stop");
    stop.title="Stop search";stop.setAttribute("aria-label","Stop search");
    body.textContent="Searching…";say("Searching…");
    t.timer=setTimeout(()=>cancelSearch("Search timed out. You can retry.",true),25000);
    try {
      const res=await fn({query:t.message},{signal:ctrl.signal});
      if(request!==t||ctrl.signal.aborted)return;
      if(!Array.isArray(res?.sources)||res.sources.length>5)throw Error();
      const rows=res.sources.filter(row=>row&&typeof row.title==="string"&&row.title.trim()&&safeHttpsUrl(row.url));
      if(res.sources.length&&!rows.length)throw Error();
      endSearch(t,"",false);
      const windowLabel = res.newsWindow === "day" ? "past 24 hours" : res.newsWindow === "week" ? "past 7 days" : null;
      renderSourceList(body,rows,Boolean(res.isFixture),windowLabel);
      if(rows.length) {
        const note=document.createElement("p");
        note.className="guest-search-disclaimer";
        note.textContent=(windowLabel ? "News search: " + windowLabel + ". " : "")
          + "Search result excerpts, not independently verified. Open a source to check it.";
        body.prepend(note);say("Search results ready.");
      } else say("No matching sources.");
    }catch(err){
      if(request!==t)return;
      if(err.seconds && (err.status===429 || err.reason==="provider_busy"))searchUntil=performance.now()+1000*err.seconds;
      endSearch(t,failureText("Search",err),true);
    }
  };

  // --- Task 8: Guest Deep Research hook (reuses source-list renderer) ---
  const popover = document.getElementById("sidebar-research-popover");
  if (popover && document.body.dataset.guestResearch==="brief" && searchEndpoint) {
    const summaryOn=document.body.dataset.guestSynthesis==="groq-snippets";
    const el=(tag,id,text)=>{const n=document.createElement(tag);if(id)n.id=id;if(text)n.textContent=text;return n;};
    const opener=el("button","guest-brief-open","Start research");opener.type="button";opener.className="pill primary";
    $("sidebar-research-copy").textContent="Search web excerpts, not full pages.";
    popover.classList.add("guest-research-ready");
    const previewActions=popover.querySelector(".research-popover-actions");
    for(const a of previewActions.querySelectorAll("a"))a.classList.remove("primary");
    previewActions.prepend(opener);
    const dlg=el("dialog","guest-brief-dialog"), form=el("form","guest-brief-form"), title=el("h2","guest-brief-title","Deep research");
    dlg.setAttribute("aria-labelledby",title.id);
    const question=el("textarea","guest-brief-query"), label=el("label",null,"Research question");
    label.htmlFor=question.id; question.required=true;question.maxLength=300;question.rows=3;
    const choice=el("input","guest-brief-opt-in");choice.type="checkbox";choice.autocomplete="off";
    const opt=el("label");opt.className="guest-brief-consent";opt.append(choice,document.createTextNode(" Also summarize the question and up to five excerpts with Groq."));opt.hidden=!summaryOn;
    const info=el("p",null,"Run shares your question with Tavily for up to two searches. Stopping does not cancel a submitted search.");
    info.className="guest-brief-info";
    const actions=el("div");actions.className="research-popover-actions";
    const run=el("button","guest-research-run","Run brief"), stop=el("button","guest-research-cancel","Stop waiting"), close=el("button","guest-brief-close","Close");
    run.type="submit";stop.type=close.type="button";stop.hidden=true;
    for(const b of [run,stop,close])b.className="pill";run.classList.add("primary");
    const status=el("p","guest-research-status");status.setAttribute("role","status");
    const out=el("section","guest-research-results");
    actions.append(run,stop,close);form.append(label,question,info,opt,actions);
    dlg.append(title,form,status,out);document.body.append(dlg);
    let active=null, timer=0;
    function finish(){clearTimeout(timer);active=null;run.disabled=false;question.disabled=false;choice.disabled=false;stop.hidden=true;}
    function reset(){active?.abort();finish();choice.checked=false;question.value="";out.replaceChildren();status.textContent="";run.textContent="Run brief";}
    function leave(){reset();if(dlg.open)dlg.close();}
    opener.onclick=()=>{reset();closeSidebarResearch(true);dlg.showModal();question.focus();};
    close.onclick=leave;dlg.addEventListener("close",reset);
    stop.onclick=()=>{active?.abort();finish();run.textContent="Run again";status.textContent="Stopped waiting. Work already submitted may still finish.";question.focus();};
    const earlierClear=clearGuestChat;
    clearGuestChat=()=>{leave();return earlierClear();};
    for(const ev of ["hashchange","pagehide"])window.addEventListener(ev,leave);
    form.onsubmit=async e=>{
      e.preventDefault();if(active||!dlg.open)return;
      const q=question.value.trim();if(!q||Array.from(q).length>300)return;
      if(waitSearch()){status.textContent="Wait before the next search. Try again in "+waitSearch()+" seconds.";return;}
      const consent=summaryOn && choice.checked;choice.checked=false;
      const ctrl=active=new AbortController();
      run.disabled=question.disabled=choice.disabled=true;stop.hidden=false;stop.focus();
      out.replaceChildren();status.textContent="Collecting source excerpts…";
      timer=setTimeout(()=>{if(active===ctrl){ctrl.abort();finish();status.textContent="Research timed out. You can run it again.";run.textContent="Run again";}},85000);
      try{
        const res=await fetch("/v1/research",{...guestPostOrigin,method:"POST",redirect:"error",credentials:"omit",
          cache:"no-store",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({query:q,synthesize:consent}),signal:ctrl.signal});
        if(active!==ctrl||!dlg.open)return;
        if(!res.ok){
          const err=featureFailure(res);
          if(err.seconds && (err.status===429 || err.reason==="provider_busy"))searchUntil=performance.now()+1000*err.seconds;
          throw err;
        }
        if(!res.body||res.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase()!=="application/json")throw Error();
        const reader=res.body.getReader(), decoder=new TextDecoder();let text="",size=0;
        for(;;){const {value,done}=await reader.read();if(done)break;
          if((size+=value.byteLength)>65536){await reader.cancel();throw Error();}text+=decoder.decode(value,{stream:true});}
        if(active!==ctrl||!dlg.open)return;
        const data=JSON.parse(text+decoder.decode());
        if(!Array.isArray(data.sources)||data.sources.length>5||![1,2].includes(data.passes)||
           !data.sources.every((s,i)=>s?.id===i+1 && safeHttpsUrl(s.url) && typeof s.title==="string" && Array.from(s.title).length<=200 &&
                 typeof s.snippet==="string" && Array.from(s.snippet).length<=500))throw Error();
        const list=el("ol");
        list.className="guest-brief-source-list";
        for(const s of data.sources){
          const li=el("li");li.className="guest-brief-source-card";
          const a=el("a",null,s.title);a.href=s.url;a.target="_blank";a.rel="noopener noreferrer";
          const domain=el("span",null,new URL(s.url).hostname.replace(/^www\./i,""));domain.className="guest-search-domain";
          const snippet=el("span",null,s.snippet);snippet.className="guest-search-snippet";
          const head=el("div");head.className="guest-search-head";head.append(a,domain);
          li.append(head,snippet);list.append(li);
        }
        out.append(list);
        let message=data.sources.length?"Source excerpts only; full pages have not been verified.":"No matching source excerpts.";
        if(data.partial)message+=" Partial brief: the second search was limited or unavailable.";
        if(consent && data.interpretation==="unverified" && Array.isArray(data.findings) && data.findings.length>=1 && data.findings.length<=3 &&
           data.findings.every(f=>Number.isInteger(f?.id) && typeof f.quote==="string" && f.quote.trim().length>=3 &&
              data.sources[f.id-1]?.snippet.includes(f.quote) && typeof f.interpretation==="string" && Array.from(f.interpretation).length<=500)){
          const wrap=el("div");wrap.className="guest-brief-findings";
          wrap.append(el("h3",null,"Unverified model interpretations"));
          for(const f of data.findings)wrap.append(el("p",null,"["+f.id+"] "+f.interpretation+" · “"+f.quote+"”"));
          out.append(wrap);
        }else if(consent)message+=" No validated interpretation available.";
        status.textContent=message;run.textContent="Run again";
      }catch(err){if(active===ctrl){status.textContent=failureText("Research",err);run.textContent="Run again";}}
      finally{if(active===ctrl){finish();run.focus();}}
    };
  } else
  if (popover) {
    const startBtn = document.createElement("button");
    startBtn.type = "button";
    startBtn.id = "guest-research-run";
    startBtn.className = "pill";
    startBtn.textContent = "Run local research fixture";
    startBtn.hidden = true;
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.id = "guest-research-cancel";
    cancelBtn.className = "pill";
    cancelBtn.textContent = "Cancel";
    cancelBtn.hidden = true;
    const status = document.createElement("p");
    status.id = "guest-research-status";
    status.className = "panel-note";
    status.setAttribute("role", "status");
    const out = document.createElement("div");
    out.id = "guest-research-results";
    popover.append(startBtn, cancelBtn, status, out);
    let rCtrl = null;
    startBtn.onclick = async () => {
      const fn = adapters().research;
      if (typeof fn !== "function") {
        status.textContent = "Deep research is not configured in this guest preview.";
        return;
      }
      rCtrl?.abort();
      const current = rCtrl = new AbortController();
      cancelBtn.hidden = false;
      status.textContent = "Running research…";
      out.replaceChildren();
      try {
        const res = await fn({ query: "guest-research" }, { signal: current.signal });
        if (rCtrl !== current || current.signal.aborted) return;
        status.textContent = res?.isFixture ? "Local test fixture research (not live web results)." : "Research complete.";
        renderSourceList(out, Array.isArray(res?.sources) ? res.sources : [], false);
      } catch (err) {
        if (rCtrl !== current) return;
        status.textContent = err?.name === "AbortError" ? "Research canceled." : (err?.message || "Research unavailable.");
      } finally {
        if (rCtrl === current) { cancelBtn.hidden = true; rCtrl = null; }
      }
    };
    cancelBtn.onclick = () => { rCtrl?.abort(); rCtrl = null; cancelBtn.hidden = true; status.textContent = "Research canceled."; };
    new MutationObserver(() => {
      startBtn.hidden = typeof adapters().research !== "function";
    }).observe(popover, { attributes: true, attributeFilter: ["hidden"] });
  }
})();
