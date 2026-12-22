"use strict";
// Isolated guest-only feature adapters (Tasks 5-8: Images, Files, Search, Deep Research).
// Disabled by default: when window.OXYGEN_GUEST_ADAPTERS is unset, no external requests
// are made and every unavailable capability keeps its honest preview/login-required state.
(() => {
  const MAX_FILE_BYTES = 2 * 1024 * 1024;
  const ALLOWED_FILE_EXT = /\.(txt|md|csv|json|pdf)$/i;
  const ALLOWED_IMAGE_MIME = new Set(["image/png", "image/jpeg", "image/webp"]);
  const adapters = () => window.OXYGEN_GUEST_ADAPTERS || {};
  const filesEndpoint = () => document.body.dataset.guestFiles === "bounded";

  function safeHttpsUrl(raw) {
    try {
      const u = new URL(raw);
      if (u.protocol !== "https:" || u.username || u.password) return null;
      return u.href;
    } catch {
      return null;
    }
  }

  function renderSourceList(container, sources, isFixture) {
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
      empty.textContent = "No matching sources returned.";
      container.append(empty);
      return;
    }
    const ul = document.createElement("ul");
    for (const s of sources.slice(0, 8)) {
      const href = safeHttpsUrl(s?.url);
      const title = typeof s?.title === "string" ? s.title.trim().slice(0, 200) : "";
      if (!href || !title) continue;
      const li = document.createElement("li");
      const a = document.createElement("a");
      a.href = href;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = title;
      li.append(a);
      if (typeof s.snippet === "string" && s.snippet.trim()) {
        const p = document.createElement("span");
        p.textContent = " — " + s.snippet.trim().slice(0, 500);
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
    chip.className = "attachment";
    chip.hidden = true;
    const nameEl = document.createElement("span");
    nameEl.id = "guest-file-name";
    const statusEl = document.createElement("span");
    statusEl.id = "guest-file-status";
    statusEl.className = "panel-note";
    const rmBtn = document.createElement("button");
    rmBtn.type = "button";
    rmBtn.id = "guest-file-remove";
    rmBtn.className = "icon-button";
    rmBtn.setAttribute("aria-label", "Remove file");
    rmBtn.textContent = "×";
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
    submitBtn.className = "pill";
    submitBtn.textContent = "Upload and parse";
    submitBtn.hidden = true;
    const extracted = document.createElement("details");
    extracted.id = "guest-file-extracted";
    extracted.hidden = true;
    const summary = document.createElement("summary");
    summary.textContent = "Extracted text";
    const preview = document.createElement("pre");
    preview.style.cssText = "white-space:pre-wrap;overflow:auto;max-height:12rem;max-width:min(100%,28rem);overflow-wrap:anywhere;";
    extracted.append(summary, preview);
    chip.append(nameEl, statusEl, submitBtn, cancelBtn, retryBtn, rmBtn, extracted);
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
        statusEl.textContent = "Uploading to Oxygen for parsing…";
        try {
          const body = await file.arrayBuffer();
          if (fileCtrl !== ctrl) return;
          const res = await fetch("/v1/files", {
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
          if (!res.ok) {
            statusEl.textContent = data?.error || (res.status === 503 ? "File processing is not enabled." : "Could not parse file.");
            retryBtn.hidden = ![429, 502, 504].includes(res.status);
          } else {
            const extra = data.pagesTotal ? ` · ${data.pagesRead}/${data.pagesTotal} pages` : data.rowsRead ? ` · ${data.rowsRead} rows` : "";
            if (!Number.isSafeInteger(data.charCount) || data.charCount < 0 || data.charCount > 12000) throw new Error("Invalid parser response.");
            if (typeof data.text !== "string" || data.text.length > 12000 || data.text.length !== data.charCount && Array.from(data.text).length !== data.charCount) throw new Error("Invalid extracted text.");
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
    if (filesMenuBtn) {
      const localBtn = document.createElement("button");
      localBtn.type = "button";
      localBtn.id = "guest-file-pick";
      localBtn.className = "nav-item";
      localBtn.textContent = filesEndpoint() ? "Upload and parse file (2 MB max)" : "Preview local file (2 MB max)";
      localBtn.onclick = () => {
        if (typeof setMenu === "function") setMenu(false, true);
        input.click();
      };
      filesMenuBtn.before(localBtn);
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
        statusEl.textContent = "Ready to upload to Oxygen for parsing. Do not upload confidential files.";
        return;
      }
      await processGuestFile(file);
    };
  }

  // --- Task 5: Guest Images adapter hook (uses existing #?panel=images form) ---
  function wireImagesPanel() {
    const form = document.querySelector(".image-composer");
    if (!form || form.dataset.oxygenImagesWired) return;
    const fn = adapters().images;
    if (typeof fn !== "function") return;
    form.dataset.oxygenImagesWired = "1";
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
    let lastReq = null;
    async function run(req) {
      lastReq = req;
      ctrl?.abort();
      const current = ctrl = new AbortController();
      box.hidden = false;
      stopBtn.hidden = false;
      retryBtn.hidden = true;
      img.hidden = true;
      dl.hidden = true;
      st.textContent = "Generating image…";
      try {
        const res = await fn(req, { signal: current.signal });
        if (ctrl !== current || current.signal.aborted) return;
        if (!res || !ALLOWED_IMAGE_MIME.has(res.mimeType) || typeof res.dataBase64 !== "string" || res.dataBase64.length > 6990508 || !/^[A-Za-z0-9+/=]+$/.test(res.dataBase64)) {
          throw new Error("Invalid generated image response.");
        }
        const dataUrl = `data:${res.mimeType};base64,${res.dataBase64}`;
        img.src = dataUrl;
        img.hidden = false;
        dl.href = dataUrl;
        dl.download = "oxygen-guest-image." + (res.mimeType === "image/png" ? "png" : res.mimeType === "image/webp" ? "webp" : "jpg");
        dl.hidden = false;
        st.textContent = res.isFixture ? "Local test fixture image (not live generation)." : "Image ready.";
      } catch (err) {
        if (ctrl !== current) return;
        st.textContent = err?.name === "AbortError" ? "Image generation canceled." : (err?.message || "Image generation unavailable.");
        retryBtn.hidden = false;
      } finally {
        if (ctrl === current) { stopBtn.hidden = true; ctrl = null; }
      }
    }
    stopBtn.onclick = () => {
      ctrl?.abort(); ctrl = null; stopBtn.hidden = true; retryBtn.hidden = !lastReq;
      st.textContent = "Image generation canceled.";
    };
    retryBtn.onclick = () => { if (lastReq) void run(lastReq); };
    form.addEventListener("submit", (e) => {
      const promptVal = document.getElementById("image-description")?.value.trim() || "";
      if (!promptVal) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      void run({ prompt: promptVal, aspectRatio: document.getElementById("image-aspect-ratio")?.value || "auto" });
    }, true);
  }
  const panelEl = document.getElementById("panel");
  if (panelEl) new MutationObserver(wireImagesPanel).observe(panelEl, { childList: true });
  wireImagesPanel();

  // --- Task 7: Guest Search adapter hook ---
  const origDisplaySample = typeof displaySample === "function" ? displaySample : null;
  if (origDisplaySample) {
    displaySample = async (turn) => {
      const searchFn = adapters().search;
      if (!turn?.search || typeof searchFn !== "function") return origDisplaySample(turn);
      const ctrl = new AbortController();
      turn.ctrl = ctrl;
      request = turn;
      retryTurn = null;
      document.getElementById("retry-sample").hidden = true;
      if (typeof controls === "function") controls();
      const body = turn.article.querySelector(".message-text");
      body.textContent = "Searching…";
      if (typeof say === "function") say("Searching…");
      try {
        const res = await searchFn({ query: turn.message }, { signal: ctrl.signal });
        if (request !== turn) return;
        request = null;
        if (typeof controls === "function") controls();
        renderSourceList(body, Array.isArray(res?.sources) ? res.sources : [], Boolean(res?.isFixture));
        if (typeof say === "function") say("");
      } catch (err) {
        if (request !== turn) return;
        request = null;
        if (typeof controls === "function") controls();
        body.textContent = err?.name === "AbortError"
          ? "Search canceled."
          : err?.status === 429
            ? "Search is temporarily rate-limited. Try again later."
            : (err?.message || "Search unavailable.");
        if (typeof say === "function") say(body.textContent);
        retryTurn = turn;
        document.getElementById("retry-sample").hidden = false;
      }
    };
  }

  // --- Task 8: Guest Deep Research hook (reuses source-list renderer) ---
  const popover = document.getElementById("sidebar-research-popover");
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
