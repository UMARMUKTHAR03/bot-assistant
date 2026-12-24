// Skydive can run only the reviewed, first-party actions below. Model output is display-only.
(() => {
    const { VisualSource, icon } = window.oxygenVisual;
    const $ = (s) => document.querySelector(s);
    const node = prefNode;
    const button = (title, glyph, cb) => {
        const b = prefButton("", cb);
        b.title = title;
        b.setAttribute("aria-label", title);
        if (glyph.startsWith(":")) b.textContent = glyph.slice(1);
        else b.append(icon(glyph));
        return b;
    };
    const host = node("section");
    host.id = "skydive";
    host.setAttribute("aria-label", "Skydive");
    host.setAttribute("aria-describedby", "sky-scope");
    host.hidden = true;
    const header = node("header");
    const brand = node("strong", "Skydive");
    brand.prepend(icon("skydive"));
    const readyBadge = node("span", "Ready", "sky-ready");
    readyBadge.setAttribute("role", "status");
    readyBadge.title = "Screen, camera and microphone are off";
    const minimize = button("Minimize Skydive", ":−", () => collapse(!host.classList.contains("mini")));
    const stop = prefButton(
        "Stop",
        () => reset("Stopped. Screen, camera and microphone are off."),
        "sky-stop",
    );
    header.append(
        brand,
        readyBadge,
        button("Skydive settings", "gear", settings),
        stop,
        minimize,
        button("Close Skydive", "close", close),
    );
    const body = node("div", null, "sky-body");
    const tabs = node("div", null, "sky-tabs");
    const ask = prefButton("Guide me", () => mode(false));
    const act = prefButton("ChatTPG actions", () => mode(true));
    tabs.append(ask, act);
    const choices = node("div", null, "sky-sources");
    let pendingPicker;
    function discardPicker() {
        if (!pendingPicker) return;
        pendingPicker.onchange = pendingPicker.oncancel = null;
        pendingPicker.remove(); pendingPicker = null;
    }
    function chooseFile() {
        discardPicker();
        const picker = pendingPicker = node("input");
        picker.type = "file"; picker.hidden = true;
        picker.accept = "image/png,image/jpeg,image/webp,video/mp4,video/webm,video/quicktime";
        picker.oncancel = discardPicker;
        picker.onchange = () => {
            if (pendingPicker !== picker || host.hidden || host.classList.contains("mini")) return;
            const file = picker.files[0];
            discardPicker();
            if (file) openMedia(file.type.startsWith("video/") ? "video" : "image", file);
        };
        choices.append(picker);
        picker.click();
    }
    const start = (title, glyph, cb) => {
        const item = prefButton(title, cb);
        item.prepend(icon(glyph));
        choices.append(item);
    };
    if (navigator.mediaDevices?.getDisplayMedia) start("Screen", "sidebar", () => openMedia("screen"));
    if (navigator.mediaDevices?.getUserMedia) start("Camera", "video", () => openMedia("camera"));
    start("Image or video", "plus", chooseFile);
    const stage = node("div", null, "sky-stage");
    const canvasWrap = node("div", null, "sky-frame");
    const stageTools = node("div", null, "sky-media-controls");
    const again = prefButton("Back to live preview", preview);
    const freeze = prefButton("Select frame", () => {
        try { selectFrame(); }
        catch (error) { result.textContent = error.message; }
    });
    let zoom;
    const expand = prefButton("Enlarge", () => {
        const canvas = canvasWrap.querySelector("canvas");
        if (!canvas) return;
        zoom = prefDialog("Inspect frame");
        zoom.classList.add("sky-zoom");
        const picture = canvasWrap.cloneNode(true);
        picture.querySelector("canvas").getContext("2d").drawImage(canvas, 0, 0);
        const scroller = node("div", null, "sky-scroller");
        scroller.append(picture);
        const resize = prefButton("Actual size", () => {
            resize.textContent = scroller.classList.toggle("full") ? "Fit to window" : "Actual size";
        });
        zoom.append(resize, scroller);
    });
    stageTools.append(
        freeze,
        again,
        expand,
        prefButton("Clear picture", () => {
            mediaEpoch++;
            lastAction = null;
            cancel();
            source.stop();
            result.textContent = "Picture cleared. Nothing is shared.";
        }),
    );
    const sourceLabel = node("small");
    stage.append(sourceLabel, canvasWrap, stageTools);
    stage.hidden = true;
    const examples = node("div", null, "sky-examples");
    const result = node("div", null, "sky-result");
    result.setAttribute("role", "status");
    const prompt = node("form");
    const field = node("input");
    field.type = "text";
    field.autocomplete = "off";
    field.maxLength = 4000;
    field.setAttribute("aria-label", "Ask Skydive");
    const micButton = button("Speak to Skydive", "mic", voice);
    const sendButton = button("Send to Skydive", ":↑", () => {});
    sendButton.type = "submit";
    prompt.append(field, micButton, sendButton);
    const foot = node("small");
    foot.id = "sky-scope";
    body.append(tabs, choices, stage, examples, result, prompt, foot);
    host.append(header, body);
    document.body.append(host);

    let perform = false,
        active,
        recording,
        marked,
        lastAction,
        selectedFrame,
        history = [],
        readout,
        escapeTime = 0, mediaEpoch = 0;
    const source = new VisualSource(() => {
        if (source.mode) {
            mode(false);
            preview();
        } else {
            cancel();
            stage.hidden = true;
            selectedFrame = null;
            sendButton.title = "Send to Skydive";
            sendButton.setAttribute("aria-label", sendButton.title);
            canvasWrap.replaceChildren();
            history = [];
            result.replaceChildren();
        }
        tabs.hidden = choices.hidden = !!source.mode;
        hints();
    });
    function clearMark() {
        marked?.classList.remove("sky-point");
        marked = null;
    }
    function cancel() {
        discardPicker();
        zoom?.close();
        zoom = null;
        active?.abort();
        readout?.abort();
        active = readout = null;
        sendButton.removeAttribute("aria-busy");
        clearMark();
        if (recording) releaseMic(recording);
        recording = null;
        micButton.setAttribute("aria-pressed", "false");
        sendButton.disabled = false;
    }
    function reset(status) {
        mediaEpoch++;
        cancel();
        source.stop();
        field.value = "";
        lastAction = null;
        result.textContent = status;
        readyBadge.textContent = status ? "Stopped" : "Ready";
    }
    function close() {
        reset("");
        host.hidden = true;
        $("#sky-open").setAttribute("aria-expanded", "false");
    }
    function collapse(mini, initial = false) {
        host.classList.toggle("mini", mini);
        minimize.textContent = mini ? "+" : "−";
        minimize.title = mini ? "Expand Skydive" : "Minimize Skydive";
        minimize.setAttribute("aria-label", minimize.title);
        minimize.setAttribute("aria-expanded", String(!mini));
        if (mini) {
            mediaEpoch++;
            lastAction = null;
            cancel();
            source.stop();
            readyBadge.textContent = initial ? "Ready" : "Paused";
            result.textContent = initial ? "" : "Paused. Screen, camera and microphone are off.";
        } else field.focus();
    }
    function open() {
        if (activeCall) {
            showTurnStatus(
                "Use the video control in your active call, or end the call to open Skydive.",
                true,
            );
            return;
        }
        closeMobileSidebar();
        closeSidebarPopovers();
        prefMenu.hidden = true;
        const first = host.hidden;
        host.hidden = false;
        $("#sky-open").setAttribute("aria-expanded", "true");
        if (!source.mode) mode(false);
        hints();
        collapse(first, first);
        if (first) { host.removeAttribute("style"); minimize.focus(); }
    }
    function hints() {
        const photo = Boolean(source.mode);
        const provider = window.personalProvider;
        examples.replaceChildren();
        const prompts = photo
            ? provider
                ? ["Explain this screen", "What should I click next?"]
                : ["Read this text", "Find Settings"]
            : perform
              ? ["Turn on dark mode", "Open projects", "New chat"]
              : ["Find voice settings", "Show my tasks", "Where is memory?"];
        for (const label of prompts)
            examples.append(
                prefButton(label, () => {
                    field.value = label;
                    field.focus();
                }),
            );
        field.placeholder = photo
            ? "Ask about this frame"
            : perform
              ? "What should I do in ChatTPG?"
              : "What would you like to find?";
        foot.textContent = photo
            ? "Select and review one frame. Send shares that frame with " +
              (provider ? "ChatTPG and " + provider.model : "ChatTPG for text recognition") +
              ". Other apps are guidance only. Avoid sensitive information."
            :  "Actions work only inside ChatTPG. Review before running an action. Share a frame for help with other apps. " +
              (matchMedia("(pointer:coarse)").matches ? "Tap Stop to stop." : "Choose Stop or press Esc twice to stop.");
    }
    function mode(value) {
        perform = value;
        ask.setAttribute("aria-pressed", String(!perform));
        act.setAttribute("aria-pressed", String(perform));
        hints();
    }
    function setSendLabel(label) {
        sendButton.title = label;
        sendButton.setAttribute("aria-label", label);
    }
    function preview() {
        cancel();
        selectedFrame = null;
        stage.hidden = false;
        sourceLabel.textContent = source.description + " · local preview";
        canvasWrap.replaceChildren(source.image || source.video);
        expand.hidden = again.hidden = true;
        freeze.hidden = source.mode === "image";
        setSendLabel(source.mode === "image" ? "Send to Skydive" : "Review frame");
        result.replaceChildren();
    }
    function selectFrame() {
        if(!source.mode) throw new Error("Choose a picture or share a screen first.");
        cancel();
        selectedFrame = source.snapshot();
        if(source.mode === "video") source.video.pause();
        canvasWrap.replaceChildren(selectedFrame.canvas);
        freeze.hidden = true;
        expand.hidden = false;
        again.hidden = source.mode === "image";
        again.textContent = source.mode === "video" ? "Choose another moment" : "Back to live preview";
        const capturing = ["screen","camera","self"].includes(source.mode);
        sourceLabel.textContent = capturing
            ? "Selected frame · screen or camera still active; Stop ends sharing"
            : "Selected frame";
        setSendLabel(source.mode === "image" ? "Send to Skydive" : "Send selected frame");
        result.textContent = "Review this exact frame. Nothing is sent until you submit a question.";
        field.focus();
    }
    async function openMedia(kind, file) {
        const epoch = ++mediaEpoch;
        lastAction = null;
        cancel();
        const opening = source.open(kind, file);
        result.textContent = kind === "screen" || kind === "camera"
            ? "Waiting for your browser’s sharing permission. Nothing is sent."
            : "Opening your local picture or video. Nothing is sent.";
        try {
            await opening;
            if (epoch !== mediaEpoch || host.hidden || host.classList.contains("mini")) return;
            if (source.mode) result.textContent = source.mode === "image"
                ? "Local preview only. Ask a question to send one frame."
                : "Local preview only. Select and review a frame before sending." ;
        } catch (e) {
            if (epoch === mediaEpoch && !host.hidden) result.textContent = e.message;
        }
    }
    function settings() {
        const d = prefDialog("Skydive settings");
        const rules = node("textarea");
        rules.maxLength = 500;
        rules.rows = 3;
        rules.placeholder = "For example, give one short step at a time.";
        rules.value = window.prefs.skyRules;
        d.append(
            prefRow(
                "Keyboard shortcut",
                prefSelect("skyKey", [
                    ["Space", "Ctrl + Space"],
                    ["KeyJ", "Ctrl + Shift + J"],
                    ["off", "Off"],
                ]),
            ),
            prefRow("Read answers aloud", prefSwitch("skySpeech")),
            node("p", "Custom instructions for image questions"),
            rules,
            prefButton("Save", async () => {
                await savePreferences({ skyRules: rules.value });
                d.close();
            }),
        );
    }
    function speak(text) {
        if (!window.prefs.skySpeech || !text) return;
        readout = new AbortController();
        const signal = readout.signal;
        (async () => {
            for (const chunk of splitCallSentences(spokenText(text.slice(0, 900)))) {
                if (signal.aborted) break;
                await speakCallSentence(chunk, callVoice(chunk), signal, () => {});
            }
        })().catch(() => {
            if (!signal.aborted) result.append(node("small", " Voice playback unavailable."));
        });
    }
    function show(text) {
        result.textContent = text;
        speak(text);
    }
    async function voice() {
        if (recording) {
            const session = recording;
            recording = null;
            releaseMic(session);
            micButton.setAttribute("aria-pressed", "false");
            if (!session.frames) {
                result.textContent = "No sound captured.";
                return;
            }
            const controller = (active = new AbortController());
            result.textContent = "Transcribing…";
            try {
                const data = await transcribeRecording(session, controller.signal);
                if (active !== controller) return;
                if (!data.text) {
                    result.textContent = "I couldn't hear that. Try again.";
                    return;
                }
                field.value = data.text;
                result.textContent = "Check the words and press send.";
                field.focus();
            } catch (e) {
                if (active === controller) result.textContent = e.message;
            }
            return;
        }
        if (capture || activeCall || !micConfig?.ready || !micSupported) {
            result.textContent = "Microphone unavailable or already in use. Type a question instead.";
            return;
        }
        if (!allowTranscription()) return;
        cancel();
        const session = (recording = { chunks: [], frames: 0 });
        result.textContent = "Mic on. Tap again to transcribe.";
        micButton.setAttribute("aria-pressed", "true");
        try {
            await openMicrophone(
                session,
                () => recording === session,
                (samples) => {
                    session.chunks.push(samples);
                    session.frames += samples.length;
                    if (session.frames >= MIC_SAMPLE_RATE * 20) voice();
                },
                () => {
                    if (recording === session) cancel();
                },
            );
        } catch (e) {
            if (recording === session) {
                cancel();
                result.textContent = "Allow microphone access to speak.";
            }
        }
    }
    // Commands come only from user text or reviewed dictation, never OCR or model output.
    const actions = [
        [
            /\b(dark|light|black)\s*(?:mode|theme)?\b/i,
            "Appearance → Theme",
            "#settings-open",
            (m) => savePreferences({ theme: m[1].toLowerCase(), foreground: "", background: "" }),
        ],
        [
            /\b(voice|speaker|microphone|audio)\b/i,
            "Settings → Voice",
            "#settings-open",
            () => showPreferences("voice"),
        ],
        [
            /\b(model|api|gemini|openai)\b/i,
            "Model & API",
            "#composer-model-pill",
            () => window.openProvider(),
        ],
        [
            /\b(settings|preferences)\b/i,
            "Settings → General",
            "#settings-open",
            () => showPreferences("general"),
        ],
        [
            /\b(memory|memories)\b/i,
            "More → Memory notes",
            "#sidebar-more-btn",
            () => $("#more-memory-btn").click(),
        ],
        [
            /\b(tasks?|scheduled|reminders?)\b/i,
            "More → Reminders & Tasks",
            "#sidebar-more-btn",
            () => $("#more-tasks-btn").click(),
        ],
        [/\b(projects?)\b/i, "Projects", "#projects-toggle-btn", () => window.openProjects()],
        [/\b(plugins?|connectors?)\b/i, "Plugins", "#sidebar-plugins-btn", () => sidebarPluginsBtn.click()],
        [/\b(files?|library|space)\b/i, "Space", "#sidebar-space-btn", () => sidebarSpaceBtn.click()],
        [
            /\b(search|history|find chats)\b/i,
            "Search chats",
            "#sidebar-search-btn",
            () => window.searchChats(),
        ],
        [/\bnew chat\b/i, "New chat", "#new-chat-btn", () => newChatBtn.click()],
        [/\b(?:dot|dod|tod)\b/i, "TOD", "#dot-mode-btn", () => $("#dot-mode-btn").click()],
        [/\b(attach|upload)\b/i, "Add photos & files", "#attach-files", () => attachmentPicker.click()],
    ];
    async function local(question) {
        const match = actions.find(([pattern]) => pattern.test(question));
        if (match) lastAction = [match, question.match(match[0])];
        else if (!/^(?:yes|go ahead|do (?:it|that)(?: for me)?)[.!]?$/i.test(question)) lastAction = null;
        if (!lastAction) {
            show(
                "I can open ChatTPG tools and change the theme. Choose Screen, Camera, or Image or video to ask about another app.",
            );
            return;
        }
        const [[, title, selector, run], args] = lastAction;
        const apply = async () => {
            lastAction = null;
            cancel();
            await run(args);
            show(title + " · Done");
            if (!document.querySelector("dialog[open]")) collapse(true);
        };
        // The action tab is a request to propose a ChatTPG action, not to
        // execute any matched string. Only a visible review button can run it.
        const proposed = lastAction;
        const target = $(selector);
        const rect = target?.getBoundingClientRect();
        if (rect?.width && rect.right > 0 && rect.left < innerWidth) {
            marked = target;
            marked.classList.add("sky-point");
        }
        show((perform ? "Review action: " : "Open ") + title + ".");
        const confirm = prefButton("Do it", () => {
            if(lastAction !== proposed || host.hidden || host.classList.contains("mini")) return;
            confirm.disabled = decline.disabled = true;
            apply().catch((e) => {result.textContent = e.message;});
        });
        const decline = prefButton("Cancel action", () => {
            if(lastAction !== proposed)return;
            lastAction = null;
            cancel();
            result.textContent = "Action canceled. Nothing changed.";
            field.focus();
        });
        result.append(confirm, decline);
    }
    async function visual(question) {
        if (!selectedFrame) selectFrame(); // image chooser already showed this still image
        const { frame, canvas } = selectedFrame;
        canvasWrap.replaceChildren(canvas);
        result.textContent = "Reading the selected frame…";
        sendButton.disabled = true;
        sendButton.setAttribute("aria-busy", "true");
        const controller = (active = new AbortController());
        let data;
        try {
            data = await request("/api/skydive", {
                method: "POST",
                headers: { ...window.providerHeaders(), "Content-Type": "application/json" },
                body: JSON.stringify({ question, frame, history, instructions: window.prefs.skyRules }),
                signal: controller.signal,
            });
        } catch (error) {
            if (active === controller) throw error;
            return;
        }
        if (active !== controller) return;
        sendButton.disabled = false;
        sendButton.removeAttribute("aria-busy");
        history = [
            ...history,
            { role: "user", content: question },
            { role: "assistant", content: data.answer },
        ].slice(-4);
        show(data.answer);
        const markers = node("div", null, "sky-markers");
        markers.setAttribute("role", "group");
        markers.setAttribute("aria-label", "Frame markers");
        for (const [i, point] of data.points.entries()) {
            const pin = node("b", String(i + 1), "sky-pin");
            pin.title = point.label;
            if (point.y < 15) pin.classList.add("below");
            pin.style.left = point.x + "%";
            pin.style.top = point.y + "%";
            canvasWrap.append(pin);
            pin.setAttribute("aria-hidden", "true");
            const row = node("div", null, "sky-marker-row");
            const remove = prefButton("Remove", () => {
                const next = row.nextElementSibling || row.previousElementSibling;
                pin.remove();
                row.remove();
                if (!markers.childElementCount) markers.remove();
                (next?.querySelector("button") || field).focus();
            });
            remove.setAttribute("aria-label", "Remove marker " + (i + 1) + ": " + point.label);
            row.append(node("span", (i + 1) + " · " + point.label), remove);
            markers.append(row);
        }
        if (markers.childElementCount) result.append(markers);
    }
    prompt.onsubmit = async (event) => {
        event.preventDefault();
        const question = field.value.trim();
        if (!question) return;
        cancel();
        try {
            if (source.mode && source.mode !== "image" && !selectedFrame) {
                // The moving source may have changed since the user looked.
                // Freeze exactly what will be sent and require a second click.
                selectFrame();
                return;
            }
            field.value = "";
            if (source.mode) await visual(question);
            else await local(question);
        } catch (e) {
            if (e.name !== "AbortError") result.textContent = e.message;
            sendButton.disabled = false;
            sendButton.removeAttribute("aria-busy");
        }
    };
    let drag;
    header.onpointerdown = (e) => {
        if (e.target.closest("button")) return;
        const r = host.getBoundingClientRect();
        drag = [e.clientX - r.left, e.clientY - r.top];
        header.setPointerCapture(e.pointerId);
    };
    header.onpointermove = (e) => {
        if (!drag) return;
        host.style.transform = "none";
        host.style.left =
            Math.max(6, Math.min(innerWidth - host.offsetWidth - 6, e.clientX - drag[0])) + "px";
        host.style.top =
            Math.max(6, Math.min(innerHeight - host.offsetHeight - 6, e.clientY - drag[1])) + "px";
    };
    header.onlostpointercapture = () => {
        drag = null;
    };
    window.addEventListener("resize", () => {
        host.removeAttribute("style");
    });
    window.addEventListener(
        "keydown",
        (e) => {
            if (e.repeat || e.isComposing || $("dialog[open]")) return;
            if (
                e.ctrlKey &&
                !e.altKey &&
                e.code === window.prefs.skyKey &&
                e.shiftKey === (e.code === "KeyJ")
            ) {
                e.preventDefault();
                if (host.hidden) open();
                else collapse(!host.classList.contains("mini"));
            }
            if (!host.hidden && e.key === "Escape") {
                const now = Date.now();
                if (now - escapeTime < 1000) {
                    reset("Stopped.");
                    escapeTime = 0;
                } else escapeTime = now;
            }
        },
        true,
    );
    window.addEventListener("threadchange", () => { if (!host.hidden) close(); });
    window.addEventListener("pagehide", close);
    document.addEventListener("visibilitychange", () => {
        if(document.hidden && !host.hidden) reset("Paused. Screen, camera and microphone are off.");
    });
    window.addEventListener("prefchange", () => {
        $("#sky-open").title =
            "Skydive" + ({ Space: " · Ctrl+Space", KeyJ: " · Ctrl+Shift+J" }[window.prefs.skyKey] || "");
    });
    $("#sky-open").onclick = open;
    window.openSkydive = open;
    window.closeSkydive = close;
    window.skydiveSettings = settings;
})();
