// Opens only after a user gesture in Diagnostics. Capture samples and device identities are never read.
(() => {
    const parent = document.querySelector("#diagnostics-dialog");
    const features = [
        {name:"Microphone", kind:"audio", policy:"microphone", method:"getUserMedia", options:{audio:true, video:false}},
        {name:"Camera", kind:"video", policy:"camera", method:"getUserMedia", options:{video:true, audio:false}},
        {name:"Screen sharing", kind:"video", policy:"display-capture", method:"getDisplayMedia", options:{video:true, audio:false}},
    ];
    let pending = null, dialog = null, refresh = () => {};
    function unavailable(feature) {
        if (!window.isSecureContext) return "Needs HTTPS or localhost.";
        if (typeof navigator.mediaDevices?.[feature.method] !== "function") return "Capture API unavailable in this browser.";
        const policy = document.permissionsPolicy || document.featurePolicy;
        try {
            if (policy?.features?.().includes(feature.policy) && !policy.allowsFeature(feature.policy))
                return "Blocked by this page’s permissions policy.";
        } catch { /* A browser without policy introspection can still offer the manual check. */ }
        return "";
    }
    function inUse() {
        return Boolean(typeof activeCall !== "undefined" && activeCall ||
            typeof capture !== "undefined" && capture ||
            document.querySelector("#skydive:not([hidden])"));
    }
    function cancel() {
        if (!pending || !pending.valid) return;
        pending.valid = false;
        if (pending.owner === dialog) pending.status.textContent = "Cancelled. Dismiss any open browser picker. A late grant will be released.";
        refresh();
    }
    function errorFor(err) {
        switch (err?.name) {
            case "NotAllowedError": case "SecurityError": return "No permission. The prompt may have been dismissed or blocked; check site permissions if you want to retry.";
            case "NotFoundError": return "No matching source is available.";
            case "NotReadableError": return "The source could not be opened. It may be in use by another app.";
            case "AbortError": return "The browser stopped the request.";
            default: return "The browser could not complete this check.";
        }
    }
    function open() {
        if (!parent.open || dialog?.open) return;
        const current = dialog = prefDialog("Check devices");
        current.id = "media-check-dialog";
        current.append(prefNode("p", "Choose one device to ask your browser for access. If granted, ChatTPG immediately stops every track. This check does not record, preview or upload any sound or image."));
        const rows = features.map(f => {
            const label = prefNode("strong", f.name);
            const info = prefNode("p", unavailable(f) || "Browser API available; access not tested.");
            const result = prefNode("p");
            result.setAttribute("role", "status");
            const test = prefButton("Check " + f.name.toLowerCase(), async () => {
                if (!current.open || dialog !== current || pending || document.hidden || unavailable(f)) return;
                if (inUse()) {result.textContent = "End the call, stop dictation or close Skydive before checking devices."; return;}
                const job = pending = {valid:true, owner:current, status:result};
                result.textContent = "Waiting for the browser. Choose a source or cancel.";
                refresh();
                let stream, outcome;
                try {
                    stream = await navigator.mediaDevices[f.method](f.options);
                    const ok = stream.getTracks().some(t => t.kind === f.kind && t.readyState === "live");
                    outcome = ok ? "Access granted; tracks released. Signal quality and provider service were not tested." :
                        "The browser returned no live matching track.";
                } catch (err) {
                    outcome = errorFor(err);
                } finally {
                    // Even a grant that arrives after Cancel, dialog close, or a thread switch is released.
                    for (const track of stream?.getTracks() || []) {
                        try {track.stop();} catch {outcome = "Could not confirm release. Stop sharing using the browser’s device control.";}
                    }
                    if (job.valid && current.open && dialog === current && !document.hidden) result.textContent = outcome;
                    if (pending === job) pending = null;
                    refresh();
                }
            });
            const row = prefNode("section");
            row.setAttribute("aria-label", f.name);
            row.append(label, info, test, result);
            current.append(row);
            return {feature:f, test};
        });
        const waiting = prefNode("p");
        waiting.setAttribute("role", "status");
        const abort = prefButton("Cancel device check", cancel);
        current.append(waiting, abort);
        refresh = () => {
            if (!current.open || dialog !== current) return;
            for (const {feature, test} of rows) test.disabled = Boolean(pending || unavailable(feature));
            abort.hidden = !pending || !pending.valid || pending.owner !== current;
            waiting.textContent = pending && (!pending.valid || pending.owner !== current) ?
                "Waiting for the previous browser prompt to finish. No new check will start." : "";
        };
        const cleanup = () => {
            if (pending?.owner === current) cancel();
            if (dialog === current) {dialog = null; refresh = () => {};}
        };
        current.addEventListener("close", cleanup, {once:true});
        refresh();
    }
    // Launching Diagnostics or this dialog alone never requests device permission.
    const openButton = prefButton("Check devices", open);
    document.querySelector("#mic-diagnostic").after(openButton);
    document.addEventListener("visibilitychange", () => {if (document.hidden) cancel();});
    const leave = () => {cancel(); if (dialog?.open) dialog.close();};
    window.addEventListener("pagehide", leave);
    window.addEventListener("threadchange", leave);
})();
