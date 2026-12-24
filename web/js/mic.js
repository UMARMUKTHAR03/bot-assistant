"use strict";

const mic = document.querySelector("#mic");
const micDiagnostic = document.querySelector("#mic-diagnostic");
const micStatus = document.querySelector("#mic-status");
const dictationBar = document.querySelector("#dictation-bar");
const dictationWave = document.querySelector("#dictation-wave");
const dictationPreviewState = document.querySelector("#dictation-preview-state");
const dictationCancel = document.querySelector("#dictation-cancel");
const dictationConfirm = document.querySelector("#dictation-confirm");
const MIC_SAMPLE_RATE = 16_000;
const CHUNK_SOFT_FRAMES = 18 * MIC_SAMPLE_RATE;
const CHUNK_HARD_FRAMES = 25 * MIC_SAMPLE_RATE;
const SILENCE_FLUSH_FRAMES = Math.round(0.4 * MIC_SAMPLE_RATE);
const LIVE_PHRASE_FRAMES = Math.round(1.25 * MIC_SAMPLE_RATE);
const LIVE_SILENCE_FRAMES = Math.round(0.65 * MIC_SAMPLE_RATE);
const PREVIEW_WINDOW_FRAMES = Math.round(6.5 * MIC_SAMPLE_RATE);
const PREVIEW_INTERVAL_MS = 1600;
const MIN_DICTATION_PEAK = 64 / 32768;
const WAVE_BARS = 48;
const AudioContextClass = window.AudioContext || window.webkitAudioContext;
const micSupported = Boolean(navigator.mediaDevices?.getUserMedia && AudioContextClass && window.AudioWorkletNode);
let micConfig;
let capture = null;
let cloudApproved = false;
// Personal cloud providers do not expose a preview endpoint. Do not show a
// toggle that promises live text or dispatch additional paid requests.
const normalChatDictation = () => activeThreadId !== "dot" && !document.querySelector(".chat")?.hidden;
const sharedDictationAvailable = () => Boolean(micConfig?.sharedFreeDictation && normalChatDictation() && !micConfig.cloud);
const liveDictationAvailable = () => Boolean(capture?.sharedFree || (micConfig?.ready && !micConfig.cloud));
function dictationProviderHeaders(session) {
    return {...voiceHeaders(), "X-Speech-Language": session.language,
        ...(session.sharedFree ? {"X-Workspace-Dictation":"groq-free-v1"} : {})};
}
function consentSharedDictation() {
    return window.confirm("Use shared free Groq dictation for this recording? Audio is sent to Groq, including short rolling live drafts when enabled. Recording stops and transcribes at 60 seconds; you can also stop earlier, edit or cancel. Shared free limits apply. Cancel uses server-local Whisper only if available.");
}
const callOwnsMicrophone = () => Boolean(handleCallText || (typeof activeCall !== "undefined" && activeCall && !activeCall.suspended));
const voiceClips = [];

function voiceHeaders() {
    return {
        ...window.providerHeaders(),
        "Content-Type": "audio/wav",
        "X-Speech-Language": (window.prefs?.speechLanguage || "").split("-")[0],
    };
}

function allowTranscription() {
    if (!micConfig?.cloud || cloudApproved) return true;
    cloudApproved = window.confirm("Send your voice audio to OpenAI for transcription while using this tab?");
    return cloudApproved;
}

function rememberClip(wav, session) {
    if (activeThreadId === "__temp__") return null;
    const clip = { wav, at: new Date(), text: "", sharedFree:session.sharedFree, language:session.language };
    voiceClips.unshift(clip);
    voiceClips.length = Math.min(voiceClips.length, 5);
    return clip;
}

