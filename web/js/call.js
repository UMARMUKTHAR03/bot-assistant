"use strict";

const callOpen = document.querySelector("#call-open");
const callPanel = document.querySelector("#call-panel");
const dockedProfile = document.createElement("aside");
dockedProfile.id = "call-docked-profile";
dockedProfile.className = "side-pane";
dockedProfile.hidden = true;
dockedProfile.setAttribute("aria-label", "Assistant summary");
dockedProfile.innerHTML = '<div class="call-docked-profile-body"></div>';
callPanel.after(dockedProfile);

const callBar = document.querySelector("#call-bar");
const callRestore = document.querySelector("#call-restore");
const chatSurface = document.querySelector(".chat");
const mobileCall = matchMedia("(max-width: 42rem)");
const callTimers = document.querySelectorAll("#call-timer, #bar-timer");
const callStatus = document.querySelector("#call-status");
const callDetail = document.querySelector("#call-detail");
const callMute = document.querySelector("#call-mute");
const barMute = document.querySelector("#bar-mute");
const callMuteLabel = document.querySelector("#call-mute-label");
const callMuteIcon = document.querySelector("#call-mute-icon");
const callManual = document.querySelector("#call-manual");
const callRetry = document.querySelector("#call-retry");
const callTiming = document.querySelector("#call-timing");
const pauseFrames = () => Math.round(MIC_SAMPLE_RATE *
    ({Short:0.55, Long:1.6}[window.prefs?.turnPause] || 0.9));
const caption = document.createElement("p");
caption.id = "call-caption";
callDetail.after(caption);
const VOICE_ONSET = 0.2 * MIC_SAMPLE_RATE;
const MANUAL_FALLBACK = 8 * MIC_SAMPLE_RATE;
let activeCall = null;
let profileOpen = false;
let browserOpen = false;
let transcriptOpen = false;
const transcriptPane = document.querySelector("#transcript-pane");
const transcriptMessagesEl = document.querySelector("#transcript-messages");
const transcriptClose = document.querySelector("#transcript-close");
const transcriptExpand = document.querySelector("#transcript-expand");
let transcriptSession = null;
const liveTranscriptButton = document.createElement("button");
liveTranscriptButton.type = "button";
liveTranscriptButton.id = "live-transcript";
liveTranscriptButton.title = "Call transcript";
liveTranscriptButton.setAttribute("aria-label", "Call transcript");
liveTranscriptButton.setAttribute("aria-controls", "transcript-pane");
liveTranscriptButton.innerHTML = '<svg viewBox="0 0 24 24" class="ui-icon" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="4"/><path d="M7 9h10M7 14h6"/></svg>';
const defaultCallCaptions = call => call.mode !== "dot" && window.prefs.liveTranscript !== false;
const captionToggle = document.createElement("button");
captionToggle.type = "button";
captionToggle.id = "call-cc";
captionToggle.textContent = "CC";
captionToggle.title = "Live captions";
captionToggle.setAttribute("aria-label", "Live captions");
captionToggle.setAttribute("aria-controls", "call-caption");
captionToggle.onclick = () => {
    if (!activeCall) return;
    activeCall.captions = !(activeCall.captions ?? defaultCallCaptions(activeCall));
    renderLiveTranscript(activeCall);
};
const callOptions=document.createElement("div");callOptions.className="call-options";
const callOptionsToggle=document.createElement("button");callOptionsToggle.id="call-options-toggle";callOptionsToggle.type="button";callOptionsToggle.textContent="Call options";callOptionsToggle.setAttribute("aria-label","Call options");
callOptionsToggle.setAttribute("aria-expanded","false");
callOptionsToggle.onclick = () => {
    const open = callOptionsToggle.getAttribute("aria-expanded") !== "true";
    if (open) {
        // Explicit call controls take precedence over any hover disclosure
        // in the same More panel. Both subgroups cannot be open together.
        stopAssistantHoverClose();
        resetAssistantDisclosures(callActionsMenu);
    }
    setCallOptionsExpanded(open);
};
callOptions.append(callOptionsToggle,captionToggle);
const callIdentity = callPanel.querySelector(".call-identity");
const callContent = callPanel.querySelector(".call-panel-content");
const callControls = callPanel.querySelector(".call-controls");
const callMinimize = document.querySelector("#call-minimize");
const callAudio = callControls.querySelector("[data-audio]");
callAudio.setAttribute("aria-label", "Audio output");
const secondaryMenu = document.createElement("div");
secondaryMenu.id = "dot-call-secondary-menu";
secondaryMenu.className = "dot-call-secondary-menu";
secondaryMenu.setAttribute("role", "group");
secondaryMenu.setAttribute("aria-labelledby",callOptionsToggle.id);
secondaryMenu.hidden = true;
const secondary = document.createElement("div");
secondary.className = "dot-call-secondary";
secondary.hidden = true;
const callActionsMenu = document.querySelector("#assistant-menu");
callActionsMenu.querySelector(".theme-options").prepend(secondary);
function setCallOptionsExpanded(expanded) {
    // Keep DOM visibility and the button's accessibility state in lockstep.
    // Outside the owning TOD view the controls are not available.
    const open = Boolean(expanded && callActionsMenu.open && !secondary.hidden &&
        secondaryMenu.isConnected && activeCall?.mode === "dot" && callViewVisible(activeCall));
    callOptionsToggle.setAttribute("aria-expanded",String(open));
    secondaryMenu.hidden = !open;
}
callActionsMenu.addEventListener("toggle", () => {
    if (!callActionsMenu.open) setCallOptionsExpanded(false);
});
secondaryMenu.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button || button.disabled) return;
    // Close the contextual menu after activation. The actual controls and
    // consent dialogs retain their original event handlers and ownership.
    const focusWasInMenu = secondary.contains(document.activeElement);
    callActionsMenu.open = false;
    setCallOptionsExpanded(false);
    // A menu action opening a dialog/card may already move focus. If it
    // did not, return keyboard users to the persistent More control.
    if (focusWasInMenu && (secondary.contains(document.activeElement) || document.activeElement === document.body)) {
        callActionsMenu.querySelector("summary").focus({preventScroll:true});
    }
});

callIdentity.append(callOptions,liveTranscriptButton);
function syncCallControls(dotMode) {
    secondary.hidden = !dotMode;
    if (dotMode) {
        if (callOptions.parentElement !== secondary) secondary.append(callOptions);
        if (secondaryMenu.parentElement !== callOptions) callOptions.append(secondaryMenu);
        const video = document.querySelector("#call-video");
        if (liveTranscriptButton.parentElement !== secondaryMenu) secondaryMenu.append(...[video,captionToggle,liveTranscriptButton,callMinimize,callAudio].filter(Boolean));
        callOptionsToggle.setAttribute("aria-controls",secondaryMenu.id);
    } else {
        setCallOptionsExpanded(false);
        if (callOptions.parentElement !== callIdentity) callIdentity.append(callOptions,liveTranscriptButton);
        if (secondaryMenu.parentElement === callOptions) {
            const video = document.querySelector("#call-video");
            callOptions.append(...[video,captionToggle].filter(Boolean));
            secondaryMenu.remove();
        }
        callOptionsToggle.removeAttribute("aria-controls");
        if (callMinimize.parentElement !== callContent) callContent.prepend(callMinimize);
        if (callAudio.parentElement !== callControls) callControls.prepend(callAudio);
    }
}
secondary.addEventListener("keydown", e => {
    if (e.key === "Escape" && callOptionsToggle.getAttribute("aria-expanded")==="true") {
        e.preventDefault();e.stopPropagation();
        setCallOptionsExpanded(false);
        callOptionsToggle.focus();
    }
});

const interruptButton = document.createElement("button");
interruptButton.type = "button";
interruptButton.id = "call-interrupt";
interruptButton.textContent = "Interrupt";
interruptButton.setAttribute("aria-label", "Interrupt voice response");
interruptButton.hidden = true;
callManual.after(interruptButton);
interruptButton.addEventListener("click", () => {
    const call = activeCall;
    if (!call?.work?.abort) return;
    interruptVoice(call);
    nextCallStep(call);
});

liveTranscriptButton.addEventListener("click", () => {
    if (!activeCall) return;
    if (transcriptOpen && transcriptSession === activeCall.id) {
        transcriptClose.click();
    } else {
        if (mobileCall.matches) minimizeCall();
        void openCallTranscript(activeCall.id);
    }
});

