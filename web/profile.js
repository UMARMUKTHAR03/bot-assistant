"use strict";

const assistantMenu = document.querySelector("#assistant-menu");
const assistantDialog = document.querySelector("#assistant-dialog");
const assistantForm = document.querySelector("#assistant-form");
const assistantEdit = document.querySelector("#assistant-edit");
const assistantEditLabel = document.querySelector("#assistant-edit-label");
const instructionsField = document.querySelector("#assistant-instructions");
const instructionsLabel = document.querySelector("#instructions-label");
const avatarOptions = document.querySelector("#avatar-options");
const avatarNameInput = document.querySelector("#avatar-name-input");
const avatarCustomIcon = document.querySelector("#avatar-custom-icon");
const avatarFile = document.querySelector("#avatar-file");
const slackDialog = document.querySelector("#slack-dialog");
const settingsSubmit = document.querySelector("#assistant-dialog-submit");
const settingsError = document.querySelector("#assistant-dialog-error");
const activityList = document.querySelector("#profile-activity");
const pauseAction = document.querySelector("#pause-action");
let profile;
let profileRequest = 0;
let savingProfile = false;
let dialogAction;
let selectedAvatar;
let pickedAvatar;
let avatarSelection = 0;

function avatarImageUrl() {
    return profile?.customAvatar ? "/api/avatar-image?v=" + profile.customAvatar : "";
}

function paintAvatar(icon, avatar, url) {
    const svg = icon.ownerSVGElement;
    let image = svg.querySelector("image");
    if (avatar === "custom" && url) {
        icon.setAttribute("visibility", "hidden");
        svg.setAttribute("viewBox", "0 0 112 82");
        if (!image) {
            image = document.createElementNS("http://www.w3.org/2000/svg", "image");
            image.setAttribute("x", "15");
            image.setAttribute("width", "82");
            image.setAttribute("height", "82");
            svg.append(image);
        }
        if (image.getAttribute("href") !== url) {
            image.setAttribute("href", url);
        }
    } else {
        image?.remove();
        svg.removeAttribute("viewBox");
        icon.removeAttribute("visibility");
        icon.setAttribute("href", "#icon-" + (avatar === "custom" ? "cloud" : avatar));
    }
}

function displayTime(timestamp) {
    return new Intl.DateTimeFormat(undefined, {dateStyle: "medium", timeStyle: "short"}).format(new Date(timestamp));
}

function applyProfile(data, recordCall = true) {
    profile = data;
    const changedSession = data.generation !== assistantGeneration;
    assistantGeneration = data.generation;
    assistantPaused = data.paused;
    assistantName = data.name;
    syncThinking();
    syncProfileToggle();
    if (changedSession || assistantPaused) {
        if (activeCall) {
            endCall(false, recordCall);
        }
        cancelMic();
        stopReading();
        interruptTextSends(!recordCall);
    }
    document.title = data.name;
    chatSurface.setAttribute("aria-label", data.name + " chat");
    document.querySelectorAll("[data-mobile-profile-open]").forEach((button) => {
        button.setAttribute("aria-label", `Open ${data.name}’s profile`);
    });
    document.querySelectorAll("[data-assistant-name]").forEach((node) => {
        node.textContent = data.name;
    });
    const emptyEl = document.querySelector("#empty");
    if (emptyEl) {
        const isDot = typeof activeThreadId === "undefined" || activeThreadId === "dot";
        emptyEl.textContent = `Your conversation with ${isDot ? data.name : "Oxygen"} will appear here.`;
    }
    const profileIdentityBtn = document.querySelector("#profile-identity");
    if (profileIdentityBtn) {
        profileIdentityBtn.setAttribute("aria-label", `Open ${data.name} profile`);
    }
    const browserEntryBtn = document.querySelector("#browser-entry");
    if (browserEntryBtn) {
        browserEntryBtn.textContent = `Your ${data.name}'s browser`;
    }
    const contactCta = document.querySelector("#contact-cta-btn");
    if (contactCta) {
        contactCta.textContent = `Call your ${data.name}`;
    }
    document.querySelectorAll("[data-assistant-avatar]").forEach((node) => {
        paintAvatar(node, data.avatar, avatarImageUrl());
    });
    const lastActive = document.querySelector("#profile-last-active");
    lastActive.textContent = data.lastActive ? "Last active " + displayTime(data.lastActive) : "";
    lastActive.hidden = Boolean(activeCall) || !data.lastActive;
    pauseAction.textContent = data.paused ? "Resume" : "Pause";
    document.querySelector("#research-indicator").hidden = !data.onlineResearch;
    document.querySelector("#activity-empty").hidden = data.activity.length > 0;
    activityList.replaceChildren(...data.activity.map(({label, at}) => {
        const item = document.createElement("li");
        const time = document.createElement("time");
        time.dateTime = at;
        time.textContent = displayTime(at);
        item.append(label + " · ", time);
        return item;
    }));
}