// Short-lived clips never enter browser storage. Retry and playback are
// available only in the current tab and never submit the resulting text.
window.showVoiceHistory = function() {
    const dialog = document.createElement("dialog");
    dialog.id = "voice-history";
    dialog.className = "settings-dialog";
    dialog.setAttribute("aria-label", "Recording history");
    const cleanup = new AbortController();
    const urls = [];
    function button(parent, label, fn) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = label;
        b.addEventListener("click", fn);
        parent.append(b);
        return b;
    }
    button(dialog, "Close", () => dialog.close());
    const title = document.createElement("h2");
    title.textContent = "Recording history";
    dialog.append(title);
    const note = document.createElement("p");
    note.textContent = voiceClips.length ? "Last five dictation clips from this tab. Reloading clears them." : "No recent dictation clips.";
    dialog.append(note);
    for (const clip of voiceClips) {
        const row = document.createElement("article");
        const audio = document.createElement("audio");
        audio.controls = true;
        audio.src = URL.createObjectURL(new Blob([clip.wav], {type:"audio/wav"}));
        urls.push(audio.src);
        const detail = document.createElement("p");
        detail.textContent = clip.text || "No transcript yet.";
        row.append(clip.at.toLocaleTimeString(), audio, detail);
        const retry = button(row, "Retry transcription", async () => {
            if (clip.sharedFree) {
                if (!sharedDictationAvailable()) {detail.textContent="Shared free dictation is not available in this view.";return;}
                if (!consentSharedDictation()) return;
            } else if (!allowTranscription()) return;
            retry.disabled = true;
            detail.textContent = "Transcribing…";
            try {
                const data = await request("/api/transcribe", { method:"POST", headers:dictationProviderHeaders(clip),
                    body:clip.wav, signal:cleanup.signal });
                clip.text = data.text || "";
                detail.textContent = clip.text || "No speech detected.";
            } catch (error) {
                detail.textContent = error.message;
            } finally {
                retry.disabled = false;
            }
        });
        button(row, "Delete", () => {
            audio.pause();
            URL.revokeObjectURL(audio.src);
            voiceClips.splice(voiceClips.indexOf(clip),1);
            row.remove();
            if (!voiceClips.length) dialog.close();
        });
        dialog.append(row);
    }
    dialog.addEventListener("close", () => {
        cleanup.abort();
        dialog.querySelectorAll("audio").forEach(a => a.pause());
        urls.forEach(url => URL.revokeObjectURL(url));
        dialog.remove();
    }, {once:true});
    document.body.append(dialog);
    dialog.showModal();
};

function showMicError(message = "") {
    micStatus.textContent = message;
    micStatus.classList.toggle("error", Boolean(message));
}
function showMicNotice(message = "") {
    micStatus.textContent = message;
    micStatus.classList.remove("error");
}
function showPreviewIssue(session, message, seconds=0) {
    if (capture !== session || !session.liveEnabled) return;
    session.previewIssue = message;
    // Keep the preview cooldown even across off/on; Stop stays available.
    if (seconds) session.previewRetryAt = performance.now()+seconds*1000;
    showMicNotice(message);
    syncDictationUI();
}

function syncDictationUI() {
    const active = capture !== null;
    const transcribing = capture?.phase === "transcribing";
    const ready = Boolean((micConfig?.ready || sharedDictationAvailable()) && micSupported);
    dictationBar.hidden = !active;
    mic.hidden = active || window.prefs?.dictation === false;
    dictationBar.classList.toggle("has-live-preview", Boolean(capture?.liveEnabled));
    dictationWave?.setAttribute("aria-pressed", String(Boolean(capture?.liveEnabled)));
    dictationWave?.setAttribute("aria-disabled", String(capture?.phase !== "recording" || !liveDictationAvailable()));
    if (dictationPreviewState) dictationPreviewState.textContent = capture?.phase === "starting" ? "Starting"
        : transcribing ? "Transcribing" : !liveDictationAvailable() ? "Stop to read"
        : capture?.liveEnabled ? (capture.previewIssue ? "Draft delayed" : "Live draft on") : "Live draft off";
    if (dictationWave) {
        const hint = capture?.phase === "starting" ? "Waiting for microphone permission"
            : transcribing ? "Transcribing dictation"
            : !liveDictationAvailable() ? "Live preview unavailable for this transcription provider. Stop to transcribe."
            : capture?.liveEnabled ? "Live transcript preview on. Toggle to pause preview"
            : "Live transcript preview off. Toggle to enable preview";
        dictationWave.setAttribute("aria-label", hint);
        dictationWave.title = hint;
    }
    dictationConfirm.setAttribute("aria-label", transcribing ? "Transcribing dictation" : "Stop recording and transcribe");
    mic.disabled = !ready || active || callOwnsMicrophone();
    dictationCancel.disabled = !active;
    dictationConfirm.disabled = capture?.phase !== "recording";
    dictationConfirm.classList.toggle("is-busy", transcribing);
    if (typeof syncSendButton === "function") {
        syncSendButton();
    }
}