function transcriptLine({role, content, createdAt, sources = []}) {
    const li = document.createElement("li");
    li.className = role;
    li.textContent = content;
    if (role === "user" && window.isReminder?.(content)) {
        li.append(prefButton("Review reminder", () => window.scheduleDot(content), "dot-review"));
    }
    for (const source of sources) {
        if (!isSafeUrl(source.url)) continue;
        const link = document.createElement("a");
        Object.assign(link, {textContent:source.title, href:source.url, target:"_blank", rel:"noopener noreferrer"});
        li.append(link);
    }
    if (createdAt) {
        const time = document.createElement("time");
        time.dateTime = createdAt;
        time.textContent = new Date(createdAt).toLocaleTimeString([], {hour: "numeric", minute: "2-digit", second: "2-digit"});
        li.append(time);
    }
    return li;
}

function renderLiveTranscript(call) {
    if (!callViewVisible(call) || call.suspended) return;
    const preview = call.preview || call.pendingSpeech?.assistant;
    if (activeCall === call) {
        const enabled = call.captions ?? defaultCallCaptions(call);
        captionToggle.setAttribute("aria-pressed", String(enabled));
        caption.textContent = !enabled ? "" :
            (preview || call.lines.at(-1)?.content || "").slice(-360);
        caption.scrollTop = caption.scrollHeight;
    }
    if (!transcriptOpen || transcriptSession !== call.id) return;
    const list = transcriptMessagesEl;
    const follow = list.scrollHeight - list.scrollTop - list.clientHeight < 56;
    list.replaceChildren(...call.lines.map(transcriptLine));
    downloadTranscript.hidden = !call.lines.length;
    if (!call.lines.length && !preview) {
        const hint = document.createElement("li");
        hint.className = "profile-meta";
        hint.textContent = "Your words and the replies will appear here as you talk.";
        list.append(hint);
    }
    if (preview) {
        list.append(transcriptLine({role:"assistant",content:preview}));
    }
    if (follow) list.scrollTop = list.scrollHeight;
}

function recordSpeech(call, role, content, sources = []) {
    call.lines.push({role, content, sources, createdAt: new Date().toISOString()});
    renderLiveTranscript(call);
}

function syncProfileToggle() {
    const modalOpen = Boolean(document.querySelector("#mobile-profile[open]"));
    const open = todViewVisible() && ((profileOpen && !mobileCall.matches && !browserOpen && !transcriptOpen) || modalOpen);
    for (const button of document.querySelectorAll("#profile-open, #profile-identity")) {
        const label = `${open ? "Close" : "Open"} ${assistantName}’s ${button.id === "profile-open" ? "summary" : "profile"}`;
        button.setAttribute("aria-expanded", String(open));
        button.setAttribute("aria-controls", modalOpen || mobileCall.matches ? "mobile-profile" : activeCall ? dockedProfile.id : "call-panel");
        button.setAttribute("aria-label", label);
        button.title = button.id === "profile-open" ? "Summary" : label;
    }
}

function syncMute(call) {
    callMuteLabel.textContent = call.muted ? "Unmute" : "Mute";
    callMute.title = callMuteLabel.textContent;
    callMute.setAttribute("aria-label", callMute.title);
    callMuteIcon.setAttribute("href", call.muted ? "#icon-muted" : "#icon-mic");
    callMute.setAttribute("aria-pressed", String(call.muted));
    barMute.setAttribute("aria-pressed", String(call.muted));
    barMute.setAttribute("aria-label", callMute.title);
    barMute.title = callMute.title;
    barMute.querySelector("use").setAttribute("href", call.muted ? "#icon-muted" : "#icon-mic");
}

// Thread identity alone is insufficient: full-page Plugins/Space/Settings
// can hide the chat without changing activeThreadId.
const todViewVisible = () => activeThreadId === "dot" && !chatSurface.hidden && !workspaceSessionBlocked;
const callViewVisible = call => Boolean(call && !chatSurface.hidden && !workspaceSessionBlocked &&
    activeThreadId === call.threadId);
// Background audio is a foreground-started, per-call permission. The
// full card, transcripts and camera never inherit this broader lifetime.
const backgroundTOD = call => Boolean(call?.mode === "dot" && call.background && call.connected);
window.todBackgroundAudioActive = () => backgroundTOD(activeCall);
const callOwnerCurrent = call => !workspaceSessionBlocked && call.owner === window.account?.storageKey &&
    call.context === window.account?.sessionContext && call.generation === assistantGeneration;
const callMediaAllowed = call => Boolean(call && activeCall === call && callOwnerCurrent(call) && !call.suspended &&
    (backgroundTOD(call) || (callViewVisible(call) && (call.mode !== "dot" || !document.hidden))));
function syncCallTitle() {
    if (workspaceSessionBlocked) return;
    document.title = (backgroundTOD(activeCall) ? (activeCall.muted ? "TOD call muted | " : "TOD call active | ") : "") +
        "ChatTPG · " + assistantName;
}
function syncCallBadge() {
    const indicator = document.querySelector("#sidebar-call-dot");
    const inCall = Boolean(activeCall?.mode === "dot" && activeCall.connected && !workspaceSessionBlocked && (todViewVisible() || backgroundTOD(activeCall)));
    indicator.hidden = !inCall;
    indicator.title = "Open TOD to mute or end the call";
    syncCallTitle();
    const launcher = document.querySelector("#dot-mode-btn");
    launcher.toggleAttribute("data-active-call", inCall);
    if (inCall) {
        launcher.setAttribute("aria-label", assistantName + (activeCall.muted ? ", call muted" : ", call in progress"));
        launcher.title = activeCall.muted ? "Call muted. Open TOD to change or end." : "Call in progress. Open TOD to mute or end.";
    } else {
        launcher.removeAttribute("aria-label");
        launcher.removeAttribute("title");
    }
    window.syncTodTabCallIndicator?.();
}
function syncCallSurface() {
    const inTOD = todViewVisible();
    const visibleCall = callViewVisible(activeCall) ? activeCall : null;
    const showBrowser = inTOD && browserOpen;
    const showTranscript = !chatSurface.hidden && !workspaceSessionBlocked && transcriptOpen &&
        (transcriptSession !== activeCall?.id || Boolean(visibleCall));
    const minimized = Boolean(visibleCall?.minimized);
    const expanded = Boolean(visibleCall && mobileCall.matches && !minimized);
    const dotMode = visibleCall?.mode === "dot";
    document.body.classList.toggle("dot-call-active", dotMode);
    document.body.classList.toggle("call-active", Boolean(visibleCall));
    document.body.classList.toggle("call-minimized", minimized);
    const fullProfile = profileOpen && inTOD && !mobileCall.matches && !showBrowser && !showTranscript && !visibleCall;
    const activeDock = profileOpen && inTOD && !mobileCall.matches && !showBrowser && !showTranscript && Boolean(visibleCall);
    document.body.classList.toggle("desktop-profile-open", fullProfile);
    document.body.classList.toggle("active-call-profile-open", activeDock);
    dockedProfile.hidden = !activeDock;
    document.body.classList.toggle("with-side-panel", fullProfile || activeDock || showBrowser || showTranscript || Boolean(visibleCall && inTOD && !mobileCall.matches));
    document.body.classList.toggle("browser-open", showBrowser);
    document.body.classList.toggle("transcript-open", showTranscript);
    if (!showBrowser && !showTranscript) {
        document.body.classList.remove("rail-expanded");
    }
    callPanel.hidden = !(expanded || (!mobileCall.matches && ((visibleCall && !minimized) || fullProfile)));
    const voiceMode = visibleCall?.mode === "voice";
    callOpen.setAttribute("aria-pressed", String(Boolean(visibleCall?.mode === "dot" && visibleCall.connected)));
    syncCallControls(dotMode);
    if (dotMode) {
        if (interruptButton.parentElement !== secondaryMenu) secondaryMenu.append(interruptButton);
    } else if (interruptButton.parentElement !== callManual.parentElement) callManual.after(interruptButton);
    // A minimized card cannot preview a source. Do not allow a new share from
    // the separate header menu until the user restores the visible call card.
    const videoControl = document.querySelector("#call-video");
    if (videoControl) videoControl.disabled = minimized;
    captionToggle.disabled = minimized;
    callMinimize.disabled = minimized;
    callOptions.hidden=!visibleCall;callOptionsToggle.hidden=voiceMode;
    if(!visibleCall||minimized)setCallOptionsExpanded(false);
    callPanel.dataset.mode = activeCall?.mode || "dot";
    callBar.dataset.mode = activeCall?.mode || "dot";
    for (const node of document.querySelectorAll(".standard-voice-name,.voice-orb")) node.hidden = !voiceMode;
    for (const node of document.querySelectorAll(".dot-call-name")) node.hidden = voiceMode;
    document.querySelector("#call-end-icon").setAttribute("href", voiceMode ? "#icon-close" : "#icon-end");
    const callEnd = document.querySelector("#call-end");
    callEnd.setAttribute("aria-label", voiceMode ? "Exit Voice" : "End call");
    callEnd.title = voiceMode ? "Exit Voice" : "End call";
    callEnd.querySelector(".end-btn-text").textContent = voiceMode ? "Exit Voice" : "End Call";
    document.querySelector("#voice-open-chat").hidden = !(voiceMode && expanded);
    const details = document.querySelector("#profile-details");
    if (!details.closest("dialog[open]")) {
        const target = activeDock ? dockedProfile.querySelector(".call-docked-profile-body") : callPanel.querySelector(".call-panel-content");
        if (details.parentElement !== target) target.append(details);
    }
    details.hidden = !fullProfile && !activeDock && !details.closest("dialog[open]");
    document.querySelector("#browser-pane").hidden = !showBrowser;
    if (transcriptPane) {
        transcriptPane.hidden = !showTranscript;
    }
    document.querySelector("#side-rail").hidden = callPanel.hidden && !activeDock && !showBrowser && !showTranscript;
    document.querySelector("#browser-entry").setAttribute("aria-expanded", String(showBrowser));
    syncProfileToggle();
    document.querySelector("#call-timer").hidden = !visibleCall;
    const title = document.querySelector("#call-title");
    title.tabIndex = visibleCall && !mobileCall.matches ? 0 : -1;
    title.title = visibleCall && !mobileCall.matches ? "Arrow keys move the call card; Home resets its position" : "";
    syncCallBadge();
    const avatarBtn = document.querySelector("#profile-avatar");
    if (avatarBtn) {
        avatarBtn.disabled = Boolean(activeCall);
        if (!activeCall) {
            avatarBtn.classList.remove("is-listening", "is-thinking", "is-speaking");
        }
    }
    const lastActive = document.querySelector("#profile-last-active");
    lastActive.hidden = Boolean(activeCall) || !lastActive.textContent;
    callBar.hidden = !(visibleCall && minimized);
    chatSurface.inert = expanded && voiceMode;
    liveTranscriptButton.hidden = !visibleCall;
    liveTranscriptButton.setAttribute("aria-expanded", String(Boolean(visibleCall && showTranscript && transcriptSession === visibleCall.id)));
}