async function refreshProfile() {
    if (savingProfile) {
        return;
    }
    const number = ++profileRequest;
    try {
        const data = await request("/api/profile");
        if (number === profileRequest) {
            applyProfile(data);
        }
    } catch {
        // Chat stays available if profile status could not be fetched.
    }
}

async function saveProfile(action, values = {}) {
    if (savingProfile) {
        return;
    }
    savingProfile = true;
    profileRequest++;
    settingsSubmit.disabled = true;
    try {
        const data = await request("/api/profile", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({action, ...values}),
        });
        applyProfile(data, action !== "delete");
        if (action === "delete") {
            savedCallCards = [];
            callCardNodes.clear();
            activeThreadId = "dot";
            document.body.classList.remove("chat-thread-mode");
            showHistory([]);
            if (typeof loadConversations === "function") {
                void loadConversations();
            }
        }
        assistantDialog.close();
        if (action === "resume") {
            showTurnStatus("Assistant resumed.");
        } else if (action === "pause") {
            showTurnStatus("Assistant paused.");
        } else if (action === "reboot") {
            showTurnStatus("Assistant session rebooted.");
        } else if (action === "delete") {
            showTurnStatus("Saved assistant data deleted.");
        }
    } catch (error) {
        if (assistantDialog.open) {
            settingsError.textContent = error.message;
        } else {
            showTurnStatus(error.message, true);
        }
    } finally {
        savingProfile = false;
        settingsSubmit.disabled = false;
    }
}

const editors = {
    rename: {title: "Choose an avatar", description: ""},
    avatar: {title: "Choose an avatar", description: ""},
    instructions: {title: "Instructions", description: ""},
    reboot: {
        title: "Reboot assistant session",
        description: "This ends an active call and clears the conversation context used for new replies. Saved chat, your typed draft, and preferences stay.",
        submit: "Reboot assistant",
    },
    delete: {
        title: "Delete saved assistant data",
        description: "This deletes the saved conversation, call records, memory, name, avatar, custom instructions, assistant settings, and recent activity for this database. It ends an active call. Your typed draft, appearance, project files, and models stay. Type DELETE to confirm.",
        submit: "Delete saved data",
    },
};
const instructionsCounter = document.querySelector("#instructions-counter");
const instructionsHint = document.querySelector("#instructions-hint");

function updateInstructionsCounter() {
    if (instructionsCounter) {
        const len = instructionsField?.value?.length || 0;
        instructionsCounter.textContent = `${len.toLocaleString()} / 35,000`;
    }
}

instructionsField?.addEventListener("input", updateInstructionsCounter);
document.querySelector("#assistant-dialog-x")?.addEventListener("click", () => assistantDialog.close());

function updateAvatarOptions() {
    const customUrl = pickedAvatar?.url || avatarImageUrl();
    paintAvatar(document.querySelector("#avatar-preview-icon"), selectedAvatar, customUrl);
    if (customUrl) {
        paintAvatar(avatarCustomIcon, "custom", customUrl);
    }
    avatarOptions.querySelector("[data-avatar=custom]").hidden = !pickedAvatar && !profile?.customAvatar;
    avatarOptions.querySelectorAll("[data-avatar]").forEach((button) => {
        button.setAttribute("aria-pressed", String(button.dataset.avatar === selectedAvatar));
    });
}

