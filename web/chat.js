"use strict";

const conversation = document.querySelector("#conversation");
const messageList = document.querySelector("#messages");
const empty = document.querySelector("#empty");
const form = document.querySelector("#composer");
const input = document.querySelector("#message");
const send = document.querySelector("#send");
const modelStatus = document.querySelector("#model-status");
const download = document.querySelector("#ollama-download");
const turnStatus = document.querySelector("#turn-status");
const speech = window.speechSynthesis;
let playback = null;
let composing = false;

async function request(path, options) {
    const response = await fetch(path, options);
    const data = await response.json();
    if (!response.ok) {
        throw new Error(data.error || "The local server could not complete this request.");
    }
    return data;
}

function showPlaybackControls({ pause, stop }, active) {
    pause.hidden = !active;
    stop.hidden = !active;
    pause.textContent = active && speech.paused ? "Resume" : "Pause";
}

function finishReading(current, message = "") {
    if (playback !== current) {
        return;
    }
    playback = null;
    const { read, pause, stop, status } = current.controls;
    if (document.activeElement === pause || document.activeElement === stop) {
        read.focus();
    }
    showPlaybackControls(current.controls, false);
    status.textContent = message;
}

function toggleReading() {
    if (!playback) {
        return;
    }
    if (speech.paused) {
        speech.resume();
    } else {
        speech.pause();
    }
}

function stopReading() {
    if (playback) {
        finishReading(playback);
        speech.cancel();
    }
}

function readReply(content, index, controls) {
    const localVoices = speech?.getVoices().filter((voice) => voice.localService === true) ?? [];
    const voice = localVoices.find((voice) => voice.default) ?? localVoices[0];
    if (!voice || typeof window.SpeechSynthesisUtterance !== "function") {
        controls.status.textContent = "No local voice is available in this browser. You can still use text chat.";
        return;
    }

    stopReading();
    // Cancel clears the queue but leaves speech synthesis paused.
    if (speech.paused) {
        speech.resume();
    }
    controls.status.textContent = "";
    const utterance = new SpeechSynthesisUtterance(content);
    utterance.voice = voice;
    utterance.lang = voice.lang;
    const current = { index, controls, utterance };
    playback = current;
    showPlaybackControls(controls, true);
    const syncControls = () => {
        if (playback === current) {
            showPlaybackControls(current.controls, true);
        }
    };
    const onError = () => finishReading(current, "The local voice could not read this reply.");
    utterance.onstart = syncControls;
    utterance.onpause = syncControls;
    utterance.onresume = syncControls;
    utterance.onend = () => finishReading(current);
    utterance.onerror = onError;
    try {
        speech.speak(utterance);
    } catch {
        onError();
    }
}

function addSpeechControls(item, content, index) {
    const actions = document.createElement("div");
    actions.className = "reply-actions";
    const read = document.createElement("button");
    read.type = "button";
    read.textContent = "Read aloud";
    const pause = document.createElement("button");
    pause.type = "button";
    const stop = document.createElement("button");
    stop.type = "button";
    stop.textContent = "Stop";
    const status = document.createElement("p");
    status.className = "speech-status";
    status.setAttribute("role", "status");

    const controls = { read, pause, stop, status };
    const active = playback?.index === index;
    showPlaybackControls(controls, active);
    if (active) {
        playback.controls = controls;
    }
    read.addEventListener("click", () => readReply(content, index, controls));
    pause.addEventListener("click", toggleReading);
    stop.addEventListener("click", stopReading);
    actions.append(read, pause, stop);
    item.append(actions, status);
}

function messageElement({ role, content }, index) {
    const item = document.createElement("li");
    item.classList.add("message", role);

    const author = document.createElement("strong");
    author.textContent = role === "user" ? "You" : "Assistant";
    const text = document.createElement("p");
    text.textContent = content;
    item.append(author, text);
    if (role === "assistant") {
        addSpeechControls(item, content, index);
    }
    return item;
}

function showHistory(messages) {
    messageList.replaceChildren(...messages.map(messageElement));
    empty.hidden = messages.length > 0;
    conversation.scrollTop = conversation.scrollHeight;
}

function showTurnStatus(message, error = false) {
    turnStatus.textContent = message;
    turnStatus.classList.toggle("error", error);
}

input.addEventListener("compositionstart", () => {
    composing = true;
});

input.addEventListener("compositionend", () => {
    composing = false;
});

input.addEventListener("keydown", (event) => {
    // Some IMEs report 229 on the Enter that commits a composition.
    if (event.key !== "Enter" || event.shiftKey || composing || event.isComposing || event.keyCode === 229) {
        return;
    }
    event.preventDefault();
    if (!event.repeat && !send.disabled) {
        form.requestSubmit();
    }
});

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || send.disabled || composing) {
        return;
    }

    input.readOnly = true;
    send.disabled = true;
    showTurnStatus("Waiting for a reply…");
    try {
        const data = await request("/api/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ message }),
        });
        showHistory(data.messages);
        input.value = "";
        showTurnStatus("");
    } catch (error) {
        showTurnStatus(error.message, true);
    } finally {
        input.readOnly = false;
        send.disabled = false;
        input.focus();
    }
});

async function start() {
    const [history, status] = await Promise.allSettled([
        request("/api/history"),
        request("/api/status"),
    ]);

    if (history.status === "fulfilled") {
        showHistory(history.value.messages);
    } else {
        empty.hidden = true;
        showTurnStatus("Could not load your saved conversation. Reload this page to try again.", true);
    }

    if (status.status === "fulfilled") {
        modelStatus.textContent = status.value.message;
        if (status.value.download) {
            download.href = status.value.download;
            download.hidden = false;
        }
        if (status.value.ready && history.status === "fulfilled") {
            input.disabled = false;
            send.disabled = false;
        }
    } else {
        modelStatus.textContent = "Could not check the model. Make sure the app is running, then reload.";
    }
}

// Start discovering voices before the first click. Playback always rechecks the list.
speech?.getVoices();
start();