const downloadTranscript = document.querySelector("#transcript-download");
downloadTranscript.addEventListener("click", () => {
    const lines = [...transcriptMessagesEl.querySelectorAll("li.user,li.assistant")];
    const text = lines.map(line => {
        const speaker = line.classList.contains("user") ? "You" : assistantName;
        const time = line.querySelector("time")?.dateTime;
        const sources = Array.from(line.querySelectorAll("a"), link => link.textContent + " — " + link.href);
        return [[speaker, time].filter(Boolean).join(" · "), line.firstChild.textContent, ...sources].join("\n");
    }).join("\n\n");
    if (!text) return;
    const link = document.createElement("a");
    const url = URL.createObjectURL(new Blob([text], {type:"text/plain;charset=utf-8"}));
    link.href = url;
    link.download = "oxygen-call-" + transcriptSession + ".txt";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
});

async function openCallTranscript(session) {
    if (chatSurface.hidden || workspaceSessionBlocked ||
        (activeCall?.id === session && !callViewVisible(activeCall))) return;
    const ownerThread = activeThreadId;
    const stillVisible = () => ownerThread === activeThreadId && !chatSurface.hidden &&
        !workspaceSessionBlocked && transcriptOpen && transcriptSession === session;
    downloadTranscript.hidden = true;
    browserOpen = false;
    profileOpen = false;
    transcriptOpen = true;
    transcriptSession = session;
    syncCallSurface();
    if (activeCall?.id === session) {
        renderLiveTranscript(activeCall);
        return;
    }
    if (transcriptMessagesEl) {
        transcriptMessagesEl.replaceChildren();
        const loading = document.createElement("li");
        loading.className = "profile-meta";
        loading.textContent = "Loading call transcript…";
        transcriptMessagesEl.append(loading);
    }
    try {
        const data = await request(`/api/calls/${encodeURIComponent(session)}`);
        if (!transcriptMessagesEl || !stillVisible()) {
            return;
        }
        const turns = data.messages || [];
        if (!turns.length) {
            const empty = document.createElement("li");
            empty.className = "profile-meta";
            empty.textContent = data.recap || "No completed voice turns were saved for this call.";
            transcriptMessagesEl.replaceChildren(empty);
            return;
        }
        transcriptMessagesEl.replaceChildren(...turns.map(transcriptLine));
        downloadTranscript.hidden = false;
    } catch (error) {
        if (transcriptMessagesEl && stillVisible()) {
            const err = document.createElement("li");
            err.className = "turn-status error";
            err.textContent = error.message || "Could not load call transcript.";
            transcriptMessagesEl.replaceChildren(err);
        }
    }
}

transcriptClose?.addEventListener("click", () => {
    transcriptOpen = false;
    transcriptSession = null;
    syncCallSurface();
});

transcriptExpand?.addEventListener("click", () => {
    document.body.classList.toggle("rail-expanded");
});

function updateCallTime(call) {
    const seconds = Math.floor((performance.now() - call.startedAt) / 1000);
    const elapsed = formatCallDuration(seconds).padStart(call.mode === "dot" ? 5 : 4,"0");
    for (const timer of callTimers) {
        timer.textContent = elapsed;
        timer.dateTime = `PT${seconds}S`;
    }
}

function minimizeCall() {
    if (!activeCall) return;
    window.stopCallVideo?.();
    activeCall.minimized = true;
    callActionsMenu.open = false;
    syncCallSurface();
    callRestore.focus();
}

function showCall(call, phase, detail = "") {
    if (!callMediaAllowed(call)) return;
    call.phase = phase;
    call.phaseDetail = detail;
    if (call.mode === "dot" && phase === "Listening") call.connected = true;
    syncVoiceMonitor(call);
    if (!callViewVisible(call)) return; // A background callback never paints another view.
    callPanel.style.setProperty("--level", "0");
    renderLiveTranscript(call);
    callPanel.dataset.phase = phase;
    callStatus.textContent = call.mode==="dot" && phase==="Listening" ? "Mic on" : phase;
    callPanel.classList.toggle("call-needs-attention", Boolean(detail) || ["Microphone unavailable", "Recording limit reached", "Call interrupted"].includes(phase));
    callDetail.textContent = detail || "";
    // Keep interruption functional, but the TOD call uses a quiet secondary
    // icon instead of repeatedly inserting an extra text row.
    interruptButton.hidden = !call.work?.abort;
    if (call.mode === "dot") {
        callOpen.setAttribute("aria-pressed", String(Boolean(call.connected)));
        syncCallBadge();
    }
    const ring = document.querySelector("#profile-avatar");
    if (ring) {
        ring.classList.toggle("is-listening", phase === "Listening");
        ring.classList.toggle("is-thinking", phase === "Thinking" || phase === "Transcribing" || phase === "Searching");
        ring.classList.toggle("is-speaking", phase === "Speaking");
    }
    syncMute(call);
    const listening = phase === "Listening";
    callManual.hidden = !(call.recording?.frames && (phase === "Recording limit reached" ||
        (listening && call.recording.frames >= MANUAL_FALLBACK && !call.recording.heardSpeech)));
    callRetry.hidden = phase !== "Microphone unavailable";
}

function interruptVoice(call) {
    call.work.abort.abort();
    call.work = null;
    call.preview = "";
    if (call.pendingSpeech?.assistant) recordSpeech(call, "assistant", call.pendingSpeech.assistant);
    call.pendingSpeech = null;
    stopReading();
    stopVoiceMonitor(call);
}

function stopVoiceMonitor(call) {
    const monitor = call.monitor;
    call.monitor = null;
    if (monitor) releaseMic(monitor);
}

