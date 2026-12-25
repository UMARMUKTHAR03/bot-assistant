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
let assistantName = "TOD";
let assistantGeneration = 0;
let workspaceSessionBlocked = false;
const workspaceSessionAbort = new AbortController();
const workspaceSessionContext = window.account?.sessionContext;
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
// Full-page navigation is independent of the selected conversation. A view
// chosen while the initial requests load must win over startup preferences.
let workspaceViewEpoch = 0;
// History may settle after the user has already operated another control
// inside the same view. Track intent, not key values or event targets.
let focusIntentEpoch = 0;
const noteFocusIntent = () => { ++focusIntentEpoch; };
for (const event of ["pointerdown", "keydown", "click", "focusin"]) {
    document.addEventListener(event, noteFocusIntent, {capture:true, passive:true});
}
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
let contextTargetRow = null;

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
    window.syncStudyMode?.();
    window.syncPlanMode?.();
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
        send.disabled = !chatReady || assistantPaused || readingFiles || inDictation;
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
    const compact = matchMedia("(min-width:42.01rem)").matches &&
        document.body.classList.contains("phone-home") && document.body.classList.contains("is-empty-home") &&
        !input.closest(".composer-stack").classList.contains("expanded");
    input.style.height = `${Math.max(compact ? 26 : 34, target)}px`;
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
        pendingReply.generation === assistantGeneration && pendingReply.shouldSend() && pendingReply.visible();
    for (const indicator of document.querySelectorAll(".assistant-thinking")) {
        indicator.hidden = !thinking;
    }
}

function requireWorkspaceSignIn(signIn) {
    if (workspaceSessionBlocked) return;
    workspaceSessionBlocked = true;
    // Retire this document rather than changing its account identity. Delayed
    // work must not update the new account if another tab signs in meanwhile.
    document.documentElement.classList.add("workspace-session-required");
    workspaceSessionAbort.abort();
    assistantGeneration++;
    threadEpoch++;
    chatReady = false;
    for (const turn of pendingTextTurns.values()) turn.controller?.abort();
    // Stop media without saving an ended-call record under a different session.
    const cleanup = [() => cancelMic(), () => endCall(false, false),
        () => stopReading(), () => window.closeSkydive?.(),
        () => window.dispatchEvent(new Event("threadchange"))];
    for (const stop of cleanup) { try { stop(); } catch {} }
    for (const modal of document.querySelectorAll("dialog[open]")) modal.close();
    const panel = document.createElement("main");
    panel.id = "workspace-session-recovery";
    panel.setAttribute("aria-labelledby", "workspace-session-title");
    const title = document.createElement("h1");
    title.id = "workspace-session-title";
    title.textContent = "Sign in to ChatTPG again";
    const explanation = document.createElement("p");
    explanation.textContent = "Your workspace session expired or changed. This page is locked. Sign in again to continue, or reload if you already signed in in another tab. Unsaved work may be lost.";
    const login = document.createElement("a");
    login.href = signIn === "/auth/firebase/login" ? signIn : "/";
    login.textContent = "Sign in again";
    const reload = document.createElement("a");
    reload.href = "/";
    reload.textContent = "Reload workspace";
    for (const link of [login, reload]) link.addEventListener("click", event => {
        event.preventDefault();
        location.replace(link.href);
    });
    panel.append(title, explanation, login, reload);
    document.body.append(panel);
    document.title = "Sign in to ChatTPG again";
    login.focus();
}

// A no-referrer document policy can serialize Origin as null for non-GET
// same-origin Fetch (WHATWG Fetch §3.2). Keep the exact server origin gate;
// send only the origin root as referrer, never a thread or credential URL.
async function workspaceFetch(path, options={}) {
    if (workspaceSessionBlocked) throw new Error("Sign in again to continue.");
    const method=String(options.method || "GET").toUpperCase();
    if(new URL(path,location.href).origin!==location.origin) throw Error("Workspace requests must stay on the ChatTPG origin.");
    const opts={...options};
    if (workspaceSessionContext) {
        opts.headers = new Headers(options.headers);
        opts.headers.set("X-Oxygen-Workspace-Context",workspaceSessionContext);
    }
    // A shared abort cancels any old response stream when one request proves
    // that the session has ended. Preserve caller cancellation too.
    if (!opts.signal) opts.signal = workspaceSessionAbort.signal;
    else if (typeof AbortSignal.any === "function") opts.signal = AbortSignal.any([opts.signal, workspaceSessionAbort.signal]);
    if (method!=="GET" && method!=="HEAD") Object.assign(opts,{mode:"same-origin",credentials:"same-origin",redirect:"error",
        referrerPolicy:"same-origin",referrer:location.origin+"/"});
    const response = await fetch(path,opts);
    if (path === "/auth/logout" && method === "POST" && response.ok) {
        // Retire media before navigation and notify other same-origin tabs;
        // send no credentials, account IDs or call contents over storage.
        try { endCall(false,false); } catch {}
        signalWorkspaceSessionChange("logout");
    }
    if (response.status === 401 && response.headers.has("X-Oxygen-Sign-In")) {
        requireWorkspaceSignIn(response.headers.get("X-Oxygen-Sign-In"));
    }
    if (workspaceSessionBlocked) throw new Error("Sign in again to continue.");
    return response;
}

// Catch a stale document even when the user has left it on an idle screen.
// Do not treat ordinary offline/unavailable/provider responses as logout.
function signalWorkspaceSessionChange(reason = "check") {
    try { localStorage.setItem("chattpg-workspace-changed", reason + ":" + crypto.randomUUID()); } catch {}
}
if (workspaceSessionContext) {
    let checkingWorkspaceSession = false, repeatSessionCheck = false;
    const checkWorkspaceSession = async (force = false) => {
        if (workspaceSessionBlocked || (force !== true && document.hidden && !window.todBackgroundAudioActive?.())) return;
        if (checkingWorkspaceSession) {
            if (force === true) repeatSessionCheck = true;
            return;
        }
        checkingWorkspaceSession = true;
        try { await workspaceFetch("/api/session", {cache:"no-store"}); }
        catch {} finally {
            checkingWorkspaceSession = false;
            if (repeatSessionCheck) { repeatSessionCheck = false; void checkWorkspaceSession(true); }
        }
    };
    window.addEventListener("storage", e => {
        if (e.key !== "chattpg-workspace-changed") return;
        // On a completed logout, stop local media immediately, even if a
        // previous session probe is in flight. Only the server may lock auth.
        if (e.newValue?.startsWith("logout:") && typeof endCall === "function") endCall(false,false);
        void checkWorkspaceSession(true);
    });
    signalWorkspaceSessionChange(); // A new signed-in document may have replaced this tab's account.
    window.addEventListener("pageshow", checkWorkspaceSession);
    window.addEventListener("focus", checkWorkspaceSession);
    document.addEventListener("visibilitychange", checkWorkspaceSession);
    setInterval(checkWorkspaceSession, 30_000);
}
async function request(path, options) {
    const response = await workspaceFetch(path, options);
    const data = await response.json();
    if (!response.ok) {
        const error = new Error(data.error || "The local server could not complete this request.");
        error.status = response.status;
        // The shared free search service may supply a bounded retry hint.
        // Preserve it for the explicit browser search UI, never auto-retry.
        if (response.status === 429 && Number.isInteger(data.retryAfter) && data.retryAfter > 0 && data.retryAfter <= 86400)
            error.retryAfter = data.retryAfter;
        throw error;
    }
    return data;
}

