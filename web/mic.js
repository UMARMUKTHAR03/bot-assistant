"use strict";

const mic = document.querySelector("#mic");
const micCancel = document.querySelector("#mic-cancel");
const micStatus = document.querySelector("#mic-status");
const micInput = document.querySelector("#mic-input");
const micDevice = document.querySelector("#mic-device");
const micLevel = document.querySelector("#mic-level");
const liveTranscript = document.querySelector("#live-transcript");
const liveText = document.querySelector("#live-transcript-text");
const liveStatus = document.querySelector("#live-transcript-status");
const MIC_SAMPLE_RATE = 16_000;
const PREVIEW_INTERVAL_FRAMES = 2.5 * MIC_SAMPLE_RATE;
const micSupported = Boolean(navigator.mediaDevices?.getUserMedia && window.AudioContext && window.AudioWorkletNode);
let micConfig;
let capture = null;

function showMicStatus(message, error = false) {
    const recording = capture?.phase === "recording";
    mic.textContent = recording ? "Stop" : "Mic";
    mic.disabled = !micConfig?.ready || !micSupported || (capture !== null && !recording);
    micLevel.hidden = !recording;
    micStatus.textContent = micConfig?.test ? `Test adapter. ${message}` : message;
    micStatus.classList.toggle("error", error);
    micCancel.hidden = capture === null;
}