// Optional local interruption detection. Keep half a second of speech so that
// transferring the live microphone to the next turn preserves the first word.
function syncVoiceMonitor(call) {
    if (!callMediaAllowed(call) || !window.prefs?.handsFree || call.muted || call.phase !== "Speaking" || !call.work?.abort) {
        stopVoiceMonitor(call);
        return;
    }
    if (call.monitor || call.device) return;
    const monitor = call.monitor = {};
    const current = () => callMediaAllowed(call) && (call.monitor === monitor || call.device === monitor);
    const recording = {chunks:[], frames:0, voiced:0, lastVoice:0, noise:.0025, heardSpeech:false};
    openMicrophone(monitor, current, samples => {
        if (call.device === monitor) return callSamples(call, recording, samples);
        let energy = 0;
        for (const sample of samples) energy += sample * sample;
        recording.chunks.push(samples);
        recording.frames += samples.length;
        while (recording.frames > MIC_SAMPLE_RATE / 2 && recording.chunks.length > 1) {
            recording.frames -= recording.chunks.shift().length;
        }
        const loud = energy > .02 ** 2 * samples.length;
        recording.voiced = Math.max(0, recording.voiced + (loud ? 1 : -.5) * samples.length);
        if (recording.voiced < VOICE_ONSET || !call.work?.abort) return;
        call.monitor = null;
        call.device = monitor;
        recording.heardSpeech = true;
        recording.lastVoice = recording.frames;
        call.recording = recording;
        interruptVoice(call);
        showCall(call,"Listening");
    }, () => {
        if (call.device === monitor) callMicFailed(call, "Check your microphone and retry.");
        else stopVoiceMonitor(call);
    }).catch(() => {
        if (current()) stopVoiceMonitor(call);
    });
}
window.addEventListener("prefchange", () => {
    if (activeCall) {
        syncVoiceMonitor(activeCall);
        renderLiveTranscript(activeCall);
    }
});

function stopCallMic(call) {
    const device = call.device;
    call.device = null;
    if (device) {
        releaseMic(device);
    }
}

function nextCallStep(call) {
    if (!callMediaAllowed(call) || call.work || assistantPaused) {
        return;
    }
    if (call.queuedText !== null && callViewVisible(call)) {
        const message = call.queuedText;
        call.queuedText = null;
        sendCallText(call, message);
    } else if (call.muted) {
        showCall(call, "Muted", call.notice);
    } else if (call.recording?.full) {
        completeCallRecording(call, false);
    } else if (!call.device) {
        listenToCall(call);
    }
}

async function listenToCall(call) {
    const device = {};
    call.device = device;
    const current = () => callMediaAllowed(call) && call.device === device;
    const recording = call.recording ??= {
        chunks: [], frames: 0, voiced: 0, heardSpeech: false, lastVoice: 0, noise: 0.0025,
    };
    showCall(call, call.retries ? "Reconnecting" : "Connecting", call.mode === "dot" ? "Allow microphone access to start." : "Waiting for microphone access. You can end the call to cancel.");
    try {
        await openMicrophone(device, current, (samples) => callSamples(call, recording, samples),
            () => {
                if (!current()) return;
                stopCallMic(call);
                call.recording = null;
                showCall(call, "Reconnecting", "Microphone disconnected.");
                call.retries = 1;
                call.retryTimer = setTimeout(() => nextCallStep(call), 1200);
            });
        if (current()) {
            call.retries = 0;
            showCall(call, "Listening", call.notice || "");
            call.notice = "";
        }
    } catch (error) {
        if (current()) {
            callMicFailed(call, error.name === "NotAllowedError"
                ? "Allow microphone access in your browser settings, then retry."
                : error.name === "NotFoundError" || error.name === "DevicesNotFoundError"
                    ? "No microphone found. Connect an input device, then retry."
                    : "Check your input device, then retry.");
        }
    }
}

function callMicFailed(call, message) {
    stopCallMic(call);
    call.recording = null;
    showCall(call, "Microphone unavailable", message);
}

function callSamples(call, recording, samples) {
    if (!callMediaAllowed(call) || call.recording !== recording || !call.device || !samples.length) {
        return;
    }
    const limit = micConfig.maxSeconds * MIC_SAMPLE_RATE;
    const chunk = samples.subarray(0, limit - recording.frames);
    recording.chunks.push(chunk);
    recording.frames += chunk.length;
    if (!recording.heardSpeech && recording.frames > 20 * MIC_SAMPLE_RATE) {
        // Trim older silent pre-roll so an idle call keeps bounded memory indefinitely.
        const keepFrames = 2 * MIC_SAMPLE_RATE;
        while (recording.chunks.length > 1 && recording.frames - recording.chunks[0].length >= keepFrames) {
            const dropped = recording.chunks.shift();
            recording.frames -= dropped.length;
            recording.lastVoice = Math.max(0, recording.lastVoice - dropped.length);
        }
    }
    if (recording.frames >= limit) {
        recording.full = true;
        stopCallMic(call);
        nextCallStep(call);
        return;
    }

    let energy = 0;
    for (const sample of chunk) {
        energy += sample * sample;
    }
    const rms = Math.sqrt(energy / chunk.length);
    const loud = rms >= Math.max(0.008, recording.noise * 3);
    if (loud) {
        recording.voiced += chunk.length;
        recording.lastVoice = recording.frames;
        recording.heardSpeech ||= recording.voiced >= VOICE_ONSET;
    } else {
        recording.voiced = Math.max(0, recording.voiced - chunk.length / 2);
        recording.noise += 0.02 * (rms - recording.noise);
    }
    if (callViewVisible(call) && recording.frames % 512 < chunk.length) {
        callPanel.style.setProperty("--level", Math.min(1, rms * 10).toFixed(2));
    }
    if (recording.heardSpeech && recording.frames - recording.lastVoice >= pauseFrames()) {
        completeCallRecording(call, true);
    } else if (call.phase === "Listening" && callViewVisible(call)) {
        callManual.hidden = recording.frames < MANUAL_FALLBACK || recording.heardSpeech;
    }
}

function showCallTiming(timing) {
    if (!callViewVisible(activeCall)) return;
    callTiming.textContent = [
        ["End-of-speech wait", timing.silenceMs], [micConfig.test ? "Test transcription" : micConfig.cloud ? "OpenAI" : "Whisper", timing.whisperMs],
        ["Model first output", timing.modelFirstMs], ["Model complete", timing.modelCompleteMs],
        ["Browser playback start after detection", timing.playbackMs],
    ].filter(([, ms]) => ms != null).map(([label, ms]) => `${label} ${ms} ms`).join(" · ");
}

const SCRIPT_LANGUAGES = [
    [/[\u0b80-\u0bff]/u, "ta", "Tamil"],
    [/[\u0900-\u097f]/u, "hi", "Hindi"],
    [/[\u0c00-\u0c7f]/u, "te", "Telugu"],
    [/[\u0c80-\u0cff]/u, "kn", "Kannada"],
    [/[\u0d00-\u0d7f]/u, "ml", "Malayalam"],
    [/[\u0980-\u09ff]/u, "bn", "Bengali"],
    [/[\u0a80-\u0aff]/u, "gu", "Gujarati"],
    [/[\u0a00-\u0a7f]/u, "pa", "Punjabi"],
    [/[\u0600-\u06ff]/u, "ar", "Arabic"],
    [/[\u3040-\u30ff]/u, "ja", "Japanese"],
    [/[\uac00-\ud7af]/u, "ko", "Korean"],
    [/[\u4e00-\u9fff]/u, "zh", "Chinese"],
    [/[\u0400-\u04ff]/u, "ru", "Russian"],
];

function detectLanguageInfo(text) {
    for (const [pattern, code, label] of SCRIPT_LANGUAGES) {
        if (pattern.test(text)) {
            return { code, label };
        }
    }
    const lower = text.toLowerCase();
    if (/[¿¡ñ]/u.test(lower) || /\b(hola|gracias|cómo|estás|buenos|días|francia|español|bien)\b/u.test(lower)) {
        return { code: "es", label: "Spanish" };
    }
    if (/\b(bonjour|merci|comment|allez|vous|français|salut|très)\b/u.test(lower)) {
        return { code: "fr", label: "French" };
    }
    if (/\b(hallo|danke|guten|wie geht|deutsch)\b/u.test(lower)) {
        return { code: "de", label: "German" };
    }
    return { code: "en", label: "English" };
}

function voicePreference() {
    // One real browser voice per surface. Unknown/unavailable voices still use
    // the existing language-aware server/local fallback; no invented provider.
    const dotMode = activeCall ? activeCall.mode === "dot" : activeThreadId === "dot";
    return dotMode ? (window.prefs?.dotVoice ?? window.prefs?.voice) : window.prefs?.voice;
}