function setCapture(session) {
    capture = session;
    syncDictationUI();
}

function drawWaveform(levels) {
    if (!dictationWave) {
        return;
    }
    const rect = dictationWave.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.max(120, Math.round((rect.width || 240) * dpr));
    const height = Math.max(24, Math.round((rect.height || 34) * dpr));
    if (dictationWave.width !== width || dictationWave.height !== height) {
        dictationWave.width = width;
        dictationWave.height = height;
    }
    const ctx = dictationWave.getContext("2d");
    if (!ctx) {
        return;
    }
    ctx.clearRect(0, 0, width, height);
    const color = getComputedStyle(dictationWave).color || "#176054";
    ctx.fillStyle = color;
    const count = levels.length;
    const gap = Math.max(2, Math.round(width / (count * 2.2)));
    const barWidth = Math.max(2, (width - gap * (count - 1)) / count);
    const mid = height / 2;
    for (let i = 0; i < count; i++) {
        const amp = Math.max(0.08, Math.min(1, levels[i]));
        const barHeight = Math.max(3 * dpr, amp * (height - 4 * dpr));
        const x = i * (barWidth + gap);
        const y = mid - barHeight / 2;
        ctx.beginPath();
        if (ctx.roundRect) {
            ctx.roundRect(x, y, barWidth, barHeight, barWidth / 2);
        } else {
            ctx.rect(x, y, barWidth, barHeight);
        }
        ctx.fill();
    }
}

function releaseMic(session) {
    session.stream?.getTracks().forEach((track) => track.stop());
    if (session.node) {
        session.node.port.onmessage = null;
        session.node.port.close();
        session.node.disconnect();
    }
    if (session.context && session.context.state !== "closed") {
        session.context.close().catch(() => {});
    }
    session.stream = session.node = session.context = null;
}

async function openMicrophone(session, current, onSamples, onEnded) {
    let context;
    try { context = new AudioContextClass({sampleRate:MIC_SAMPLE_RATE}); }
    catch { context = new AudioContextClass(); }
    session.context = context;
    const permission = navigator.mediaDevices.getUserMedia({ audio: {
        echoCancellation: true,
        noiseSuppression: true,
        deviceId: window.prefs?.microphone ? {ideal: window.prefs.microphone} : undefined,
    } }).then((stream) => {
        if (current()) {
            session.stream = stream;
        } else {
            stream.getTracks().forEach((track) => track.stop());
        }
    });
    await Promise.all([context.resume(), permission, context.audioWorklet.addModule("/mic-capture.js")]);
    if (!current()) {
        return;
    }
    const node = new AudioWorkletNode(context, "mic-capture", {
        channelCount: 1, channelCountMode: "explicit",
    });
    session.node = node;
    // Some mobile browsers ignore the requested 16kHz context sample rate.
    // Resample continuously, including the fractional remainder across packets,
    // so the WAV header always matches the actual samples.
    const rate = context.sampleRate || MIC_SAMPLE_RATE;
    const ratio = rate / MIC_SAMPLE_RATE;
    let phase = 0, sum = 0, weight = 0;
    node.port.onmessage = ({ data }) => {
        if (!current() || !(data instanceof Float32Array)) return;
        if (rate === MIC_SAMPLE_RATE) return onSamples(data);
        const converted = [];
        for (const sample of data) {
            let remaining = 1;
            while (remaining > 1e-8) {
                const part = Math.min(remaining, ratio - phase);
                sum += sample * part;
                weight += part;
                phase += part;
                remaining -= part;
                if (phase >= ratio - 1e-8) {
                    converted.push(sum / weight);
                    phase = sum = weight = 0;
                }
            }
        }
        if (converted.length) onSamples(Float32Array.from(converted));
    };
    const track = session.stream.getAudioTracks()[0];
    track.addEventListener("ended", () => {
        if (current()) {
            onEnded();
        }
    });
    context.createMediaStreamSource(session.stream).connect(node).connect(context.destination);
    return track;
}