function resetAvatarSelection() {
    avatarSelection++;
    if (pickedAvatar) {
        URL.revokeObjectURL(pickedAvatar.url);
        pickedAvatar = null;
    }
}

function imageDimensions(bytes) {
    const data = new DataView(bytes);
    if (data.byteLength < 24) {
        return [];
    }
    if (data.getUint32(0) === 0x89504e47 && data.getUint32(4) === 0x0d0a1a0a && data.getUint32(12) === 0x49484452) {
        return ["image/png", data.getUint32(16), data.getUint32(20)];
    }
    if (data.getUint16(0) === 0xffd8) {
        let offset = 2;
        while (offset + 4 <= data.byteLength && data.getUint8(offset++) === 0xff) {
            while (offset + 3 <= data.byteLength && data.getUint8(offset) === 0xff) {
                offset++;
            }
            if (offset + 3 > data.byteLength) {
                break;
            }
            const marker = data.getUint8(offset++);
            const size = data.getUint16(offset);
            if (marker === 0xd9 || marker === 0xda || size < 2 || offset + size > data.byteLength) {
                break;
            }
            if (size >= 8 && marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
                return ["image/jpeg", data.getUint16(offset + 5), data.getUint16(offset + 3)];
            }
            offset += size;
        }
    }
    return [];
}

async function avatarThumbnail(file) {
    if (!file.size || file.size > 3 * 1024 * 1024) {
        throw new Error("Choose a PNG or JPEG up to 3 MiB.");
    }
    const bytes = await file.arrayBuffer();
    const [type, width, height] = imageDimensions(bytes);
    if (!type || (file.type && file.type !== type) || !width || !height ||
        width > 4096 || height > 4096 || width * height > 8_000_000) {
        throw new Error("Choose a valid PNG or JPEG no larger than 4096 pixels per side and 8 megapixels.");
    }
    const image = await createImageBitmap(new Blob([bytes], {type}));
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 160;
    try {
        const size = Math.min(image.width, image.height);
        canvas.getContext("2d").drawImage(image, (image.width - size) / 2, (image.height - size) / 2,
            size, size, 0, 0, 160, 160);
    } finally {
        image.close();
    }
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!blob) {
        throw new Error("Could not create the avatar thumbnail.");
    }
    let raw = "";
    for (const octet of new Uint8Array(await blob.arrayBuffer())) {
        raw += String.fromCharCode(octet);
    }
    return {image: btoa(raw), url: URL.createObjectURL(blob)};
}

document.querySelector("#avatar-add").addEventListener("click", () => avatarFile.click());
avatarFile.addEventListener("change", async () => {
    const [file] = avatarFile.files;
    avatarFile.value = "";
    if (!file) {
        return;
    }
    const selection = ++avatarSelection;
    settingsError.textContent = "";
    settingsSubmit.disabled = true;
    try {
        const thumbnail = await avatarThumbnail(file);
        if (selection !== avatarSelection || !assistantDialog.open) {
            URL.revokeObjectURL(thumbnail.url);
            return;
        }
        if (pickedAvatar) {
            URL.revokeObjectURL(pickedAvatar.url);
        }
        pickedAvatar = thumbnail;
        selectedAvatar = "custom";
        updateAvatarOptions();
    } catch (error) {
        if (selection === avatarSelection && assistantDialog.open) {
            settingsError.textContent = error.message || "Could not read the selected image.";
        }
    } finally {
        if (selection === avatarSelection) {
            settingsSubmit.disabled = false;
        }
    }
});
assistantDialog.addEventListener("close", () => {
    if (!assistantDialog.open) {
        resetAvatarSelection();
        settingsSubmit.disabled = false;
    }
});