function callVoice(text) {
    const { code } = detectLanguageInfo(text);
    const preferred = voicePreference();
    const voices = speech?.getVoices().filter((voice) =>
        (voice.localService === true || voice.voiceURI === preferred) && voice.lang.toLowerCase().split("-")[0] === code) ?? [];
    return voices.find((voice) => voice.voiceURI === preferred)
        ?? voices.find((voice) => voice.lang === window.prefs?.speechLanguage)
        ?? voices.find((voice) => voice.default) ?? voices[0];
}

function firstCompleteSentence(text) {
    if (!Intl.Segmenter || !/[.!?।]\s/u.test(text) || /[<>`]|https?:|www\./i.test(text)) {
        return "";
    }
    const segments = new Intl.Segmenter(undefined, {granularity: "sentence"}).segment(text)[Symbol.iterator]();
    const first = segments.next().value?.segment.trim();
    const next = segments.next().value?.segment.trim();
    if (!next || !/^\p{L}/u.test(next) || first.length < 8 || !/[.!?।]$/u.test(first) ||
        /(?:^|\s)(?:\p{L}(?:\.\p{L})*|\d+|mr|mrs|ms|dr|prof|sr|jr|st|vs|etc|no|fig|inc|ltd)\.$/iu.test(first)) {
        return "";
    }
    return first;
}

function splitCallSentences(text) {
    const trimmed = (text || "").trim();
    if (!trimmed) {
        return [];
    }
    if (!Intl.Segmenter) {
        return [trimmed];
    }
    const parts = [];
    let current = "";
    for (const seg of new Intl.Segmenter(undefined, { granularity: "sentence" }).segment(trimmed)) {
        const piece = seg.segment.trim();
        if (!piece) {
            continue;
        }
        current = current ? `${current} ${piece}` : piece;
        if (current.length >= 28 && /[.!?।]$/u.test(current)) {
            parts.push(current);
            current = "";
        }
    }
    if (current) {
        parts.push(current);
    }
    return parts.length ? parts : [trimmed];
}

async function fetchServerTtsBlob(text, signal) {
    const response = await workspaceFetch("/api/tts", {
        method: "POST",
        headers: { ...window.providerHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
        signal,
    });
    if (!response.ok) {
        const err = await response.json().catch(() => ({}));
        const error = new Error(err.error || "TTS unavailable.");
        error.status = response.status;
        throw error;
    }
    return await response.blob();
}

async function playTtsBlob(blob, signal, onStart) {
    if (signal.aborted || !blob) {
        return "";
    }
    const url = URL.createObjectURL(blob);
    const audio = activeCall?.player || new Audio();
    audio.src = url;
    activeSpeechAudio = audio;
    return await new Promise((resolve) => {
        let settled = false;
        const done = (notice = "") => {
            if (settled) {
                return;
            }
            settled = true;
            signal.removeEventListener("abort", onAbort);
            if (activeSpeechAudio === audio) {
                activeSpeechAudio = null;
            }
            audio.onplaying = audio.onended = audio.onerror = null;
            URL.revokeObjectURL(url);
            resolve(notice);
        };
        const onAbort = () => {
            try {
                audio.pause();
            } catch {
                // Ignore pause errors on abort.
            }
            done("");
        };
        signal.addEventListener("abort", onAbort, { once: true });
        audio.onplaying = () => onStart();
        audio.onended = () => done("");
        audio.onerror = () => done("Audio playback failed.");
        const output = window.prefs?.speaker;
        const routed = output && audio.setSinkId ? audio.setSinkId(output).catch(() => audio.setSinkId("")) : Promise.resolve();
        routed.then(() => {
            if (!signal.aborted && !settled) return audio.play();
        }).catch(() => done("Check your audio output and allow sound playback."));
    });
}

async function speakViaServerTts(text, signal, onStart, prefetchedPromise = null) {
    const blob = prefetchedPromise ? await prefetchedPromise : await fetchServerTtsBlob(text, signal);
    if (!blob) throw new Error("Audio unavailable.");
    return await playTtsBlob(blob, signal, onStart);
}

function spokenText(text) {
    return text.replace(/\[([^\]]+)\]\(https?:\/\/[^)]+\)/gi, "$1")
        .replace(/https?:\/\/\S+|\[\d+\]|[*#`]+/gi, "").trim();
}

async function speakCallSentence(text, voice, signal, onStart, prefetchedPromise = null) {
    text = spokenText(text);
    if (!text) return "";
    if (signal.aborted) {
        return "";
    }
    try {
        const preferred = voicePreference();
        if (window.personalProvider?.speech || !voice || !preferred || voice.voiceURI !== preferred) {
            const notice = await speakViaServerTts(text, signal, onStart, prefetchedPromise);
            if (!notice || !voice || signal.aborted) return notice;
        }
    } catch (error) {
        if (signal.aborted) {
            return "";
        }
        if (error?.status === 422 && !voice) {
            return error.message;
        }
    }
    if (!voice || typeof window.SpeechSynthesisUtterance !== "function") {
        const { label } = detectLanguageInfo(text);
        return `No local ${label} voice is available.`;
    }
    return new Promise((resolve) => {
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.voice = voice;
        utterance.lang = voice.lang;
        const error = "The local voice could not finish this reply.";
        const timeout = () => {
            finish(error);
            speech.cancel();
        };
        let timer = setTimeout(timeout, 5_000);
        function finish(notice = "") {
            clearTimeout(timer);
            signal.removeEventListener("abort", cancel);
            utterance.onstart = utterance.onend = utterance.onerror = null;
            resolve(notice);
        }
        function cancel() {
            finish();
            speech.cancel();
        }
        signal.addEventListener("abort", cancel, {once: true});
        utterance.onstart = () => {
            clearTimeout(timer);
            timer = setTimeout(timeout, 60_000);
            onStart();
        };
        utterance.onend = () => finish();
        utterance.onerror = () => finish(error);
        try {
            if (speech.paused) {
                speech.resume();
            }
            speech.speak(utterance);
        } catch {
            finish(error);
        }
    });
}

