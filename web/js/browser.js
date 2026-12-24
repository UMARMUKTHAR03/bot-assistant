"use strict";

function closeBrowserPane() {
    browserOpen = false;
    window.clearBrowserView?.();
    syncCallSurface();
    const entry = document.getElementById("browser-entry");
    const fallback = document.querySelector("#assistant-menu > summary");
    (entry.getClientRects().length ? entry : fallback)?.focus();
}

(() => {
    const el = name => document.getElementById("browser-" + name);
    const pane = el("pane"), address = el("url"), frame = el("live-img");
    const wrap = el("viewport-wrap"), status = el("status"), form = el("form");
    const button = el("takeover"), type = el("type-input");
    const sendBrowser = (action, body = {}) => request("/api/browser", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({action, ...body})
    });
    let state = {}, timer, pending = false, sequence = Promise.resolve(), queued = 0;
    let lastError = "", observed = false, pollError = false, addressDirty = false, loading = false, ending = false, revision = 0, sessionEpoch = 0;
    let frameUrl = "", framePending = false, frameError = false, frameVersion = 0, paneEpoch = 0;
    const frameNote = document.createElement("p");
    frameNote.id = "browser-frame-note";
    frameNote.setAttribute("role", "status");
    frameNote.hidden = true;
    frame.tabIndex = 0;
    frame.alt = "Live Chromium viewport";
    frame.draggable = false;
    address.addEventListener("input", () => { addressDirty = true; });
    el("back").insertAdjacentHTML("afterend", '<button id="browser-forward" type="button" title="Forward" aria-label="Forward" class="icon-btn">→</button>');
    el("expand").insertAdjacentHTML("beforebegin", `
        <details id="browser-options">
            <summary aria-label="Browser actions" title="Browser actions">•••</summary>
            <div>
                <button type="button" id="browser-summarize">Summarize with assistant</button>
                <button type="button" id="browser-save-frame">Save screenshot</button>
                <button type="button" id="browser-save-text">Save page text</button>
                <button type="button" id="browser-reset">End session</button>
            </div>
        </details>`);
    el("options").querySelector("div").prepend(el("external"));
    el("options").querySelector("div").onclick = () => { el("options").open = false; };
    document.addEventListener("pointerdown", e => {
        if (!el("options").contains(e.target)) el("options").open = false;
    });
    wrap.hidden = false;
    wrap.prepend(form);
    wrap.insertAdjacentHTML("beforeend", '<div id="browser-welcome"></div>');
    wrap.after(status, frameNote);
    const welcome = el("welcome");
    const retry = document.createElement("button");
    retry.type = "button"; retry.id = "browser-retry"; retry.textContent = "Retry connection"; retry.hidden = true;
    status.after(retry);
    const help = document.createElement("p");
    welcome.append(document.querySelector("#profile-avatar svg").cloneNode(true), help);
    const typeForm = el("type-form");
    el("control-bar").after(typeForm);
    const modeNote=document.createElement("p");modeNote.id="browser-mode-note";modeNote.hidden=true;
    modeNote.textContent="Hosted reading mode · Public navigation only. Text entry and sign-in are unavailable.";
    el("control-bar").after(modeNote);
    type.maxLength = 900;
    type.autocomplete = "off";
    type.placeholder = "Type into focused field";
    typeForm.querySelector("button").textContent = "Insert";
    const manual = () => state.control === "user";
    function clearFrame() {
        frameVersion++;
        frame.removeAttribute("src");
        if (frameUrl) URL.revokeObjectURL(frameUrl);
        frameUrl = "";
        frameError = false;
    }
    // Use the authenticated workspace request context rather than a raw img
    // network load; a replacement cookie in another tab cannot return that
    // account's screenshot to a stale workspace.
    async function refreshFrame() {
        if (framePending || !browserOpen || workspaceSessionBlocked || !state.active || loading || ending || pollError) return;
        framePending = true;
        const version = frameVersion;
        try {
            const response = await workspaceFetch("/api/browser/frame.jpg", {cache:"no-store"});
            if (!response.ok || !/^image\/jpeg(?:;|$)/i.test(response.headers.get("Content-Type") || ""))
                throw new Error("Browser frame unavailable.");
            const blob = await response.blob();
            if (!blob.size) throw new Error("Browser frame unavailable.");
            if (version !== frameVersion || !browserOpen || workspaceSessionBlocked) return;
            const previous = frameUrl;
            frameUrl = URL.createObjectURL(blob);
            frame.src = frameUrl;
            if (previous) URL.revokeObjectURL(previous);
            frameError = false;
        } catch {
            if (version === frameVersion && browserOpen && !workspaceSessionBlocked) {
                clearFrame();
                frameError = true;
            }
        } finally {
            framePending = false;
            render();
        }
    }
    frame.onerror = () => {
        if (!frameUrl || frame.getAttribute("src") !== frameUrl) return;
        clearFrame();
        frameError = true;
        render();
    };
    function render() {
        const connecting = loading || !observed;
        const active = observed && !pollError && !ending && state.active && /^https?:\/\//.test(state.url);
        const user = manual();
        frame.hidden = !active || connecting || !frameUrl;
        welcome.hidden = !frame.hidden;
        form.hidden = connecting || ending || pollError;
        frameNote.hidden = !active || connecting || ending || (!frameError && Boolean(frameUrl));
        frameNote.textContent = frameError ? "Browser image unavailable. Retrying while this pane is open." : "Loading browser image…";
        el("save-frame").disabled = !frameUrl || frameError || !active || connecting;
        el("expand").setAttribute("aria-pressed", String(document.body.classList.contains("rail-expanded")));
        el("control-bar").hidden = !active || loading;
        typeForm.hidden = !user || !active || loading || state.restricted;
        modeNote.hidden = !active || loading || !state.restricted;
        el("options").hidden = !active;
        for (const action of ["back", "forward", "reload"]) el(action).disabled = !user;
        el("control-label").textContent = user ? "You have control" : "Your " + assistantName + " has control";
        button.textContent = user ? "Hand back to " + assistantName : "Take over";
        frame.tabIndex = user ? 0 : -1;
        if (active) {
            el("external").href = state.url;
            el("external").hidden = false;
            if (!addressDirty) address.value = state.url;
        } else { el("external").removeAttribute("href"); el("external").hidden = true; }
        status.hidden = !ending && !connecting && !lastError;
        status.textContent = ending ? "Ending browser session…" : lastError || "Connecting to browser…";
        retry.hidden = !pollError || pending || ending;
        button.disabled = queued > 0 || pollError || connecting;
        help.textContent = loading || ending ? "" : pollError ? "The browser connection is unavailable. Retry to reconnect." : active && !frameUrl ? "Browser page opened; waiting for its image." : "This separate Oxygen browser does not control your computer or personal tabs. " + (state.restricted
            ? "Hosted reading mode disables scripts and sign-in."
            : "Enter an address or search above.");
        pane.classList.toggle("browser-loading", connecting && !pollError);
        pane.classList.toggle("browser-manual", user);
        frame.title = user ? state.title : "Take over to interact";
    }
    function schedule(delay) {
        clearTimeout(timer);
        if (browserOpen) timer = setTimeout(poll, delay);
    }
    async function poll() {
        if (!browserOpen || workspaceSessionBlocked) return;
        if (!pending && !queued && !document.hidden) {
            pending = true;
            const epoch = revision;
            try {
                const fresh = await request("/api/browser");
                if (epoch !== revision || ending) return;
                if (fresh.url !== state.url || !fresh.active) clearFrame();
                state = fresh;
                observed = true;
                if (pollError) lastError = "";
                pollError = false;
                render();
                if (browserOpen && state.active) void refreshFrame();
            } catch (e) {
                if (epoch !== revision || ending) return;
                clearFrame();
                lastError = "Could not connect to the Oxygen browser. " + e.message;
                observed = true;
                pollError = true;
            } finally {
                pending = false;
                render();
            }
        }
        if (!pollError) schedule(manual() ? 420 : 1250);
    }
    function command(action, body = {}) {
        if (ending || (action !== "close" && queued >= 64)) return;
        if (action === "close") {
            ending = true; sessionEpoch++; type.value = ""; address.value = ""; addressDirty = false;
            clearFrame(); el("options").open = false;
            render();
        }
        const epoch = sessionEpoch;
        revision++;
        queued++;
        sequence = sequence.then(async () => {
            if (epoch !== sessionEpoch) { queued--; return; }
            lastError = "";
            loading = ["navigate", "reload", "back", "forward"].includes(action);
            if (loading) clearFrame();
            render();
            try {
                const response = await sendBrowser(action, body);
                if (epoch !== sessionEpoch) return;
                state = response;
                observed = true;
                pollError = false;
                if (action === "close") {
                    address.value = "";
                    clearFrame();
                    type.value = "";
                }
            } catch (e) {
                lastError = e.message;
            } finally {
                if (action === "close") ending = false;
                loading = false;
                queued--;
                render();
                schedule(30);
            }
        });
        return sequence;
    }
    function show() {
        paneEpoch++;
        transcriptOpen = false;
        browserOpen = true;
        syncCallSurface();
        el("title").textContent = "Your " + assistantName + "’s browser";
        clearFrame();
        lastError = "";
        observed = false; pollError = false;
        render();
        poll();
        el("close").focus();
    }
    el("entry").addEventListener("click", show);
    retry.onclick = () => { if (!pending) { observed = false; pollError = false; lastError = ""; render(); poll(); } };
    const menu = document.getElementById("assistant-menu");
    const openComputer = document.createElement("button");
    openComputer.type = "button"; openComputer.id = "assistant-computer";
    openComputer.textContent = "Assistant browser";
    openComputer.onclick = () => { menu.open = false; show(); };
    menu.querySelector(".theme-options").prepend(openComputer);
    el("close").title = "Close pane without ending the browser session";
    window.clearBrowserView = () => {
        paneEpoch++;
        clearTimeout(timer);
        clearFrame();
    };
    const hidePane = closeBrowserPane;
    el("close").onclick = hidePane;
    el("expand").onclick = () => { document.body.classList.toggle("rail-expanded"); render(); };
    el("save-frame").onclick = () => {
        if (!frameUrl || frameError || workspaceSessionBlocked || !browserOpen) return;
        const link = document.createElement("a");
        link.download = "browser.jpg";
        link.href = frameUrl;
        link.click();
    };
    window.addEventListener("threadchange", () => {
        if (workspaceSessionBlocked) {
            clearTimeout(timer);
            sessionEpoch++;
            revision++;
            clearFrame();
            if (browserOpen) closeBrowserPane();
        }
    });
    el("reset").onclick = () => command("close");
    el("summarize").onclick = () => {
        if (manual()) {
            lastError = "Hand control back before sharing the page with your assistant.";
            render();
            return;
        }
        const message = document.getElementById("message");
        if (message.value.trim()) {
            lastError = "Your chat draft was kept. Send or clear it before drafting a page summary.";
            render(); return;
        }
        message.value = "Summarize the current browser page.";
        message.dispatchEvent(new Event("input", {bubbles:true}));
        if (mobileCall.matches) hidePane();
        message.focus();
    };
    el("save-text").onclick = async () => {
        try {
            const epoch = sessionEpoch, opening = paneEpoch;
            if (ending) return;
            const {text} = await sendBrowser("read");
            if (epoch !== sessionEpoch || opening !== paneEpoch || !browserOpen) return;
            const link = document.createElement("a");
            link.download = "page.txt";
            link.href = URL.createObjectURL(new Blob([text], {type:"text/plain"}));
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 1500);
        } catch (e) {
            lastError = e.message;
            render();
        }
    };
    form.onsubmit = event => {
        event.preventDefault();
        const url = address.value.trim();
        if (!url) return;
        addressDirty = false;
        command("navigate", {url, manual:manual()});
    };
    for (const action of ["back", "forward", "reload"]) {
        el(action).onclick = () => {
            addressDirty = false;
            command(action);
        };
    }
    button.onclick = () => command("control", {control:manual() ? "dot" : "user"});
    frame.onclick = e => {
        if (!manual()) {
            lastError = "Choose Take over to interact.";
            render();
            return;
        }
        const rect = frame.getBoundingClientRect();
        const scale = Math.min(rect.width / state.width, rect.height / state.height);
        const x = (e.clientX - rect.left - rect.width / 2) / scale + state.width / 2;
        const y = (e.clientY - rect.top - rect.height / 2) / scale + state.height / 2;
        if (x < 0 || y < 0 || x >= state.width || y >= state.height) return;
        frame.focus();
        command("click", {x,y});
    };
    let scrollTimer, dx = 0, dy = 0;
    function scroll(x, y) {
        dx += x;
        dy += y;
        if (!scrollTimer) scrollTimer = setTimeout(() => {
            if (manual() && browserOpen) command("scroll", {dx, dy});
            dx = dy = scrollTimer = 0;
        }, 90);
    }
    frame.addEventListener("wheel", e => {
        if (!manual()) return;
        e.preventDefault();
        scroll(e.deltaX, e.deltaY);
    }, {passive:false});
    let touchY;
    frame.ontouchstart = e => { touchY = e.touches[0].clientY; };
    frame.addEventListener("touchmove", e => {
        if (!manual()) return;
        e.preventDefault();
        scroll(0, (touchY - e.touches[0].clientY) * state.width / frame.clientWidth);
        touchY = e.touches[0].clientY;
    }, {passive:false});
    frame.onkeydown = e => {
        if (!manual() || e.altKey || e.metaKey) return;
        if (state.restricted && (e.key.length === 1 || ["Delete","Backspace"].includes(e.key))) { e.preventDefault();return; }
        if (e.ctrlKey && e.key !== "a") return;
        const key = e.ctrlKey ? "Control+a" : e.shiftKey && e.key === "Tab" ? "Shift+Tab" : e.key;
        if (key.length !== 1 && !/^(Enter|Tab|Shift\+Tab|Arrow(Left|Right|Down|Up)|Home|End|PageUp|PageDown|Delete|Backspace|Control\+a)$/.test(key)) return;
        e.preventDefault();
        e.stopPropagation();
        if (key.length === 1) command("type", {text:key});
        else command("key", {key});
    };
    typeForm.onsubmit = event => {
        event.preventDefault();
        if (manual() && !state.restricted && type.value) {
            command("type", {text:type.value});
            type.value = "";
            frame.focus();
        }
    };
    document.getElementById("composer").addEventListener("submit", () => {
        if (/^(\/browse|browse|open in (?:the |your )?browser)\s+/i.test(document.getElementById("message").value)) show();
    }, true);
})();