function openAssistantEditor(action) {
    if (!profile || savingProfile) {
        showTurnStatus("Assistant settings are unavailable. Reload the page to try again.", true);
        return;
    }
    if (action === "pause") {
        void saveProfile(assistantPaused ? "resume" : "pause");
        return;
    }
    const focusName = action === "rename";
    dialogAction = action === "rename" ? "avatar" : action;
    const editor = editors[dialogAction];
    document.querySelector("#assistant-dialog-title").textContent = editor.title;
    const descEl = document.querySelector("#assistant-dialog-description");
    descEl.textContent = editor.description;
    descEl.hidden = !editor.description;
    settingsSubmit.textContent = editor.submit || "Save";
    settingsSubmit.classList.toggle("end-call", dialogAction === "delete");
    settingsError.textContent = "";
    const hasDeleteField = dialogAction === "delete";
    assistantEdit.hidden = assistantEditLabel.hidden = !hasDeleteField;
    assistantEdit.required = hasDeleteField;
    assistantEdit.maxLength = 6;
    assistantEdit.value = "";
    assistantEditLabel.textContent = "Confirmation";
    instructionsField.hidden = instructionsLabel.hidden = dialogAction !== "instructions";
    instructionsField.value = profile.instructions;
    if (instructionsCounter) {
        instructionsCounter.hidden = dialogAction !== "instructions";
    }
    if (instructionsHint) {
        instructionsHint.hidden = dialogAction !== "instructions";
    }
    updateInstructionsCounter();
    avatarOptions.hidden = dialogAction !== "avatar";
    avatarNameInput.required = dialogAction === "avatar";
    avatarNameInput.value = profile.name;
    resetAvatarSelection();
    selectedAvatar = profile.avatar;
    updateAvatarOptions();
    assistantDialog.showModal();
    if (hasDeleteField) {
        assistantEdit.focus();
    } else if (dialogAction === "instructions") {
        instructionsField.focus();
    } else if (dialogAction === "avatar") {
        if (focusName) {
            avatarNameInput.focus();
            avatarNameInput.select();
        } else {
            avatarOptions.querySelector("[aria-pressed=true]").focus();
        }
    } else {
        document.querySelector("#assistant-dialog-close").focus();
    }
}

assistantMenu.addEventListener("click", (event) => {
    const action = event.target.closest("[data-assistant-action]")?.dataset.assistantAction;
    if (action) {
        assistantMenu.open = false;
        assistantMenu.querySelector("summary").focus();
        openAssistantEditor(action);
    }
});
assistantMenu.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && assistantMenu.open) {
        event.preventDefault();
        assistantMenu.open = false;
        assistantMenu.querySelector("summary").focus();
    }
});
document.addEventListener("pointerdown", (event) => {
    if (assistantMenu.open && !assistantMenu.contains(event.target)) {
        assistantMenu.open = false;
    }
});
document.querySelectorAll("[data-avatar-picker]").forEach((button) => {
    button.addEventListener("click", () => {
        if (button.id === "profile-avatar" && typeof activeCall !== "undefined" && activeCall) {
            return;
        }
        openAssistantEditor("avatar");
    });
});
document.querySelectorAll("[data-profile-rename]").forEach((button) => {
    button.addEventListener("click", () => openAssistantEditor("rename"));
});
document.querySelector("#profile-slack")?.addEventListener("click", () => {
    slackDialog.showModal();
});
document.querySelectorAll("[data-mobile-profile-open]").forEach((button) => {
    button.addEventListener("click", () => document.querySelector("#mobile-profile").showModal());
});
document.querySelector("#assistant-dialog-close").addEventListener("click", () => assistantDialog.close());
document.querySelector("#more-diagnostics-btn")?.addEventListener("click", () => {
    if (typeof closeSidebarPopovers === "function") {
        closeSidebarPopovers();
    }
    if (typeof closeMobileSidebar === "function") {
        closeMobileSidebar();
    }
    document.querySelector("#diagnostics-dialog").showModal();
});
avatarOptions.addEventListener("click", (event) => {
    const avatar = event.target.closest("[data-avatar]")?.dataset.avatar;
    if (avatar) {
        selectedAvatar = avatar;
        updateAvatarOptions();
    }
});
assistantForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = {
        name: avatarNameInput.value.trim(),
        instructions: instructionsField.value,
        avatar: selectedAvatar,
        confirmation: assistantEdit.value,
    };
    if (dialogAction === "delete" && values.confirmation !== "DELETE") {
        settingsError.textContent = "Type DELETE to confirm.";
        return;
    }
    if (dialogAction === "avatar") {
        if (!values.name || values.name.length > 40) {
            settingsError.textContent = "Enter a name between 1 and 40 characters.";
            avatarNameInput.focus();
            return;
        }
        void saveProfile("identity", {
            name: values.name,
            avatar: selectedAvatar,
            ...(selectedAvatar === "custom" && pickedAvatar ? {image: pickedAvatar.image} : {}),
        });
        return;
    }
    const field = {instructions: "instructions", delete: "confirmation"}[dialogAction];
    void saveProfile(dialogAction, field ? {[field]: values[field]} : {});
});