async function completeCallRecording(call, automatic = false) {
    const recording = call.recording;
    if (!callMediaAllowed(call) || call.work || !recording?.frames) {
        return;
    }
    const detectedAt = performance.now();
    const timing = {
        silenceMs: automatic ? Math.round((recording.frames - recording.lastVoice) * 1000 / MIC_SAMPLE_RATE) : null,
    };
    showCallTiming(timing);
    stopCallMic(call);
    call.recording = null;
    const work = { abort: new AbortController() };
    call.work = work;
    const current = () => callMediaAllowed(call) && call.work === work;
    showCall(call, "Transcribing");
    try {
        const result = await transcribeRecording(recording, work.abort.signal);
        if (!current()) {
            return;
        }
        timing.whisperMs = Math.round(performance.now() - detectedAt);
        showCallTiming(timing);
        const transcript = result.outcome === "transcript" ? result.text.trim() : "";
        if (!transcript || transcript.length > input.maxLength) {
            call.notice = transcript ? "The transcript was too long. Try a shorter turn." : "No words were recognized.";
            return;
        }
        recordSpeech(call, "user", transcript);
        showCall(call, "Thinking");
        const voice = {session: call.id, turn: crypto.randomUUID()};
        call.pendingSpeech = {turn:voice.turn, user:transcript, started:new Date().toISOString()};
        const speak = (text, localVoice) => speakCallSentence(text, localVoice, work.abort.signal, () => {
            if (current()) {
                if (call.pendingSpeech && !call.pendingSpeech.assistant) {
                    call.pendingSpeech.assistant = text;
                    renderLiveTranscript(call);
                }
                timing.playbackMs ??= Math.round(performance.now() - detectedAt);
                showCallTiming(timing);
                showCall(call, "Speaking");
            }
        });
        let generating = true;
        let sources = [];
        let prefix = "";
        let first = "";
        let earlyPlayback;
        const reply = await sendVoiceReply(transcript, voice, work.abort.signal, current, (event) => {
            if (!current()) return;
            if (Number.isFinite(event.modelFirstMs) || Number.isFinite(event.modelCompleteMs)) {
                timing.modelFirstMs = event.modelFirstMs ?? timing.modelFirstMs;
                timing.modelCompleteMs = event.modelCompleteMs ?? timing.modelCompleteMs;
                showCallTiming(timing);
            }
            if (event.viewing && current()) showCall(call,"Looking…");
            if (event.searching && current()) showCall(call,"Searching");
            if (event.sources) sources = event.sources;
            if (event.fragment && current()) {
                call.preview = ((call.preview || "") + event.fragment).slice(-5000);
                renderLiveTranscript(call);
            }
            if (current() && !earlyPlayback && event.fragment && prefix.length < 2_048) {
                prefix += event.fragment;
                const sentence = firstCompleteSentence(prefix);
                const localVoice = sentence && (callVoice(sentence));
                if (sentence) {
                    first = sentence;
                    earlyPlayback = speak(first, localVoice).then((notice) => {
                        if (generating && current()) {
                            showCall(call, "Thinking");
                        }
                        return notice;
                    });
                }
            }
        });
        generating = false;
        if (!current() || !reply) {
            return;
        }
        call.pendingSpeech = null;
        call.preview = "";
        recordSpeech(call, "assistant", reply, sources);
        call.completedVoiceTurns.push(voice.turn);
        let notice = await earlyPlayback;
        if (!current()) {
            return;
        }
        if (!notice) {
            const remaining = reply.startsWith(first) ? reply.slice(first.length).trim() : (first ? "" : reply);
            if (remaining) {
                const chunks = splitCallSentences(spokenText(remaining)).filter(Boolean);
                const prefetch = window.personalProvider?.speech || !window.prefs?.voice;
                let nextBlobPromise = prefetch && chunks.length > 1 ? fetchServerTtsBlob(chunks[0], work.abort.signal).catch(() => null) : null;
                for (let i = 0; i < chunks.length && current(); i++) {
                    const currentPromise = nextBlobPromise;
                    nextBlobPromise = prefetch && i + 1 < chunks.length ? fetchServerTtsBlob(chunks[i + 1], work.abort.signal).catch(() => null) : null;
                    notice = await speakCallSentence(chunks[i], callVoice(chunks[i]), work.abort.signal, () => {
                        if (current()) {
                            timing.playbackMs ??= Math.round(performance.now() - detectedAt);
                            showCallTiming(timing);
                            showCall(call, "Speaking");
                        }
                    }, currentPromise);
                    if (notice) {
                        break;
                    }
                }
            }
        }
        if (current()) {
            call.notice = notice ? `${notice} ${reply}` : "";
        }
    } catch (error) {
        if (current()) {
            call.notice = error.message;
        }
    } finally {
        if (current()) {
            work.abort.abort();
            call.preview = "";
            call.work = null;
            stopVoiceMonitor(call);
            nextCallStep(call);
        }
    }
}

function submitCallText(call, turn) {
    if (call.queuedText !== null) {
        showTurnStatus("One message is already queued. Your draft is still here.");
        return false;
    }
    call.queuedText = turn;
    nextCallStep(call);
    return true;
}

async function sendCallText(call, turn) {
    const work = {};
    call.work = work;
    stopCallMic(call);
    if (call.recording) {
        // Resume a partial recording without treating the model's wait as silence.
        call.recording.heardSpeech = false;
        call.recording.voiced = 0;
        call.recording.lastVoice = call.recording.frames;
    }
    showCall(call, "Thinking", "The typed reply will appear in chat.");
    try {
        if (await sendChatMessage(turn) && activeCall === call) {
            call.typedTurns++;
        }
    } finally {
        if (activeCall === call) {
            call.work = null;
            nextCallStep(call);
        }
    }
}

async function saveEndedCall(call, duration) {
    if (!callOwnerCurrent(call)) return;
    const generation = call.generation;
    const completedVoiceTurns = call.completedVoiceTurns.length <= 1000 ? call.completedVoiceTurns : [];
    try {
        const data = await request("/api/call-end", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            keepalive: true,
            body: JSON.stringify({
                session: call.id, generation, duration, voice: call.completedVoiceTurns.length, typed: call.typedTurns,
                completedVoiceTurns, threadId: call.threadId, interrupted:call.pendingSpeech,
            }),
        });
        if (callOwnerCurrent(call) && call.threadId === activeThreadId) {
            setCallCards(data.calls);
            if (transcriptOpen && transcriptSession === call.id && !activeCall) {
                await openCallTranscript(call.id);
            }
        }
    } catch {
        if (callOwnerCurrent(call) && !chatSurface.hidden && call.threadId === activeThreadId) {
            showTurnStatus("The call ended, but its duration could not be saved.", true);
        }
    }
}

// Files in unsent call turns remain in this page only, never in browser storage.
const displacedCallDrafts = new Map();
const callDraftKey = thread => JSON.stringify([window.account?.storageKey || "", thread]);
function restoreQueuedCallDraft(turn) {
    restoreChatDraft(turn);
    input.dispatchEvent(new Event("input",{bubbles:true}));
}

function endCall(restoreFocus = true, record = true) {
    const call = activeCall;
    if (!call) {
        return;
    }
    call.phase = "Ending";
    window.stopCallVideo?.();
    stopVoiceMonitor(call);
    caption.textContent = "";
    activeCall = null;
    interruptButton.hidden = true;
    clearTimeout(call.retryTimer);
    syncThinking();
    clearInterval(call.timer);
    handleCallText = null;
    syncDictationUI();
    call.work?.abort?.abort();
    stopCallMic(call);
    call.recording = null;
    stopReading();
    call.player?.pause();
    call.player?.removeAttribute("src");
    callPanel.style.removeProperty("left");
    callPanel.style.removeProperty("top");
    call.phase = "Ended";
    callPanel.dataset.phase = "Ended";
    callStatus.textContent = "";
    callDetail.textContent = "";
    syncCallSurface();
    document.querySelectorAll("[data-audio]").forEach((button) => setAudioHint(button, false));
    callOpen.setAttribute("aria-label", "Start a call");
    callOpen.title = "Start a call";
    if (restoreFocus) {
        if (call.mode === "voice") {
            // Let the composer reveal Voice after syncVoiceButton's observer.
            window.syncVoiceButton?.();
            const control = document.querySelector("#voice-shortcut");
            if (control && !control.hidden && control.offsetWidth) control.focus();
            else if (!input.disabled) input.focus();
        } else callOpen.focus();
    }
    const preserveDraft = record && callOwnerCurrent(call);
    if (!preserveDraft) displacedCallDrafts.clear();
    if (preserveDraft) {
        void saveEndedCall(call, Math.floor((performance.now() - call.startedAt) / 1000));
    }
    if (call.queuedText !== null) {
        pendingTextTurns.delete(call.queuedText.id);
        if (preserveDraft) {
            if (activeThreadId === call.threadId) restoreQueuedCallDraft(call.queuedText);
            else displacedCallDrafts.set(callDraftKey(call.threadId), call.queuedText);
        }
        call.queuedText = null;
        showHistory(visibleMessages);
    }
}

