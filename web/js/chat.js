"use strict";

const conversation = document.querySelector("#conversation");
const messageList = document.querySelector("#messages");
const empty = document.querySelector("#empty");
const form = document.querySelector("#composer");
const input = document.querySelector("#message");
const send = document.querySelector("#send");
const sendIcon = document.querySelector("#send-icon");
const modelStatus = document.querySelector("#model-status");
const download = document.querySelector("#ollama-download");
const turnStatus = document.querySelector("#turn-status");
const speech = window.speechSynthesis;
const attach = document.querySelector("#attach");
const attachmentControl = document.querySelector("#attachment-control");
const attachmentMenu = document.querySelector("#attachment-menu");
const attachFiles = document.querySelector("#attach-files");
const attachmentPicker = document.querySelector("#attachments");
const attachmentArea = document.querySelector("#attachment-area");
const attachmentList = document.querySelector("#selected-files");
const ALLOWED_REACTIONS = ["👍", "👎", "❤️", "😂", "🎉", "🤔"];
const shareDialog = document.querySelector("#share-dialog");
const shareText = document.querySelector("#share-text");
const shareCopy = document.querySelector("#share-copy");
const shareDownload = document.querySelector("#share-download");
const shareNative = document.querySelector("#share-native");
const shareStatus = document.querySelector("#share-status");
const ATTACHMENT_LIMIT = 5;
const ATTACHMENT_UPLOAD_BYTES = 25 * 1024 * 1024;
const SUPPORTED_ATTACHMENT_EXT = /\.(txt|md|markdown|csv|tsv|json|log|ya?ml|xml|html?|pdf|docx|xlsx|pptx|png|jpe?g|webp|bmp|gif|wav|mp3|m4a|ogg|flac|aac|wma|mp4|mov|avi|mkv|webm)$/i;
const TEXT_REPLY_TIMEOUT = 600_000;
let selectedFiles = [];
let readingFiles = false;
let chatReady = false;
let composing = false;
let handleCallText;
let chatTail = Promise.resolve();
let assistantPaused = false;
let assistantName = "Dot";
let assistantGeneration = 0;
let pendingReply = null;
let savedCallCards = [];
let visibleMessages = [];
const pendingTextTurns = new Map();
const callCardNodes = new Map();
let pollingCallRecaps = false;
let editingKey = null;
let lastTextTiming = null;
let activeThreadId = "__draft__";
let threadEpoch = 0;
let threadListData = [];
let activeSpeechAudio = null;

const sidebarToggle = document.querySelector("#sidebar-toggle");
const sidebarCloseBtn = document.querySelector("#sidebar-close-btn");
const sidebarBackdrop = document.querySelector("#sidebar-backdrop");
const sidebarSearchBtn = document.querySelector("#sidebar-search-btn");
const sidebarSearchWrap = document.querySelector("#sidebar-search-wrap");
const sidebarSearchInput = document.querySelector("#sidebar-search-input");
const sidebarSpaceBtn = document.querySelector("#sidebar-space-btn");
const sidebarPluginsBtn = document.querySelector("#sidebar-plugins-btn");
const sidebarMoreBtn = document.querySelector("#sidebar-more-btn");
const sidebarMoreMenu = document.querySelector("#sidebar-more-menu");
const recentsToggleBtn = document.querySelector("#recents-toggle-btn");
const recentsOrganizeBtn = document.querySelector("#recents-organize-btn");
const recentsNewBtn = document.querySelector("#recents-new-btn");
const organizeMenu = document.querySelector("#organize-menu");
const filterArchivedBtn = document.querySelector("#filter-archived-btn");
const threadContextMenu = document.querySelector("#thread-context-menu");
const threadListEl = document.querySelector("#thread-list");
const newChatBtn = document.querySelector("#new-chat-btn");
const dotModeBtn = document.querySelector("#dot-mode-btn");
const threadHeaderTitle = document.querySelector("#thread-header-title");
const scrollBottomBtn = document.querySelector("#scroll-bottom");

let sidebarSort = "newest";
let sidebarFilter = "all";
let showArchivedThreads = false;
let contextTargetConv = null;

function activeSendingTurn() {
    if (handleCallText) {
        return null;
    }
    for (const turn of pendingTextTurns.values()) {
        if (turn.state === "queued" || turn.state === "sending") {
            return turn;
        }
    }
    return null;
}

function syncSendButton() {
    window.syncVoiceButton?.();
    const generating = Boolean(activeSendingTurn());
    const inDictation = typeof capture !== "undefined" && capture !== null;
    if (generating && !inDictation) {
        send.type = "button";
        send.classList.add("is-stop");
        send.setAttribute("aria-label", "Stop");
        send.title = "Stop";
        sendIcon.setAttribute("href", "#icon-stop");
        send.disabled = false;
    } else {
        send.type = "submit";
        send.classList.remove("is-stop");
        send.setAttribute("aria-label", "Send message");
        send.title = "Send message";
        sendIcon.setAttribute("href", "#icon-send");
        send.disabled = !chatReady || readingFiles || inDictation;
    }
}

const composerWrapEl = document.querySelector(".composer-wrap");
const chatRootEl = document.querySelector(".chat");
const replyPreviewEl = document.querySelector("#reply-preview");
const replyPreviewText = document.querySelector("#reply-preview-text");
const replyPreviewClose = document.querySelector("#reply-preview-close");
let activeReplyQuote = "";
let lastComposerPad = 104;

function resizeComposer() {
    if (!input) {
        return;
    }
    input.closest(".composer-stack").classList.toggle("expanded", input.value.includes("\n") || input.value.length > 45);
    input.style.height = "auto";
    const styles = getComputedStyle(input);
    const lineHeight = parseFloat(styles.lineHeight) || 23;
    const pad = (parseFloat(styles.paddingTop) || 0) + (parseFloat(styles.paddingBottom) || 0);
    const tenLineHeight = Math.ceil(lineHeight * 10 + pad);
    const viewportHeight = window.visualViewport?.height || window.innerHeight || 720;
    const headerHeight = document.querySelector(".chat-header")?.getBoundingClientRect().height || 64;
    const attachmentsHeight = attachmentArea.hidden ? 0 : attachmentArea.getBoundingClientRect().height + 8;
    const replyHeight = (!replyPreviewEl || replyPreviewEl.hidden) ? 0 : replyPreviewEl.getBoundingClientRect().height + 8;
    const statusHeight = turnStatus.textContent ? 28 : 0;
    const availableMax = Math.max(Math.ceil(lineHeight * 3 + pad), viewportHeight - headerHeight - attachmentsHeight - replyHeight - statusHeight - 130);
    const maxHeight = Math.min(tenLineHeight, availableMax);
    input.style.maxHeight = `${maxHeight}px`;
    const target = Math.min(input.scrollHeight, maxHeight);
    input.style.height = `${Math.max(34, target)}px`;
    input.style.overflowY = input.scrollHeight > maxHeight + 1 ? "auto" : "hidden";

    if (composerWrapEl && chatRootEl && conversation) {
        const nextPad = Math.ceil(composerWrapEl.getBoundingClientRect().height + 16);
        const delta = nextPad - lastComposerPad;
        chatRootEl.style.setProperty("--composer-pad", `${nextPad}px`);
        if (delta !== 0) {
            conversation.scrollTop = Math.max(0, conversation.scrollTop + delta);
        }
        lastComposerPad = nextPad;
        syncScrollBottom();
    }
}

function syncThinking() {
    const thinking = pendingReply && !assistantPaused &&
        pendingReply.generation === assistantGeneration && pendingReply.shouldSend();
    for (const indicator of document.querySelectorAll(".assistant-thinking")) {
        indicator.hidden = !thinking;
    }
}

async function request(path, options) {
    const response = await fetch(path, options);
    const data = await response.json();
    if (!response.ok) {
        throw new Error(data.error || "The local server could not complete this request.");
    }
    return data;
}

function queueReply(send, shouldSend = () => true) {
    const generation = assistantGeneration;
    const turn = chatTail.then(async () => {
        if (!shouldSend() || assistantPaused || generation !== assistantGeneration) {
            return;
        }
        pendingReply = {generation, shouldSend};
        syncThinking();
        try {
            return await send(generation);
        } finally {
            pendingReply = null;
            syncThinking();
        }
    });
    chatTail = turn.catch(() => {});
    return turn;
}

function submitTextTurn(turn) {
    if (assistantPaused) {
        showTurnStatus("Resume the assistant before sending.", true);
        return false;
    }
    if (!handleCallText && activeSendingTurn()) {
        showTurnStatus("Wait for the reply or press Stop first.");
        return false;
    }
    turn.threadId ??= activeThreadId;
    turn.project ??= window.draftProject;
    turn.work ??= !["dot", "__temp__"].includes(turn.threadId) &&
        (workMode === "work" || Boolean(turn.project || turn.attachments?.length) ||
         /^(deep research|search online|create |generate |build |make |write a )/i.test(turn.message));
    if (turn.work) window.recordWork(turn, "Queued");
    const previous = turn.state;
    turn.state = "queued";
    turn.error = "";
    turn.streamingText = "";
    pendingTextTurns.set(turn.id, turn);
    if (handleCallText) {
        if (!handleCallText(turn)) {
            if (previous) {
                turn.state = previous;
            } else {
                pendingTextTurns.delete(turn.id);
            }
            return false;
        }
        if (turn.state === "queued") {
            showHistory(visibleMessages);
        }
    } else {
        void sendChatMessage(turn);
    }
    showTurnStatus("");
    syncSendButton();
    return true;
}