const browserEntry = document.querySelector("#browser-entry");
const browserAddress = document.querySelector("#browser-url");
const browserStatus = document.querySelector("#browser-status");
const browserExternal = document.querySelector("#browser-external");
const browserViewportWrap = document.querySelector("#browser-viewport-wrap");
const browserLiveImg = document.querySelector("#browser-live-img");
const browserControlBar = document.querySelector("#browser-control-bar");
const browserControlLabel = document.querySelector("#browser-control-label");
const browserTakeoverBtn = document.querySelector("#browser-takeover");
const browserTypeForm = document.querySelector("#browser-type-form");
const browserTypeInput = document.querySelector("#browser-type-input");
let browserControl = "dot";
let browserFrameTimer = null;

function stopBrowserPolling() {
    clearTimeout(browserFrameTimer);
    browserFrameTimer = null;
}

function syncBrowserControls(state) {
    browserControl = state?.control || "dot";
    const active = Boolean(state?.active);
    if (browserViewportWrap) {
        browserViewportWrap.hidden = !active;
    }
    if (browserControlBar) {
        browserControlBar.hidden = !active;
    }
    if (browserControlLabel) {
        browserControlLabel.textContent = browserControl === "user" ? "You have control" : `Your ${assistantName} has control`;
    }
    if (browserTakeoverBtn) {
        browserTakeoverBtn.textContent = browserControl === "user" ? `Hand back to ${assistantName}` : "Take over";
    }
    if (browserTypeForm) {
        browserTypeForm.hidden = browserControl !== "user";
    }
    if (state?.url && state.url !== "about:blank") {
        browserAddress.value = state.url;
        browserExternal.href = state.url;
        browserExternal.hidden = false;
        browserStatus.textContent = state.title || state.url;
    }
}

function refreshBrowserFrame() {
    if (!browserOpen || !browserLiveImg) {
        return;
    }
    browserLiveImg.src = `/api/browser/frame.jpg?t=${Date.now()}`;
    clearTimeout(browserFrameTimer);
    browserFrameTimer = setTimeout(refreshBrowserFrame, browserControl === "user" ? 700 : 1400);
}

browserEntry.addEventListener("click", async () => {
    transcriptOpen = false;
    browserOpen = true;
    syncCallSurface();
    browserAddress.focus();
    try {
        const st = await request("/api/browser");
        syncBrowserControls(st);
        if (st.active) {
            refreshBrowserFrame();
        }
    } catch {
        // Browser stays ready for URL submission.
    }
});

function closeBrowserPane() {
    browserOpen = false;
    stopBrowserPolling();
    syncCallSurface();
    browserEntry.focus();
}

document.querySelector("#browser-close").addEventListener("click", closeBrowserPane);
document.querySelector("#browser-expand")?.addEventListener("click", () => {
    document.body.classList.toggle("rail-expanded");
});

document.querySelector("#browser-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const value = browserAddress.value.trim();
    if (!value) {
        return;
    }
    browserStatus.textContent = "Loading page in Chromium…";
    try {
        const st = await request("/api/browser", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({action: "navigate", url: value}),
        });
        syncBrowserControls(st);
        refreshBrowserFrame();
    } catch (error) {
        browserStatus.textContent = error.message || "Could not open that URL.";
    }
});

document.querySelector("#browser-back")?.addEventListener("click", async () => {
    try {
        syncBrowserControls(await request("/api/browser", {
            method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "back"}),
        }));
        refreshBrowserFrame();
    } catch (error) {
        browserStatus.textContent = error.message;
    }
});

document.querySelector("#browser-reload")?.addEventListener("click", async () => {
    try {
        syncBrowserControls(await request("/api/browser", {
            method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "reload"}),
        }));
        refreshBrowserFrame();
    } catch (error) {
        browserStatus.textContent = error.message;
    }
});