function encodeWav(session, frames = session.frames) {
    const data = new DataView(new ArrayBuffer(44 + frames * 2));
    for (const [offset, text] of [[0, "RIFF"], [8, "WAVEfmt "], [36, "data"]]) {
        for (let i = 0; i < text.length; i++) {
            data.setUint8(offset + i, text.charCodeAt(i));
        }
    }
    data.setUint32(4, data.byteLength - 8, true);
    data.setUint32(16, 16, true);
    data.setUint16(20, 1, true);
    data.setUint16(22, 1, true);
    data.setUint32(24, MIC_SAMPLE_RATE, true);
    data.setUint32(28, MIC_SAMPLE_RATE * 2, true);
    data.setUint16(32, 2, true);
    data.setUint16(34, 16, true);
    data.setUint32(40, frames * 2, true);
    let offset = 44;
    let skip = session.frames - frames;
    for (const chunk of session.chunks) {
        if (skip >= chunk.length) {
            skip -= chunk.length;
            continue;
        }
        for (const sample of skip ? chunk.subarray(skip) : chunk) {
            const value = Math.max(-1, Math.min(1, sample));
            data.setInt16(offset, value < 0 ? value * 32768 : value * 32767, true);
            offset += 2;
        }
        skip = 0;
    }
    return data.buffer;
}

function transcribeRecording(recording, signal) {
    const body = encodeWav(recording);
    recording.chunks = [];
    return request("/api/transcribe", {
        method: "POST",
        headers: voiceHeaders(),
        body,
        signal,
    });
}

function joinDraftParts(base, parts) {
    let out = base || "";
    for (const part of parts) {
        const cleaned = (part || "").trim();
        if (!cleaned) {
            continue;
        }
        const sep = out && !/\s$/.test(out) ? " " : "";
        out += sep + cleaned;
    }
    return out;
}

function dictationDraftChanged(session) {
    return session.edited || input.value !== session.appliedDraft;
}

function writeDictationDraft(session, draft) {
    session.appliedDraft = draft;
    input.value = draft;
    resizeComposer();
    syncSendButton();
}

function revertDictationDraft(session) {
    if (!dictationDraftChanged(session)) writeDictationDraft(session, session.baseDraft);
}

function renderDictationDraft(session) {
    if (capture !== session || !session.liveEnabled || dictationDraftChanged(session)) {
        return;
    }
    const draft = joinDraftParts(session.baseDraft, [...session.segments, session.livePreview]);
    if (draft.length <= input.maxLength) {
        writeDictationDraft(session, draft);
    }
}

function abortLivePreview(session) {
    session.previewAbort?.abort();
    session.previewAbort = null;
    session.previewPending = false;
    session.previewRevision++;
}