function stopPendingTurn() {
    const turn = activeSendingTurn();
    if (!turn) {
        return;
    }
    turn.controller?.abort();
    if (turn.work) window.recordWork(turn, "Cancelled");
    turn.controller = null;
    turn.state = "stopped";
    turn.error = "Stopped.";
    turn.streamingText = "";
    showHistory(visibleMessages);
    syncSendButton();
}

function formatTextError(error) {
    if (error.name === "TimeoutError") {
        return "Timed out. Retry or edit.";
    }
    const msg = error.message || "Send failed. Retry or edit.";
    if (/unavailable/i.test(msg)) {
        return "Ollama is not running. Start Ollama and retry.";
    }
    return msg;
}

async function sendChatMessage(turn) {
    const controller = new AbortController();
    const generation = assistantGeneration;
    const current = () => pendingTextTurns.get(turn.id) === turn && turn.controller === controller &&
        turn.state === "sending" && generation === assistantGeneration;
    turn.controller = controller;
    turn.state = "sending";
    turn.error = "";
    turn.streamingText = "";
    const startedAt = performance.now();
    showHistory(visibleMessages);
    syncSendButton();
    try {
        const data = await queueReply(async () => {
            const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(TEXT_REPLY_TIMEOUT)]);
            const payload = {
                message: turn.message,
                attachments: turn.attachments,
                requestId: turn.id,
                generation,
                threadId: turn.threadId,
                personalized: turn.threadId === "__temp__" && window.tempPersonalized === true,
                temporaryContext: turn.threadId === "__temp__" ? visibleMessages.slice(-12).map(({role,content}) => ({role,content})) : undefined,
                stream: true,
            };
            if (turn.reuseAttachmentsFrom) {
                payload.reuseAttachmentsFrom = turn.reuseAttachmentsFrom;
            }
            if (turn.editMessageId) {
                payload.editMessageId = turn.editMessageId;
            }
            if (turn.work) window.recordWork(turn, "Running");
            const dispatchMs = Math.round(performance.now() - startedAt);
            const response = await fetch("/api/chat", {
                method: "POST",
                headers: { ...window.providerHeaders(), "Content-Type": "application/json" },
                body: JSON.stringify(payload),
                signal,
            });
            signal.throwIfAborted();
            if (!response.ok) {
                const errData = await response.json().catch(() => ({}));
                throw new Error(errData.error || "Send failed. Retry.");
            }
            const contentType = response.headers.get("Content-Type") || "";
            if (!contentType.includes("application/x-ndjson")) {
                return await response.json();
            }
            const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
            let buffer = "";
            let finalResult = null;
            let firstVisibleMs = null;
            try {
                while (current()) {
                    const { value, done } = await reader.read();
                    if (done || !current()) {
                        break;
                    }
                    const lines = (buffer + value).split("\n");
                    buffer = lines.pop();
                    for (const line of lines) {
                        if (!line.trim()) {
                            continue;
                        }
                        const event = JSON.parse(line);
                        if (event.error) {
                            throw new Error(event.error);
                        }
                        if (event.searching || event.effort && event.effort !== "fast") {
                            const status = document.querySelector('[data-pending-turn="' + turn.id + '"] .turn-status');
                            if (status) status.textContent = event.searching ? "Checking sources…" : event.effort === "thinking" ? "Thinking…" : "Working · " + event.effort;
                        }
                        if (typeof event.fragment === "string") {
                            turn.streamingText += event.fragment;
                            if (firstVisibleMs === null) {
                                if (turn.work) window.recordWork(turn, "Receiving output");
                                firstVisibleMs = Math.round(performance.now() - startedAt);
                            }
                            updateStreamingBubble(turn);
                        }
                        if (Array.isArray(event.messages)) {
                            const completeMs = Math.round(performance.now() - startedAt);
                            lastTextTiming = {
                                dispatchMs,
                                firstVisibleMs: firstVisibleMs ?? completeMs,
                                completeMs,
                            };
                            const textTimingEl = document.querySelector("#text-timing");
                            if (textTimingEl) {
                                textTimingEl.textContent =
                                    `Dispatch ${lastTextTiming.dispatchMs} ms · ` +
                                    `First visible reply ${lastTextTiming.firstVisibleMs} ms · ` +
                                    `Complete ${lastTextTiming.completeMs} ms`;
                            }
                            finalResult = event;
                        }
                    }
                }
            } finally {
                reader.releaseLock();
            }
            return finalResult;
        }, current);
        if (!current()) {
            return false;
        }
        if (!Array.isArray(data?.messages) || (!turn.editMessageId && !data.messages.some(({requestId}) => requestId === turn.id))) {
            throw new Error("Could not confirm send. Retry.");
        }
        if (data.threadId && activeThreadId === "__draft__") {
            activeThreadId = data.threadId;
            window.migrateDraft?.(turn.threadId);
            if (turn.project && turn.project !== "General") {
                window.moveDraft?.(data.threadId, turn.project);
            }
            window.draftProject = "";
            window.dispatchEvent(new Event("threadchange"));
            if (Array.isArray(data.conversations)) {
                threadListData = data.conversations;
                renderFilteredConversations();
            }
            const meta = threadListData.find((c) => c.id === activeThreadId);
            if (threadHeaderTitle) {
                threadHeaderTitle.textContent = meta?.title || turn.message.slice(0, 44) || "Chat";
                threadHeaderTitle.hidden = false;
            }
        }
        if (turn.work) window.recordWork(turn, "Completed", data.threadId);
        pendingTextTurns.delete(turn.id);
        showHistory(activeThreadId === "__temp__" ? [...visibleMessages, ...data.messages] : data.messages);
        void loadConversations();
        void refreshProfile();
        return true;
    } catch (error) {
        if (current()) {
            turn.controller = null;
            turn.streamingText = "";
            if (turn.work) window.recordWork(turn, error.name === "AbortError" ? "Cancelled" : "Failed");
            turn.state = error.name === "AbortError" ? "stopped" : "failed";
            turn.error = error.name === "AbortError" ? "Stopped." : formatTextError(error);
            showHistory(visibleMessages);
            void refreshProfile();
        }
        return false;
    } finally {
        syncSendButton();
    }
}

function isSafeUrl(raw) {
    if (typeof raw !== "string") {
        return false;
    }
    const trimmed = raw.trim();
    if (!trimmed || /[\u0000-\u001f\u007f]/.test(trimmed)) {
        return false;
    }
    return /^(?:https?:\/\/|mailto:)/i.test(trimmed);
}

