// A frame leaves the tab only on a question or an explicitly shared voice turn.
(() => {
    const icon = (name) => {
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        const use = document.createElementNS(svg.namespaceURI, "use");
        use.setAttribute("href", "#icon-" + name);
        svg.classList.add("ui-icon");
        svg.setAttribute("aria-hidden", "true");
        svg.append(use);
        return svg;
    };
    class VisualSource {
        constructor(changed) {
            this.changed = changed;
            this.video = prefNode("video");
            this.video.muted = this.video.playsInline = true;
            this.video.setAttribute("aria-label", "Local preview");
            this.video.disablePictureInPicture = true;
            this.version = 0;
        }
        get description() {
            if (this.mode === "screen") return "Shared screen";
            if (this.mode === "image") return "Selected image";
            if (this.mode === "video") return "Selected video";
            if (!this.mode) return "";
            return ({user:"Front camera", environment:"Rear camera", left:"Left-facing camera", right:"Right-facing camera"})[this.facing]
                || "Camera · direction not reported";
        }
        stop() {
            this.version++;
            this.facing = "";
            this.video.srcObject?.getTracks().forEach((track) => track.stop());
            this.video.onloadeddata = this.video.onerror = null;
            this.video.srcObject = null;
            this.video.pause();
            this.video.removeAttribute("src");
            this.video.load();
            if (this.url) URL.revokeObjectURL(this.url);
            this.url = null;
            this.image = null;
            this.mode = null;
            this.changed();
        }
        async open(kind, file) {
            this.stop();
            const version = this.version;
            try {
                if (kind === "video" || kind === "image") {
                    this.url = URL.createObjectURL(file);
                    if (kind === "image") {
                        this.image = new Image();
                        this.image.alt = "Selected screenshot";
                        this.image.src = this.url;
                        await this.image.decode();
                    } else {
                        this.video.controls = true;
                        await new Promise((resolve, reject) => {
                            this.video.onloadeddata = resolve;
                            this.video.onerror = () =>
                                reject(new Error("Choose a video format supported by this browser."));
                            this.video.src = this.url;
                        });
                        this.video.onloadeddata = this.video.onerror = null;
                    }
                } else {
                    this.video.controls = false;
                    const stream =
                        kind === "screen"
                            ? await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false })
                            : await navigator.mediaDevices.getUserMedia({
                                  video: { facingMode: { ideal: kind === "self" ? "user" : "environment" } },
                                  audio: false,
                              });
                    if (this.version !== version) {
                        stream.getTracks().forEach((t) => t.stop());
                        return;
                    }
                    // Keep ownership before inspecting tracks so every validation error also releases the stream.
                    this.video.srcObject = stream;
                    const track = stream.getVideoTracks()[0];
                    if (!track || track.readyState === "ended") throw new Error("No active video source was returned.");
                    if (kind !== "screen") {
                        let facing;
                        try {facing = track.getSettings?.().facingMode;} catch { /* optional browser metadata */ }
                        this.facing = ["user","environment","left","right"].includes(facing) ? facing : "";
                        if (kind === "self" && this.facing !== "user") {
                            throw new Error("The front camera could not be confirmed. Nothing is shared. Choose Camera to use an available camera.");
                        }
                    }
                    track.onended = () => {
                        if (this.version === version) this.stop();
                    };
                    await this.video.play();
                }
                if (this.version !== version) return;
                this.mode = kind;
                this.changed();
            } catch (error) {
                if (this.version !== version) return;
                this.stop();
                if (error.name === "NotAllowedError")
                    throw new Error("Sharing was canceled or blocked. Check browser permissions.");
                throw error;
            }
        }
        snapshot() {
            const media = this.image || this.video;
            const width = media.naturalWidth || media.videoWidth,
                height = media.naturalHeight || media.videoHeight;
            if (!this.mode || !width || !height || (!this.image && this.video.readyState < 2))
                throw new Error("Wait for the picture or restart sharing.");
            const canvas = prefNode("canvas");
            const scale = Math.min(1, 1440 / Math.max(width, height), Math.sqrt(1800000 / (width * height)));
            canvas.width = Math.floor(width * scale);
            canvas.height = Math.floor(height * scale);
            const ctx = canvas.getContext("2d", { alpha: false });
            ctx.fillStyle = "white";
            ctx.fillRect(0, 0, canvas.width, canvas.height);
            ctx.drawImage(media, 0, 0, canvas.width, canvas.height);
            const data = canvas.toDataURL("image/jpeg", 0.82).split(",")[1];
            return {
                canvas,
                frame: data.length > 1500000 ? canvas.toDataURL("image/jpeg", 0.57).split(",")[1] : data,
            };
        }
    }
    window.oxygenVisual = { VisualSource, icon };
    const toggle = prefButton("", showMenu);
    toggle.id = "call-video";
    toggle.title = "Share camera or screen";
    toggle.setAttribute("aria-label", toggle.title);
    toggle.append(icon("video"));
    captionToggle.before(toggle);
    const panel = prefNode("div", null, "call-preview");
    panel.hidden = true;
    const source = new VisualSource(() => {
        const visible = Boolean(source.mode);
        panel.hidden = !visible;
        toggle.setAttribute("aria-pressed", String(visible));
        if (visible) {
            const description = prefNode("p", source.description, "call-source-label");
            description.setAttribute("role", "status");
            source.video.setAttribute("aria-label", source.description + " preview");
            panel.replaceChildren(
                description, source.video,
                prefButton("Stop sharing", () => source.stop()),
            );
        } else panel.replaceChildren();
    });
    callPanel.querySelector(".call-state").before(panel);
    let choiceEpoch = 0;
    window.stopCallVideo = () => {
        choiceEpoch++;
        source.stop();
        document.querySelector("#visual-choice")?.close();
    };
    window.callFrame = () =>
        source.mode && activeCall && source.owner === activeCall.id ? source.snapshot().frame : undefined;
    function showMenu() {
        if (!activeCall || activeCall.minimized) return;
        // The separate Dot menu must not obscure Mute, End or the consent preview.
        callOptionsToggle.setAttribute("aria-expanded", "false");
        const session = activeCall;
        const choice = ++choiceEpoch;
        let attempt = 0;
        const d = prefDialog("Share with " + assistantName);
        d.id = "visual-choice";
        const note = prefNode(
            "p",
            "One frame per spoken question goes to " +
                (window.personalProvider
                    ? "ChatTPG and " + window.personalProvider.model
                    : "ChatTPG for text recognition") +
                ". The transcript keeps answers. Avoid sensitive screens. Mute pauses new voice turns. Minimizing or stopping releases video.",
        );
        const state = prefNode("p", "");
        state.setAttribute("role", "status");
        const add = (name, kind) =>
            d.append(
                prefButton(name, async () => {
                    if (!d.open || activeCall !== session || choice !== choiceEpoch) return;
                    const version = ++attempt;
                    source.owner = session.id;
                    state.textContent = "Waiting for permission…";
                    try {
                        await source.open(kind);
                        if (version !== attempt || choice !== choiceEpoch) return;
                        if (!d.open || activeCall !== session) { source.stop(); return; }
                        d.close();
                    } catch (e) {
                        if (d.open && choice === choiceEpoch && version === attempt) state.textContent = e.message;
                    }
                }),
            );
        d.append(note);
        if (navigator.mediaDevices?.getUserMedia) {
            add("Camera", "camera");
            if (navigator.maxTouchPoints) add("Front camera", "self");
        }
        if (navigator.mediaDevices?.getDisplayMedia) add("Share screen", "screen");
        else d.append(prefNode("small", "Screen sharing is unavailable in this browser."));
        if (source.mode)
            d.append(
                prefButton("Stop sharing", () => {
                    source.stop();
                    d.close();
                }),
            );
        d.append(state);
        d.addEventListener("close", () => {
            if (choice === choiceEpoch && !source.mode) { choiceEpoch++; source.stop(); }
        });
    }
    window.addEventListener("pagehide", () => source.stop());
})();