let pendingCallSetup = null;
function clearCallSetup(attempt) {
    if (pendingCallSetup !== attempt) return;
    pendingCallSetup = null;
    callOpen.removeAttribute("aria-busy");
    callOpen.setAttribute("aria-label", "Start a call");
    callOpen.title = "Start a call";
}
window.addEventListener("threadchange", () => {
    if (pendingCallSetup) clearCallSetup(pendingCallSetup);
});
callOpen.addEventListener("click", async () => {
    if (pendingCallSetup) {
        clearCallSetup(pendingCallSetup);
        showTurnStatus("Call setup cancelled.");
        return;
    }
    if (activeCall && !callViewVisible(activeCall)) {
        if (!chatSurface.hidden) showTurnStatus("Finish the other voice session before starting another.");
        return;
    }
    window.closeSkydive?.();
    if (!activeCall) {
        if (assistantPaused) {
            showTurnStatus("The assistant is paused. Choose Resume in Assistant actions.", true);
            return;
        }
        if (!micSupported) {
            showTurnStatus("Open the HTTPS site in a browser with microphone support.", true);
            return;
        }
        const startEpoch = threadEpoch, startThread = activeThreadId;
        const sameStart = () => !workspaceSessionBlocked && (startThread !== "dot" || !document.hidden) && startEpoch === threadEpoch && startThread === activeThreadId && !chatSurface.hidden;
        if (!micConfig?.ready) {
            const attempt = pendingCallSetup = {};
            callOpen.setAttribute("aria-busy", "true");
            callOpen.setAttribute("aria-label", "Cancel call setup");
            callOpen.title = "Cancel call setup";
            showTurnStatus("Checking microphone…");
            try { await setupMic(); } finally {
                if (pendingCallSetup !== attempt) return;
                clearCallSetup(attempt);
            }
        }
        if (!sameStart() || assistantPaused) return;
        if (!micConfig?.ready) {
            showTurnStatus(micDiagnostic.textContent, true);
            return;
        }
        if (activeCall || input.disabled || input.readOnly || capture) {
            showTurnStatus("Call requires a ready microphone and chat. Finish any active recording or message first.", true);
            return;
        }
        if (!allowTranscription()) return;
        if (activeThreadId === "__temp__") {
            showTurnStatus("Calls save a transcript. Leave temporary chat to start a call.", true);
            return;
        }
        // Explicit for each new TOD call, never stored or enabled silently.
        const background = startThread === "dot" && window.confirm(
            "Keep this TOD call listening and speaking when you switch chats or browser tabs? " +
            "Transcripts and replies belong only to TOD. Open TOD from the sidebar to mute or end. " +
            "In this tab, Alt+Shift+M mutes and Alt+Shift+E ends. " +
            "OK allows background audio for this call. Cancel keeps audio in TOD only."
        );
        if (!sameStart()) return;
        // Unlock one reusable output element during the tap, before any network wait.
        const player = new Audio();
        const silence = encodeWav({frames: 800, chunks: [new Float32Array(800)]});
        const silentURL = URL.createObjectURL(new Blob([silence], {type:"audio/wav"}));
        player.src = silentURL;
        player.play().catch(() => {}).finally(() => URL.revokeObjectURL(silentURL));
        if (activeThreadId === "__draft__") {
            if (callOpen.dataset.connecting) return;
            callOpen.dataset.connecting = "true";
            try {
                const {created, conversations} = await prefPost("/api/conversations", {
                    action:"create", title:"Voice chat", space:window.draftProject || "General", projectId:window.draftProjectId || undefined,
                });
                if (!sameStart() || activeCall) return;
                // Resolve the same title in the header and sidebar on the first render.
                threadListData = conversations;
                const expectedEpoch = threadEpoch + 1;
                await switchThread(created.id);
                if (threadEpoch !== expectedEpoch || activeCall || activeThreadId !== created.id || input.disabled) return;
            } catch (error) {
                showTurnStatus(error.message,true);
                return;
            } finally {
                delete callOpen.dataset.connecting;
            }
        }
        stopReading();
        showTurnStatus("");
        const call = {
            player, background, owner:window.account?.storageKey, context:window.account?.sessionContext,
            generation:assistantGeneration, muted: false, minimized: false, queuedText: null, notice: "", startedAt: performance.now(),
            id: crypto.randomUUID(), threadId: activeThreadId, mode: activeThreadId === "dot" ? "dot" : "voice",
            lines: [], typedTurns: 0, completedVoiceTurns: [],
        };
        activeCall = call;
        handleCallText = (turn) => submitCallText(call, turn);
        syncDictationUI();
        if (call.mode !== "dot") profileOpen = false;
        syncCallSurface();
        callOpen.setAttribute("aria-label", "Active call");
        callOpen.title = "Active call";
        updateCallTime(call);
        call.timer = setInterval(() => updateCallTime(call), 250);
        nextCallStep(call);
    }
    if (activeCall?.minimized) {
        activeCall.minimized = false;
        syncCallSurface();
    }
    if (activeCall) document.querySelector("#call-title").focus();
});

const compactProfile = document.querySelector("#mobile-profile");
const profileDetails = document.querySelector("#profile-details");
compactProfile.addEventListener("close", () => {
    callPanel.querySelector(".call-panel-content").append(profileDetails);
    syncCallSurface();
});
compactProfile.addEventListener("click", event => {
    if (event.target === compactProfile || event.target.closest("#profile-details button:not([data-profile-tab])")) {
        compactProfile.close();
    }
});
function toggleProfile() {
    if (!todViewVisible()) return;
    if (mobileCall.matches || transcriptOpen) {
        compactProfile.querySelector(".assistant-dialog-actions").before(profileDetails);
        profileDetails.hidden = false;
        compactProfile.showModal();
        syncProfileToggle();
        return;
    }
    if (browserOpen) {
        closeBrowserPane();
        transcriptOpen = false;
        profileOpen = true;
    } else {
        profileOpen = !profileOpen;
    }
    syncCallSurface();
    // The same header Summary button opens and closes the desktop rail.
    // Move focus from the now-hidden center identity to that reachable toggle.
    if (profileOpen) document.querySelector("#profile-open").focus();
}
document.querySelector("#side-rail").addEventListener("keydown", event => {
    if (event.key === "Escape" && !event.defaultPrevented && profileOpen && !mobileCall.matches &&
        (dockedProfile.contains(event.target) || (!activeCall && callPanel.contains(event.target)))) {
        event.preventDefault();
        profileOpen = false;
        syncCallSurface();
        document.querySelector("#profile-open").focus();
    }
});

// A mobile Dot conversation has a quick path to a separate normal chat.
const dotNewChat = document.createElement("button");
dotNewChat.id = "dot-new-chat";
dotNewChat.className = "icon-btn";
dotNewChat.type = "button";
dotNewChat.setAttribute("aria-label", "New chat");
dotNewChat.title = "New chat";
dotNewChat.innerHTML = '<svg class="ui-icon" aria-hidden="true"><use href="#icon-newchat"/></svg>';
document.querySelector("#sidebar-toggle").after(dotNewChat);
dotNewChat.onclick = () => document.querySelector("#new-chat-btn").click();