const INLINE_TOKEN_RE = /`([^`\n]+)`|\[([^\]]+)\]\(([^)\s]+)\)|(https?:\/\/[^\s<>()]+)|\*\*([^*\n](?:[\s\S]*?[^*\n])?)\*\*|__([^_\n](?:[\s\S]*?[^_\n])?)__|~~([^~\n]+)~~|(?<!\*)\*([^*\n]+)\*(?!\*)|(?<!\w)_([^_\n]+)_(?!\w)/;

function renderInlineMarkdown(text, depth = 0) {
    const fragment = document.createDocumentFragment();
    if (!text) {
        return fragment;
    }
    if (depth > 4) {
        fragment.append(document.createTextNode(text));
        return fragment;
    }
    let rest = text;
    while (rest) {
        const match = INLINE_TOKEN_RE.exec(rest);
        if (!match) {
            fragment.append(document.createTextNode(rest));
            break;
        }
        if (match.index > 0) {
            fragment.append(document.createTextNode(rest.slice(0, match.index)));
        }
        const [full, code, linkLabel, linkUrl, bareUrl, boldStar, boldUnder, strike, emStar, emUnder] = match;
        if (code !== undefined) {
            const el = document.createElement("code");
            el.textContent = code;
            fragment.append(el);
        } else if (linkLabel !== undefined) {
            if (isSafeUrl(linkUrl)) {
                const a = document.createElement("a");
                a.href = linkUrl.trim();
                a.target = "_blank";
                a.rel = "noopener noreferrer";
                a.append(renderInlineMarkdown(linkLabel, depth + 1));
                fragment.append(a);
            } else {
                fragment.append(document.createTextNode(full));
            }
        } else if (bareUrl !== undefined) {
            const cleaned = bareUrl.replace(/[.,;:!?]+$/, "");
            const trailing = bareUrl.slice(cleaned.length);
            if (isSafeUrl(cleaned)) {
                const a = document.createElement("a");
                a.href = cleaned;
                a.target = "_blank";
                a.rel = "noopener noreferrer";
                a.textContent = cleaned;
                fragment.append(a);
                if (trailing) {
                    fragment.append(document.createTextNode(trailing));
                }
            } else {
                fragment.append(document.createTextNode(bareUrl));
            }
        } else if (boldStar !== undefined || boldUnder !== undefined) {
            const el = document.createElement("strong");
            el.append(renderInlineMarkdown(boldStar ?? boldUnder, depth + 1));
            fragment.append(el);
        } else if (strike !== undefined) {
            const el = document.createElement("del");
            el.append(renderInlineMarkdown(strike, depth + 1));
            fragment.append(el);
        } else if (emStar !== undefined || emUnder !== undefined) {
            const el = document.createElement("em");
            el.append(renderInlineMarkdown(emStar ?? emUnder, depth + 1));
            fragment.append(el);
        }
        rest = rest.slice(match.index + full.length);
    }
    return fragment;
}

function appendInlineLines(container, lines) {
    lines.forEach((line, index) => {
        if (index > 0) {
            container.append(document.createElement("br"));
        }
        container.append(renderInlineMarkdown(line));
    });
}

function renderMarkdown(source, depth = 0) {
    const fragment = document.createDocumentFragment();
    if (!source) {
        return fragment;
    }
    const lines = source.replace(/\r\n?/g, "\n").split("\n");
    const isFence = (line) => /^\s*```/.test(line);
    const isHeading = (line) => /^(#{1,6})\s+(.+)$/.test(line);
    const isHr = (line) => /^\s*(?:---+|\*\*\*+|___+)\s*$/.test(line);
    const isQuote = (line) => /^\s*>\s?(.*)$/.test(line);
    const listMatch = (line) => /^(\s*)(?:([-*+])|(\d+)[.)])\s+(.*)$/.exec(line);

    let i = 0;
    while (i < lines.length) {
        const line = lines[i];
        if (!line.trim()) {
            i++;
            continue;
        }
        if (line.includes("|") && /^\s*\|?\s*:?-{3,}:?\s*\|(?:\s*:?-{3,}:?\s*\|?)+\s*$/.test(lines[i+1] || "")) {
            const scroller = document.createElement("div");
            scroller.className = "md-table";
            const table = document.createElement("table");
            const addRow = (text, tag) => {
                const row = table.insertRow();
                for (const value of text.trim().replace(/^\||\|$/g, "").split("|")) {
                    const cell = document.createElement(tag);
                    cell.append(renderInlineMarkdown(value.trim()));
                    row.append(cell);
                }
            };
            addRow(line, "th");
            i += 2;
            while (i < lines.length && lines[i].includes("|")) addRow(lines[i++], "td");
            scroller.append(table);
            fragment.append(scroller);
            continue;
        }
        if (isFence(line)) {
            const fenceLang = line.replace(/^\s*```+/, "").trim() || "Plain text";
            i++;
            const codeLines = [];
            while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) {
                codeLines.push(lines[i]);
                i++;
            }
            if (i < lines.length) {
                i++;
            }
            const codeText = codeLines.join("\n");
            const card = document.createElement("div");
            card.className = "code-block-card";
            const header = document.createElement("div");
            header.className = "code-block-header";
            const langLabel = document.createElement("span");
            langLabel.textContent = `</> ${fenceLang}`;
            const headerBtns = document.createElement("div");
            headerBtns.className = "code-block-actions";
            const wrapBtn = document.createElement("button");
            wrapBtn.type = "button";
            wrapBtn.className = "code-block-btn";
            wrapBtn.textContent = "Wrap";
            const copyCodeBtn = document.createElement("button");
            copyCodeBtn.type = "button";
            copyCodeBtn.className = "code-block-btn";
            copyCodeBtn.textContent = "Copy";
            const pre = document.createElement("pre");
            const code = document.createElement("code");
            code.textContent = codeText;
            window.highlightCode?.(code, codeText, fenceLang);
            pre.append(code);
            wrapBtn.addEventListener("click", () => {
                pre.classList.toggle("is-wrapped");
                wrapBtn.textContent = pre.classList.contains("is-wrapped") ? "Unwrap" : "Wrap";
            });
            copyCodeBtn.addEventListener("click", () => {
                void copyMessageText(codeText, copyCodeBtn);
            });
            headerBtns.append(wrapBtn, copyCodeBtn);
            header.append(langLabel, headerBtns);
            card.append(header, pre);
            fragment.append(card);
            continue;
        }
        const heading = /^(#{1,6})\s+(.+)$/.exec(line);
        if (heading) {
            const level = Math.min(6, heading[1].length);
            const h = document.createElement(`h${level}`);
            h.append(renderInlineMarkdown(heading[2].replace(/\s+#+\s*$/, "")));
            fragment.append(h);
            i++;
            continue;
        }
        if (isHr(line)) {
            fragment.append(document.createElement("hr"));
            i++;
            continue;
        }
        if (isQuote(line)) {
            const quoteLines = [];
            while (i < lines.length) {
                const qm = /^\s*>\s?(.*)$/.exec(lines[i]);
                if (!qm) {
                    break;
                }
                quoteLines.push(qm[1]);
                i++;
            }
            const bq = document.createElement("blockquote");
            bq.append(depth < 4 ? renderMarkdown(quoteLines.join("\n"), depth + 1) : document.createTextNode(quoteLines.join("\n")));
            fragment.append(bq);
            continue;
        }
        const firstList = listMatch(line);
        if (firstList) {
            const ordered = Boolean(firstList[3]);
            const baseIndent = firstList[1].length;
            const list = document.createElement(ordered ? "ol" : "ul");
            if (ordered && firstList[3] !== "1") {
                list.start = Number(firstList[3]);
            }
            while (i < lines.length) {
                const itemMatch = listMatch(lines[i]);
                if (!itemMatch) {
                    break;
                }
                const indent = itemMatch[1].length;
                const itemOrdered = Boolean(itemMatch[3]);
                if (indent < baseIndent || (indent === baseIndent && itemOrdered !== ordered)) {
                    break;
                }
                if (indent > baseIndent && list.lastElementChild && depth < 4) {
                    const nestedLines = [];
                    while (i < lines.length) {
                        const nm = listMatch(lines[i]);
                        if (nm && nm[1].length >= indent) {
                            nestedLines.push(lines[i].slice(indent));
                            i++;
                        } else if (!lines[i].trim()) {
                            break;
                        } else {
                            break;
                        }
                    }
                    list.lastElementChild.append(renderMarkdown(nestedLines.join("\n"), depth + 1));
                    continue;
                }
                const li = document.createElement("li");
                const itemLines = [itemMatch[4]];
                i++;
                while (i < lines.length) {
                    const next = lines[i];
                    if (!next.trim() || isFence(next) || isHeading(next) || isHr(next) || isQuote(next) || listMatch(next)) {
                        break;
                    }
                    itemLines.push(next.trim());
                    i++;
                }
                appendInlineLines(li, itemLines);
                list.append(li);
            }
            fragment.append(list);
            continue;
        }
        const paraLines = [line];
        i++;
        while (i < lines.length) {
            const next = lines[i];
            if (!next.trim() || isFence(next) || isHeading(next) || isHr(next) || isQuote(next) || listMatch(next)) {
                break;
            }
            paraLines.push(next);
            i++;
        }
        const p = document.createElement("p");
        appendInlineLines(p, paraLines);
        fragment.append(p);
    }
    return fragment;
}

function updateStreamingBubble(turn) {
    const node = messageList.querySelector(`[data-streaming-turn="${turn.id}"] .message-body`);
    if (node) {
        if (turn.streamingText) {
            node.replaceChildren(renderMarkdown(turn.streamingText));
        } else {
            const p = document.createElement("p");
            p.textContent = "Thinking…";
            node.replaceChildren(p);
        }
        conversation.scrollTop = conversation.scrollHeight;
    }
}

function interruptTextSends(clear = false) {
    if (!pendingTextTurns.size) {
        return;
    }
    for (const turn of pendingTextTurns.values()) {
        turn.controller?.abort();
        turn.controller = null;
        turn.streamingText = "";
        if (turn.state !== "failed" && turn.state !== "stopped") {
            if (turn.work) window.recordWork(turn, "Cancelled");
            turn.state = "stopped";
            turn.error = "Stopped. Retry when ready.";
        }
    }
    if (clear) {
        pendingTextTurns.clear();
    }
    showHistory(visibleMessages);
    syncSendButton();
}

function sendVoiceReply(message, voice, signal, current, onProgress) {
    return queueReply(async (generation) => {
        if (!current() || activeCall?.id !== voice.session || signal.aborted) return;
        const response = await fetch("/api/chat", {
            method: "POST",
            headers: { ...window.providerHeaders(), "Content-Type": "application/json" },
            body: JSON.stringify({ message, voice, frame:window.callFrame?.(), threadId: activeCall?.threadId || activeThreadId }),
            signal,
        });
        if (!response.ok) {
            throw new Error((await response.json()).error || "Could not start the voice reply.");
        }
        const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
        let buffer = "";
        let reply;
        try {
            while (current()) {
                const { value, done } = await reader.read();
                if (done || !current()) {
                    break;
                }
                const lines = (buffer + value).split("\n");
                buffer = lines.pop();
                for (const line of lines) {
                    const event = JSON.parse(line);
                    if (event.error) {
                        throw new Error(event.error);
                    }
                    if (typeof event.reply === "string") {
                        reply = event.reply;
                        onProgress({sources:event.sources || []});
                    } else {
                        onProgress(event);
                    }
                }
            }
        } finally {
            reader.releaseLock();
        }
        if (!current() || generation !== assistantGeneration) {
            return;
        }
        if (!reply) {
            throw new Error("The model did not finish the voice reply.");
        }
        void refreshProfile();
        return reply;
    }, current);
}

let readController;
function stopReading() {
    readController?.abort();
    readController = null;
    speech?.cancel();
    if (activeSpeechAudio) {
        try {
            activeSpeechAudio.pause();
            activeSpeechAudio.src = "";
        } catch {
            // Ignore audio teardown errors.
        }
        activeSpeechAudio = null;
    }
}

async function copyMessageText(text, button) {
    let copied = false;
    try {
        if (navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(text);
            copied = true;
        }
    } catch {
        // Fallback below.
    }
    if (!copied) {
        const helper = document.createElement("textarea");
        helper.value = text;
        helper.setAttribute("readonly", "");
        helper.style.position = "fixed";
        helper.style.opacity = "0";
        document.body.append(helper);
        helper.select();
        try {
            copied = document.execCommand("copy");
        } catch {
            copied = false;
        }
        helper.remove();
    }
    const label = button.querySelector("span") || button;
    const original = label.textContent;
    label.textContent = copied ? "Copied" : "Select text";
    setTimeout(() => {
        if (button.isConnected) {
            label.textContent = original;
        }
    }, 1800);
}

function makeActionButton(iconHref, label, onClick) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "message-action";
    button.title = label;
    button.setAttribute("aria-label", label);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "ui-icon");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", iconHref);
    svg.append(use);
    const span = document.createElement("span");
    span.textContent = label;
    button.append(svg, span);
    button.addEventListener("click", onClick);
    return button;
}

function formatFileSize(bytes) {
    if (typeof bytes !== "number" || bytes < 0) {
        return "";
    }
    if (bytes < 1024) {
        return `${bytes} B`;
    }
    if (bytes < 1024 * 1024) {
        return `${(bytes / 1024).toFixed(1)} KB`;
    }
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function setShareStatus(message, error = false) {
    if (!shareStatus) {
        return;
    }
    shareStatus.textContent = message;
    shareStatus.classList.toggle("error", error);
}

function openShareDialog(text) {
    if (!shareDialog || !shareText) {
        return;
    }
    shareText.value = text;
    setShareStatus("");
    if (shareNative) {
        shareNative.hidden = typeof navigator.share !== "function";
    }
    if (!shareDialog.open) {
        shareDialog.showModal();
    }
    shareText.focus();
    shareText.setSelectionRange(0, 0);
}

shareDialog?.addEventListener("click", (event) => {
    if (event.target === shareDialog) {
        shareDialog.close();
    }
});

shareCopy?.addEventListener("click", async () => {
    const text = shareText?.value || "";
    try {
        if (navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(text);
        } else {
            shareText.select();
            document.execCommand("copy");
        }
        setShareStatus("Copied selected message text.");
    } catch {
        shareText.select();
        setShareStatus("Press Ctrl+C to copy the selected text.", true);
    }
});

shareDownload?.addEventListener("click", () => {
    const text = shareText?.value || "";
    const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "message.txt";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setShareStatus("Exported selected text as message.txt.");
});

shareNative?.addEventListener("click", async () => {
    if (typeof navigator.share !== "function") {
        return;
    }
    try {
        await navigator.share({ text: shareText?.value || "" });
        setShareStatus("Shared selected message text.");
    } catch (error) {
        if (error?.name !== "AbortError") {
            setShareStatus("System share is unavailable; use Copy text or Download .txt.", true);
        }
    }
});

function clearReplyQuote() {
    activeReplyQuote = "";
    if (replyPreviewEl) {
        replyPreviewEl.hidden = true;
    }
    if (replyPreviewText) {
        replyPreviewText.textContent = "";
    }
    resizeComposer();
}

replyPreviewClose?.addEventListener("click", () => {
    clearReplyQuote();
    input?.focus();
});

function replyToMessage(text) {
    const snippetLines = String(text || "")
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean)
        .slice(0, 2);
    if (!snippetLines.length) {
        return;
    }
    let snippet = snippetLines.join(" ");
    if (snippet.length > 160) {
        snippet = `${snippet.slice(0, 157).trimEnd()}…`;
    }
    activeReplyQuote = snippet;
    if (replyPreviewEl && replyPreviewText) {
        replyPreviewText.textContent = snippet;
        replyPreviewEl.hidden = false;
    } else {
        const quoteBlock = `> ${snippet}\n\n`;
        const existing = input.value;
        if (!existing.startsWith(quoteBlock)) {
            input.value = existing ? `${quoteBlock}${existing}` : quoteBlock;
        }
    }
    resizeComposer();
    input.focus();
}

function renderGeneratedFiles(files) {
    const container = document.createElement("div");
    container.className = "generated-files";
    container.setAttribute("aria-label", "Generated files");
    for (const file of files) {
        const card = document.createElement("div");
        card.className = "generated-file-card";
        const header = document.createElement("div");
        header.className = "generated-file-header";

        const meta = document.createElement("div");
        meta.className = "generated-file-meta";
        const name = document.createElement("span");
        name.className = "generated-file-name";
        name.textContent = file.name;
        const size = document.createElement("span");
        size.className = "generated-file-size";
        size.textContent = formatFileSize(file.size);
        meta.append(name, size);

        const link = document.createElement("a");
        link.className = "generated-file-download";
        link.href = `/api/files/${encodeURIComponent(file.id)}`;
        link.download = file.name;
        link.setAttribute("aria-label", `Download ${file.name}`);
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.setAttribute("class", "ui-icon");
        svg.setAttribute("aria-hidden", "true");
        const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
        use.setAttribute("href", "#icon-download");
        svg.append(use);
        const dlLabel = document.createElement("span");
        dlLabel.textContent = "Download";
        link.append(svg, dlLabel);

        header.append(meta, link);
        card.append(header);

        if (file.mime?.startsWith("audio/")) {
            const audio = document.createElement("audio");
            audio.className = "file-audio";
            audio.controls = true;
            audio.preload = "metadata";
            audio.src = `/api/files/${encodeURIComponent(file.id)}?inline=1`;
            card.append(audio);
        } else if (file.mime?.startsWith("image/")) {
            const img = document.createElement("img");
            img.className = "file-preview";
            img.src = `/api/files/${encodeURIComponent(file.id)}?inline=1`;
            img.alt = file.name;
            img.loading = "lazy";
            card.append(img);
        }
        container.append(card);
    }
    return container;
}

function updateReactionsDisplay(message, bar, picker) {
    const reactions = Array.isArray(message.reactions) ? message.reactions : [];
    bar.replaceChildren(...reactions.map((emoji) => {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "reaction-chip is-active";
        chip.setAttribute("aria-label", `Remove ${emoji} reaction`);
        chip.textContent = emoji;
        chip.addEventListener("click", () => {
            void toggleReaction(message, emoji, bar, picker);
        });
        return chip;
    }));
    bar.hidden = reactions.length === 0;
    for (const vote of bar.parentNode?.querySelectorAll("[data-vote]") || []) {
        vote.setAttribute("aria-pressed", String(reactions.includes(vote.dataset.vote)));
    }
    if (picker) {
        for (const option of picker.querySelectorAll(".reaction-option")) {
            option.classList.toggle("is-active", reactions.includes(option.dataset.emoji));
        }
    }
}

async function toggleReaction(message, emoji, bar, picker) {
    try {
        const data = await request("/api/reactions", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ messageId: message.id, emoji }),
        });
        message.reactions = Array.isArray(data.reactions) ? data.reactions : [];
        updateReactionsDisplay(message, bar, picker);
    } catch (error) {
        showTurnStatus(error.message || "Could not update reaction.", true);
    }
}

function openInlineEdit(item, { key, initialText, attachments, onSubmit }) {
    editingKey = key;
    const existing = item.querySelector(".message-edit-form");
    if (existing) {
        existing.querySelector("textarea")?.focus();
        return;
    }
    const textNode = item.querySelector(":scope > p:not(.turn-status)");
    const actionsNode = item.querySelector(":scope > .message-actions");
    if (textNode) {
        textNode.hidden = true;
    }
    if (actionsNode) {
        actionsNode.hidden = true;
    }
    const editForm = document.createElement("form");
    editForm.className = "message-edit-form";
    const field = document.createElement("textarea");
    field.className = "message-edit-input";
    field.maxLength = input.maxLength;
    field.value = initialText;
    field.setAttribute("aria-label", "Edit message");
    const controls = document.createElement("div");
    controls.className = "message-edit-actions";
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "message-edit-cancel";
    cancelBtn.textContent = "Cancel";
    const submitBtn = document.createElement("button");
    submitBtn.type = "submit";
    submitBtn.textContent = "Resubmit";
    controls.append(cancelBtn, submitBtn);
    editForm.append(field, controls);
    cancelBtn.addEventListener("click", () => {
        editingKey = null;
        showHistory(visibleMessages);
    });
    editForm.addEventListener("submit", (event) => {
        event.preventDefault();
        const nextText = field.value.trim();
        if (!nextText && !attachments?.length) {
            showTurnStatus("Enter a message to resubmit.", true);
            field.focus();
            return;
        }
        editingKey = null;
        onSubmit(nextText);
    });
    item.append(editForm);
    field.focus();
    field.setSelectionRange(field.value.length, field.value.length);
}

function messageElement(message, index) {
    const { id, role, content, attachments, sources, files } = message;
    const item = document.createElement("li");
    item.classList.add("message", role);

    const author = document.createElement("strong");
    author.textContent = role === "user" ? "You" : assistantName;
    item.append(author);
    if (content) {
        if (role === "assistant") {
            const body = document.createElement("div");
            body.className = "message-body";
            body.append(renderMarkdown(content));
            item.append(body);
        } else {
            const quoteMatch = content.match(/^>\s*([^\n]+)\n\n([\s\S]*)$/);
            if (quoteMatch) {
                const quote = document.createElement("div");
                quote.className = "user-reply-quote";
                quote.textContent = quoteMatch[1];
                item.append(quote);
                const text = document.createElement("p");
                text.textContent = quoteMatch[2];
                item.append(text);
            } else {
                const text = document.createElement("p");
                text.textContent = content;
                item.append(text);
            }
        }
    }
    if (attachments?.length) {
        const list = document.createElement("ul");
        list.className = "sent-attachments";
        list.setAttribute("aria-label", "Sent attachments");
        list.replaceChildren(...attachments.map(({ name }) => {
            const file = document.createElement("li");
            file.textContent = name;
            return file;
        }));
        item.append(list);
    }
    if (files?.length) {
        item.append(renderGeneratedFiles(files));
    }
    if (sources?.length) {
        const list = document.createElement("ul");
        list.className = "message-sources";
        list.setAttribute("aria-label", "Dated sources");
        for (const source of sources) {
            const row = document.createElement("li");
            const link = document.createElement("a");
            link.textContent = source.title;
            if (!isSafeUrl(source.url)) continue;
            link.href = source.url;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            const time = document.createElement("time");
            time.dateTime = source.published || source.retrieved || "";
            time.textContent = (source.publisher || "") + (Number.isFinite(Date.parse(time.dateTime))
                ? (source.published && source.dateType !== "retrieved" ? " · " : " · checked ") + new Intl.DateTimeFormat(undefined, {dateStyle: "medium"}).format(new Date(time.dateTime)) : "");
            row.append(link, time);
            list.append(row);
        }
        item.append(list);
    }
    if (typeof index === "number") {
        let reactionBar = null;
        let reactionPicker = null;
        if (typeof id === "number") {
            reactionBar = document.createElement("div");
            reactionBar.className = "message-reactions";
            reactionBar.setAttribute("aria-label", "Reactions");
            reactionPicker = document.createElement("div");
            reactionPicker.className = "reaction-picker";
            reactionPicker.hidden = true;
            reactionPicker.setAttribute("role", "group");
            reactionPicker.setAttribute("aria-label", "Choose a reaction");
            for (const emoji of ALLOWED_REACTIONS) {
                const option = document.createElement("button");
                option.type = "button";
                option.className = "reaction-option";
                option.dataset.emoji = emoji;
                option.setAttribute("aria-label", `React with ${emoji}`);
                option.textContent = emoji;
                option.addEventListener("click", () => {
                    reactionPicker.hidden = true;
                    void toggleReaction(message, emoji, reactionBar, reactionPicker);
                });
                reactionPicker.append(option);
            }
            updateReactionsDisplay(message, reactionBar, reactionPicker);
            item.append(reactionBar);
        }
        const actions = document.createElement("div");
        actions.className = "message-actions";
        if (content) {
            actions.append(makeActionButton("#icon-reply", "Reply", () => {
                replyToMessage(content);
            }));
            actions.append(makeActionButton("#icon-copy", "Copy", (event) => {
                void copyMessageText(content, event.currentTarget);
            }));
            actions.append(makeActionButton("#icon-share", "Share", () => {
                openShareDialog(content);
            }));
        }
        if (typeof id === "number" && reactionPicker) {
            if (role === "assistant") {
                for (const [emoji,icon,label] of [["👍","up","Good response"],["👎","down","Bad response"]]) {
                    const vote = makeActionButton("#icon-"+icon, label, () =>
                        toggleReaction(message, emoji, reactionBar, reactionPicker));
                    vote.dataset.vote = emoji;
                    vote.setAttribute("aria-pressed", String(Boolean(message.reactions?.includes(emoji))));
                    actions.append(vote);
                }
            }
            const reactBtn = makeActionButton("#icon-react", "React", () => {
                const open = !reactionPicker.hidden;
                reactionPicker.hidden = open;
                reactBtn.setAttribute("aria-expanded", String(!open));
            });
            reactBtn.setAttribute("aria-expanded", "false");
            actions.append(reactBtn);
        }
        if (role === "user") {
            if ((message.versionCount || 1) > 1 && id) {
                const nav = document.createElement("div");
                nav.className = "message-version-nav";
                const activeV = message.activeVersion || message.versionCount;
                const prevBtn = document.createElement("button");
                prevBtn.type = "button";
                prevBtn.textContent = "‹";
                prevBtn.setAttribute("aria-label", "Previous prompt version");
                prevBtn.disabled = activeV <= 1;
                const counter = document.createElement("span");
                counter.textContent = `${activeV} / ${message.versionCount}`;
                const nextBtn = document.createElement("button");
                nextBtn.type = "button";
                nextBtn.textContent = "›";
                nextBtn.setAttribute("aria-label", "Next prompt version");
                nextBtn.disabled = activeV >= message.versionCount;
                const jumpVersion = async (v) => {
                    try {
                        const res = await request("/api/messages/version", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ messageId: id, version: v }),
                        });
                        if (Array.isArray(res?.messages)) {
                            showHistory(res.messages);
                        }
                    } catch (err) {
                        showTurnStatus(err.message || "Could not switch version.", true);
                    }
                };
                prevBtn.addEventListener("click", () => void jumpVersion(activeV - 1));
                nextBtn.addEventListener("click", () => void jumpVersion(activeV + 1));
                nav.append(prevBtn, counter, nextBtn);
                actions.append(nav);
            }
            const key = id ?? `idx-${index}`;
            actions.append(makeActionButton("#icon-edit", "Edit", () => {
                openInlineEdit(item, {
                    key,
                    initialText: content,
                    attachments,
                    onSubmit: (nextText) => {
                        submitTextTurn({
                            id: crypto.randomUUID(),
                            message: nextText,
                            attachments: [],
                            files: [],
                            displayAttachments: attachments || [],
                            reuseAttachmentsFrom: id ?? null,
                            editMessageId: id ?? null,
                        });
                    },
                });
            }));
        }
        if (role === "assistant") window.assistantActions?.(actions, content, index);
        if (actions.children.length) {
            item.append(actions);
        }
        if (reactionPicker) {
            item.append(reactionPicker);
        }
    }
    return item;
}

function formatChatTimestamp(iso) {
    if (!iso) {
        return "";
    }
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) {
        return "";
    }
    const now = new Date();
    const todayKey = now.toDateString();
    const yest = new Date(now);
    yest.setDate(now.getDate() - 1);
    const timePart = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(date);
    if (date.toDateString() === todayKey) {
        return `Today ${timePart}`;
    }
    if (date.toDateString() === yest.toDateString()) {
        return `Yesterday ${timePart}`;
    }
    const dayPart = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" }).format(date);
    return `${dayPart}, ${timePart}`;
}

function showHistory(messages) {
    visibleMessages = messages;
    for (const {requestId} of messages) {
        if (requestId) {
            pendingTextTurns.delete(requestId);
        }
    }
    const rendered = messages.map(messageElement);
    const byPosition = new Map();
    for (const card of savedCallCards) {
        const position = Math.min(card.after, rendered.length);
        if (!byPosition.has(position)) {
            byPosition.set(position, []);
        }
        byPosition.get(position).push(callEndedCard(card));
    }
    const items = [...(byPosition.get(0) || [])];
    let lastStampMs = 0;
    rendered.forEach((item, index) => {
        const msg = messages[index];
        if (msg?.role === "user" && msg.createdAt) {
            const ms = Date.parse(msg.createdAt);
            if (Number.isFinite(ms) && (!lastStampMs || ms - lastStampMs >= 15 * 60 * 1000)) {
                const stampLabel = formatChatTimestamp(msg.createdAt);
                if (stampLabel) {
                    const tsEl = document.createElement("li");
                    tsEl.className = "message-timestamp";
                    tsEl.textContent = stampLabel;
                    items.push(tsEl);
                    lastStampMs = ms;
                }
            }
        }
        items.push(item, ...(byPosition.get(index + 1) || []));
    });
    for (const turn of pendingTextTurns.values()) {
        items.push(pendingMessage(turn));
        if (turn.state === "sending" || turn.state === "queued") {
            const preview = document.createElement("li");
            preview.className = "message assistant";
            preview.dataset.streamingTurn = turn.id;
            const author = document.createElement("strong");
            author.textContent = assistantName;
            const body = document.createElement("div");
            body.className = "message-body";
            if (turn.streamingText) {
                body.append(renderMarkdown(turn.streamingText));
            } else {
                const thinking = document.createElement("p");
                thinking.textContent = "Thinking…";
                body.append(thinking);
            }
            preview.append(author, body);
            items.push(preview);
        }
    }
    messageList.replaceChildren(...items);
    const lastVisible = rendered[rendered.length - 1];
    if (lastVisible && lastVisible.classList.contains("user") && !pendingTextTurns.size) {
        const delivered = document.createElement("li");
        delivered.className = "delivered-note";
        delivered.textContent = "Delivered";
        messageList.append(delivered);
    }
    const isEmptyOxygenHome = items.length === 0 && (activeThreadId === "__draft__" || activeThreadId === "__temp__");
    document.body.classList.toggle("is-empty-home", isEmptyOxygenHome);
    const homeHero = document.querySelector("#home-hero");
    const homeHeroTitle = document.querySelector("#home-hero-title");
    const homeHeroSub = document.querySelector("#home-hero-sub");
    const homeSuggest = document.querySelector("#home-suggestions");
    if (homeHero) {
        homeHero.hidden = !isEmptyOxygenHome;
    }
    if (homeSuggest) {
        homeSuggest.hidden = !isEmptyOxygenHome;
    }
    if (isEmptyOxygenHome && homeHeroTitle) {
        if (activeThreadId === "__temp__") {
            homeHeroTitle.textContent = "Temporary chat";
            if (homeHeroSub) {
                homeHeroSub.textContent = "Messages here stay private and are not saved to history or memory.";
                homeHeroSub.hidden = false;
            }
        } else {
            homeHeroTitle.textContent = (typeof workMode !== "undefined" && workMode === "work")
                ? "What should we work on?"
                : "What's on your mind today?";
            if (homeHeroSub) {
                homeHeroSub.hidden = true;
            }
        }
    }
    const dotIntro = document.querySelector("#dot-intro");
    dotIntro.hidden = items.length > 0 || activeThreadId !== "dot";
    empty.hidden = items.length > 0 || isEmptyOxygenHome || !dotIntro.hidden;
    window.syncShell?.();
    conversation.scrollTop = conversation.scrollHeight;
    syncScrollBottom();
    syncSendButton();
}

function syncScrollBottom() {
    if (!scrollBottomBtn) {
        return;
    }
    const distance = conversation.scrollHeight - conversation.scrollTop - conversation.clientHeight;
    scrollBottomBtn.hidden = distance < 72;
}

conversation?.addEventListener("scroll", syncScrollBottom);
scrollBottomBtn?.addEventListener("click", () => {
    conversation.scrollTo({ top: conversation.scrollHeight, behavior: "smooth" });
});

function pendingMessage(turn) {
    const shownAttachments = turn.attachments?.length ? turn.attachments : (turn.displayAttachments || []);
    const item = messageElement({role: "user", content: turn.message, attachments: shownAttachments});
    item.dataset.pendingTurn = turn.id;
    const status = document.createElement("p");
    status.className = "turn-status";
    status.setAttribute("role", "status");
    if (turn.state === "queued") {
        status.textContent = "Queued";
    } else if (turn.state === "sending") {
        status.textContent = turn.work ? (turn.workStatus || "Queued") : "Sending…";
    } else if (turn.state === "stopped") {
        status.textContent = turn.error || "Stopped.";
    } else {
        status.classList.add("error");
        status.textContent = turn.error || "Send failed.";
    }
    item.append(status);
    if (turn.state === "failed" || turn.state === "stopped") {
        const actions = document.createElement("div");
        actions.className = "reply-actions";
        const retry = document.createElement("button");
        retry.type = "button";
        retry.textContent = "Retry";
        retry.addEventListener("click", () => {
            if (activeSendingTurn() || readingFiles) {
                showTurnStatus("Wait for the current turn or press Stop first.");
            } else if (turn.state === "failed" || turn.state === "stopped") {
                submitTextTurn(turn);
            }
        });
        const edit = document.createElement("button");
        edit.type = "button";
        edit.textContent = "Edit";
        edit.addEventListener("click", () => {
            openInlineEdit(item, {
                key: `pending-${turn.id}`,
                initialText: turn.message,
                attachments: shownAttachments,
                onSubmit: (nextText) => {
                    pendingTextTurns.delete(turn.id);
                    submitTextTurn({
                        ...turn,
                        id: crypto.randomUUID(),
                        message: nextText,
                        state: undefined,
                        error: "",
                        controller: null,
                    });
                },
            });
        });
        actions.append(retry, edit);
        if (turn.message) {
            const copy = document.createElement("button");
            copy.type = "button";
            copy.textContent = "Copy";
            copy.addEventListener("click", (event) => {
                void copyMessageText(turn.message, event.currentTarget);
            });
            actions.append(copy);
        }
        item.append(actions);
    }
    return item;
}

function formatCallDuration(seconds) {
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

function callEndedCard({session, duration, voice, typed, recap}) {
    if (callCardNodes.has(session)) {
        return callCardNodes.get(session);
    }
    const card = document.createElement("li");
    card.className = "call-ended";
    card.dataset.callSession = session;
    card.tabIndex = 0;
    card.setAttribute("role", "button");
    card.setAttribute("aria-label", `Call ended, ${formatCallDuration(duration)}, open transcript`);

    const head = document.createElement("div");
    head.className = "call-ended-head";
    const phoneSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    phoneSvg.setAttribute("class", "ui-icon");
    phoneSvg.setAttribute("aria-hidden", "true");
    const phoneUse = document.createElementNS("http://www.w3.org/2000/svg", "use");
    phoneUse.setAttribute("href", "#icon-phone");
    phoneSvg.append(phoneUse);

    const elapsed = document.createElement("time");
    elapsed.dateTime = `PT${duration}S`;
    elapsed.textContent = formatCallDuration(duration);
    const label = document.createElement("strong");
    label.textContent = "Call ended";
    head.append(phoneSvg, elapsed, " · ", label);

    const chevSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    chevSvg.setAttribute("class", "ui-icon call-ended-chevron");
    chevSvg.setAttribute("aria-hidden", "true");
    const chevUse = document.createElementNS("http://www.w3.org/2000/svg", "use");
    chevUse.setAttribute("href", "#icon-chevron-right");
    chevSvg.append(chevUse);

    const recapText = document.createElement("p");
    recapText.className = "call-recap";
    recapText.dir = "auto";
    recapText.setAttribute("aria-label", "Call recap");
    recapText.hidden = !recap;
    recapText.textContent = recap || "";

    card.append(head, chevSvg, recapText);
    const open = () => {
        if (typeof openCallTranscript === "function") {
            void openCallTranscript(session);
        }
    };
    card.addEventListener("click", open);
    card.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            open();
        }
    });
    callCardNodes.set(session, card);
    return card;
}

function setCallCards(cards) {
    const bySession = new Map(savedCallCards.map((card) => [card.session, card]));
    let added = false;
    for (const card of cards) {
        const previous = bySession.get(card.session);
        if (previous && !previous.recapPending && card.recapPending) {
            continue;
        }
        added ||= !previous;
        bySession.set(card.session, card);
        const recap = callCardNodes.get(card.session)?.querySelector(".call-recap");
        if (recap && card.recap !== previous?.recap) {
            recap.hidden = !card.recap;
            recap.textContent = card.recap || "";
        }
    }
    savedCallCards = [...bySession.values()].sort((left, right) => left.order - right.order);
    if (added) {
        showHistory(visibleMessages);
    }
    scheduleRecapPoll();
}

function scheduleRecapPoll() {
    if (pollingCallRecaps || !savedCallCards.some((card) => card.recapPending)) {
        return;
    }
    pollingCallRecaps = true;
    setTimeout(async () => {
        const generation = assistantGeneration;
        try {
            if (savedCallCards.some((card) => card.recapPending)) {
                const thread = activeThreadId;
                const data = await request(`/api/calls?thread=${encodeURIComponent(thread)}`);
                if (thread === activeThreadId && generation === assistantGeneration) {
                    setCallCards(data.calls);
                }
            }
        } catch {
            // The saved card stays visible if a status check fails.
        } finally {
            pollingCallRecaps = false;
            scheduleRecapPoll();
        }
    }, 1500);
}
function showTurnStatus(message, error = false) {
    turnStatus.textContent = message;
    turnStatus.classList.toggle("error", error);
}

function renderAttachments() {
    attach.disabled = readingFiles;
    attachmentArea.hidden = selectedFiles.length === 0;
    if (readingFiles) {
        setAttachmentMenu(false);
    }
    attachmentList.replaceChildren(...selectedFiles.map((file, index) => {
        const item = document.createElement("li");
        const name = document.createElement("span");
        name.textContent = file.name;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "×";
        remove.setAttribute("aria-label", `Remove ${file.name}`);
        remove.title = `Remove ${file.name}`;
        remove.disabled = readingFiles;
        remove.addEventListener("click", () => {
            selectedFiles.splice(index, 1);
            renderAttachments();
            (attachmentList.children[index]?.querySelector("button") || attach).focus();
        });
        if (/^image\/(png|jpeg|gif|webp|bmp)$/.test(file.type)) {
            const img = new Image();
            img.alt = file.name;
            img.width = img.height = 32;
            img.onload = img.onerror = () => URL.revokeObjectURL(img.src);
            img.src = URL.createObjectURL(file);
            item.append(img);
        }
        item.append(name, remove);
        return item;
    }));
    resizeComposer();
}

function validateFiles(files) {
    if (files.length > ATTACHMENT_LIMIT) {
        throw new Error(`Attach up to ${ATTACHMENT_LIMIT} files per message.`);
    }
    for (const file of files) {
        if (!file.name || file.name.length > 160 || /[\\/:\u0000-\u001f\u007f-\u009f]/.test(file.name)) {
            throw new Error("Use a short filename without path characters.");
        }
        if (/\.(doc|xls|ppt)$/i.test(file.name)) {
            throw new Error(`Legacy ${file.name.slice(file.name.lastIndexOf("."))} files are not supported. Save as .docx, .xlsx, .pptx, or .pdf.`);
        }
        if (!SUPPORTED_ATTACHMENT_EXT.test(file.name)) {
            throw new Error(`Unsupported file format for ${file.name}.`);
        }
        if (file.size <= 0) {
            throw new Error(`${file.name} is empty.`);
        }
        if (file.size > ATTACHMENT_UPLOAD_BYTES) {
            throw new Error(`${file.name} exceeds the 25 MiB limit.`);
        }
    }
}

async function loadAttachments(files) {
    const temporary = activeThreadId === "__temp__";
    validateFiles(files);
    const extracted = [];
    for (const file of files) {
        const response = await fetch("/api/attachments", {
            method: "POST",
            headers: {
                "Content-Type": "application/octet-stream",
                "X-File-Name": encodeURIComponent(file.name),
                ...(temporary ? {"X-Temporary": "1"} : {}),
            },
            body: file,
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(data.error || `Could not read ${file.name}.`);
        }
        extracted.push({
            name: data.name,
            content: data.content,
            ...(data.blobId ? { blobId: data.blobId } : {}),
        });
    }
    return extracted;
}

function clearAttachments() {
    selectedFiles = [];
    renderAttachments();
}

function restoreChatDraft({ message, files }) {
    if (message) {
        input.value = input.value ? `${message}\n${input.value}` : message;
    }
    if (files.length) {
        selectedFiles = [...files, ...selectedFiles];
        renderAttachments();
    }
    resizeComposer();
}

function setAttachmentMenu(open) {
    attachmentMenu.hidden = !open;
    attach.setAttribute("aria-expanded", String(open));
    if (open) {
        window.fitTools?.(attachmentMenu);
        attachmentMenu.scrollTop = 0;
        attachFiles.focus({preventScroll:true});
    }
}

attach.addEventListener("click", () => setAttachmentMenu(attachmentMenu.hidden));
attachFiles.addEventListener("click", () => {
    setAttachmentMenu(false);
    attach.focus();
    attachmentPicker.click();
});
attachmentControl.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !attachmentMenu.hidden) {
        event.preventDefault();
        setAttachmentMenu(false);
        attach.focus();
    }
});
attachmentControl.addEventListener("focusout", (event) => {
    if (!attachmentControl.contains(event.relatedTarget)) {
        setAttachmentMenu(false);
    }
});
document.addEventListener("pointerdown", (event) => {
    if (!attachmentControl.contains(event.target)) {
        setAttachmentMenu(false);
    }
});
attachmentPicker.addEventListener("change", () => {
    const files = [...selectedFiles, ...attachmentPicker.files];
    attachmentPicker.value = "";
    try {
        validateFiles(files);
        selectedFiles = files;
        renderAttachments();
        showTurnStatus("");
    } catch (error) {
        showTurnStatus(error.message, true);
    }
});

function fitComposerToViewport() {
    const viewport = window.visualViewport;
    const narrow = matchMedia("(max-width: 42rem)").matches;
    if (narrow && viewport?.scale === 1 && form.contains(document.activeElement)) {
        document.documentElement.style.setProperty("--chat-viewport", `${viewport.height}px`);
    } else {
        document.documentElement.style.removeProperty("--chat-viewport");
    }
    resizeComposer();
}

window.visualViewport?.addEventListener("resize", fitComposerToViewport);
window.addEventListener("resize", resizeComposer);
form.addEventListener("focusin", fitComposerToViewport);
form.addEventListener("focusout", () => requestAnimationFrame(fitComposerToViewport));

input.addEventListener("input", resizeComposer);
input.addEventListener("compositionstart", () => {
    composing = true;
});

input.addEventListener("compositionend", () => {
    composing = false;
});

input.addEventListener("keydown", (event) => {
    // Some IMEs report 229 on the Enter that commits a composition.
    if (event.key !== "Enter" || (window.prefs?.sendShortcut === "Ctrl + Enter" && !event.ctrlKey && !event.metaKey) || event.shiftKey || composing || event.isComposing || event.keyCode === 229) {
        return;
    }
    event.preventDefault();
    if (activeSendingTurn()) {
        showTurnStatus("Wait for the reply or press Stop first.");
        return;
    }
    if (!event.repeat && !send.disabled) {
        form.requestSubmit();
    }
});

send.addEventListener("click", (event) => {
    if (activeSendingTurn()) {
        event.preventDefault();
        stopPendingTurn();
    }
});

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (activeSendingTurn()) {
        stopPendingTurn();
        return;
    }
    const epoch = threadEpoch;
    const rawMessage = input.value.trim();
    const files = [...selectedFiles];
    if ((!rawMessage && !files.length) || send.disabled || composing) {
        return;
    }
    const message = activeReplyQuote ? `> ${activeReplyQuote}\n\n${rawMessage}` : rawMessage;
    if (assistantPaused) {
        showTurnStatus("The assistant is paused. Choose Resume in Assistant actions.", true);
        return;
    }
    if (activeThreadId === "dot" && !files.length && !activeReplyQuote && window.offerDotTask?.(rawMessage)) return;
    const generation = assistantGeneration;
    input.readOnly = true;
    readingFiles = true;
    if (files.length) {
        showTurnStatus("Reading attachments…");
    }
    syncSendButton();
    renderAttachments();
    try {
        const attachments = files.length ? await loadAttachments(files) : [];
        if (epoch !== threadEpoch || generation !== assistantGeneration || assistantPaused) {
            return;
        }
        if (submitTextTurn({id: crypto.randomUUID(), message, attachments, files})) {
            window.clearSentDraft?.();
            input.value = "";
            clearReplyQuote();
            clearAttachments();
            resizeComposer();
        }
    } catch (error) {
        showTurnStatus(error.message, true);
    } finally {
        readingFiles = false;
        renderAttachments();
        input.readOnly = false;
        syncSendButton();
        input.focus();
    }
});

function closeSidebarPopovers() {
    if (sidebarMoreMenu) {
        sidebarMoreMenu.hidden = true;
        sidebarMoreBtn?.setAttribute("aria-expanded", "false");
    }
    if (organizeMenu) {
        organizeMenu.hidden = true;
    }
    if (threadContextMenu) {
        threadContextMenu.hidden = true;
        contextTargetConv = null;
    }
}

function renderThreadRow(conv) {
    const row = document.createElement("li");
    row.className = "thread-row" + (conv.id === activeThreadId ? " is-active" : "");
    const selectBtn = document.createElement("button");
    selectBtn.type = "button";
    selectBtn.className = "thread-select";
    const titleSpan = document.createElement("span");
    titleSpan.className = "thread-title-text";
    titleSpan.textContent = (conv.space && conv.space !== "General") ? `${conv.title} · ${conv.space}` : conv.title;
    selectBtn.append(titleSpan);
    if (conv.pinned || conv.locked) {
        const badges = document.createElement("span");
        badges.className = "thread-badges";
        if (conv.pinned) {
            badges.innerHTML += '<svg class="ui-icon" aria-label="Pinned"><use href="#icon-pin"/></svg>';
        }
        if (conv.locked) {
            badges.innerHTML += '<svg class="ui-icon" aria-label="Locked"><use href="#icon-lock"/></svg>';
        }
        selectBtn.append(badges);
    }
    selectBtn.addEventListener("click", () => {
        closeSidebarPopovers();
        void switchThread(conv.id);
    });
    const moreBtn = document.createElement("button");
    moreBtn.type = "button";
    moreBtn.className = "thread-more-btn";
    moreBtn.setAttribute("aria-label", `Actions for ${conv.title}`);
    moreBtn.title = "More actions";
    moreBtn.textContent = "⋯";
    moreBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        openThreadContextMenu(conv, row);
    });
    row.append(selectBtn, moreBtn);
    return row;
}

function openThreadContextMenu(conv, anchorRow) {
    if (!threadContextMenu) {
        return;
    }
    const alreadySame = !threadContextMenu.hidden && contextTargetConv?.id === conv.id;
    closeSidebarPopovers();
    if (alreadySame) {
        return;
    }
    contextTargetConv = conv;
    const pinLabel = threadContextMenu.querySelector("[data-ctx-pin-label]");
    const lockLabel = threadContextMenu.querySelector("[data-ctx-lock-label]");
    if (pinLabel) {
        pinLabel.textContent = conv.pinned ? "Unpin" : "Pin";
    }
    if (lockLabel) {
        lockLabel.textContent = conv.locked ? "Unlock" : "Lock";
    }
    const delBtn = threadContextMenu.querySelector('[data-ctx="delete"]');
    if (delBtn) {
        delBtn.disabled = Boolean(conv.locked);
    }
    threadContextMenu.querySelector('[data-ctx="archive"] span').textContent = conv.archived ? "Restore" : "Archive";
    const rect = anchorRow.getBoundingClientRect();
    threadContextMenu.style.top = Math.max(6, Math.min(innerHeight - 310, rect.bottom + 4)) + "px";
    threadContextMenu.style.left = Math.max(6, Math.min(innerWidth - 224, anchorRow === threadHeaderTitle ? rect.left : rect.right - 24)) + "px";
    threadContextMenu.hidden = false;
}

async function runThreadAction(action, conv, extra = {}) {
    if (!conv) {
        return;
    }
    const data = await request("/api/conversations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, id: conv.id, ...extra }),
    });
    threadListData = data.conversations || threadListData;
    if (action === "delete") window.forgetDraft?.(conv.id);
    if (action === "delete" && activeThreadId === conv.id) {
        await switchThread("__draft__");
    } else if (action === "archive" && extra.archived && activeThreadId === conv.id) {
        await switchThread("__draft__");
    } else {
        renderFilteredConversations();
        syncLockState();
    }
}

function syncLockState() {
    const activeMeta = threadListData.find((c) => c.id === activeThreadId);
    const locked = Boolean(activeMeta?.locked);
    if (input) {
        input.disabled = !chatReady || locked;
        input.placeholder = locked ? "This chat is locked. Unlock it from the sidebar menu to reply." : "Send a message";
    }
    window.syncShell?.();
    syncSendButton();
}

function renderFilteredConversations() {
    if (!threadListEl) {
        return;
    }
    const query = (sidebarSearchInput?.value || "").trim().toLowerCase();
    let chats = threadListData.filter((item) => item.id !== "dot");
    if (!showArchivedThreads) {
        chats = chats.filter((item) => !item.archived);
    }
    if (sidebarFilter === "pinned") {
        chats = chats.filter((item) => item.pinned);
    } else if (sidebarFilter === "locked") {
        chats = chats.filter((item) => item.locked);
    }
    if (query) {
        chats = chats.filter((item) =>
            (item.title || "").toLowerCase().includes(query) ||
            (item.space || "").toLowerCase().includes(query));
    }
    if (sidebarSort === "name") {
        chats.sort((a, b) => (b.pinned - a.pinned) || (a.title || "").localeCompare(b.title || ""));
    }
    dotModeBtn?.classList.toggle("is-active", activeThreadId === "dot");
    threadListEl.replaceChildren(...chats.map(renderThreadRow));
    window.renderProjects?.();
}

async function loadConversations() {
    if (!threadListEl) {
        return;
    }
    try {
        const data = await request("/api/conversations");
        threadListData = data.conversations || [];
        renderFilteredConversations();
        syncLockState();
    } catch {
        // Keep chat operational if sidebar fails to refresh.
    }
}

async function switchThread(threadId) {
    const epoch = ++threadEpoch;
    interruptTextSends(true);
    if (!activeCall) stopReading();
    clearReplyQuote();
    clearAttachments();
    showTurnStatus("");
    window.changeDraft?.(threadId);
    window.draftProject = "";
    if (typeof closeSpaceView === "function") {
        closeSpaceView();
    }
    if (activeThreadId !== threadId) window.tempPersonalized = false;
    activeThreadId = threadId || "dot";
    window.dispatchEvent(new Event("threadchange"));
    const isDot = activeThreadId === "dot";
    const isDraft = activeThreadId === "__draft__";
    const isTemp = activeThreadId === "__temp__";
    document.body.classList.toggle("chat-thread-mode", !isDot);
    dotModeBtn?.classList.toggle("is-active", isDot);
    const modeSwitch = document.querySelector("#mode-switch");
    const tempBtn = document.querySelector("#temp-chat-btn");
    if (modeSwitch) {
        modeSwitch.hidden = isDot;
    }
    if (tempBtn) {
        tempBtn.hidden = isDot;
        tempBtn.setAttribute("aria-pressed", String(isTemp));
    }
    const meta = threadListData.find((c) => c.id === activeThreadId);
    if (threadHeaderTitle) {
        threadHeaderTitle.textContent = isDot ? "" : (isTemp ? "Temporary chat" : (isDraft ? "New chat" : (meta?.title || "New chat")));
        threadHeaderTitle.hidden = isDot;
    }
    if (empty) {
        empty.textContent = isTemp
            ? "Temporary chat — messages here are not saved to history or memory."
            : `Your conversation with ${isDot ? assistantName : "Oxygen"} will appear here.`;
    }
    if (typeof syncCallSurface === "function") {
        syncCallSurface();
    }
    closeMobileSidebar();
    callCardNodes.clear();
    savedCallCards = [];
    if (isDraft || isTemp) {
        showHistory([]);
        syncLockState();
        renderFilteredConversations();
        if (!matchMedia("(max-width:42rem)").matches) input?.focus();
        else input?.blur();
        return;
    }
    showHistory([]);
    try {
        const data = await request(`/api/history?thread=${encodeURIComponent(activeThreadId)}`);
        if (epoch !== threadEpoch) return;
        savedCallCards = data.calls || [];
        showHistory(data.messages || []);
        scheduleRecapPoll();
    } catch {
        showTurnStatus("Could not switch conversation.", true);
    }
    await loadConversations();
    if (!matchMedia("(max-width:42rem)").matches) input?.focus();
}

function closeMobileSidebar() {
    document.body.classList.remove("mobile-sidebar-open");
    if (sidebarBackdrop) {
        sidebarBackdrop.hidden = true;
    }
    closeSidebarPopovers();
}

function toggleSidebar() {
    closeSidebarPopovers();
    if (matchMedia("(max-width: 42rem)").matches) {
        const nextOpen = !document.body.classList.contains("mobile-sidebar-open");
        document.body.classList.toggle("mobile-sidebar-open", nextOpen);
        if (sidebarBackdrop) {
            sidebarBackdrop.hidden = !nextOpen;
        }
    } else {
        document.body.classList.toggle("sidebar-collapsed");
        window.saveSidebar?.();
    }
}

sidebarToggle?.addEventListener("click", toggleSidebar);
sidebarCloseBtn?.addEventListener("click", toggleSidebar);
sidebarBackdrop?.addEventListener("click", closeMobileSidebar);

sidebarSearchBtn?.addEventListener("click", () => {
    if (!sidebarSearchWrap) {
        return;
    }
    const open = sidebarSearchWrap.hidden;
    sidebarSearchWrap.hidden = !open;
    if (open) {
        sidebarSearchInput?.focus();
    } else if (sidebarSearchInput) {
        sidebarSearchInput.value = "";
        renderFilteredConversations();
    }
});

sidebarSearchInput?.addEventListener("input", renderFilteredConversations);

sidebarMoreBtn?.addEventListener("click", (event) => {
    event.stopPropagation();
    const willOpen = sidebarMoreMenu?.hidden;
    closeSidebarPopovers();
    if (sidebarMoreMenu && willOpen) {
        sidebarMoreMenu.hidden = false;
        sidebarMoreBtn.setAttribute("aria-expanded", "true");
    }
});

document.querySelector("#more-contact-btn")?.addEventListener("click", () => {
    closeSidebarPopovers();
    closeMobileSidebar();
    document.querySelector("#contact-dialog")?.showModal();
});

recentsToggleBtn?.addEventListener("click", () => {
    if (threadListEl) {
        threadListEl.hidden = !threadListEl.hidden;
    }
});

recentsOrganizeBtn?.addEventListener("click", (event) => {
    event.stopPropagation();
    const willOpen = organizeMenu?.hidden;
    closeSidebarPopovers();
    if (organizeMenu && willOpen) {
        organizeMenu.hidden = false;
    }
});

organizeMenu?.addEventListener("click", (event) => {
    const btn = event.target.closest("button");
    if (!btn) {
        return;
    }
    if (btn.dataset.sort) {
        sidebarSort = btn.dataset.sort;
    } else if (btn.dataset.filter) {
        sidebarFilter = btn.dataset.filter;
    } else if (btn.id === "filter-archived-btn") {
        showArchivedThreads = !showArchivedThreads;
        btn.classList.toggle("is-selected", showArchivedThreads);
        btn.textContent = showArchivedThreads ? "Hide archived" : "Show archived";
    }
    for (const option of organizeMenu.querySelectorAll("[data-sort]")) {
        option.classList.toggle("is-selected", option.dataset.sort === sidebarSort);
    }
    for (const option of organizeMenu.querySelectorAll("[data-filter]")) {
        option.classList.toggle("is-selected", option.dataset.filter === sidebarFilter);
    }
    renderFilteredConversations();
    closeSidebarPopovers();
});

threadContextMenu?.addEventListener("click", async (event) => {
    const btn = event.target.closest("button[data-ctx]");
    const conv = contextTargetConv;
    if (!btn || !conv) {
        return;
    }
    const ctx = btn.dataset.ctx;
    closeSidebarPopovers();
    try {
        if (ctx === "pin") {
            await runThreadAction("pin", conv, { pinned: !conv.pinned });
        } else if (ctx === "lock") {
            await runThreadAction("lock", conv, { locked: !conv.locked });
        } else if (ctx === "rename") {
            const nextTitle = await window.chatPrompt("Rename chat", conv.title, "Save");
            if (nextTitle && nextTitle.trim()) {
                await runThreadAction("rename", conv, { title: nextTitle.trim() });
                if (activeThreadId === conv.id && threadHeaderTitle) {
                    threadHeaderTitle.textContent = nextTitle.trim();
                }
            }
        } else if (ctx === "share") {
            const hist = await request(`/api/history?thread=${encodeURIComponent(conv.id)}`);
            const exportText = (hist.messages || [])
                .map((m) => `${m.role === "user" ? "You" : assistantName}: ${m.content}`)
                .join("\n\n");
            openShareDialog(exportText || conv.title);
        } else if (ctx === "space") {
            const space = await window.chatPrompt("Move to project", conv.space, "Move", true);
            if (space !== null) {
                await runThreadAction("move", conv, { space: space.trim() });
            }
        } else if (ctx === "archive") {
            await runThreadAction("archive", conv, { archived: !conv.archived });
        } else if (ctx === "link") {
            const link = new URL("/", location.origin);
            link.searchParams.set("thread", conv.id);
            await navigator.clipboard.writeText(link.href);
            showTurnStatus("Private link copied. Sign in with this account to open it.");
        } else if (ctx === "delete" && await window.chatConfirm("Delete chat?", conv.title)) {
            await runThreadAction("delete", conv);
        }
    } catch (error) {
        showTurnStatus(error.message, true);
    }
});

document.addEventListener("click", (event) => {
    if (!event.target.closest("#sidebar-more-menu, #sidebar-more-btn, #organize-menu, #recents-organize-btn, #thread-context-menu, .thread-more-btn")) {
        closeSidebarPopovers();
    }
});

async function createAndOpenNewChat() {
    closeSidebarPopovers();
    await switchThread("__draft__");
}

newChatBtn?.addEventListener("click", () => void createAndOpenNewChat());
recentsNewBtn?.addEventListener("click", () => void createAndOpenNewChat());

dotModeBtn?.addEventListener("click", () => {
    closeSidebarPopovers();
    void switchThread("dot");
});

document.querySelector("#menu-create-image")?.addEventListener("click", () => {
    setAttachmentMenu(false);
    if (input) {
        if (!input.value.trim()) {
            input.value = "Generate an image of ";
        }
        resizeComposer();
        syncSendButton();
        input.focus();
        input.setSelectionRange(input.value.length, input.value.length);
    }
});

async function start() {
    const statusRequest = request("/api/status");
    const [status] = await Promise.allSettled([statusRequest, loadConversations()]);
    await window.prefsReady;
    if (status.status === "fulfilled") window.setPersonalProvider?.(status.value.personal);
    const requested = new URLSearchParams(location.search).get("thread");
    const target = new URLSearchParams(location.search).get("view") === "new" ? "__draft__"
        : requested === "dot" ? "dot" : threadListData.find(c => c.id === requested)?.id;
    if (!threadEpoch) {
        await switchThread(target || (window.prefs?.workspace === "Dot" ? "dot" : "__draft__"));
        if (!target && window.prefs?.workspace === "Work") document.querySelector('[data-work-mode="work"]').click();
        if (!target && window.prefs?.workspace === "Space") sidebarSpaceBtn.click();
    }
    if (status.status === "fulfilled") {
        modelStatus.textContent = status.value.message;
        if (status.value.download) {
            download.href = status.value.download;
            download.hidden = false;
        }
        if (status.value.ready) {
            chatReady = true;
            syncLockState();
            resizeComposer();
        } else if (!status.value.ready) {
            showTurnStatus("No model available. Choose a model or configure a provider in the composer.", true);
        }
    } else {
        modelStatus.textContent = "Could not check the model. Make sure the app is running, then reload.";
        showTurnStatus("No model available. Choose a model or configure a provider in the composer.", true);
    }
}

// Start discovering voices before the first click. Playback always rechecks the list.
speech?.getVoices();
window.addEventListener("DOMContentLoaded", start);