browserTakeoverBtn?.addEventListener("click", async () => {
    const nextControl = browserControl === "user" ? "dot" : "user";
    try {
        syncBrowserControls(await request("/api/browser", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({action: "control", control: nextControl}),
        }));
    } catch (error) {
        browserStatus.textContent = error.message;
    }
});

browserLiveImg?.addEventListener("click", async (event) => {
    if (browserControl !== "user") {
        browserStatus.textContent = "Click 'Take over' first to interact with the page directly.";
        return;
    }
    const rect = browserLiveImg.getBoundingClientRect();
    const x = Math.round(((event.clientX - rect.left) / rect.width) * 1024);
    const y = Math.round(((event.clientY - rect.top) / rect.height) * 640);
    try {
        syncBrowserControls(await request("/api/browser", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({action: "click", x, y}),
        }));
        refreshBrowserFrame();
    } catch (error) {
        browserStatus.textContent = error.message;
    }
});

browserTypeForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = browserTypeInput?.value || "";
    if (!text) {
        return;
    }
    try {
        await request("/api/browser", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({action: "type", text}),
        });
        syncBrowserControls(await request("/api/browser", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({action: "key", key: "Enter"}),
        }));
        browserTypeInput.value = "";
        refreshBrowserFrame();
    } catch (error) {
        browserStatus.textContent = error.message;
    }
});

/* Contact Oxygen Anywhere, Slack Webhook, Settings & Plugins, and Reminders */
const contactDialog = document.querySelector("#contact-dialog");
document.querySelector("#contact-close-x")?.addEventListener("click", () => contactDialog?.close());
document.querySelector("#contact-call-btn")?.addEventListener("click", () => {
    contactDialog?.close();
    callOpen?.click();
});
document.querySelector("#contact-cta-btn")?.addEventListener("click", () => {
    contactDialog?.close();
    callOpen?.click();
});
document.querySelector("#contact-slack-btn")?.addEventListener("click", () => {
    contactDialog?.close();
    slackDialog?.showModal();
});

const slackStatusEl = document.querySelector("#slack-status");
const slackMsgInput = document.querySelector("#slack-message-input");
document.querySelector("#slack-close-btn")?.addEventListener("click", () => slackDialog?.close());
document.querySelector("#slack-open-settings")?.addEventListener("click", () => {
    slackDialog?.close();
    void openSettingsDialog();
});
document.querySelector("#slack-send-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!slackMsgInput?.value.trim()) {
        if (slackStatusEl) {
            slackStatusEl.textContent = "Enter a message to post to Slack.";
        }
        return;
    }
    try {
        await request("/api/slack", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({text: slackMsgInput.value.trim(), title: assistantName}),
        });
        slackMsgInput.value = "";
        if (slackStatusEl) {
            slackStatusEl.className = "turn-status";
            slackStatusEl.textContent = "Sent to Slack webhook.";
        }
    } catch (error) {
        if (slackStatusEl) {
            slackStatusEl.className = "turn-status error";
            slackStatusEl.textContent = error.message;
        }
    }
});

const settingsDialog = document.querySelector("#settings-dialog");
const settingsSaveStatus = document.querySelector("#settings-save-status");

