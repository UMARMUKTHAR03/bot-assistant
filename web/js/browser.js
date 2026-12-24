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
    let searchView = null, searching = false, submitPending = false;
    let searchRetryUntil = 0, searchRetryTimer;
    const waitingForSearch = () => Date.now() < searchRetryUntil;
    const retryHint = () => {
        const seconds = Math.max(1, Math.ceil((searchRetryUntil-Date.now())/1000));
        return "Try searching again in about " + (seconds>60 ? Math.ceil(seconds/60)+" minutes" : seconds+" seconds") + ".";
    };
    const searchButton = document.createElement("button");
    searchButton.type = "submit"; searchButton.id = "browser-search-submit"; searchButton.textContent = "Search";
    form.append(searchButton);
    address.placeholder = "Enter URL or search keywords";
    const searchHelp = document.createElement("p");
    searchHelp.id = "browser-search-help";
    searchHelp.textContent = "Search sends only the typed keywords to the configured web provider, shared free web search, or Wikipedia article search when no web provider is available.";
    searchHelp.hidden = true;
    address.setAttribute("aria-describedby",searchHelp.id);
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
    const resultsPanel=document.createElement("section");
    resultsPanel.id="browser-search-results";resultsPanel.hidden=true;
    resultsPanel.setAttribute("aria-label","Web search results");
    status.setAttribute("aria-atomic", "true");
    wrap.append(resultsPanel);
    form.after(searchHelp);
    function clearSearch() {searchView=null;resultsPanel.replaceChildren();}
    function showResults(view) {
        const heading=document.createElement("h3");
        heading.textContent="Search results for "+view.query;
        heading.tabIndex=-1;
        const source=document.createElement("p");
        source.textContent=(typeof view.source==="string"?view.source:"Configured web search")+" · Public results are not independently verified.";
        const back=document.createElement("button");
        back.type="button";back.textContent="Return to browser page";
        back.onclick=()=>{clearSearch();addressDirty=false;address.value=state.active?state.url:"";render();address.focus();void refreshFrame();};
        resultsPanel.replaceChildren(heading,source,back);
        if(!view.results.length) {
            const empty=document.createElement("p");
            empty.textContent="No displayable matches from this provider.";
            resultsPanel.append(empty);
        }
        for (const result of view.results) {
            const row=document.createElement("article"),title=document.createElement("h4"),url=document.createElement("p"),detail=document.createElement("p");
            title.textContent=result.title;
            url.textContent=result.url;
            url.className="browser-result-url";
            detail.textContent=result.detail;
            if(result.publisher) {
                const publisher=document.createElement("p");
                publisher.textContent=result.publisher;
                row.append(title,publisher,url,detail);
            } else row.append(title,url,detail);
            if(result.browserAllowed) {
                const open=document.createElement("button");
                open.type="button";open.textContent="Open in TOD browser";
                open.setAttribute("aria-describedby", url.id="browser-result-url-"+resultsPanel.childElementCount);
                open.onclick=()=>{address.value=result.url;addressDirty=false;command("navigate",{url:result.url,manual:manual()});};
                row.append(open);
            } else {
                const availability=document.createElement("p");
                availability.textContent="Outside the managed browser’s approved public sites.";
                row.append(availability);
            }
            resultsPanel.append(row);
        }
    }
    const retry = document.createElement("button");
    retry.type = "button"; retry.id = "browser-retry"; retry.textContent = "Retry connection"; retry.hidden = true;
    status.after(retry);
    const help = document.createElement("p");
    welcome.append(document.querySelector("#profile-avatar svg").cloneNode(true), help);
    const typeForm = el("type-form");
    el("control-bar").after(typeForm);
    const modeNote=document.createElement("p");modeNote.id="browser-mode-note";modeNote.hidden=true;
    modeNote.textContent="Read-only public browsing. Text entry and sign-in are unavailable.";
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
        if (framePending || !browserOpen || workspaceSessionBlocked || !state.active || loading || ending || pollError || searchView || searching) return;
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
        const resultsVisible=Boolean(searchView);
        frame.hidden = resultsVisible || searching || !active || connecting || !frameUrl;
        welcome.hidden = resultsVisible || searching || !frame.hidden;
        resultsPanel.hidden = !resultsVisible;
        wrap.classList.toggle("browser-show-results",resultsVisible);
        searchHelp.hidden = connecting || ending || pollError;
        const submitBusy = searching || loading || ending || submitPending;
        form.setAttribute("aria-busy",String(submitBusy));
        searchButton.disabled = submitBusy || waitingForSearch();
        searchButton.title = waitingForSearch() ? retryHint() : "Search public sources";
        form.querySelector('button[type="submit"]:not(#browser-search-submit)').disabled=submitBusy;
        form.hidden = connecting || ending || pollError;
        frameNote.hidden = resultsVisible || searching || !active || connecting || ending || (!frameError && Boolean(frameUrl));
        frameNote.textContent = frameError ? "Browser image unavailable. Retrying while this pane is open." : "Loading browser image…";
        el("save-frame").disabled = !frameUrl || frameError || !active || connecting;
        el("expand").setAttribute("aria-pressed", String(document.body.classList.contains("rail-expanded")));
        el("control-bar").hidden = resultsVisible || searching || !active || loading;
        typeForm.hidden = resultsVisible || searching || !user || !active || loading || state.restricted;
        modeNote.hidden = resultsVisible || searching || !active || loading || !state.restricted;
        el("options").hidden = resultsVisible || searching || !active;
        for (const action of ["back", "forward", "reload"]) el(action).disabled = !user || searching;
        el("control-label").textContent = user ? "You have control" : "Assistant mode";
        button.textContent = user ? "Hand back to " + assistantName : "Take over";
        frame.tabIndex = user ? 0 : -1;
        if (active) {
            el("external").href = state.url;
            el("external").hidden = false;
            if (!addressDirty && !resultsVisible && !searching) address.value = state.url;
        } else { el("external").removeAttribute("href"); el("external").hidden = true; }
        status.hidden = !ending && !connecting && !lastError && !searching && !waitingForSearch();
        const statusText = ending ? "Ending browser session…" : searching ? "Searching…" :
            (waitingForSearch() ? [lastError,retryHint()].filter(Boolean).join(" ") : lastError || "Connecting to browser…");
        if (status.textContent !== statusText) status.textContent = statusText;
        retry.hidden = !pollError || pending || ending;
        button.disabled = queued > 0 || pollError || connecting;
        help.textContent = loading || ending ? "" : pollError ? "The browser connection is unavailable. Retry to reconnect." : active && !frameUrl ? "Browser page opened; waiting for its image." :  "This separate ChatTPG browser does not control your computer or personal tabs. " + (state.restricted
            ? "Hosted mode disables scripts and sign-in."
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
                lastError = "Could not connect to the ChatTPG browser. " + e.message;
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
        const submitted = action === "search" || action === "navigate";
        if (ending || (action !== "close" && queued >= 64) || (submitted && submitPending)) return;
        if (action === "search" && waitingForSearch()) {render();return;}
        // Fence repeated Enter/click events before the queued promise begins.
        if (submitted) {submitPending=true;render();}
        if (["navigate","back","forward","reload","close"].includes(action)) clearSearch();
        if (action === "close") {
            ending = true; sessionEpoch++; type.value = ""; address.value = ""; addressDirty = false;
            clearFrame(); el("options").open = false;
            render();
        }
        const epoch = sessionEpoch, opening=paneEpoch;
        revision++;
        queued++;
        sequence = sequence.then(async () => {
            if (epoch !== sessionEpoch || (action==="search" && (opening!==paneEpoch || !browserOpen || workspaceSessionBlocked))) { if(submitted) submitPending=false; queued--; render(); schedule(30); return; }
            if (["navigate","back","forward","reload","close"].includes(action)) clearSearch();
            lastError = "";
            searching = action === "search";
            if (searching) {clearSearch();addressDirty=true;}
            loading = ["navigate", "reload", "back", "forward"].includes(action);
            if (loading) clearFrame();
            render();
            try {
                const response = await sendBrowser(action, body);
                if (epoch !== sessionEpoch || (action==="search" && (opening!==paneEpoch || !browserOpen || workspaceSessionBlocked))) return;
                if(action==="search") {
                    const result=response?.search;
                    if (!result || typeof result.query!=="string" || !Array.isArray(result.results))
                        throw new Error("The configured search provider could not return valid results.");
                    searchView=result;
                    showResults(searchView);
                    // Reveal the new region before moving keyboard focus.
                    render();
                    if (pane.contains(document.activeElement) || document.activeElement===document.body)
                        resultsPanel.querySelector("h3")?.focus();
                }
                state = response;
                observed = true;
                pollError = false;
                if (action === "close") {
                    address.value = "";
                    clearFrame();
                    type.value = "";
                }
            } catch (e) {
                if(action!=="search" || (opening===paneEpoch && browserOpen && !workspaceSessionBlocked)) {
                    lastError = e.message;
                    if (action==="search" && e.status===429 && Number.isInteger(e.retryAfter) && e.retryAfter>0 && e.retryAfter<=86400) {
                        searchRetryUntil = Date.now()+e.retryAfter*1000;
                        clearTimeout(searchRetryTimer);
                        searchRetryTimer = setTimeout(()=>{
                            searchRetryUntil=0;
                            render();
                        }, Math.max(1000,searchRetryUntil-Date.now()));
                    }
                }
            } finally {
                if (action === "close") ending = false;
                loading = false;
                searching = false;
                if (submitted) submitPending=false;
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
        clearSearch();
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
    openComputer.innerHTML = '<svg class="ui-icon" aria-hidden="true"><use href="#icon-site"/></svg><span>TOD browser</span>';
    openComputer.onclick = () => { menu.open = false; show(); };
    menu.querySelector(".theme-options").prepend(openComputer);
    el("close").title = "Close pane without ending the browser session";
    window.clearBrowserView = () => {
        paneEpoch++;
        clearTimeout(timer);
        if(searchView || searching || addressDirty) address.value="";
        clearSearch();
        searching=false;
        addressDirty=false;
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
        if (!url || submitPending || searching || loading || ending) return;
        const isAddress = /^[a-z][a-z0-9+.-]*:/i.test(url) || /^(?:[\w-]+\.)+[\w-]+(?::[0-9]{1,5})?(?:[/?#][^\s]*)?$/u.test(url);
        if (event.submitter===searchButton || !isAddress) {
            addressDirty=true;
            if ([...url].length>160 || /[\u0000-\u001f\u007f-\u009f]/u.test(address.value)) {
                lastError="Enter a search query of 1–160 characters without control characters.";
                render();address.focus();return;
            }
            if (waitingForSearch()) {render();return;}
            command("search",{query:url,manual:manual()});
        } else {
            addressDirty=false;
            command("navigate",{url,manual:manual()});
        }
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