function queueReply(send, shouldSend = () => true, visible = () => true) {
    const generation = assistantGeneration;
    const turn = chatTail.then(async () => {
        if (!shouldSend() || assistantPaused || generation !== assistantGeneration) {
            return;
        }
        pendingReply = {generation, shouldSend, visible};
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
    if (window.studyChanging?.()) {showTurnStatus("Wait for the Study setting to finish saving.");return false;}
    turn.studyMode = window.studyForThisTurn?.();
    turn.threadId ??= activeThreadId;
    turn.project ??= window.draftProject;
    if (turn.projectId === undefined) turn.projectId = window.draftProjectId || null;
    turn.work ??= !turn.studyMode && !turn.planOnly && !["dot", "__temp__"].includes(turn.threadId) &&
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
    // Preserve the server’s actual provider or quota error in hosted and local mode.
    return error.message || "Send failed. Retry or edit.";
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
            const openRouter=window.personalProvider?.provider==="openrouter";
            if(openRouter && (turn.attachments?.length || turn.reuseAttachmentsFrom || turn.editMessageId || turn.studyMode || turn.planOnly))
                throw new Error("OpenRouter free sends only the current typed message. Disconnect for files, editing, Study or Plan.");
            const payload = {
                message: turn.message,
                openRouterCurrentTurn: openRouter ? true : undefined,
                attachments: turn.attachments,
                requestId: turn.id,
                generation,
                threadId: turn.threadId,
                draftProject: turn.threadId === "__draft__" ? (turn.project || "General") : undefined,
                draftProjectId: turn.threadId === "__draft__" ? turn.projectId : undefined,
                personalized: !openRouter && turn.threadId === "__temp__" && window.tempPersonalized === true,
                temporaryContext: !openRouter && turn.threadId === "__temp__" ? visibleMessages.slice(-12).map(({role,content}) => ({role,content})) : undefined,
                studyMode:turn.studyMode,
                planOnly:turn.planOnly === true,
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
            const response = await workspaceFetch("/api/chat", {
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
            window.draftProject = "";
            window.draftProjectId = null;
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

// These controls operate on rendered cells, never execute model-supplied HTML/code.
function tableRows(table) {
    return Array.from(table.rows, row => Array.from(row.cells, cell => cell.textContent.trim()));
}

function tableTSV(rows) {
    return rows.map(row => row.map(value => {
        const clean = value.replace(/[\t\r\n]/g, " ").trim();
        // Spreadsheet paste should not turn an untrusted answer into a formula.
        const numeric = /^[+-]?\d+(?:\.\d+)?$/.test(clean);
        return /^[=+\-@]/.test(clean) && !numeric ? "'" + clean : clean;
    }).join("\t")).join("\n");
}

function tableButton(text, action) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = text;
    button.className = "md-table-btn";
    button.addEventListener("click", action);
    return button;
}

async function copyTable(rows, button) {
    const text = tableTSV(rows);
    let copied = false;
    try {
        if (navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(text);
            copied = true;
        }
    } catch {}
    if (!copied) {
        const helper = document.createElement("textarea");
        helper.value = text; helper.readOnly = true;
        helper.style.position = "fixed"; helper.style.opacity = "0";
        (button.closest("dialog") || document.body).append(helper);
        helper.select();
        try { copied = document.execCommand("copy"); } catch {}
        helper.remove();
        if (button.isConnected) button.focus();
    }
    const status = button.parentElement?.querySelector("[role=status]");
    if (status) status.textContent = copied ? "Table copied" : "Copy unavailable; select the table text.";
}

function expandTable(table, opener) {
    const dialog = document.createElement("dialog");
    dialog.className = "settings-dialog md-table-dialog";
    dialog.setAttribute("aria-label", "Expanded table");
    const header = document.createElement("div");
    header.className = "dialog-header-row";
    const title = document.createElement("h2"); title.textContent = "Table";
    const close = tableButton("Close", () => dialog.close());
    header.append(title,close);
    const controls = document.createElement("div"); controls.className = "md-table-actions";
    const status = document.createElement("span"); status.setAttribute("role","status");
    const rows = tableRows(table);
    const copy = tableButton("Copy table", () => void copyTable(rows, copy));
    controls.append(copy,status);
    const scroller = document.createElement("div"); scroller.className = "md-table";
    const clone = table.cloneNode(true);
    scroller.append(clone);
    dialog.append(header,controls,scroller);
    const leave = () => { if (dialog.open) dialog.close(); };
    window.addEventListener("threadchange",leave);
    dialog.addEventListener("close", () => {
        window.removeEventListener("threadchange",leave);
        dialog.remove();
        if (opener.isConnected) opener.focus({preventScroll:true});
    },{once:true});
    document.body.append(dialog); dialog.showModal(); close.focus();
}

function numericTableColumns(rows) {
    if (rows.length < 3 || rows.length > 41 || rows[0].length < 2 || rows[0].length > 12) return [];
    const width = rows[0].length;
    if (rows.some(row => row.length !== width)) return [];
    const strict = /^[+-]?\d+(?:\.\d+)?$/;
    return rows[0].map((name,index) => ({name,index})).slice(1).filter(({index}) =>
        rows.slice(1).every(row => strict.test(row[index]) && Number.isFinite(Number(row[index])) && Math.abs(Number(row[index])) <= 1e12));
}

function addTableControls(scroller, table) {
    const wrapper = document.createElement("div"); wrapper.className = "md-table-card";
    const controls = document.createElement("div"); controls.className = "md-table-actions";
    const status = document.createElement("span"); status.setAttribute("role","status");
    const rows = tableRows(table);
    const copy = tableButton("Copy table", () => void copyTable(rows,copy));
    const expand = tableButton("Expand table", () => expandTable(table,expand));
    controls.append(expand,copy);
    const columns = numericTableColumns(rows);
    if (columns.length) {
        const panel = document.createElement("section"); panel.className = "md-table-chart";
        panel.hidden = true;
        const label = document.createElement("label"); label.textContent = "Chart column ";
        const select = document.createElement("select"); select.setAttribute("aria-label","Chart column");
        for (const col of columns) {
            const option = document.createElement("option"); option.value = String(col.index);
            option.textContent = col.name || "Column " + (col.index+1); select.append(option);
        }
        label.append(select);
        const chart = document.createElement("div"); chart.className = "md-chart-bars";
        chart.setAttribute("aria-label","Bar chart based on this table");
        const render = () => {
            chart.replaceChildren();
            const index = Number(select.value), values = rows.slice(1).map(r => Number(r[index]));
            const max = Math.max(1,...values.map(Math.abs));
            rows.slice(1).forEach((row,i) => {
                const line = document.createElement("div"); line.className = "md-chart-row";
                const name = document.createElement("span"); name.textContent = row[0];
                const meter = document.createElement("div"); meter.className = "md-chart-meter"; meter.setAttribute("aria-hidden","true");
                const bar = document.createElement("span"); bar.className = "md-chart-bar";
                bar.style.width = (Math.abs(values[i])/max*50) + "%";
                bar.style.left = values[i] < 0 ? (50-Math.abs(values[i])/max*50)+"%" : "50%";
                bar.classList.toggle("negative",values[i]<0);
                meter.append(bar);
                const amount = document.createElement("span"); amount.textContent = row[index];
                line.append(name,meter,amount); chart.append(line);
            });
        };
        select.addEventListener("change",render);
        panel.append(label,chart);
        const toggle = tableButton("Chart", () => {
            panel.hidden = !panel.hidden;
            toggle.setAttribute("aria-expanded",String(!panel.hidden));
            if (!panel.hidden) render();
        });
        toggle.setAttribute("aria-expanded","false");
        controls.append(toggle);
        wrapper.append(controls,scroller,panel);
    } else wrapper.append(controls,scroller);
    controls.append(status);
    return wrapper;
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
            fragment.append(addTableControls(scroller,table));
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
            copyCodeBtn.dataset.copyFencedCode = "";
            const expandBtn = document.createElement("button");
            expandBtn.type = "button";
            expandBtn.className = "code-block-btn";
            expandBtn.textContent = "Expand";
            expandBtn.setAttribute("aria-label","Expand code");
            expandBtn.setAttribute("aria-haspopup","dialog");
            expandBtn.addEventListener("click", () => window.oxygenReplyTools?.openCodeReader(codeText,fenceLang,expandBtn));
            headerBtns.append(wrapBtn, copyCodeBtn, expandBtn);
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
        const response = await workspaceFetch("/api/chat", {
            method: "POST",
            headers: { ...window.providerHeaders(), "Content-Type": "application/json" },
            body: JSON.stringify({ message, voice, frame:callViewVisible(activeCall) && !document.hidden ? window.callFrame?.() : undefined, threadId: activeCall.threadId }),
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
    }, current, () => callViewVisible(activeCall) && activeCall?.id === voice.session);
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
        // A modal makes the body inert. Put fallback selection inside the active dialog.
        const focused = document.activeElement;
        (button.closest("dialog[open]") || document.body).append(helper);
        helper.select();
        try {
            copied = document.execCommand("copy");
        } catch {
            copied = false;
        }
        helper.remove();
        if (focused?.isConnected) focused.focus({preventScroll:true});
    }
    const label = button.querySelector("span") || button;
    const original = label.dataset.originalCopyLabel ??= label.textContent;
    label.textContent = copied ? "Copied" : "Select text";
    setTimeout(() => {
        if (button.isConnected) {
            label.textContent = original;
        }
    }, 1800);
    return copied;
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

// Ordinary chat replies expose common actions first. Secondary actions remain
// real, reachable controls with their original callbacks and permission guards.
function closeResponseActions(except = null) {
    for (const group of document.querySelectorAll(".response-more-group.is-open")) {
        if (group === except) continue;
        group.classList.remove("is-open");
        group.querySelector(".response-more-panel").hidden = true;
        group.querySelector(".response-more-trigger").setAttribute("aria-expanded","false");
    }
}
function messageActionDisclosure(label,icon,controls,timestamp=""){
    const group=document.createElement("div");group.className="response-more-group";
    const panel=document.createElement("div");panel.className="response-more-panel";
    panel.setAttribute("role","group");panel.setAttribute("aria-label",label);
    panel.hidden=true;
    const trigger=makeActionButton(icon,label,()=>{
        const opening=panel.hidden;closeResponseActions();
        if(opening){
            group.classList.add("is-open");panel.hidden=false;
            trigger.setAttribute("aria-expanded","true");
            // Keep a desktop popover above the trigger if its lower edge
            // would enter the viewport's fixed composer or off-screen area.
            const r=trigger.getBoundingClientRect(), bottom=document.querySelector(".composer-wrap")?.getBoundingClientRect().top||innerHeight;
            group.classList.toggle("open-above",innerWidth>672 && bottom-r.bottom<panel.offsetHeight+12 && r.top>panel.offsetHeight+12);
        }
    });
    trigger.classList.add("response-more-trigger");trigger.setAttribute("aria-expanded","false");
    if(timestamp){const t=document.createElement("small");t.className="response-menu-time";t.textContent=timestamp;panel.append(t);}
    panel.append(...controls);
    group.append(trigger,panel);
    group.addEventListener("keydown",event=>{
        if(event.key==="Escape"&&!panel.hidden){event.preventDefault();event.stopPropagation();closeResponseActions();trigger.focus();}
    });
    return group;
}

function groupResponseActions(actions,message) {
    const buttons=[...actions.children], byLabel=label=>buttons.find(b=>b.getAttribute("aria-label")===label);
    const votes=["Good response","Bad response"].map(byLabel).filter(Boolean);
    const primary=["Copy","Read aloud","Share"].map(byLabel).filter(Boolean);
    const secondary=buttons.filter(b=>!primary.includes(b)&&!votes.includes(b));
    const order=[], copy=byLabel("Copy"),read=byLabel("Read aloud"),share=byLabel("Share");
    if(copy)order.push(copy);
    if(votes.length)order.push(messageActionDisclosure("Feedback","#icon-up",votes));
    if(read)order.push(read);
    if(share)order.push(share);
    if(secondary.length)order.push(messageActionDisclosure("More response actions","#icon-settings",secondary,formatChatTimestamp(message?.createdAt)));
    actions.replaceChildren(...order);
    actions.classList.add("response-actions-compact");
}
function groupUserMessageActions(actions) {
    const buttons=[...actions.children];
    const copy=buttons.find(b=>b.getAttribute("aria-label")==="Copy");
    const share=buttons.find(b=>b.getAttribute("aria-label")==="Share");
    const edit=buttons.find(b=>b.getAttribute("aria-label")==="Edit");
    for(const [button,label] of [[copy,"Copy message"],[share,"Share prompt"]]){
        if(button){button.setAttribute("aria-label",label);button.title=label;button.querySelector("span").textContent=label;}
    }
    const versions=buttons.find(b=>b.getAttribute("aria-label")==="See versions");
    const primary=[copy,share,edit,versions].filter(Boolean);
    const extras=buttons.filter(b=>!primary.includes(b));
    if(extras.length)primary.push(messageActionDisclosure("More message actions","#icon-settings",extras));
    actions.replaceChildren(...primary);
    actions.classList.add("response-actions-compact");
}
document.addEventListener("pointerdown",event=>{
    if(!event.target.closest(".response-more-group")&&!document.querySelector("dialog[open]"))closeResponseActions();
});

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

function replyToMessage(text, selected = false) {
    const snippetLines = String(text || "")
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean)
        .slice(0, 2);
    if (!snippetLines.length) {
        return;
    }
    let snippet = selected ? String(text).trim().replace(/\s+/g, " ") : snippetLines.join(" ");
    if (!selected && snippet.length > 160) {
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

// Build source rows solely from the answer's saved metadata. Never fetch a preview.
function answerSources(records) {
    const sources = [], seen = new Set();
    for (const raw of (Array.isArray(records) ? records : [])) {
        if (!raw || typeof raw.url !== "string" || !/^https?:\/\//i.test(raw.url.trim()) ||
            /[\u0000-\u001f\u007f\\]/.test(raw.url)) continue;
        let url;
        try { url = new URL(raw.url.trim()); } catch { continue; }
        if (!url.host || url.username || url.password || seen.has(url.href)) continue;
        seen.add(url.href);
        const title = typeof raw.title === "string" && raw.title.trim() || url.host;
        const publisher = typeof raw.publisher === "string" ? raw.publisher.trim() : "";
        const published = raw.dateType !== "retrieved" && typeof raw.published === "string" &&
            Number.isFinite(Date.parse(raw.published)) ? raw.published : "";
        const checked = typeof raw.retrieved === "string" && Number.isFinite(Date.parse(raw.retrieved)) ? raw.retrieved : "";
        sources.push({href:url.href, host:url.host, title, publisher, date:published || checked,
            dateLabel:published ? "Published" : "Checked"});
    }
    return sources;
}
function answerSourcesList(sources) {
    const list = document.createElement("ul");
    list.className = "message-sources";
    list.setAttribute("aria-label", "Sources for this answer");
    for (const source of sources) {
        const row = document.createElement("li"), link = document.createElement("a");
        link.textContent = source.title; link.href = source.href;
        link.target = "_blank"; link.rel = "noopener noreferrer";
        const detail = document.createElement("small");
        detail.className = "answer-source-meta";
        detail.textContent = source.publisher && source.publisher !== source.host ?
            source.publisher + " · " + source.host : source.host;
        if (source.date) {
            const date = document.createElement("time");
            date.dateTime = source.date;
            const formatted = new Intl.DateTimeFormat(undefined,{dateStyle:"medium",timeZone:"UTC"}).format(new Date(source.date));
            date.textContent = source.dateLabel + " " + formatted;
            detail.append(" · ", date);
        }
        row.append(link,detail); list.append(row);
    }
    return list;
}
function openAnswerSources(sources, opener) {
    const dialog = document.createElement("dialog");
    dialog.className = "settings-dialog answer-sources-dialog";
    dialog.setAttribute("aria-label","Sources for this answer");
    const heading = document.createElement("h2"); heading.textContent = "Sources for this answer";
    const header = document.createElement("div"); header.className = "dialog-header-row";
    const close = tableButton("Close", () => dialog.close()); header.append(heading,close);
    const note = document.createElement("p");
    note.textContent = "These links were returned with this answer. Opening one takes you to the publisher in a new tab.";
    dialog.append(header,note,answerSourcesList(sources));
    const leave = () => { if (dialog.open) dialog.close(); };
    window.addEventListener("threadchange",leave);
    dialog.addEventListener("close", () => {
        window.removeEventListener("threadchange",leave); dialog.remove();
        if (opener.isConnected) opener.focus({preventScroll:true});
    },{once:true});
    document.body.append(dialog); dialog.showModal(); close.focus();
}

function messageElement(message, index) {
    const { id, role, content, attachments, sources, files } = message;
    const item = document.createElement("li");
    item.classList.add("message", role);
    if (id != null) item.dataset.savedMessageId = String(id);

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
    const returnedSources = answerSources(sources);
    if (returnedSources.length) {
        const open = tableButton("View sources (" + returnedSources.length + ")", () => openAnswerSources(returnedSources, open));
        open.classList.add("answer-sources-open");
        open.setAttribute("aria-haspopup","dialog");
        item.append(open, answerSourcesList(returnedSources));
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
            if (role === "assistant" && id && window.oxygenReplyTools?.validSource()) {
                const saveNote = makeActionButton("#icon-space", "Save reply to Space", event => {
                    window.oxygenReplyTools.reviewNote(content, event.currentTarget);
                });
                saveNote.dataset.saveNote = "";
                actions.append(saveNote);
            }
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
                const versions = document.createElement("button");
                versions.type = "button";
                versions.className = "message-version-nav";
                versions.dataset.promptVersions = String(id);
                versions.setAttribute("aria-label", "See versions");
                versions.textContent = "Versions " + (message.activeVersion || 1) + " / " + message.versionCount;
                versions.addEventListener("click", () => window.oxygenReplyTools?.previewVersions(message,versions));
                actions.append(versions);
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
        if (role === "assistant") {
            window.assistantActions?.(actions, content, index);
            if (activeThreadId !== "dot") groupResponseActions(actions,message);
        }
        if (role==="user" && activeThreadId!=="dot") groupUserMessageActions(actions);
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
    window.oxygenReplyTools?.refresh(messages, rendered);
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
                : "Where should we begin?";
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

function callEndedCard({session, duration, voice, typed, recap, recapPending}) {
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
    recapText.hidden = !recap && !recapPending;
    recapText.textContent = recap || (recapPending ? "Summarizing…" : "");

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
        if (recap && (card.recap !== previous?.recap || card.recapPending !== previous?.recapPending)) {
            recap.hidden = !card.recap && !card.recapPending;
            recap.textContent = card.recap || (card.recapPending ? "Summarizing…" : "");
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

// Clipboard content stays in-memory with this draft until the normal Send path.
const pastedFiles = new WeakMap();
const PASTE_LIMIT = 10000, PASTE_CONTEXT_LIMIT = 16000;
input.addEventListener("paste", event => {
    const clip = event.clipboardData;
    if (event.defaultPrevented || !clip || clip.files.length || !clip.types.includes("text/plain") ||
        composing || event.isComposing || readingFiles || input.readOnly || input.disabled) return;
    const raw = clip.getData("text/plain");
    if (raw.length <= PASTE_LIMIT) return;
    // The composer limit is in UTF-16 units, as enforced by textarea.maxLength.
    // Check before allocating a File or walking an unbounded paste.
    const tooLarge=()=>{
        event.preventDefault();
        showTurnStatus("This paste will not fit back in the message. Paste a smaller section or attach a text file instead. Your draft was not changed.",true);
    };
    if (raw.length > input.maxLength * 2) return tooLarge();
    const text = raw.replace(/\r\n?/g,"\n");
    const points = Array.from(text).length;
    if (points <= PASTE_LIMIT) return;
    const start = input.selectionStart, end = input.selectionEnd;
    if (input.value.length - (end-start) + text.length > input.maxLength) return tooLarge();
    // Preserve native direct paste when otherwise a single extracted file would
    // clip text. Never silently discard the suffix or bypass the server limits.
    if (points > PASTE_CONTEXT_LIMIT || new TextEncoder().encode(text).length > 48*1024) {
        showTurnStatus("Using the text field to keep this entire paste; it exceeds the automatic attachment limit.");
        return;
    }
    event.preventDefault();
    let n=1, filename="Pasted text.txt";
    while(selectedFiles.some(f=>f.name===filename))filename="Pasted text ("+(++n)+").txt";
    const file=new File([text],filename,{type:"text/plain;charset=utf-8"});
    try{validateFiles([...selectedFiles,file]);}catch(error){return showTurnStatus(error.message+" Your draft was not changed.",true);}
    pastedFiles.set(file,{thread:activeThreadId,epoch:threadEpoch,before:input.value,start,end});
    selectedFiles=[...selectedFiles,file];
    renderAttachments();syncSendButton();
    showTurnStatus("Pasted text attached in this draft only. Nothing is uploaded until Send.");
});

function addPasteRestore(item, file) {
    const saved=pastedFiles.get(file);
    if(!saved || saved.epoch!==threadEpoch || saved.thread!==activeThreadId)return;
    const undo=document.createElement("button");
    undo.type="button";undo.className="restore-paste";undo.textContent="Show in text field";
    undo.setAttribute("aria-label","Show "+file.name+" in text field");
    undo.disabled=readingFiles;
    undo.onclick=async()=>{
        undo.disabled=true;
        try{
            const text=await file.text();
            if(saved.epoch!==threadEpoch || saved.thread!==activeThreadId || !selectedFiles.includes(file) ||
               readingFiles || input.readOnly || input.disabled || composing)return;
            // Unchanged draft: replace the original highlighted range. With
            // intervening edits, keep all existing text and insert at the caret.
            const same=input.value===saved.before;
            const start=same?saved.start:input.selectionEnd,end=same?saved.end:start;
            if(input.value.length-(end-start)+text.length>input.maxLength){
                showTurnStatus("Make room in the message first. The full paste is still attached.",true);
                return;
            }
            selectedFiles=selectedFiles.filter(f=>f!==file);pastedFiles.delete(file);
            input.setRangeText(text,start,end,"end");
            input.dispatchEvent(new Event("input",{bubbles:true}));
            renderAttachments();syncSendButton();input.focus();
            showTurnStatus("The paste is back in the text field.");
        }catch{showTurnStatus("Could not restore the paste. It is still attached.",true);}
        finally{if(undo.isConnected)undo.disabled=readingFiles;}
    };
    item.append(undo);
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
        item.append(name);
        addPasteRestore(item,file);
        item.append(remove);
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
        const response = await workspaceFetch("/api/attachments", {
            method: "POST",
            headers: {
                "Content-Type": "application/octet-stream",
                "X-File-Name": encodeURIComponent(file.name),
                ...(!temporary ? {"X-Chat-Upload":"1"} : {}),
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
    if (!open) window.resetAdditionalTools?.();
    if (open) {
        window.resetAdditionalTools?.();
        window.syncAttachmentChoices?.();
        window.syncComposerConnectorRows?.();
        window.fitTools?.(attachmentMenu);
        attachmentMenu.scrollTop = 0;
        attachmentMenu.querySelector("button:not([hidden]):not(:disabled)")?.focus({preventScroll:true});
    }
}

attach.addEventListener("click", () => setAttachmentMenu(attachmentMenu.hidden));
attachFiles.addEventListener("click", () => {
    setAttachmentMenu(false);
    attach.focus();
    attachmentPicker.click();
});
attachmentControl.addEventListener("keydown", (event) => {
    if (event.target === attach && event.key === "ArrowDown" && attachmentMenu.hidden) {
        event.preventDefault();
        setAttachmentMenu(true);
        return;
    }
    if (!attachmentMenu.hidden && ["ArrowDown","ArrowUp","Home","End"].includes(event.key)) {
        const items = [...attachmentMenu.querySelectorAll("button:not(:disabled):not([hidden])")].filter(item=>!item.closest("[hidden]"));
        if (!items.length) return;
        event.preventDefault();
        const i = items.indexOf(document.activeElement);
        const to = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 :
            (i + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        items[to].focus({preventScroll:true});
        items[to].scrollIntoView({block:"nearest",inline:"nearest"});
        return;
    }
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
function appendDraftFiles(chosen) {
    if (!chosen.length || assistantPaused || readingFiles || input.readOnly || input.disabled) return;
    const files = [...selectedFiles, ...chosen];
    try {
        validateFiles(files);
        selectedFiles = files;
        renderAttachments();
        showTurnStatus("");
    } catch (error) {
        showTurnStatus(error.message, true);
    }
}

// A file chooser is an asynchronous operation; the result belongs to the
// draft that actually opened it, never to whichever thread is later visible.
const draftPickerOrigin = () => ({thread:activeThreadId, epoch:threadEpoch, generation:assistantGeneration, paused:assistantPaused});
const matchesDraftPicker = origin => !origin.paused && !assistantPaused
    && origin.thread === activeThreadId && origin.epoch === threadEpoch
    && origin.generation === assistantGeneration;
let attachmentPickerOrigin = null;
attachmentPicker.addEventListener("click", () => {
    attachmentPickerOrigin = draftPickerOrigin();
});
attachmentPicker.addEventListener("cancel", () => {
    attachmentPickerOrigin = null;
});
attachmentPicker.addEventListener("change", () => {
    const chosen = [...attachmentPicker.files];
    attachmentPicker.value = "";
    const origin = attachmentPickerOrigin;
    attachmentPickerOrigin = null;
    if (origin && !matchesDraftPicker(origin)) return;
    appendDraftFiles(chosen);
});

let quickPicker = null;
function chooseQuickAttachment(kind) {
    setAttachmentMenu(false);
    attach.focus({preventScroll:true});
    quickPicker?.remove();
    const picker = quickPicker = document.createElement("input");
    picker.type = "file";
    picker.hidden = true;
    picker.accept = "image/jpeg,image/png,image/webp,image/gif,image/bmp,.jpg,.jpeg,.png,.webp,.gif,.bmp";
    if (kind === "camera") picker.setAttribute("capture", "environment");
    else picker.multiple = true;
    const origin = draftPickerOrigin();
    const current = () => quickPicker === picker && matchesDraftPicker(origin);
    const remove = () => {
        if (quickPicker === picker) quickPicker = null;
        picker.remove();
    };
    picker.addEventListener("change", () => {
        const files = current() ? [...picker.files] : [];
        remove();
        appendDraftFiles(files);
    }, {once:true});
    picker.addEventListener("cancel", remove, {once:true});
    form.append(picker);
    try { picker.click(); }
    catch (error) {remove();showTurnStatus(error.message,true);}
}
window.addEventListener("threadchange", () => {
    const picker = quickPicker;
    quickPicker = null;
    picker?.remove();
    setAttachmentMenu(false);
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
    const openRouter=window.personalProvider?.provider==="openrouter";
    if(openRouter && (activeReplyQuote || files.length || window.planForThisTurn?.() === true)){
        showTurnStatus("OpenRouter free sends only your current typed text. Remove the quote/files or turn off Plan, or disconnect this provider.",true);
        return;
    }
    if ((!rawMessage && !files.length) || send.disabled || composing) {
        return;
    }
    if (window.studyChanging?.()) {showTurnStatus("Wait for the Study setting to finish saving.");return;}
    const message = activeReplyQuote ? `> ${activeReplyQuote}\n\n${rawMessage}` : rawMessage;
    if (assistantPaused) {
        showTurnStatus("The assistant is paused. Choose Resume in Assistant actions.", true);
        return;
    }
    if (!openRouter && activeThreadId === "dot" && !files.length && !activeReplyQuote && window.offerDotTask?.(rawMessage)) return;
    const generation = assistantGeneration;
    const planOnly = window.planForThisTurn?.() === true;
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
        if (submitTextTurn({id: crypto.randomUUID(), message, attachments, files, planOnly})) {
            window.clearPlanSelection?.();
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
        recentsOrganizeBtn?.setAttribute("aria-expanded", "false");
        window.resetOrganizeSubmenu?.();
    }
    window.closeProjectSort?.();
    if (threadContextMenu) {
        threadContextMenu.hidden = true;
        contextTargetRow?.querySelector?.(".thread-more-btn")?.setAttribute("aria-expanded","false");
        document.querySelector("#phone-chat-more")?.setAttribute("aria-expanded","false");
        contextTargetConv = null;
        contextTargetRow = null;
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
    if (conv.locked) {
        const badges = document.createElement("span");
        badges.className = "thread-badges";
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
    moreBtn.innerHTML = '<svg class="ui-icon" aria-hidden="true"><use href="#icon-settings"/></svg>';
    moreBtn.setAttribute("aria-haspopup","true");moreBtn.setAttribute("aria-controls","thread-context-menu");moreBtn.setAttribute("aria-expanded","false");
    moreBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        openThreadContextMenu(conv, row);
    });
    const pinBtn = document.createElement("button");
    pinBtn.type="button";pinBtn.className="thread-pin-btn";
    pinBtn.dataset.threadId=conv.id;
    pinBtn.title=conv.pinned?"Unpin chat":"Pin chat";
    pinBtn.setAttribute("aria-label",conv.pinned?"Pinned":"Pin "+conv.title);
    pinBtn.setAttribute("aria-pressed",String(Boolean(conv.pinned)));
    pinBtn.innerHTML='<svg class="ui-icon" aria-hidden="true"><use href="#icon-pin"/></svg>';
    pinBtn.addEventListener("click",async event=>{
        event.stopPropagation();closeSidebarPopovers();
        try {
            await runThreadAction("pin",conv,{pinned:!conv.pinned});
            if(event.detail===0)[...threadListEl.querySelectorAll(".thread-pin-btn")].find(b=>b.dataset.threadId===conv.id)?.focus({preventScroll:true});
        }catch(error){showTurnStatus(error.message,true);}
    });
    row.append(selectBtn,pinBtn,moreBtn);
    return row;
}

// Rename within a recents row without opening a second modal.
function openInlineThreadTitle(conv, row) {
    const original = row.querySelector(".thread-select");
    const more = row.querySelector(".thread-more-btn");
    if (!original || !more) return;
    const form = document.createElement("form");
    form.className = "thread-rename-form";
    const field = document.createElement("input");
    field.type = "text";
    field.setAttribute("aria-label", "Chat title");
    field.value = conv.title || "";
    field.maxLength = 120;
    const save = document.createElement("button");
    save.type = "submit"; save.textContent = "✓"; save.setAttribute("aria-label", "Save chat title");
    const cancel = document.createElement("button");
    cancel.type = "button"; cancel.textContent = "×"; cancel.setAttribute("aria-label", "Cancel chat rename");
    form.append(field, save, cancel);
    original.hidden = more.hidden = true;
    row.prepend(form);
    const close = () => {
        form.remove();
        original.hidden = more.hidden = false;
        if (original.isConnected) more.focus();
    };
    cancel.addEventListener("click", close);
    form.addEventListener("keydown", event => {
        if (event.key === "Escape") {event.preventDefault(); event.stopPropagation(); close();}
    });
    let saving = false;
    form.addEventListener("submit", async event => {
        event.preventDefault();
        const title = field.value.trim();
        if (!title || saving) return;
        if (title === conv.title) {close(); return;}
        saving = true;
        field.disabled = save.disabled = cancel.disabled = true;
        try {
            await runThreadAction("rename", conv, {title});
            if (activeThreadId === conv.id && threadHeaderTitle) threadHeaderTitle.textContent = title;
        } catch(error) {
            showTurnStatus(error.message || "Could not rename chat.", true);
            saving = false;
            field.disabled = save.disabled = cancel.disabled = false;
            field.focus();
        }
    });
    field.focus();
    field.select();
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
    contextTargetRow = anchorRow;
    const pinLabel = threadContextMenu.querySelector("[data-ctx-pin-label]");
    const lockLabel = threadContextMenu.querySelector("[data-ctx-lock-label]");
    if (pinLabel) {
        pinLabel.textContent = conv.pinned ? "Unpin" : "Pin";
        threadContextMenu.querySelector('[data-ctx="pin"] use')?.setAttribute("href",conv.pinned?"#icon-unpin":"#icon-pin");
    }
    if (lockLabel) {
        lockLabel.textContent = conv.locked ? "Unlock" : "Lock";
        threadContextMenu.querySelector('[data-ctx="lock"] use')?.setAttribute("href",conv.locked?"#icon-chat-unlock":"#icon-lock");
    }
    const delBtn = threadContextMenu.querySelector('[data-ctx="delete"]');
    if (delBtn) {
        delBtn.disabled = Boolean(conv.locked);
    }
    threadContextMenu.querySelector('[data-ctx="archive"] span').textContent = conv.archived ? "Restore" : "Archive";
    const isCurrentHeader = conv.id === activeThreadId && (anchorRow === threadHeaderTitle || anchorRow?.id === "phone-chat-more");
    for (const action of threadContextMenu.querySelectorAll("[data-current-chat]")) action.hidden = !isCurrentHeader;
    const trigger = anchorRow.querySelector?.(".thread-more-btn") || anchorRow;
    const rect = trigger.getBoundingClientRect();
    threadContextMenu.hidden = false;
    trigger.setAttribute("aria-expanded","true");
    if(anchorRow?.id==="phone-chat-more")anchorRow.setAttribute("aria-expanded","true");
    threadContextMenu.querySelector("button:not([hidden]):not(:disabled)")?.focus({preventScroll:true});
    const menuRect = threadContextMenu.getBoundingClientRect();
    const viewportW = window.visualViewport?.width || innerWidth;
    const viewportH = window.visualViewport?.height || innerHeight;
    threadContextMenu.style.top = Math.max(6, Math.min(viewportH - menuRect.height - 6, rect.bottom + 4)) + "px";
    threadContextMenu.style.left = Math.max(6, Math.min(viewportW - menuRect.width - 6, anchorRow === threadHeaderTitle ? rect.left : anchorRow?.id === "phone-chat-more" ? rect.right-menuRect.width : rect.right - 24)) + "px";
}

threadContextMenu?.addEventListener("keydown",event=>{
    if(event.key==="Escape"){
        const trigger=contextTargetRow?.querySelector?.(".thread-more-btn") || contextTargetRow;
        event.preventDefault();event.stopPropagation();closeSidebarPopovers();trigger?.focus({preventScroll:true});return;
    }
    if(!["ArrowDown","ArrowUp","Home","End"].includes(event.key))return;
    const rows=[...threadContextMenu.querySelectorAll("button:not([hidden]):not(:disabled)")];
    if(!rows.length)return;
    event.preventDefault();event.stopPropagation();
    const i=rows.indexOf(document.activeElement);
    const next=event.key==="Home"?0:event.key==="End"?rows.length-1:(i+(event.key==="ArrowDown"?1:-1)+rows.length)%rows.length;
    rows[next].focus({preventScroll:true});rows[next].scrollIntoView({block:"nearest"});
});

function confirmChatDeletion(conv) {
    return new Promise(resolve => {
        const dialog = document.createElement("dialog");
        dialog.className = "shell-dialog chat-delete-dialog";
        dialog.setAttribute("aria-label", "Delete chat?");
        const title = document.createElement("h2");
        title.textContent = "Delete chat?";
        const notice = document.createElement("p");
        notice.textContent = `This permanently deletes “${conv.title}”. It cannot be undone. Scheduled Dot tasks are separate and will not change.`;
        const option = document.createElement("label");
        const check = document.createElement("input");
        check.type = "checkbox";
        option.append(check, document.createTextNode(" Also move eligible files created or uploaded in this chat to Trash"));
        const detail = document.createElement("p");
        detail.textContent = "Project files, reused files and unknown origins are kept. Eligible files can be recovered from Trash.";
        const footer = document.createElement("footer");
        const cancel = document.createElement("button");
        cancel.textContent = "Cancel";
        cancel.onclick = () => dialog.close("cancel");
        const accept = document.createElement("button");
        accept.className = "destructive";
        accept.textContent = "Delete chat";
        accept.onclick = () => dialog.close("confirm");
        footer.append(cancel, accept);
        dialog.append(title, notice, option, detail, footer);
        dialog.addEventListener("close", () => {
            const result = dialog.returnValue === "confirm" ? {trashOriginFiles: check.checked} : null;
            dialog.remove();
            resolve(result);
        }, {once:true});
        document.body.append(dialog);
        dialog.showModal();
        cancel.focus();
    });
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
    if (action === "move") await loadConversations();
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
        input.disabled = !chatReady || locked || assistantPaused;
        input.placeholder = locked ? "Read-only chat. Unlock to reply or retrieve hidden chat files." : "Send a message";
    }
    document.body.classList.toggle("assistant-paused",assistantPaused);
    document.querySelector("#assistant-paused-badge").hidden = !assistantPaused;
    document.querySelector("#paused-composer").hidden = !assistantPaused;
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
    // Limit only the default Recents list. Explicit searches and filters still
    // work across the owner's chats; pinning a project chat keeps it in view.
    if (window.prefs?.hideProjectRecents && !query && sidebarFilter === "all" && !showArchivedThreads) {
        chats = chats.filter(item => item.pinned || !item.space || item.space === "General");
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

let lastHideProjectRecents = false;
window.addEventListener("prefchange", () => {
    const hide = window.prefs?.hideProjectRecents === true;
    if (hide !== lastHideProjectRecents) {
        lastHideProjectRecents = hide;
        renderFilteredConversations();
    }
});

async function loadConversations() {
    if (!threadListEl) {
        return;
    }
    try {
        const data = await request("/api/conversations");
        threadListData = data.conversations || [];
        window.projectCatalog = data.projects || [];
        renderFilteredConversations();
        syncLockState();
    } catch {
        // Keep chat operational if sidebar fails to refresh.
    }
}

async function switchThread(threadId, {preserveView = false} = {}) {
    if (workspaceSessionBlocked) return;
    const epoch = ++threadEpoch;
    interruptTextSends(true);
    if (!activeCall) stopReading();
    clearReplyQuote();
    clearAttachments();
    showTurnStatus("");
    // Do not save provisional dictation into another chat or draft.
    if (typeof capture !== "undefined" && capture) cancelMic("", false);
    window.changeDraft?.(threadId);
    window.draftProject = "";
    window.draftProjectId = null;
    if (!preserveView && typeof closeSpaceView === "function") {
        closeSpaceView();
    }
    const viewEpoch = workspaceViewEpoch;
    if (activeThreadId !== threadId) {
        window.tempPersonalized = threadId === "__temp__" && window.prefs?.temporaryPersonalized === true;
    }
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
            : `Your conversation with ${isDot ? assistantName : "ChatTPG"} will appear here.`;
    }
    if (typeof syncCallSurface === "function") {
        syncCallSurface();
    }
    if (!preserveView) closeMobileSidebar();
    callCardNodes.clear();
    savedCallCards = [];
    if (isDraft || isTemp) {
        showHistory([]);
        syncLockState();
        renderFilteredConversations();
        if (!preserveView) {
            if (!matchMedia("(max-width:42rem)").matches) input?.focus();
            else input?.blur();
        }
        return;
    }
    showHistory([]);
    const focusOnEntry = focusIntentEpoch;
    try {
        const data = await request(`/api/history?thread=${encodeURIComponent(activeThreadId)}`);
        if (epoch !== threadEpoch) return;
        savedCallCards = data.calls || [];
        showHistory(data.messages || []);
        scheduleRecapPoll();
    } catch {
        if (epoch === threadEpoch && !workspaceSessionBlocked) showTurnStatus("Could not switch conversation.", true);
    }
    if (epoch !== threadEpoch || workspaceSessionBlocked) return;
    await loadConversations();
    if (!preserveView && epoch === threadEpoch && viewEpoch === workspaceViewEpoch &&
        focusOnEntry === focusIntentEpoch && !workspaceSessionBlocked && !matchMedia("(max-width:42rem)").matches) input?.focus();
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

// More's desktop hover and touch/keyboard disclosure are handled in shell.js.

document.querySelector("#more-contact-btn")?.addEventListener("click", () => {
    closeSidebarPopovers();
    closeMobileSidebar();
    document.querySelector("#contact-dialog")?.showModal();
});

recentsToggleBtn?.addEventListener("click", () => {
    if (threadListEl) {
        threadListEl.hidden = !threadListEl.hidden;
        recentsToggleBtn.setAttribute("aria-expanded", String(!threadListEl.hidden));
    }
});

recentsOrganizeBtn?.addEventListener("click", (event) => {
    event.stopPropagation();
    const willOpen = organizeMenu?.hidden;
    closeSidebarPopovers();
    if (organizeMenu && willOpen) {
        organizeMenu.hidden = false;
        recentsOrganizeBtn.setAttribute("aria-expanded", "true");
        for(const option of organizeMenu.querySelectorAll("[data-sort],[data-filter]")){
            let selected=option.dataset.sort?option.dataset.sort===sidebarSort:option.dataset.filter===sidebarFilter;
            option.classList.toggle("is-selected",selected);option.setAttribute("aria-pressed",String(selected));
        }
        window.positionOrganizeMenu?.();
        if(event.detail===0) organizeMenu.querySelector("button")?.focus({preventScroll:true});
    }
});

organizeMenu?.addEventListener("click", (event) => {
    const btn = event.target.closest("button");
    if (!btn) {
        return;
    }
    if (btn.dataset.organizeGroup) return;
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
        const selected=option.dataset.sort === sidebarSort; option.classList.toggle("is-selected",selected);option.setAttribute("aria-pressed",String(selected));
    }
    for (const option of organizeMenu.querySelectorAll("[data-filter]")) {
        const selected=option.dataset.filter === sidebarFilter; option.classList.toggle("is-selected",selected);option.setAttribute("aria-pressed",String(selected));
    }
    renderFilteredConversations();
    closeSidebarPopovers();
});

// These actions operate only on messages already visible in the current saved
// conversation. Uploaded attachment metadata deliberately lacks download IDs;
// show the original message location, never guess or bypass file privacy checks.
function currentChatContents(attachmentsOnly) {
    const ownerThread = activeThreadId, epoch = threadEpoch;
    const dialog = document.createElement("dialog");
    dialog.className = "shell-dialog chat-contents-dialog";
    dialog.setAttribute("aria-label", attachmentsOnly ? "Uploaded files" : "Find in chat");
    const heading = document.createElement("h2");
    heading.textContent = attachmentsOnly ? "Uploaded files" : "Find in chat";
    const query = document.createElement("input");
    query.type="search"; query.placeholder=attachmentsOnly?"Search attachments":"Search messages";
    query.setAttribute("aria-label",query.placeholder);
    const help=document.createElement("p");
    help.className="profile-meta";
    help.textContent=attachmentsOnly?"Attachment names from this chat. Open the message to see the original context.":"Search only the messages in this saved chat.";
    const results=document.createElement("div");results.className="chat-contents-results";results.setAttribute("aria-live","polite");
    const button=document.createElement("button");button.textContent="Close";button.onclick=()=>dialog.close();
    function render(){
        results.replaceChildren();
        if(ownerThread!==activeThreadId||epoch!==threadEpoch){dialog.close();return;}
        const needle=query.value.trim().toLocaleLowerCase();
        let count=0;
        const append=(message,text)=>{
            const opt=document.createElement("button");
            opt.type="button"; opt.className="chat-contents-result";
            opt.textContent=text;
            opt.onclick=()=>{
                if(ownerThread!==activeThreadId||threadEpoch!==epoch){dialog.close();return;}
                const item=[...messageList.querySelectorAll("[data-saved-message-id]")].find(el=>el.dataset.savedMessageId===String(message.id));
                dialog.close();
                if(item){item.scrollIntoView({block:"center",behavior:"auto"});item.tabIndex=-1;item.focus({preventScroll:true});}
            };
            results.append(opt); count++;
        };
        for(const msg of visibleMessages){
            if(msg.id==null)continue;
            if(attachmentsOnly){
                for(const {name} of msg.attachments||[])if(name.toLocaleLowerCase().includes(needle))append(msg,name);
            }else if(needle){
                const raw=msg.content||"", index=raw.toLocaleLowerCase().indexOf(needle);
                if(index>=0){
                    const start=Math.max(0,index-50);
                    append(msg,(msg.role==="user"?"You: ":"Assistant: ")+(start?"…":"")+raw.slice(start,index+Math.max(needle.length,1)+85));
                }
            }
        }
        if(!count){const empty=document.createElement("p");empty.textContent=attachmentsOnly?(needle?"No matching attachments.":"No uploaded attachments in this chat."):(needle?"No matching messages.":"Enter a word or phrase.");results.append(empty);}
    }
    const closeOnThread=()=>{if(dialog.open)dialog.close();};
    dialog.addEventListener("close",()=>{window.removeEventListener("threadchange",closeOnThread);dialog.remove();},{once:true});
    window.addEventListener("threadchange",closeOnThread);
    query.addEventListener("input",render);
    dialog.append(heading,query,help,results,button);
    document.body.append(dialog);dialog.showModal();render();query.focus();
}

for(const [label,action,symbol] of [["New chat","new","newchat"],["Uploaded files","attachments","space"],["Find in chat","find","search"]]){
    const button=document.createElement("button");button.type="button";button.dataset.ctx=action;button.dataset.currentChat="true";button.hidden=true;
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");svg.classList.add("ui-icon");svg.setAttribute("aria-hidden","true");
    const use=document.createElementNS("http://www.w3.org/2000/svg","use");use.setAttribute("href","#icon-"+symbol);svg.append(use);
    const text=document.createElement("span");text.textContent=label;button.append(svg,text);
    const target=action==="new"?threadContextMenu.firstElementChild:threadContextMenu.querySelector('[data-ctx="archive"]');
    threadContextMenu.insertBefore(button,target);
}

threadContextMenu?.addEventListener("click", async (event) => {
    const btn = event.target.closest("button[data-ctx]");
    const conv = contextTargetConv;
    const anchorRow = contextTargetRow;
    if (!btn || !conv) {
        return;
    }
    const ctx = btn.dataset.ctx;
    closeSidebarPopovers();
    try {
        if (ctx === "new" && conv.id===activeThreadId) {
            await createAndOpenNewChat();
        } else if (["find","attachments"].includes(ctx) && conv.id===activeThreadId) {
            currentChatContents(ctx==="attachments");
        } else if (ctx === "pin") {
            await runThreadAction("pin", conv, { pinned: !conv.pinned });
        } else if (ctx === "lock") {
            await runThreadAction("lock", conv, { locked: !conv.locked });
            showTurnStatus(conv.locked ? "Chat unlocked. Its files are available again." :
                "Chat is read-only. Known chat-origin files without project links are hidden from Space until unlocked. This is not PIN protection.");
        } else if (ctx === "rename") {
            if (anchorRow?.matches(".thread-row")) {
                openInlineThreadTitle(conv, anchorRow);
                return;
            }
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
                await runThreadAction("move", conv, { space: space.trim(), projectId: (window.projectCatalog || []).find(p => p.name === space.trim())?.id });
            }
        } else if (ctx === "archive") {
            await runThreadAction("archive", conv, { archived: !conv.archived });
        } else if (ctx === "link") {
            const link = new URL("/", location.origin);
            link.searchParams.set("thread", conv.id);
            const copied=await copyMessageText(link.href,btn);
            showTurnStatus(copied?"Private link copied. Sign in with this account to open it.":"Could not access the clipboard.",!copied);
        } else if (ctx === "delete") {
            const options = await confirmChatDeletion(conv);
            if (options) await runThreadAction("delete", conv, options);
        }
    } catch (error) {
        showTurnStatus(error.message, true);
    }
});

document.addEventListener("click", (event) => {
    if (!event.target.closest("#sidebar-more-menu, #sidebar-more-btn, #organize-menu, #recents-organize-btn, #thread-context-menu, .thread-more-btn, #project-sort-menu, #project-sort-btn")) {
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
        if (!/^Generate an image of\s/i.test(input.value)) {
            input.value = "Generate an image of " + input.value.trimStart();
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
    if (workspaceSessionBlocked) return;
    if (status.status === "fulfilled") window.setPersonalProvider?.(status.value.personal);
    const requested = new URLSearchParams(location.search).get("thread");
    const target = new URLSearchParams(location.search).get("view") === "new" ? "__draft__"
        : requested === "dot" ? "dot" : threadListData.find(c => c.id === requested)?.id;
    if (!threadEpoch) {
        if (workspaceViewEpoch) {
            // Initialize the underlying draft, not the view the user already
            // selected. No hiding panels, closing the drawer or stealing focus.
            await switchThread("__draft__", {preserveView:true});
        } else {
            const previousView = workspaceViewEpoch;
            await switchThread(target || (window.prefs?.workspace === "Dot" ? "dot" : "__draft__"));
            // One epoch for this startup thread switch; a later view/thread
            // change wins, including while the linked conversation is loading.
            if (threadEpoch === 1 && workspaceViewEpoch === previousView + 1 && !workspaceSessionBlocked && !target) {
                if (window.prefs?.workspace === "Work") document.querySelector('[data-work-mode="work"]').click();
                if (window.prefs?.workspace === "Space") sidebarSpaceBtn.click();
            }
        }
    }
    if (workspaceSessionBlocked) return;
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
    if(status.status === "fulfilled") await window.consumeConnectorIntent?.();
}

// Start discovering voices before the first click. Playback always rechecks the list.
speech?.getVoices();
window.addEventListener("DOMContentLoaded", start);
