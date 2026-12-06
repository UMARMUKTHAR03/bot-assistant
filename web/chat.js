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

async function request(path, options) {
    const response = await fetch(path, options);
    const data = await response.json();
    if (!response.ok) {
        throw new Error(data.error || "The local server could not complete this request.");
    }
    return data;
}

function messageElement({ role, content }) {
    const item = document.createElement("li");
    item.classList.add("message", role);

    const author = document.createElement("strong");
    author.textContent = role === "user" ? "You" : "Assistant";
    const text = document.createElement("p");
    text.textContent = content;
    item.append(author, text);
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

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || send.disabled) {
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

start();