function populateSettingsUI(data) {
    const cfg = data.config || {};
    document.querySelector("#cfg-provider").value = cfg.provider || "ollama";
    document.querySelector("#cfg-ollama-model").value = cfg.ollama_model || "qwen3:1.7b";
    document.querySelector("#cfg-gemini-model").value = cfg.gemini_model || "gemini-2.5-flash";
    document.querySelector("#cfg-openai-model").value = cfg.openai_model || "gpt-4o-mini";
    document.querySelector("#cfg-tts-mode").value = cfg.tts_mode || "auto";
    document.querySelector("#cfg-search-provider").value = cfg.search_provider || "builtin";
    document.querySelector("#cfg-auto-memory").checked = cfg.auto_memory !== "0";

    document.querySelector("#cfg-gemini-key").value = "";
    document.querySelector("#cfg-openai-key").value = "";
    document.querySelector("#cfg-search-key").value = "";
    document.querySelector("#cfg-slack-url").value = "";
    document.querySelector("#cfg-gemini-status").textContent = cfg.gemini_api_key_configured ? `Saved (${cfg.gemini_api_key_preview})` : "Not set";
    document.querySelector("#cfg-openai-status").textContent = cfg.openai_api_key_configured ? `Saved (${cfg.openai_api_key_preview})` : "Not set";
    document.querySelector("#cfg-search-status").textContent = cfg.search_api_key_configured ? `Saved (${cfg.search_api_key_preview})` : "Not set";
    document.querySelector("#cfg-slack-status").textContent = cfg.slack_webhook_url_configured ? `Saved (${cfg.slack_webhook_url_preview})` : "Not set";

    const ollamaList = document.querySelector("#ollama-models-list");
    const pulled = data.modelStatus?.installedOllamaModels || [];
    ollamaList.replaceChildren(...pulled.map((tag) => {
        const opt = document.createElement("option");
        opt.value = tag;
        return opt;
    }));

    const tts = data.tts || {};
    document.querySelector("#cfg-tts-caps").textContent =
        `Local Windows voices: ${(tts.localLanguages || []).join(", ") || "none"} · ` +
        `Edge neural TTS: ${tts.edgeTtsInstalled ? "installed" : "not installed"} · ` +
        `OpenAI TTS: ${tts.openaiTtsReady ? "key saved" : "no key"}`;

    const pluginsUl = document.querySelector("#plugins-status-list");
    pluginsUl.replaceChildren(...(data.plugins || []).map((pl) => {
        const li = document.createElement("li");
        const info = document.createElement("div");
        const title = document.createElement("strong");
        title.textContent = pl.name;
        const desc = document.createElement("div");
        desc.className = "profile-meta";
        desc.textContent = pl.description;
        info.append(title, desc);
        const badge = document.createElement("span");
        badge.className = "key-badge";
        badge.textContent = pl.connected ? "Ready" : "Needs setup";
        li.append(info, badge);
        return li;
    }));
}

async function openSettingsDialog() {
    assistantMenu.open = false;
    if (typeof closeMobileSidebar === "function") {
        closeMobileSidebar();
    }
    settingsSaveStatus.textContent = "";
    settingsDialog.showModal();
    try {
        populateSettingsUI(await request("/api/settings"));
    } catch (error) {
        settingsSaveStatus.className = "turn-status error";
        settingsSaveStatus.textContent = error.message;
    }
}

const pluginsDialog = document.querySelector("#plugins-dialog");

async function openPluginsDialog() {
    assistantMenu.open = false;
    if (typeof closeMobileSidebar === "function") {
        closeMobileSidebar();
    }
    pluginsDialog?.showModal();
    try {
        populateSettingsUI(await request("/api/settings"));
    } catch {
        // Keep plugins modal responsive if status refresh fails.
    }
}

document.querySelector("#sidebar-plugins-btn")?.addEventListener("click", () => {
    if (typeof closeSidebarPopovers === "function") {
        closeSidebarPopovers();
    }
    void openPluginsDialog();
});
document.querySelector("#plugins-close-x")?.addEventListener("click", () => pluginsDialog?.close());
document.querySelector("#plugins-close-btn")?.addEventListener("click", () => pluginsDialog?.close());
document.querySelector("#settings-open")?.addEventListener("click", () => void openSettingsDialog());
document.querySelector("#settings-close-btn")?.addEventListener("click", () => settingsDialog?.close());