async function enqueueLivePreview(session) {
    if (capture !== session || session.phase !== "recording" || !session.liveEnabled || session.previewPending ||
        session.pendingChunks || dictationDraftChanged(session) || (session.previewRetryAt || 0)>performance.now()) {
        return;
    }
    if (session.frames < MIC_SAMPLE_RATE * 0.5 || session.chunkPeak < MIN_DICTATION_PEAK) {
        return;
    }
    const sliceFrames = Math.min(session.frames, session.sharedFree ? 6*MIC_SAMPLE_RATE : PREVIEW_WINDOW_FRAMES);
    const wav = encodeWav(session, sliceFrames);
    const index = session.chunkIndex;
    session.previewPending = true;
    session.lastPreviewAt = performance.now();
    const revision = session.previewRevision;
    const controller = new AbortController();
    session.previewAbort = controller;
    try {
        const data = await request("/api/transcribe/preview", {
            method: "POST",
            headers: dictationProviderHeaders(session),
            body: wav,
            signal: controller.signal,
        });
        if (capture === session && session.phase === "recording" && session.liveEnabled && revision === session.previewRevision && index === session.chunkIndex &&
            data.outcome === "transcript" && typeof data.text === "string" && data.text.trim()) {
            session.livePreview = data.text.trim();
            session.previewIssue = "";
            showMicNotice(session.sharedFree ? "Live draft · Groq shared free; Stop to finalize." : "");
            syncDictationUI();
            renderDictationDraft(session);
        } else if (capture === session && session.liveEnabled && revision===session.previewRevision &&
                ["preview-slow","preview-skipped","preview-unavailable"].includes(data.outcome)) {
            showPreviewIssue(session, "Live draft delayed. Stop to transcribe your recording.", 2);
        }
    } catch (error) {
        if (!controller.signal.aborted && capture===session && revision===session.previewRevision) {
            const wait = Number.isInteger(error.retryAfter) ? error.retryAfter : error.status===429 ? 60 : 5;
            showPreviewIssue(session, error.status===429 ? "Live draft quota reached. Stop to finalize; shared limits apply."
                : "Live draft unavailable right now. Stop to transcribe your recording.", wait);
        }
    } finally {
        if (session.previewAbort === controller) {
            session.previewAbort = null;
            session.previewPending = false;
        }
    }
}

function enqueueDictationChunk(session, finalFlush = false) {
    if (!session.frames || (!finalFlush && session.frames < MIC_SAMPLE_RATE * 0.25)) {
        if (finalFlush) {
            session.chunks = [];
            session.frames = 0;
        }
        return;
    }
    const peak = session.chunkPeak;
    const chunkSession = { chunks: session.chunks, frames: session.frames };
    session.chunks = [];
    session.frames = 0;
    session.chunkPeak = 0;
    if (peak < MIN_DICTATION_PEAK) {
        return;
    }
    session.anySignal = true;
    session.chunkIndex++;
    abortLivePreview(session);
    session.livePreview = "";
    session.pendingChunks++;
    const wav = encodeWav(chunkSession, chunkSession.frames);
    chunkSession.chunks = [];
    const clip = rememberClip(wav, session);
    if (clip) session.clips.push(clip);
    session.queue = session.queue.then(async () => {
        if (capture !== session) {
            return;
        }
        const data = await request("/api/transcribe", {
            method: "POST",
            headers: dictationProviderHeaders(session),
            body: wav,
            signal: session.abort.signal,
        });
        if (capture !== session) {
            return;
        }
        if (data.outcome === "transcript" && typeof data.text === "string" && data.text.trim()) {
            if (clip) clip.text = data.text.trim();
            session.segments.push(data.text.trim());
            renderDictationDraft(session);
        } else if (data.outcome === "transcript" && typeof data.text !== "string") {
            throw new Error("Whisper returned an invalid transcript.");
        }
    }).catch(error => {
        if (capture !== session) return;
        session.chunkError = error.message;
        showMicError(session.chunkError);
    }).finally(() => { session.pendingChunks--; });
}

function cancelMic(errorMessage = "", focus = true) {
    if (!capture) {
        return;
    }
    const session = capture;
    session.abort.abort();
    abortLivePreview(session);
    releaseMic(session);
    revertDictationDraft(session);
    session.chunks = [];
    session.segments = [];
    session.livePreview = "";
    // Cancel discards this recording's temporary history, including chunks
    // committed while live preview was active.
    for (const clip of session.clips) {
        const index = voiceClips.indexOf(clip);
        if (index >= 0) voiceClips.splice(index,1);
    }
    session.clips.length=0;
    setCapture(null);
    showMicError(errorMessage);
    if (typeof resizeComposer === "function") {
        resizeComposer();
    }
    if (typeof syncSendButton === "function") {
        syncSendButton();
    }
    if (focus) input.focus({preventScroll:true});
}