document.querySelector("#profile-open").addEventListener("click", toggleProfile);
document.querySelector("#profile-identity").addEventListener("click", () => {
    toggleProfile();
    if (!compactProfile.open && profileOpen) document.querySelector("#profile-open").focus();
});
document.querySelector("#call-minimize").addEventListener("click", minimizeCall);
document.querySelector("#voice-open-chat").addEventListener("click", () => {
    if (activeCall?.mode !== "voice" || !mobileCall.matches) return;
    minimizeCall();
    if (!input.disabled && !input.readOnly) input.focus({preventScroll:true});
});
callRestore.addEventListener("click", () => {
    if (!activeCall) return;
    activeCall.minimized = false;
    syncCallSurface();
    document.querySelector("#call-title").focus();
});
document.querySelector("#call-end").addEventListener("click", () => endCall());
document.querySelector("#bar-end").addEventListener("click", () => endCall());
mobileCall.addEventListener("change", () => {
    if (!mobileCall.matches && compactProfile.open && activeCall && !transcriptOpen) {
        profileOpen = true;
        compactProfile.close();
    }
    if (mobileCall.matches && profileOpen) profileOpen = false;
    syncCallSurface();
});
const grip = callPanel.querySelector(".call-identity");
function moveCard(x, y) {
    if (!activeCall || activeCall.minimized || mobileCall.matches || callPanel.hidden) return;
    const rect = callPanel.getBoundingClientRect();
    const bound = (v, max) => Math.max(8, Math.min(v, max - 8)) + "px";
    callPanel.style.left = bound(x, innerWidth - rect.width);
    callPanel.style.top = bound(y, innerHeight - rect.height);
}
// Arrow-key movement on the focused card title offers the same spatial
// adjustment without requiring a mouse. Home returns it to its default anchor.
const callTitle = document.querySelector("#call-title");
callTitle.addEventListener("keydown", event => {
    if (!activeCall || activeCall.minimized || mobileCall.matches) return;
    if (event.key === "Home") {
        callPanel.style.removeProperty("left");
        callPanel.style.removeProperty("top");
        event.preventDefault();
        return;
    }
    const vector = {ArrowLeft: [-1,0], ArrowRight: [1,0], ArrowUp: [0,-1], ArrowDown: [0,1]}[event.key];
    if (!vector) return;
    const rect = callPanel.getBoundingClientRect();
    const step = event.shiftKey ? 64 : 16;
    moveCard(rect.left + vector[0] * step, rect.top + vector[1] * step);
    event.preventDefault();
});
grip.addEventListener("pointerdown", event => {
    if (!activeCall || mobileCall.matches || event.target.closest("button") || event.button !== 0) return;
    const rect = callPanel.getBoundingClientRect();
    const dx = event.clientX - rect.left, dy = event.clientY - rect.top;
    grip.setPointerCapture(event.pointerId);
    grip.onpointermove = e => {
        if (activeCall && e.pointerId === event.pointerId) moveCard(e.clientX - dx, e.clientY - dy);
    };
    grip.onlostpointercapture = () => { grip.onpointermove = null; };
});
function clampMovedCard() {
    if (!callPanel.style.left || callPanel.hidden) return;
    const rect = callPanel.getBoundingClientRect();
    moveCard(rect.left, rect.top);
}
new ResizeObserver(clampMovedCard).observe(callPanel);
window.addEventListener("resize", () => {
    if (!activeCall) return;
    if (mobileCall.matches) {
        callPanel.style.removeProperty("left");
        callPanel.style.removeProperty("top");
    } else clampMovedCard();
});
function toggleCallMute() {
    const call = activeCall;
    if (!call) return;
    call.muted = !call.muted;
    syncCallBadge();
    syncVoiceMonitor(call);
    if (call.muted) {
        stopCallMic(call);
        call.recording = null;
    }
    if (call.work) {
        syncMute(call);
    } else {
        nextCallStep(call);
    }
}
callMute.addEventListener("click", toggleCallMute);
barMute.addEventListener("click", toggleCallMute);
callManual.addEventListener("click", () => completeCallRecording(activeCall));
callRetry.addEventListener("click", () => {
    if (activeCall) {
        activeCall.retries = 1;
        nextCallStep(activeCall);
    }
});
function closeCallViewPanels() {
    profileOpen = false;
    if (browserOpen) window.clearBrowserView?.();
    browserOpen = false;
    transcriptOpen = false;
    transcriptSession = null;
    transcriptMessagesEl.replaceChildren();
    downloadTranscript.hidden = true;
    if (compactProfile.open) compactProfile.close();
    document.body.classList.remove("rail-expanded");
    setCallOptionsExpanded(false);
    document.querySelector("#assistant-menu").open = false;
}
function suspendTODCall(call) {
    if (call.suspended) return;
    call.suspended = true;
    window.stopCallVideo?.();
    clearTimeout(call.retryTimer);
    stopVoiceMonitor(call);
    stopCallMic(call);
    call.recording = null;
    if (call.work?.abort) interruptVoice(call);
    call.player?.pause();
    call.phase = "Suspended";
    call.notice = ""; // Do not carry an old status into the restored call.
    handleCallText = null;
    syncThinking();
    syncDictationUI();
}
function syncCallContext() {
    // A same-thread excursion through a non-chat view invalidates an
    // unconfirmed microphone setup, just like changing conversations.
    if ((chatSurface.hidden || document.hidden) && pendingCallSetup) clearCallSetup(pendingCallSetup);
    const call = activeCall;
    if (!todViewVisible() && (profileOpen || browserOpen || compactProfile.open)) closeCallViewPanels();
    if (chatSurface.hidden && transcriptOpen) closeCallViewPanels();
    if (call && !callOwnerCurrent(call)) {
        endCall(false, false);
        return;
    }
    if (call && (!callViewVisible(call) || (call.mode === "dot" && document.hidden))) {
        closeCallViewPanels();
        if (call.mode !== "dot" || !call.connected) {
            endCall(false);
        } else if (backgroundTOD(call)) {
            // Screen/camera sharing is always foreground-only. Another view's
            // composer is independent; keep only the explicitly allowed audio.
            window.stopCallVideo?.();
            if (!callViewVisible(call)) handleCallText = null;
            syncDictationUI();
        } else {
            suspendTODCall(call);
        }
    } else if (call) {
        if (call.suspended) {
            call.suspended = false;
            if (capture) cancelMic("", false);
        }
        handleCallText = turn => submitCallText(call, turn);
        syncDictationUI();
        if (call.phase && call.phase !== "Suspended") showCall(call,call.phase,call.phaseDetail);
        nextCallStep(call);
    }
    syncThinking();
    syncCallSurface();
}
document.addEventListener("visibilitychange", syncCallContext);
document.addEventListener("keydown", event => {
    if (!backgroundTOD(activeCall) || !event.altKey || !event.shiftKey ||
        event.ctrlKey || event.metaKey || event.repeat || event.isComposing) return;
    if (event.code === "KeyE") { event.preventDefault(); endCall(callViewVisible(activeCall)); }
    if (event.code === "KeyM") {
        event.preventDefault();
        if (!activeCall.muted) toggleCallMute(); // Never turn capture back on from an unrelated page.
    }
});
window.addEventListener("threadchange", () => {
    const call = activeCall;
    if (call && call.threadId !== activeThreadId && call.mode === "dot" && call.queuedText) {
        displacedCallDrafts.set(callDraftKey(call.threadId), call.queuedText);
        call.queuedText = null;
    }
    if (transcriptOpen) closeCallViewPanels();
    syncCallContext();
    const key = callDraftKey(activeThreadId), displaced = displacedCallDrafts.get(key);
    if (displaced) {
        displacedCallDrafts.delete(key);
        restoreQueuedCallDraft(displaced);
    }
    if (activeCall?.queuedText && !pendingTextTurns.has(activeCall.queuedText.id)) {
        activeCall.queuedText = null;
    }
});
// Full-page views can change without threadchange. Observe the actual chat
// container instead of guessing every current/future workspace destination.
new MutationObserver(syncCallContext).observe(chatSurface,{attributes:true,attributeFilter:["hidden"]});
callPanel.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && mobileCall.matches && activeCall) {
        event.preventDefault();
        minimizeCall();
    }
});
window.addEventListener("pagehide", () => { endCall(false); displacedCallDrafts.clear(); });

function audioGuidance() {
    const platform = navigator.userAgentData?.platform || navigator.platform;
    if (/Windows|Win32/i.test(platform)) {
        return "Choose your speaker or Bluetooth device in Windows Settings → System → Sound → Output.";
    }
    if (/iPhone|iPad/i.test(platform) || (platform === "MacIntel" && navigator.maxTouchPoints > 1)) {
        return "Choose your speaker or Bluetooth device in the audio controls in Control Center.";
    }
    if (/Android/i.test(platform) || /Android/i.test(navigator.userAgent)) {
        return "Choose your Bluetooth device in Android Settings → Connected devices, or use the system media output controls.";
    }
    if (/Mac/i.test(platform)) {
        return "Choose your device in System Settings → Sound → Output.";
    }
    return "Choose your speaker or Bluetooth device in your system sound settings.";
}

function setAudioHint(button, visible) {
    const hint = document.getElementById(button.dataset.audio);
    if (visible) {
        hint.textContent = audioGuidance();
    }
    hint.hidden = !visible;
    button.setAttribute("aria-expanded", String(visible));
}

document.querySelectorAll("[data-audio]").forEach((button) => {
    button.addEventListener("click", () => setAudioHint(button, button.getAttribute("aria-expanded") === "false"));
});

const themeChoices = document.querySelectorAll("[data-theme-choice]");
const themeKey = "local-assistant-theme:" + (window.account?.storageKey || window.account?.email || "local");

function applyTheme(choice, {persistAccount=true}={}) {
    if(window.chatTPGAppearance)window.chatTPGAppearance.paint(choice);
    else {
        document.documentElement.dataset.theme = choice;
        const themeColor=document.querySelector('meta[name="theme-color"]');
        if(themeColor)themeColor.content=choice==="black"?"#000000":choice==="dark"?"#12151a":"#ffffff";
    }
    for (const button of themeChoices) {
        button.setAttribute("aria-pressed", String(button.dataset.themeChoice === choice));
    }
    if(persistAccount)try {
        localStorage.setItem(themeKey, choice);
    } catch {
        // The current page still uses the theme if storage is unavailable.
    }
}

let savedAccountTheme;
try {savedAccountTheme=localStorage.getItem(themeKey);} catch {}
const validTheme = value => ["light", "dark", "black", "system"].includes(value);
// Migrate only this authenticated workspace's existing local, non-default
// appearance scalar, if no explicit same-browser choice already exists.
// Never enumerate other accounts' storage or silently change server prefs.
if(window.chatTPGAppearance&&!window.chatTPGAppearance.get()&&
   ["dark","black","system"].includes(savedAccountTheme)) window.chatTPGAppearance.choose(savedAccountTheme);
const sharedTheme=window.chatTPGAppearance?.get();
let savedTheme=validTheme(sharedTheme)?sharedTheme:savedAccountTheme;
applyTheme(validTheme(savedTheme)?savedTheme:"light", {persistAccount:!validTheme(sharedTheme)});

for (const button of themeChoices) {
    button.addEventListener("click", () => { const theme=button.dataset.themeChoice; if(window.prefsReady) void savePreferences({theme,background:"",foreground:""}).catch(()=>{}); else {window.chatTPGAppearance?.choose(theme);applyTheme(theme);} });
}