document.querySelector("#settings-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
        provider: document.querySelector("#cfg-provider").value,
        ollama_model: document.querySelector("#cfg-ollama-model").value.trim() || "qwen3:1.7b",
        gemini_model: document.querySelector("#cfg-gemini-model").value.trim() || "gemini-2.5-flash",
        openai_model: document.querySelector("#cfg-openai-model").value.trim() || "gpt-4o-mini",
        tts_mode: document.querySelector("#cfg-tts-mode").value,
        search_provider: document.querySelector("#cfg-search-provider").value,
        auto_memory: document.querySelector("#cfg-auto-memory").checked ? "1" : "0",
    };
    const gk = document.querySelector("#cfg-gemini-key").value.trim();
    const ok = document.querySelector("#cfg-openai-key").value.trim();
    const sk = document.querySelector("#cfg-search-key").value.trim();
    const wu = document.querySelector("#cfg-slack-url").value.trim();
    if (gk) payload.gemini_api_key = gk;
    if (ok) payload.openai_api_key = ok;
    if (sk) payload.search_api_key = sk;
    if (wu) payload.slack_webhook_url = wu;
    try {
        const res = await request("/api/settings", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(payload),
        });
        populateSettingsUI(res);
        settingsSaveStatus.className = "turn-status";
        settingsSaveStatus.textContent = `Saved. ${res.modelStatus?.message || ""}`;
        modelStatus.textContent = res.modelStatus?.message || "";
        chatReady = Boolean(res.modelStatus?.ready);
        input.disabled = !chatReady;
        syncSendButton();
    } catch (error) {
        settingsSaveStatus.className = "turn-status error";
        settingsSaveStatus.textContent = error.message;
    }
});

/* Scheduled Reminders & Background Tasks */
const tasksDialog = document.querySelector("#tasks-dialog");
const tasksListEl = document.querySelector("#tasks-list");
const tasksStatusEl = document.querySelector("#tasks-status");

function renderTasks(tasks) {
    if (!tasksListEl) {
        return;
    }
    if (!tasks.length) {
        const li = document.createElement("li");
        li.className = "profile-meta";
        li.textContent = "No scheduled reminders yet.";
        tasksListEl.replaceChildren(li);
        return;
    }
    tasksListEl.replaceChildren(...tasks.map((t) => {
        const li = document.createElement("li");
        const meta = document.createElement("div");
        const title = document.createElement("strong");
        title.textContent = t.title;
        const sub = document.createElement("div");
        sub.className = "profile-meta";
        sub.textContent = `${t.prompt} · ${t.enabled ? "Active" : "Done/Paused"} · Next: ${displayTime(t.nextRunAt)}`;
        meta.append(title, sub);
        const actions = document.createElement("div");
        const del = document.createElement("button");
        del.type = "button";
        del.textContent = "Delete";
        del.addEventListener("click", async () => {
            const res = await request("/api/tasks", {
                method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "delete", id: t.id}),
            });
            renderTasks(res.tasks);
        });
        actions.append(del);
        li.append(meta, actions);
        return li;
    }));
}

document.querySelector("#more-tasks-btn")?.addEventListener("click", async () => {
    if (typeof closeSidebarPopovers === "function") {
        closeSidebarPopovers();
    }
    if (typeof closeMobileSidebar === "function") {
        closeMobileSidebar();
    }
    tasksStatusEl.textContent = "";
    tasksDialog.showModal();
    try {
        renderTasks((await request("/api/tasks")).tasks);
    } catch (error) {
        tasksStatusEl.textContent = error.message;
    }
});
document.querySelector("#tasks-close-btn")?.addEventListener("click", () => tasksDialog?.close());
document.querySelector("#tasks-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
        const res = await request("/api/tasks", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                action: "add",
                title: document.querySelector("#task-title-input").value,
                prompt: document.querySelector("#task-prompt-input").value,
                delayMinutes: Number(document.querySelector("#task-delay-input").value || 5),
                intervalMinutes: Number(document.querySelector("#task-interval-input").value || 0),
            }),
        });
        renderTasks(res.tasks);
        document.querySelector("#task-title-input").value = "";
        document.querySelector("#task-prompt-input").value = "";
        tasksStatusEl.textContent = "Reminder scheduled.";
    } catch (error) {
        tasksStatusEl.textContent = error.message;
    }
});
document.querySelector("#tasks-run-now")?.addEventListener("click", async () => {
    try {
        const res = await request("/api/tasks", {
            method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "run-due"}),
        });
        renderTasks(res.tasks);
        if (activeThreadId === "dot") {
            await switchThread("dot");
        }
        tasksStatusEl.textContent = "Checked due tasks.";
    } catch (error) {
        tasksStatusEl.textContent = error.message;
    }
});

void refreshProfile();