async function startMic() {
    if (capture || mic.disabled || document.querySelector(".chat")?.hidden || callOwnsMicrophone()) {
        return;
    }
    if (assistantPaused) {
        showMicError("Resume the assistant before dictating.");
        return;
    }
    if (input.disabled || input.readOnly || composing) {
        return;
    }

    const sharedFree = sharedDictationAvailable() && consentSharedDictation();
    if (!sharedFree && !micConfig?.ready) {
        showMicError("Dictation unavailable without consent to the configured shared speech service.");
        return;
    }
    if (!sharedFree && !allowTranscription()) return;
    stopReading();
    showMicError("");
    const session = {
        phase: "starting",
        abort: new AbortController(),
        baseDraft: input.value,
        appliedDraft: input.value,
        edited: false,
        sharedFree,
        language: (window.prefs?.speechLanguage || "").split("-")[0],
        liveEnabled: (sharedFree || (micConfig?.ready && !micConfig.cloud)) && window.prefs?.liveTranscript !== false,
        previewIssue: "",
        previewRetryAt: 0,
        chunkIndex: 0,
        previewRevision: 0,
        previewAbort: null,
        pendingChunks: 0,
        clips: [],
        livePreview: "",
        previewPending: false,
        lastPreviewAt: performance.now(),
        chunks: [],
        frames: 0,
        chunkPeak: 0,
        anySignal: false,
        silenceFrames: 0,
        levels: new Array(WAVE_BARS).fill(0.08),
        meterPeak: 0,
        meterUpdated: performance.now(),
        segments: [],
        queue: Promise.resolve(),
    };
    setCapture(session);
    drawWaveform(session.levels);
    try {
        await openMicrophone(session, () => capture === session, (data) => {
            if (session.phase !== "recording" || document.querySelector(".chat")?.hidden) {
                return;
            }
            if (session.sharedFree) data = data.subarray(0, Math.max(0, 60*MIC_SAMPLE_RATE-session.frames));
            session.chunks.push(data);
            session.frames += data.length;
            let chunkPeak = 0;
            for (let i = 0; i < data.length; i++) {
                const abs = Math.abs(data[i]);
                if (abs > chunkPeak) {
                    chunkPeak = abs;
                }
            }
            if (chunkPeak > session.chunkPeak) {
                session.chunkPeak = chunkPeak;
            }
            if (chunkPeak > session.meterPeak) {
                session.meterPeak = chunkPeak;
            }
            if (chunkPeak < 0.012) {
                session.silenceFrames += data.length;
            } else {
                session.silenceFrames = 0;
            }
            const now = performance.now();
            if (now - session.meterUpdated >= 50) {
                const normalized = Math.min(1, Math.pow(session.meterPeak * 3.2, 0.72));
                session.levels.shift();
                session.levels.push(Math.max(0.08, normalized));
                drawWaveform(session.levels);
                session.meterPeak = 0;
                session.meterUpdated = now;
            }
            // A complete utterance followed by a pause can be committed while
            // recording. This uses the existing configured local transcriber,
            // not a second provider; final Stop cannot duplicate it.
            if (session.sharedFree) {
                // One bounded final recording, rolling six-second drafts use
                // the independent preview quota (never a final per phrase).
                if (session.frames >= 60*MIC_SAMPLE_RATE) void finishMic(session);
                else if (session.liveEnabled && now-session.lastPreviewAt >= 2200) void enqueueLivePreview(session);
                return;
            }
            const phraseReady = session.liveEnabled && !session.pendingChunks &&
                session.chunkPeak >= MIN_DICTATION_PEAK && session.frames >= LIVE_PHRASE_FRAMES &&
                session.silenceFrames >= LIVE_SILENCE_FRAMES;
            if (session.frames >= CHUNK_HARD_FRAMES || phraseReady ||
                (session.frames >= CHUNK_SOFT_FRAMES && session.silenceFrames >= SILENCE_FLUSH_FRAMES)) {
                enqueueDictationChunk(session, false);
            } else if (session.liveEnabled && now - session.lastPreviewAt >= PREVIEW_INTERVAL_MS) {
                void enqueueLivePreview(session);
            }
        }, () => cancelMic("Microphone disconnected. Check your input device."));
        if (capture !== session) {
            return;
        }
        session.phase = "recording";
        if (session.sharedFree) showMicNotice(session.liveEnabled
            ? "Live draft · Groq shared free; Stop to finalize." : "Groq shared free · recording, Stop to transcribe.");
        syncDictationUI();
    } catch (error) {
        if (capture !== session) {
            return;
        }
        releaseMic(session);
        setCapture(null);
        const message = error.name === "NotAllowedError"
            ? "Microphone permission denied. Allow access in your browser."
            : "Could not start the microphone. Check your input device.";
        showMicError(message);
    }
}

