"use strict";

function closeBrowserPane() {
    browserOpen = false;
    syncCallSurface();
    document.getElementById("browser-entry").focus();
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
    let lastError = "", addressDirty = false, loading = false;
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
                <a download="browser.jpg" href="/api/browser/frame.jpg">Save screenshot</a>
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
    wrap.after(status);
    const welcome = el("welcome");
    const help = document.createElement("p");
    welcome.append(document.querySelector("#profile-avatar svg").cloneNode(true), help);
    const typeForm = el("type-form");
    el("control-bar").after(typeForm);
    type.maxLength = 900;
    type.autocomplete = "off";
    type.placeholder = "Type into focused field";
    typeForm.querySelector("button").textContent = "Insert";
    const manual = () => state.control === "user";
    function render() {
        const active = state.active && /^https?:\/\//.test(state.url);
        const user = manual();
        frame.hidden = !active || loading;
        welcome.hidden = !frame.hidden;
        form.hidden = loading;
        el("control-bar").hidden = !active || loading;
        typeForm.hidden = !user || !active || loading;
        el("options").hidden = !active;
        for (const action of ["back", "forward", "reload"]) el(action).disabled = !user;
        el("control-label").textContent = user ? "You have control" : "Your " + assistantName + " has control";
        button.textContent = user ? "Hand back to " + assistantName : "Take over";
        frame.tabIndex = user ? 0 : -1;
        if (active) {
            el("external").href = state.url;
            el("external").hidden = false;
            if (!addressDirty) address.value = state.url;
        }
        status.hidden = !loading && !lastError;
        status.textContent = lastError || "Connecting to browser…";
        help.textContent = loading ? "" : state.restricted
            ? "Search Bing or open a supported site like github.com or docs.python.org. Hosted reading mode disables scripts and sign-in."
            : "Enter an address or search above.";
        pane.classList.toggle("browser-loading", loading);
        pane.classList.toggle("browser-manual", user);
        frame.title = user ? state.title : "Take over to interact";
    }
    function schedule(delay) {
        clearTimeout(timer);
        if (browserOpen) timer = setTimeout(poll, delay);
    }
    async function poll() {
        if (!browserOpen) return;
        if (!pending && !queued && !document.hidden) {
            pending = true;
            try {
                state = await request("/api/browser");
                render();
                if (!frame.hidden && browserOpen && frame.complete) {
                    frame.src = "/api/browser/frame.jpg?t=" + Date.now();
                }
            } catch (e) {
                lastError = e.message;
                render();
            } finally {
                pending = false;
            }
        }
        schedule(manual() ? 420 : 1250);
    }
    function command(action, body = {}) {
        if (queued >= 64) return;
        queued++;
        sequence = sequence.then(async () => {
            lastError = "";
            loading = ["navigate", "reload", "back", "forward"].includes(action);
            render();
            try {
                state = await sendBrowser(action, body);
                if (action === "close") {
                    address.value = "";
                    frame.removeAttribute("src");
                    type.value = "";
                }
            } catch (e) {
                lastError = e.message;
            } finally {
                loading = false;
                queued--;
                render();
                schedule(30);
            }
        });
        return sequence;
    }
    function show() {
        transcriptOpen = false;
        browserOpen = true;
        syncCallSurface();
        el("title").textContent = "Your " + assistantName + "’s browser";
        lastError = "";
        render();
        address.focus();
        poll();
    }
    el("entry").addEventListener("click", show);
    el("close").onclick = closeBrowserPane;
    el("expand").onclick = () => document.body.classList.toggle("rail-expanded");
    el("reset").onclick = () => command("close");
    el("summarize").onclick = () => {
        if (manual()) {
            lastError = "Hand control back before sharing the page with your assistant.";
            render();
            return;
        }
        const message = document.getElementById("message");
        message.value = "Summarize the current browser page.";
        message.dispatchEvent(new Event("input", {bubbles:true}));
        if (mobileCall.matches) closeBrowserPane();
        message.focus();
    };
    el("save-text").onclick = async () => {
        try {
            const {text} = await sendBrowser("read");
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
        if (manual() && type.value) {
            command("type", {text:type.value});
            type.value = "";
            frame.focus();
        }
    };
    document.getElementById("composer").addEventListener("submit", () => {
        if (/^(\/browse|browse|open in (?:the |your )?browser)\s+/i.test(document.getElementById("message").value)) show();
    }, true);
})();