function setCapture(session) {
    capture = session;
    send.disabled = session !== null;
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

function clearPreview(session) {
    session.preview?.abort();
    liveTranscript.hidden = true;
    liveText.textContent = "";
    liveStatus.textContent = "";
}

function cancelMic(message = "Microphone input canceled.") {
    if (!capture) {
        return;
    }
    const session = capture;
    setCapture(null);
    session.abort.abort();
    clearPreview(session);
    releaseMic(session);
    session.chunks = [];
    showMicStatus(message);
}

async function startMic() {
    if (capture || mic.disabled) {
        return;
    }
    if (input.disabled || input.readOnly || send.disabled || composing) {
        showMicStatus("Wait until the message box is ready, then click Mic again.");
        return;
    }

    stopReading();
    const session = {
        phase: "starting", abort: new AbortController(), chunks: [], frames: 0,
        meterPeak: 0, meterUpdated: performance.now(),
        preview: null, previewDisabled: false, nextPreviewFrame: PREVIEW_INTERVAL_FRAMES,
    };
    setCapture(session);
    micInput.hidden = true;
    micLevel.value = 0;
    showMicStatus("Waiting for microphone permission and setup…");
    try {
        const context = new AudioContext({ sampleRate: MIC_SAMPLE_RATE });
        session.context = context;
        const permission = navigator.mediaDevices.getUserMedia({ audio: true }).then((stream) => {
            if (capture === session) {
                session.stream = stream;
            } else {
                stream.getTracks().forEach((track) => track.stop());
            }
        });
        await Promise.all([context.resume(), permission, context.audioWorklet.addModule("/mic-capture.js")]);
        if (capture !== session) {
            return;
        }

        const node = new AudioWorkletNode(context, "mic-capture", {
            channelCount: 1, channelCountMode: "explicit",
        });
        session.node = node;
        session.phase = "recording";
        const track = session.stream.getAudioTracks()[0];
        micDevice.textContent = track.label || "Default microphone";
        micInput.hidden = false;
        node.port.onmessage = ({ data }) => {
            if (capture !== session || session.phase !== "recording") {
                return;
            }
            const limit = micConfig.maxSeconds * MIC_SAMPLE_RATE;
            const samples = data.subarray(0, limit - session.frames);
            session.chunks.push(samples);
            session.frames += samples.length;
            for (const sample of samples) {
                session.meterPeak = Math.max(session.meterPeak, Math.abs(sample));
            }
            const now = performance.now();
            if (now - session.meterUpdated >= 100) {
                micLevel.value = Math.min(1, session.meterPeak);
                session.meterPeak = 0;
                session.meterUpdated = now;
            }
            if (session.frames === limit) {
                finishMic(session);
            } else if (!session.preview && !session.previewDisabled && session.frames >= session.nextPreviewFrame) {
                updatePreview(session);
            }
        };
        const source = context.createMediaStreamSource(session.stream);
        source.connect(node).connect(context.destination);
        track.addEventListener("ended", () => {
            if (capture === session && session.phase === "recording") {
                cancelMic("Microphone disconnected. Try again when it is available.");
            }
        });
        liveStatus.textContent = "Listening for speech…";
        liveTranscript.hidden = false;
        showMicStatus(`Listening… Click Stop when finished. Limit ${micConfig.maxSeconds} seconds.`);
    } catch (error) {
        if (capture !== session) {
            return;
        }
        setCapture(null);
        releaseMic(session);
        const message = error.name === "NotAllowedError"
            ? "Microphone permission denied. Allow it in your browser to record."
            : "Could not start the microphone. Check that a device is available.";
        showMicStatus(message, true);
    }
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

async function updatePreview(session) {
    const controller = new AbortController();
    session.preview = controller;
    session.nextPreviewFrame = session.frames + PREVIEW_INTERVAL_FRAMES;
    const timeout = setTimeout(() => controller.abort(), (micConfig.previewTimeout + 1) * 1000);
    const current = () => capture === session && session.phase === "recording";
    try {
        const frames = Math.min(session.frames, micConfig.previewSeconds * MIC_SAMPLE_RATE);
        const { outcome, text } = await request("/api/transcribe/preview", {
            method: "POST",
            headers: { "Content-Type": "audio/wav" },
            body: encodeWav(session, frames),
            signal: controller.signal,
        });
        if (!current()) {
            return;
        }
        if (outcome === "preview-slow" || controller.signal.aborted) {
            session.previewDisabled = true;
            liveStatus.textContent = "Live preview is too slow. Click Stop for the full transcript.";
        } else if (outcome === "transcript") {
            liveText.textContent = text;
            liveStatus.textContent = "";
        }
    } catch {
        if (current()) {
            session.previewDisabled = true;
            liveStatus.textContent = controller.signal.aborted
                ? "Live preview is too slow. Click Stop for the full transcript."
                : "Live preview is unavailable. Click Stop to transcribe.";
        }
    } finally {
        clearTimeout(timeout);
        session.preview = null;
    }
}

async function finishMic(session) {
    if (!session.frames) {
        cancelMic("No microphone audio was captured. Check the input device or record a little longer.");
        return;
    }
    session.phase = "transcribing";
    clearPreview(session);
    releaseMic(session);
    showMicStatus("Transcribing…");
    try {
        const body = encodeWav(session);
        session.chunks = [];
        const { outcome, text, audio } = await request("/api/transcribe", {
            method: "POST",
            headers: { "Content-Type": "audio/wav" },
            body,
            signal: session.abort.signal,
        });
        if (capture !== session) {
            return;
        }
        const duration = audio.duration.toFixed(1);
        if (outcome === "transcript" && typeof text !== "string") {
            throw new Error("Local Whisper returned an invalid transcript.");
        }
        setCapture(null);
        if (outcome === "no-signal") {
            showMicStatus(`No usable microphone signal in ${duration} s. Check the input device and volume.`, true);
            return;
        }
        if (outcome === "no-speech") {
            showMicStatus(`Whisper received ${duration} s of audio and returned no words.`);
            return;
        }
        const separator = input.value && !/\s$/.test(input.value) ? " " : "";
        const draft = input.value + separator + text;
        if (draft.length > input.maxLength) {
            showMicStatus("The transcript will not fit. Shorten the draft and record again.", true);
            return;
        }
        input.value = draft;
        showMicStatus("Transcript added to your draft. Review it before sending.");
        input.focus();
        input.setSelectionRange(draft.length, draft.length);
    } catch (error) {
        if (capture === session) {
            setCapture(null);
            showMicStatus(error.message, true);
        }
    }
}

mic.addEventListener("click", () => {
    if (capture?.phase === "recording") {
        finishMic(capture);
    } else {
        startMic();
    }
});
micCancel.addEventListener("click", () => {
    cancelMic();
    mic.focus();
});
document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && capture && !event.isComposing) {
        event.preventDefault();
        cancelMic();
    }
});
document.addEventListener("visibilitychange", () => {
    if (document.hidden && capture?.phase !== "transcribing") {
        cancelMic();
    }
});
window.addEventListener("pagehide", () => cancelMic());

async function setupMic() {
    try {
        micConfig = await request("/api/mic");
        if (micConfig.ready && !micSupported) {
            showMicStatus("Microphone capture is unavailable in this browser. Use Chrome or Edge on the local app URL.", true);
            return;
        }
        showMicStatus(micConfig.message);
    } catch {
        showMicStatus("Could not check local microphone setup. Reload the page to try again.", true);
    }
}

setupMic();