async function finishMic(session) {
    if (capture !== session || session.phase !== "recording") {
        return;
    }
    session.phase = "transcribing";
    abortLivePreview(session);
    releaseMic(session);
    syncDictationUI();
    try {
        enqueueDictationChunk(session, true);
        await session.queue;
        if (capture !== session) {
            return;
        }
        const text = session.segments.join(" ").trim();
        const baseDraft = session.baseDraft || "";
        session.livePreview = "";
        setCapture(null);
        if (!session.anySignal) {
            revertDictationDraft(session);
            showMicError("No usable microphone signal. Check your input device.");
            return;
        }
        if (!text) {
            revertDictationDraft(session);
            showMicError(session.chunkError || "No words were recognized.");
            return;
        }
        const draft = joinDraftParts(baseDraft, [text]);
        if (dictationDraftChanged(session) || draft.length > input.maxLength) {
            const edited = dictationDraftChanged(session);
            revertDictationDraft(session);
            reviewDictation(text, edited
                ? "Your edits were kept. Review the transcript separately."
                : "Dictation exceeds the message length limit. Review the transcript separately.");
            return;
        }
        input.value = draft;
        input.dispatchEvent(new Event("input", { bubbles: true }));
        showMicError(session.chunkError ? "Part of the dictation failed. Retry it from Voice settings." : "");
        syncDictationUI();
        if (typeof resizeComposer === "function") {
            resizeComposer();
        }
        input.focus();
        input.setSelectionRange(draft.length, draft.length);
    } catch (error) {
        if (capture === session) {
            revertDictationDraft(session);
            setCapture(null);
            showMicError(error.message || "Transcription failed. Try again.");
        }
    }
}

// Keep the user's edits, and present the final text separately when the
// field was changed mid-dictation. No automatic message submission.
function reviewDictation(text, message) {
    const dialog = document.createElement("dialog");
    dialog.className = "shell-dialog";
    dialog.id = "dictation-review";
    dialog.setAttribute("aria-label", "Review dictation");
    const title = document.createElement("h2");
    title.textContent = "Review dictation";
    const detail = document.createElement("p");
    detail.textContent = message;
    const field = document.createElement("textarea");
    field.value = text;
    field.setAttribute("aria-label", "Transcribed text");
    const actions = document.createElement("footer");
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "Keep current draft";
    close.onclick = () => dialog.close();
    const insert = document.createElement("button");
    insert.type = "button";
    insert.textContent = "Append transcript";
    insert.onclick = () => {
        const next = joinDraftParts(input.value, [field.value]);
        if (next.length > input.maxLength) {
            detail.textContent = "The combined draft is too long. Edit or copy the transcript first.";
            return;
        }
        input.value = next;
        input.dispatchEvent(new Event("input", {bubbles:true}));
        dialog.close();
    };
    actions.append(close, insert);
    dialog.append(title, detail, field, actions);
    const leave = () => dialog.close();
    window.addEventListener("threadchange", leave);
    dialog.addEventListener("close", () => {
        window.removeEventListener("threadchange", leave);
        dialog.remove();
        input.focus({preventScroll:true});
    }, {once:true});
    document.body.append(dialog);
    dialog.showModal();
}

input.addEventListener("input", () => {
    if (capture && input.value !== capture.appliedDraft) {
        capture.edited = true;
        abortLivePreview(capture);
    }
});
mic.addEventListener("click", () => startMic());
function toggleLiveTranscribe() {
    if (!capture || capture.phase !== "recording" || !liveDictationAvailable()) {
        return;
    }
    capture.liveEnabled = !capture.liveEnabled;
    syncDictationUI();
    dictationBar.classList.toggle("has-live-preview", capture.liveEnabled);
    if (capture.liveEnabled) {
        if (!capture.previewIssue && capture.sharedFree) showMicNotice("Live draft · Groq shared free; Stop to finalize.");
        renderDictationDraft(capture);
        void enqueueLivePreview(capture);
    } else {
        abortLivePreview(capture);
        capture.livePreview = "";
        capture.previewIssue = "";
        showMicNotice(capture.sharedFree ? "Groq shared free · recording, Stop to transcribe." : "");
        revertDictationDraft(capture);
    }
}
dictationWave?.addEventListener("click", toggleLiveTranscribe);
dictationWave?.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        toggleLiveTranscribe();
    }
});
dictationConfirm.addEventListener("click", () => {
    dictationBar.classList.remove("has-live-preview");
    if (capture?.phase === "recording") {
        void finishMic(capture);
    }
});
dictationCancel.addEventListener("click", () => {
    dictationBar.classList.remove("has-live-preview");
    cancelMic();
});
document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && capture && !event.isComposing) {
        event.preventDefault();
        cancelMic();
    }
});
document.addEventListener("visibilitychange", () => {
    if (document.hidden && capture) {
        cancelMic();
    }
});
window.addEventListener("pagehide", () => cancelMic());

async function setupMic() {
    try {
        micConfig = await request("/api/mic");
        micDiagnostic.textContent = !micSupported
            ? "Microphone capture is unavailable in this browser. Check browser permission and use a supported HTTPS page."
            : micConfig.sharedFreeDictation ? "Normal chat can use Groq shared free dictation after consent. Calls and TOD retain their separately configured speech service. " + micConfig.message
            : micConfig.test ? "Test adapter. " + micConfig.message : micConfig.message;
        mic.title = micSupported && (micConfig.ready || sharedDictationAvailable()) ? "Dictate" : micDiagnostic.textContent;
        if (!micSupported || (!micConfig.ready && !sharedDictationAvailable())) showMicError(micDiagnostic.textContent);
        syncDictationUI();
    } catch {
        micDiagnostic.textContent = "Could not check microphone setup. Reload the page to try again.";
        showMicError(micDiagnostic.textContent);
    }
}

window.addEventListener("prefchange", () => {
    if (capture?.liveEnabled && window.prefs?.liveTranscript === false) {
        capture.liveEnabled=false;
        abortLivePreview(capture);
        capture.livePreview="";
        revertDictationDraft(capture);
    }
    syncDictationUI();
});
window.addEventListener("threadchange", () => {
    if (capture) {
        const nextDraft = input.value;
        cancelMic();
        input.value = nextDraft;
        resizeComposer();
    }
    syncDictationUI();
});
// A normal chat recording must not capture while Plugins/Space/Settings
// hides the chat without changing its thread.
new MutationObserver(() => {
    if (document.querySelector(".chat")?.hidden && capture) cancelMic("", false);
    syncDictationUI();
}).observe(document.querySelector(".chat"), {attributes:true, attributeFilter:["hidden"]});
setupMic();
