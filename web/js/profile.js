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
    window.syncSearch?.();
    document.querySelector("#activity-empty").hidden = data.activity.length > 0;
    activityList.replaceChildren(...data.activity.map(({label, at}) => {
        const item = document.createElement("li");
        const time = document.createElement("time");
        time.dateTime = at;
        time.textContent = displayTime(at);
        const detail = prefButton(label, () => {
            const dlg = prefDialog(label);
            dlg.append(prefNode("p", "Completed · " + displayTime(at)));
            if (label.startsWith("Reminder")) dlg.append(prefButton("Manage reminders", () => {
                dlg.close(); document.querySelector("#more-tasks-btn").click();
            }));
        });
        item.append(detail, time);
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
        description: "This permanently deletes all chats, message versions, call records, memories, assistant identity, instructions, scheduled reminders, activity, and uploaded and generated Space files. It ends any active call. Your account, provider settings, skills, appearance and coding workspaces stay. Type DELETE to confirm.",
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

function populateLocalProviderSettings(data) {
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
        `Installed voices: ${(tts.localLanguages || []).join(", ") || "none"} · ` +
        `Edge neural TTS: ${tts.edgeTtsInstalled ? "installed" : "not installed"} · ` +
        `OpenAI TTS: ${tts.openaiTtsReady ? "key saved" : "no key"}`;

}
function populateSettingsUI(data) {
    if (document.querySelector("#settings-form")) populateLocalProviderSettings(data);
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
    settingsDialog.showModal();
    if (!document.querySelector('#settings-form[data-local-personal-keys="true"]')) return;
    settingsSaveStatus.textContent = "";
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

/* Full-Page Plugins & Skills Directory */
const pluginsViewEl = document.querySelector("#plugins-view");
const pluginsDirGridEl = document.querySelector("#plugins-directory-grid");
const pluginsSearchEl = document.querySelector("#plugins-search");
let pluginsCatalogData = [];
let activePluginTab = "plugins";

async function openPluginsView() {
    if (!pluginsViewEl) return;
    if (typeof closeSidebarPopovers === "function") closeSidebarPopovers();
    if (typeof closeMobileSidebar === "function") closeMobileSidebar();
    closeSpaceView();
    document.querySelector(".chat").hidden = true;
    pluginsViewEl.hidden = false;
    try {
        const res = await request("/api/settings");
        pluginsCatalogData = res.plugins || [];
    } catch {
        pluginsCatalogData = [];
    }
    renderPluginsDirectory();
}

document.querySelector("#sidebar-plugins-btn")?.addEventListener("click", () => void openPluginsView());
document.querySelector("#plugins-view-back")?.addEventListener("click", closeSpaceView);

pluginsSearchEl?.addEventListener("input", renderPluginsDirectory);
document.querySelectorAll("[data-plugin-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
        activePluginTab = btn.dataset.pluginTab || "plugins";
        document.querySelectorAll("[data-plugin-tab]").forEach((b) => b.classList.toggle("is-active", b === btn));
        renderPluginsDirectory();
    });
});
document.querySelector("#plugins-close-x")?.addEventListener("click", () => pluginsDialog?.close());
document.querySelector("#plugins-close-btn")?.addEventListener("click", () => pluginsDialog?.close());

document.querySelector("#settings-open")?.addEventListener("click", () => {
    if (typeof closeSidebarPopovers === "function") closeSidebarPopovers();
    if (typeof closeMobileSidebar === "function") closeMobileSidebar();
    closeSpaceView();
    document.querySelector(".chat").hidden = true;
    const fs = document.querySelector("#full-settings-view");
    if (fs) {
        fs.hidden = false;
        void renderFullSettings("general");
    }
});

document.querySelectorAll("[data-suggest]").forEach((btn) => {
    btn.addEventListener("click", () => {
        if (!input) return;
        input.value = btn.dataset.suggest || "";
        if (typeof resizeComposer === "function") resizeComposer();
        if (typeof syncSendButton === "function") syncSendButton();
        document.querySelector("#composer")?.requestSubmit();
    });
});

document.querySelector("#projects-toggle-btn")?.addEventListener("click", () => {
    const list = document.querySelector("#project-list");
    if (list) list.hidden = !list.hidden;
});
/* Chat / Work Mode Toggle & Temporary Chat */
let workMode = "chat";
document.querySelectorAll("[data-work-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
        workMode = btn.dataset.workMode === "work" ? "work" : "chat";
        document.querySelectorAll("[data-work-mode]").forEach((b) => {
            const active = b.dataset.workMode === workMode;
            b.classList.toggle("is-active", active);
            b.setAttribute("aria-selected", String(active));
        });
        if (input) {
            input.placeholder = workMode === "work" ? "Work with Oxygen (tasks, files, code)…" : "Send a message";
        }
        const heroTitle = document.querySelector("#home-hero-title");
        if (heroTitle && document.body.classList.contains("is-empty-home") && activeThreadId !== "__temp__") {
            heroTitle.textContent = workMode === "work" ? "What should we work on?" : "What's on your mind today?";
        }
    });
});

document.querySelector("#temp-chat-btn")?.addEventListener("click", () => {
    if (typeof switchThread === "function") {
        void switchThread(activeThreadId === "__temp__" ? "__draft__" : "__temp__");
    }
});

/* Profile Activity / Files Tabs */
const profileFilesListEl = document.querySelector("#profile-files-list");
const profileFilesEmptyEl = document.querySelector("#profile-files-empty");
document.querySelectorAll("[data-profile-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
        const target = tab.dataset.profileTab;
        document.querySelectorAll("[data-profile-tab]").forEach((t) => {
            const active = t.dataset.profileTab === target;
            t.classList.toggle("is-active", active);
            t.setAttribute("aria-selected", String(active));
        });
        const actEl = document.querySelector("#profile-tab-activity");
        const filesEl = document.querySelector("#profile-tab-files");
        const custEl = document.querySelector("#profile-tab-customize");
        if (actEl) actEl.hidden = target !== "activity";
        if (filesEl) filesEl.hidden = target !== "files";
        if (custEl) custEl.hidden = target !== "customize";
        if (target === "files") {
            void refreshProfileFiles();
        }
    });
});
document.querySelector("#prof-edit-instructions")?.addEventListener("click", () => openAssistantEditor("instructions"));

/* Space Workspace View */
const spaceViewEl = document.querySelector("#space-view");
const spaceFilesListEl = document.querySelector("#space-files-list");
const spaceSearchInput = document.querySelector("#space-search");
let spaceFilesData = [];
let spaceCategory = "all";

function renderSpaceFiles() {
    if (!spaceFilesListEl) {
        return;
    }
    const q = (spaceSearchInput?.value || "").trim().toLowerCase();
    const filtered = spaceFilesData.filter((f) => {
        if (q && !(f.name || "").toLowerCase().includes(q)) return false;
        const mime = (f.mime || "").toLowerCase();
        if (spaceCategory === "images") return mime.startsWith("image/");
        if (spaceCategory === "audio") return mime.startsWith("audio/");
        if (spaceCategory === "documents") return !mime.startsWith("image/") && !mime.startsWith("audio/");
        return true;
    });
    if (!filtered.length) {
        const emptyLi = document.createElement("li");
        emptyLi.className = "profile-meta";
        emptyLi.textContent = "No files in Space yet.";
        spaceFilesListEl.replaceChildren(emptyLi);
        return;
    }
    spaceFilesListEl.replaceChildren(...filtered.map((f) => {
        const li = document.createElement("li");
        li.className = "space-file-card";
        if ((f.mime || "").startsWith("image/") && f.source === "generated") {
            const thumb = document.createElement("img");
            thumb.className = "space-thumb";
            thumb.src = `/api/files/${f.id}?inline=1`;
            thumb.alt = f.name;
            li.append(thumb);
        }
        const nameEl = document.createElement("strong");
        nameEl.textContent = f.name;
        const metaEl = document.createElement("span");
        metaEl.className = "profile-meta";
        metaEl.textContent = `${f.source === "uploaded" ? "Uploaded" : "Generated"} · ${Math.max(1, Math.round((f.size || 0) / 1024))} KB`;
        const actions = document.createElement("div");
        actions.className = "space-file-actions";
        if (f.source === "generated") {
            const dl = document.createElement("a");
            dl.href = `/api/files/${f.id}`;
            dl.download = f.name;
            dl.textContent = "Download";
            actions.append(dl);
        }
        const del = document.createElement("button");
        del.type = "button";
        del.textContent = "Delete";
        del.addEventListener("click", async () => {
            try {
                const res = await request("/api/space/files", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ action: "delete", id: f.id, source: f.source }),
                });
                spaceFilesData = res.files || [];
                renderSpaceFiles();
            } catch (err) {
                showTurnStatus(err.message || "Could not delete file.", true);
            }
        });
        const toggle = prefButton(t.enabled ? "Pause" : "Resume", async () => {
            const res = await prefPost("/api/tasks", {action:"toggle",id:t.id,enabled:!t.enabled});
            renderTasks(res.tasks);
        });
        actions.append(toggle,del);
        if (t.enabled) actions.append(prefButton("Calendar",()=>window.downloadCalendar(t)));
        li.append(nameEl, metaEl, actions);
        return li;
    }));
}

async function openSpaceView() {
    if (!spaceViewEl) return;
    if (typeof closeMobileSidebar === "function") closeMobileSidebar();
    closeSpaceView();
    document.querySelector(".chat").hidden = true;
    spaceViewEl.hidden = false;
    try {
        const res = await request("/api/space/files");
        spaceFilesData = res.files || [];
        renderSpaceFiles();
    } catch {
        spaceFilesData = [];
        renderSpaceFiles();
    }
}

function closeSpaceView() {
    if (!activeCall && (profileOpen || browserOpen || transcriptOpen)) {
        profileOpen = browserOpen = transcriptOpen = false;
        syncCallSurface();
    }
    if (spaceViewEl) spaceViewEl.hidden = true;
    const pluginsEl = document.querySelector("#plugins-view");
    if (pluginsEl) pluginsEl.hidden = true;
    const codingEl = document.querySelector("#coding-view");
    if (codingEl) codingEl.hidden = true;
    const fullSettingsEl = document.querySelector("#full-settings-view");
    if (fullSettingsEl) fullSettingsEl.hidden = true;
    const chatEl = document.querySelector(".chat");
    if (chatEl) chatEl.hidden = false;
}

document.querySelector("#space-view-grid")?.addEventListener("click", () => {
    spaceFilesListEl?.classList.remove("space-files-list-mode");
    spaceFilesListEl?.classList.add("space-files-grid");
    document.querySelector("#space-view-grid")?.classList.add("is-active");
    document.querySelector("#space-view-list")?.classList.remove("is-active");
});
document.querySelector("#space-view-list")?.addEventListener("click", () => {
    spaceFilesListEl?.classList.remove("space-files-grid");
    spaceFilesListEl?.classList.add("space-files-list-mode");
    document.querySelector("#space-view-list")?.classList.add("is-active");
    document.querySelector("#space-view-grid")?.classList.remove("is-active");
});

/* Coding Workspace */
const codingViewEl = document.querySelector("#coding-view");
document.querySelector("#more-coding-btn")?.addEventListener("click", () => {
    if (typeof closeSidebarPopovers === "function") closeSidebarPopovers();
    if (typeof closeMobileSidebar === "function") closeMobileSidebar();
    closeSpaceView();
    document.querySelector(".chat").hidden = true;
    if (codingViewEl) codingViewEl.hidden = false;
});
document.querySelector("#coding-back-btn")?.addEventListener("click", closeSpaceView);
document.querySelector("#coding-task-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const taskTxt = document.querySelector("#coding-task-input")?.value?.trim();
    if (!taskTxt) return;
    closeSpaceView();
    if (typeof switchThread === "function") {
        await switchThread("__draft__");
    }
    if (input) {
        input.value = taskTxt;
        if (typeof resizeComposer === "function") resizeComposer();
        if (typeof syncSendButton === "function") syncSendButton();
        document.querySelector("#composer")?.requestSubmit();
    }
});

/* Full-Page Settings Workspace */
const fullSettingsViewEl = document.querySelector("#full-settings-view");
const fullSettingsContentEl = document.querySelector("#full-settings-content");
let activeSettingsCat = "general";

document.querySelector("#sidebar-space-btn")?.addEventListener("click", () => void openSpaceView());
document.querySelector("#space-back-btn")?.addEventListener("click", closeSpaceView);
document.querySelector("#space-upload-btn")?.addEventListener("click", () => document.querySelector("#attachments")?.click());
spaceSearchInput?.addEventListener("input", renderSpaceFiles);
document.querySelectorAll("[data-space-cat]").forEach((btn) => {
    btn.addEventListener("click", () => {
        spaceCategory = btn.dataset.spaceCat || "all";
        document.querySelectorAll("[data-space-cat]").forEach((b) => b.classList.toggle("is-active", b === btn));
        renderSpaceFiles();
    });
});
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
        li.textContent = "No scheduled tasks yet.";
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
        if (t.runs?.length) {
            const history = prefNode("details");
            history.append(prefNode("summary","History · "+t.runs[0].status));
            for (const run of t.runs) history.append(prefNode("p",displayTime(run.time)+" · "+run.status+" · "+run.detail));
            meta.append(history);
        }
        const actions = document.createElement("div");
        const del = document.createElement("button");
        del.type = "button";
        del.textContent = "Delete";
        del.addEventListener("click", async () => {
            if (!confirm("Delete this task and its history?")) return;
            const res = await request("/api/tasks", {
                method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "delete", id: t.id}),
            });
            renderTasks(res.tasks);
        });
        const toggle = prefButton(t.enabled ? "Pause" : "Resume", async () => {
            const res = await prefPost("/api/tasks", {action:"toggle",id:t.id,enabled:!t.enabled});
            renderTasks(res.tasks);
        });
        actions.append(toggle,del);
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
                kind: document.querySelector("#task-kind").value,
                title: document.querySelector("#task-title-input").value,
                prompt: document.querySelector("#task-prompt-input").value,
                delayMinutes: Number(document.querySelector("#task-delay-input").value || 5),
                intervalMinutes: Number(document.querySelector("#task-interval-input").value || 0),
            }),
        });
        renderTasks(res.tasks);
        document.querySelector("#task-title-input").value = "";
        document.querySelector("#task-prompt-input").value = "";
        tasksStatusEl.textContent = "Task scheduled.";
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

// Account-scoped preferences, shared by chat, dictation, and voice calls.
function prefNode(tag, text, css) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (css) node.className = css;
    return node;
}
function prefButton(text, action, css) {
    const btn = prefNode("button", text, css);
    btn.type = "button";
    btn.addEventListener("click", action);
    return btn;
}
function prefDialog(title) {
    const dlg = prefNode("dialog", null, "settings-dialog pref-dialog");
    const h = prefNode("h2", title);
    const close = prefButton("×", () => dlg.close());
    close.setAttribute("aria-label", "Close");
    h.append(close);
    dlg.append(h);
    dlg.setAttribute("aria-label", title);
    dlg.onclose = () => dlg.remove();
    document.body.append(dlg);
    dlg.showModal();
    return dlg;
}
const prefPost = (path, values) => request(path, {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(values),
});
window.prefs = {
    skyKey:"Space",skyRules:"",skySpeech:false,classicTabs:false, autoEffort:true, turnPause:"Natural", handsFree:false, suggestions:true, sendShortcut:"Enter", workspace:"Chat", theme:matchMedia("(max-width:42rem)").matches ? "light" : "black", accent:"Blue",
    language:"", voice:"", speechLanguage:"", dictation:true, liveTranscript:true, microphone:"", speaker:"",
    contrast:"System", background:"", foreground:"", typeface:"System", motion:true, memory:true, personality:"Default", communication:"Default", replyLanguage:"Auto detect", skills:[],
};
const prefAccents = {Blue:"#039de4",Green:"#10825a",Purple:"#7951ce",Orange:"#ce6016",Pink:"#ca3881",Red:"#d43e43"};
function applyPreferences() {
    applyTheme(window.prefs.theme);
    const root = document.documentElement;
    const {contrast,background,foreground,typeface,motion} = window.prefs;
    root.dataset.contrast = contrast;
    root.dataset.motion = motion ? "on" : "off";
    root.style.fontFamily = {Serif:"Georgia,serif",Mono:"monospace",Sans:"Arial,sans-serif"}[typeface] || "";
    for (const [name, value] of [["--chat-backdrop",background],["--page",background],["--ink",foreground]]) {
        root.style.setProperty(name, /^#[0-9a-f]{6}$/i.test(value) ? value : "");
    }
    for (const token of ["--accent", "--user"]) {
        document.documentElement.style.setProperty(token, prefAccents[window.prefs.accent] || prefAccents.Blue);
    }
    document.documentElement.lang = window.prefs.language || navigator.language;
    localizePreferences();
    window.dispatchEvent(new Event("prefchange"));
}
window.prefsReady = request("/api/settings").then(({config}) => {
    const saved = JSON.parse(config.ui_prefs || "{}");
    for (const key of Object.keys(window.prefs)) {
        if (typeof saved[key] === typeof window.prefs[key]) window.prefs[key] = saved[key];
    }
}).catch(() => {}).finally(applyPreferences);
let prefQueue = Promise.resolve();
async function savePreferences(changes) {
    const save = prefQueue.then(async () => {
        const next = {...window.prefs,...changes};
        await prefPost("/api/settings", {ui_prefs:JSON.stringify(next)});
        window.prefs = next;
        applyPreferences();
    });
    prefQueue = save.catch(err => {
        prefDialog("Could not save preferences").append(prefNode("p", err.message));
    });
    return save;
}
function prefSelect(key, options, customChange) {
    const select = prefNode("select");
    for (const option of options) {
        const [id, name] = Array.isArray(option) ? option : [option,option];
        select.add(new Option(name,id));
    }
    select.value = window.prefs[key];
    select.onchange = () => customChange ? customChange(select.value) : savePreferences({[key]:select.value});
    return select;
}
function prefSwitch(key, value = window.prefs[key], change) {
    const toggle = prefNode("input");
    toggle.type = "checkbox";
    toggle.role = "switch";
    toggle.checked = value;
    toggle.onchange = () => change ? change(toggle.checked) : savePreferences({[key]:toggle.checked});
    return toggle;
}
function prefRow(name, control, description) {
    const row = prefNode("div", null, "settings-row");
    const label = prefNode("div", name);
    if (description) label.append(prefNode("div", description, "profile-meta"));
    if (control instanceof Element) control.setAttribute("aria-label", name);
    row.append(label,control);
    return row;
}
function localizePreferences() {
    const tamil = document.documentElement.lang.toLowerCase().startsWith("ta");
    const dictionary = {
        "New chat":"புதிய உரையாடல்", Space:"இடம்", Plugins:"செருகுநிரல்கள்", More:"மேலும்",
        "Security and login":"பாதுகாப்பு மற்றும் உள்நுழைவு", Account:"கணக்கு", Usage:"பயன்பாடு",
        General:"பொது", Appearance:"தோற்றம்", Voice:"குரல்", Personalization:"தனிப்பயனாக்கம்", Keyboard:"விசைப்பலகை",
        "Archived chats":"காப்பக உரையாடல்கள்","File storage":"கோப்பு சேமிப்பு","Data controls":"தரவு கட்டுப்பாடுகள்",
        Browser:"உலாவி", Environments:"சூழல்கள்", Help:"உதவி", "← Back to app":"← திரும்பிச் செல்",
        Activity:"செயல்பாடு",Files:"கோப்புகள்",Customize:"தனிப்பயனாக்கு"
    };
    for (const item of document.querySelectorAll(".sidebar-nav button > span:not([data-assistant-name]),[data-settings-cat],#full-settings-back,[data-profile-tab]")) {
        const source = item.dataset.originalText || item.textContent;
        if (dictionary[source]) {
            item.dataset.originalText = source;
            item.textContent = tamil ? dictionary[source] : source;
        }
    }
}
const prefAccountRow = document.querySelector(".sidebar-account-row");
const prefMenu = prefNode("div",null,"pref-menu");
prefMenu.hidden = true;
const prefUser = () => window.account?.name || "Local user";
function showPreferences(category) {
    prefMenu.hidden = true;
    closeSidebarPopovers();
    closeMobileSidebar();
    closeSpaceView();
    document.querySelector(".chat").hidden = true;
    fullSettingsViewEl.hidden = false;
    void renderFullSettings(category);
}
function accountIdentity() {
    const name = prefUser();
    prefAccountRow.querySelector(".user-monogram").textContent = name.slice(0,2).toUpperCase();
    prefAccountRow.querySelector(".user-meta").replaceChildren(prefNode("strong",name),prefNode("small",window.account ? "Personal":"Local"));
    prefMenu.replaceChildren(
        prefButton(name + "   ›", () => showPreferences("account")),
        prefButton("Personalization", () => showPreferences("personalization")),
        prefButton("Profile", () => showPreferences("account")),
        prefButton("Settings", () => showPreferences("general")),
        prefButton("Help", () => showPreferences("help")),
    );
    if (window.account) prefMenu.append(prefButton("Log out",logoutAccount));
}
async function logoutAccount() {
    const res = await fetch("/auth/logout", {method:"POST", headers:{"Content-Type":"application/json"},body:"{}"});
    if (res.ok) location.reload();
    else prefDialog("Log out failed").append("Please try again.");
}
prefAccountRow.before(prefMenu);
prefAccountRow.tabIndex = 0;
prefAccountRow.setAttribute("role","button");
prefAccountRow.setAttribute("aria-label","Account menu");
prefAccountRow.onclick = e => {
    if (e.target.closest("#settings-open,#sky-open")) return;
    accountIdentity();
    prefMenu.hidden = !prefMenu.hidden;
};
prefAccountRow.onkeydown = e => {if (e.target === prefAccountRow && ["Enter"," "].includes(e.key)) prefAccountRow.click()};
document.addEventListener("pointerdown", e => {
    if (!prefMenu.contains(e.target) && !prefAccountRow.contains(e.target)) prefMenu.hidden = true;
});
document.addEventListener("keydown", e => {
    if (e.key !== "Escape" || document.querySelector("dialog[open]")) return;
    prefMenu.hidden = true;
    if (!fullSettingsViewEl.hidden) closeSpaceView();
});
window.addEventListener("DOMContentLoaded", accountIdentity);
accountIdentity();
const prefSections = {
    Account:{security:"Security and login",account:"Account",storage:"Usage"},
    App:{general:"General", appearance:"Appearance",voice:"Voice",personalization:"Personalization",keyboard:"Keyboard"},
    "Data & Privacy":{archived:"Archived chats",files:"File storage",privacy:"Data controls"},
    Integrations:{plugins:"Plugins",browser:"Browser"},
    Coding:{coding:"Environments"},
    Support:{help:"Help"},
};
const prefNav = fullSettingsViewEl.querySelector(".settings-nav");
const prefBack = document.querySelector("#full-settings-back");
const prefSearch = prefNode("input");
prefSearch.type = "search";
prefSearch.placeholder = "Search";
prefSearch.setAttribute("aria-label","Search settings");
prefNav.replaceChildren(prefBack,prefSearch);
prefBack.onclick = closeSpaceView;
for (const [section,items] of Object.entries(prefSections)) {
    prefNav.append(prefNode("small",section));
    for (const [cat,label] of Object.entries(items)) {
        const btn = prefButton(label,()=>renderFullSettings(cat),"sidebar-item");
        btn.dataset.settingsCat = cat;
        prefNav.append(btn);
    }
}
prefSearch.oninput = () => {
    for (const btn of prefNav.querySelectorAll("[data-settings-cat]")) {
        btn.hidden = !btn.textContent.toLowerCase().includes(prefSearch.value.toLowerCase());
    }
};
async function exportConversations() {
    const {conversations} = await request("/api/conversations");
    for (const c of conversations) c.history = await request("/api/history?thread="+encodeURIComponent(c.id));
    const a = prefNode("a");
    a.download = "conversations.json";
    a.href = URL.createObjectURL(new Blob([JSON.stringify(conversations,null,2)],{type:"application/json"}));
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href), 15000);
}
function chooseVoice() {
    const dlg = prefDialog("Voice");
    let choice = window.prefs.voice;
    const options = prefNode("div",null,"voice-choices");
    function fill() {
        const voices = window.speechSynthesis?.getVoices() || [];
        options.replaceChildren();
        for (const voice of [null,...voices]) {
            const uri = voice?.voiceURI || "";
            const option = prefButton((uri === choice ? "✓  ":"")+(voice ? voice.name+" · "+voice.lang:"System default"), () => {
                choice = uri;
                if (window.speechSynthesis) {
                    const demo = new SpeechSynthesisUtterance("Hello, I'm "+assistantName+". How can I help?");
                    if (voice) {demo.voice = voice; demo.lang = voice.lang}
                    speechSynthesis.cancel();
                    speechSynthesis.speak(demo);
                }
                fill();
            });
            options.append(option);
        }
        if (!voices.length) options.append(prefNode("p","No selectable voices reported by this browser."));
    }
    fill();
    window.speechSynthesis?.addEventListener("voiceschanged",fill);
    dlg.addEventListener("close",()=>{window.speechSynthesis?.removeEventListener("voiceschanged",fill);window.speechSynthesis?.cancel()});
    dlg.append(options,prefButton("Cancel",()=>dlg.close()),prefButton("Done",async()=>{
        await savePreferences({voice:choice});dlg.close();void renderFullSettings("voice");
    }));
}
async function renderFullSettings(cat = activeSettingsCat) {
    activeSettingsCat = cat;
    const page = prefNode("section");
    const navItem = prefNav.querySelector('[data-settings-cat="'+cat+'"]');
    for (const item of prefNav.querySelectorAll("[data-settings-cat]")) item.classList.toggle("is-active",item===navItem);
    page.append(prefNode("h2",navItem.textContent));
    fullSettingsContentEl.replaceChildren(page);
    fullSettingsContentEl.scrollTop = 0;
    const row = (...args) => page.append(prefRow(...args));
    const link = (name,callback) => prefButton(name,callback);
    const manage = ()=>document.querySelector("#more-memory-btn").click();
    try {
        await window.prefsReady;
        if (cat === "general") {
            row("App language",prefSelect("language",[["","Auto detect"],["en","English"],["ta","தமிழ்"]]),"Main navigation and settings categories");
            row("Send message",prefSelect("sendShortcut",[["Enter","Enter"],["Ctrl + Enter", /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘ + Enter" : "Ctrl + Enter"]]),"Choose which shortcut submits your message.");
            row("Suggestions",prefSwitch("suggestions"),"Show starter prompts on the home screen.");
            row("Separate Chat and Work tabs",prefSwitch("classicTabs"),"Show the two workspaces on the new chat screen.");
            row("Automatic effort",prefSwitch("autoEffort"),"Use more detail for complex requests on Instant.");
            row("Default workspace",prefSelect("workspace",["Chat","Work","Dot","Space"]));
            row("Reply language",prefSelect("replyLanguage",["Auto detect","English","Tamil","Hindi","French","Spanish","German","Arabic","Japanese"]));
            const {config,modelStatus} = await request("/api/settings");
            if (modelStatus?.capabilities?.includes("thinking")) {
                const selector = prefSelect("reasoning",[["fast","Instant"],["thinking","Thinking"]],async reasoning=>{
                    await prefPost("/api/settings",{reasoning});
                    document.querySelector("#composer-model-label").textContent=reasoning==="thinking"?"Thinking":"Instant";
                });
                selector.value = config.reasoning;
                row("Available reasoning levels",selector);
            }
            row("AI provider",link(window.account ? "Model & API" : "Configure",window.openProvider),modelStatus.model);
            row("Oxygen app",link("Installation",window.openInstall),"Open Oxygen in its own window.");
            row("Skydive",link("Customize",window.skydiveSettings),"Shortcut, spoken answers and custom instructions.");
            row("Assistant",link("Customize",()=>renderFullSettings("personalization")),assistantName);
        } else if (cat === "appearance") {
            page.append(prefNode("p","Choose the colors and fonts you see in the app.", "appearance-note"),prefNode("strong","Visual style"));
            const modes = prefNode("div",null,"theme-samples");
            for (const mode of ["system","light","dark"]) {
                const sample = prefButton("",async()=>{
                    await savePreferences({theme:mode,background:"",foreground:""});
                    renderFullSettings("appearance");
                });
                sample.title=mode; sample.setAttribute("aria-label",mode);
                sample.setAttribute("aria-pressed", String(window.prefs.theme===mode));
                sample.dataset.mode=mode;
                modes.append(sample);
            }
            row("Color mode",modes,"Use light or dark colors, or follow your system setting.");
            row("High contrast mode",prefSelect("contrast",["System","On","Off"]),"Make muted text, icons and controls easier to see.");
            row("Theme",prefSelect("theme",[["system","System"],["light","Light"],["dark","Dark"],["black","Pure black"]],async theme=>{
                await savePreferences({theme,background:"",foreground:""});
                renderFullSettings("appearance");
            }),"Start with a preset, then adjust its colors and fonts.");
            row("Accent",prefSelect("accent",Object.keys(prefAccents)),"Set the color for highlights and selected controls.");
            for (const [key,label,hint] of [["background","Background","Set the color behind app content."],["foreground","Foreground","Choose the main text color."]]) {
                const field=prefNode("input");
                field.type="color";
                const dark=["dark","black"].includes(window.prefs.theme) || window.prefs.theme==="system" && matchMedia("(prefers-color-scheme: dark)").matches;
                field.value=window.prefs[key] || (key==="background"?(dark?"#000000":"#ffffff"):(dark?"#ededed":"#14171a"));
                field.onchange=()=>savePreferences({[key]:field.value});
                row(label,field,hint);
            }
            const advanced=prefNode("details");
            advanced.append(prefNode("summary","Advanced"),prefRow("Font",prefSelect("typeface",["System","Sans","Serif","Mono"])),prefRow("Animations",prefSwitch("motion")));
            page.append(advanced);
            row("Restore defaults",link("Reset",async()=>{
                await savePreferences({theme:"black",accent:"Blue",background:"",foreground:"",motion:true,typeface:"System",contrast:"System"});
                renderFullSettings("appearance");
            }));
        } else if (cat === "voice") {
            const voice = window.speechSynthesis?.getVoices().find(v=>v.voiceURI===window.prefs.voice);
            row("Voice",link(voice?.name || "System default",chooseVoice),"Select and preview a browser voice.");
            row("Speech language",prefSelect("speechLanguage",[["","Auto detect"],["en-US","English (US)"],["en-GB","English (UK)"],["ta-IN","Tamil"],["hi-IN","Hindi"],["es-ES","Spanish"],["fr-FR","French"],["de-DE","German"]]));
            row("Pause before sending",prefSelect("turnPause",["Short","Natural","Long"]),"Wait for a pause of 0.55, 0.9, or 1.6 seconds.");
            row("Interrupt by speaking",prefSwitch("handsFree"),"While replies play, listen for your voice to stop playback. Headphones recommended.");
            row("Dictation",prefSwitch("dictation"));
            row("Live transcription",prefSwitch("liveTranscript"));
            row("Recording history",link("Manage",()=>window.showVoiceHistory()),"Dictation clips are held in this tab until you close or reload it.");
            const devices = await navigator.mediaDevices?.enumerateDevices().catch(()=>[]) || [];
            for (const [key,kind,label] of [["microphone","audioinput","Microphone"],["speaker","audiooutput","Audio output"]]) {
                const choices = devices.filter(d=>d.kind===kind&&d.deviceId&&d.deviceId!=="default");
                if (choices.length && (key==="microphone" || HTMLMediaElement.prototype.setSinkId))
                    row(label,prefSelect(key,[["","System default"],...choices.map((d,i)=>[d.deviceId,d.label||label+" "+(i+1)])]));
            }
        } else if (cat === "personalization") {
            row("Character",link("Edit",()=>openAssistantEditor("avatar")),assistantName);
            row("Personality",prefSelect("personality",["Default","Friendly","Professional","Candid","Quirky"]));
            row("Communication",prefSelect("communication",["Default","Concise","Detailed","Step by step"]));
            row("Custom instructions",link("Edit",()=>openAssistantEditor("instructions")));
            row("Reference saved memories",prefSwitch("memory"));
            const {config} = await request("/api/settings");
            row("Save requested memories",prefSwitch("auto_memory",config.auto_memory==="1",checked=>prefPost("/api/settings",{auto_memory:checked?"1":"0"})),"Requires memory to be enabled.");
            row("Saved memories",link("Manage",manage));
        } else if (cat === "keyboard") {
            row("Send message",window.prefs.sendShortcut);
            row("New line","Shift + Enter");
            const modifier = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";
            row("Search",modifier + " + K");
            row("Toggle sidebar",modifier + " + Shift + S");
            row("New chat",modifier + " + Shift + O");
            row("Attach files",modifier + " + U");
            row("Close","Escape");
        } else if (cat === "storage" || cat === "files") {
            if (cat === "storage") {
                const usage = await request("/api/usage");
                const chart = prefNode("div",null,"usage-chart");
                page.append(prefNode("h3","Your messages · last 7 days (UTC)"),chart);
                const peak = Math.max(1,...Object.values(usage.days));
                for (let i = 6; i >= 0; i--) {
                    const date = new Date(Date.now()-i*86400000);
                    const count = usage.days[date.toISOString().slice(0,10)] || 0;
                    const col = prefNode("div");
                    const bar = prefNode("i");
                    bar.style.height = (2+count/peak*76)+"px";
                    col.append(String(count),bar,date.toLocaleDateString(undefined,{weekday:"short",timeZone:"UTC"}));
                    chart.append(col);
                }
                row("Conversations",String(usage.chats));
                row("Text messages",String(usage.messages));
                row("Completed calls",String(usage.calls));
                row("Files created",String(usage.files));
            }
            const stats = await request("/api/storage");
            const size = b => new Intl.NumberFormat(undefined,{style:"unit",unit:"kilobyte",maximumFractionDigits:1}).format((b||0)/1024);
            row("Database",size(stats.databaseBytes),stats.conversationsCount+" chats · "+stats.messagesCount+" messages");
            row("Generated files",size(stats.generatedFilesBytes),stats.generatedFilesCount+" files");
            row("Uploaded attachments",size(stats.uploadedBlobsBytes),stats.uploadedBlobsCount+" files");
            row("Space",link("Manage files",()=>openSpaceView()));
        } else if (cat === "archived") {
            const {conversations} = await request("/api/conversations");
            const archived = conversations.filter(c=>c.archived);
            if (!archived.length) page.append("No archived chats.");
            for (const c of archived) row(c.title,link("Restore",async()=>{
                await prefPost("/api/conversations",{action:"archive",id:c.id,archived:false});
                await loadConversations();void renderFullSettings(cat);
            }));
        } else if (cat === "privacy") {
            row("Export conversations",link("Download JSON",exportConversations));
            row("Saved memories",link("Manage",manage));
            row("Delete assistant data",link("Delete",()=>openAssistantEditor("delete")),"Review the confirmation before deleting.");
        } else if (cat === "plugins") {
            row("Plugins and skills",link("Manage",()=>openPluginsView()));
            for (const p of (await request("/api/settings")).plugins) row(p.name,p.connected?"Configured":"Needs setup",p.description);
        } else if (cat === "security" || cat === "account") {
            row("Name",prefUser());
            if (window.account) { if (window.account.signInMethod==="phone") row("Sign-in method","Phone"); else row("Email",window.account.email); }
            row("Plan",window.account?"Personal":"Local","No subscription managed by this app.");
            if (window.account) {
                row("Password",link("Change password",()=>{
                    const dialog=prefDialog("Change password");
                    const form=prefNode("form");
                    for (const [name,title] of [["current","Current password"],["new","New password"]]) {
                        const label=prefNode("label",title);
                        const field=prefNode("input");
                        Object.assign(field,{type:"password",name,required:true,minLength:10,maxLength:256,autocomplete:name+"-password"});
                        label.append(field); form.append(label);
                    }
                    const status=prefNode("p","Changing your password signs out other devices.");
                    status.role="status";
                    const submit=prefNode("button","Save password");
                    form.append(status,submit);
                    form.onsubmit=async event=>{
                        event.preventDefault();
                        submit.disabled=true;
                        try {
                            await prefPost("/auth/password",Object.fromEntries(new FormData(form)));
                            form.replaceChildren(prefNode("p","Password changed."));
                        } catch(error) {status.textContent=error.message;submit.disabled=false}
                    };
                    dialog.append(form);
                }));
                row("Other devices",link("Log out other sessions",async()=>{
                    await prefPost("/auth/logout-others",{});
                    prefDialog("Other sessions signed out");
                }));
                row("Current session",link("Log out",logoutAccount));
            }
        } else if (cat === "coding") {
            row("Coding workspace",link("Open",()=>document.querySelector("#more-coding-btn").click()));
        } else if (cat === "browser") {
            row("Assistant browser",link("Open",async()=>{closeSpaceView();await switchThread("dot");document.querySelector("#browser-entry").click()}));
        } else {
            row("Keyboard shortcuts",link("View",()=>renderFullSettings("keyboard")));
            row("Personalization",link("Open",()=>renderFullSettings("personalization")),"Adjust memory and assistant behavior.");
            row("Source and setup",link("GitHub",()=>window.open("https://github.com/UMARMUKTHAR03/bot-assistant","_blank","noopener")));
        }
    } catch (err) { page.append(prefNode("p",err.message)); }
}

// A token is kept only for the life of this page, never sent to our backend or model.
const sessionConnectors = new Map();
const connectorSpecs = {
    "Google Drive":["drive.metadata.readonly","https://www.googleapis.com/drive/v3/files?pageSize=10&fields=files(name)", data=>data.files.map(f=>f.name)],
    "Gmail":["gmail.labels","https://www.googleapis.com/gmail/v1/users/me/labels",data=>data.labels.map(f=>f.name)],
    "Google Calendar":["calendar.readonly","https://www.googleapis.com/calendar/v3/users/me/calendarList",data=>data.items.map(f=>f.summary)],
    "Outlook Email":["Mail.ReadBasic","https://graph.microsoft.com/v1.0/me/messages?$select=subject&$top=10",data=>data.value.map(f=>f.subject)],
    "GitHub":["Metadata (read-only)","https://api.github.com/user/repos?sort=updated&per_page=10",data=>data.map(f=>f.full_name)],
};
const directoryGroups = {
    "Popular":[["Google Drive","List recent files","△"],["Gmail","Read mailbox labels","M"],["Google Calendar","View calendars","31"],["Outlook Email","Read recent subject lines","✉"],["GitHub","List repositories","GH"],["Health","Explore your health data","♥"]],
    "New & Noteworthy":[["Shop","Shop millions of stores"],["Booking.com","Find stays"],["iCloud Mail","Read and manage iCloud email"],["iCloud Calendar","Manage iCloud events"],["ElevenLabs","Voice agents and media"],["Tripsy","Plan and organize your trips"]],
    "Entertainment":[["Daily Tarot","Draw cards and reflect"],["Flaim Fantasy","Your fantasy sports leagues"],["Apple Music","Build playlists and find music"],["Steer Astro","Your personal astrologer"],["FantasyBot Sports","Waivers and trades"],["Destiny AI Astrology","Birth charts and horoscopes"]],
    "Education":[["Consensus","Search peer-reviewed research"],["Zotero","Find papers and add citations"],["SciSpace","Find and cite research papers"],["Scite","Search scientific literature"],["Sider Scholar","Search papers and research"],["Wolfram","Add computation and knowledge"]],
    "Security":[["Codex Security","Security scanning for your codebase"],["Malwarebytes","Verify links, domains and phones"],["Daybreak","Find and fix vulnerabilities"],["PrivacyHawk","Protect your personal data"],["AJAXX Data Scrubber","Remove exposed personal data"],["Bitdefender","Digital security tools"]],
    "Other":[["LinkedIn","Find the right professional"],["Kleinanzeigen","Echte Deals. Echte Menschen."],["Etsy","Shop home, style and more"],["Homey","A better smart home"],["Ask Tarot Cards","Tarot card readings"],["Astrologic","Birth charts and horoscopes"]],
};
function openConnector(name) {
    const dlg = prefDialog(name);
    if (!document.querySelector('#settings-form[data-local-personal-keys="true"]')) {
        dlg.append("Manual connections are available only in a local Oxygen installation. Do not enter provider access tokens on this site.");
        return;
    }
    const spec = connectorSpecs[name];
    if (!spec) {
        dlg.append("Unsupported in this installation. This service needs a connector and provider authorization before it can access your data.");
        return;
    }
    const [scope,url,extract] = spec;
    const token = prefNode("input");
    token.type = "password";
    token.autocomplete = "off";
    token.placeholder = "Access token";
    token.setAttribute("aria-label",token.placeholder);
    const status = prefNode("p",sessionConnectors.has(name)?"Connected for this page":"Not connected");
    const results = prefNode("ol");
    const disconnect = prefButton("Disconnect",()=>{
        sessionConnectors.delete(name);
        dlg.close();
        renderPluginsDirectory();
    });
    disconnect.hidden = !sessionConnectors.has(name);
    const connect = prefButton(disconnect.hidden?"Connect and read":"Refresh",async()=>{
        const key = token.value.trim() || sessionConnectors.get(name);
        if (!key) {status.textContent = "Enter a token first.";return}
        connect.disabled = true;
        status.textContent = "Connecting…";
        results.replaceChildren();
        try {
            const response = await fetch(url,{headers:{Authorization:"Bearer "+key},redirect:"error",credentials:"omit",signal:AbortSignal.timeout(15000)});
            if (!response.ok) throw new Error(response.status === 401?"Authorization expired or invalid.":response.status === 403?"Permission denied. Check the token scope.":"Request failed ("+response.status+").");
            const items = extract(await response.json());
            if (!dlg.open) return;
            sessionConnectors.set(name,key);
            token.value = "";
            status.textContent = "Connected · "+items.length+" results";
            for (const item of items) results.append(prefNode("li",item));
            connect.textContent = "Refresh";
            disconnect.hidden = false;
        } catch (e) {
            sessionConnectors.delete(name);
            status.textContent = e.message;
        } finally {connect.disabled = false; renderPluginsDirectory()}
    });
    dlg.append(prefNode("p","Use a provider access token with "+scope+" permission. This tab sends it directly to "+new URL(url).hostname+". Reloading or disconnecting clears it. Revoke permissions at the provider."),token,status,connect,disconnect,results);
}
const skillDefaults = [
    {name:"Proofreader",instructions:"For editing tasks, correct grammar, preserve the author's voice, and briefly list significant changes."},
    {name:"Meeting notes",instructions:"For meeting transcripts, extract decisions and action items with owners and deadlines. Flag missing details."},
    {name:"Code review",instructions:"When reviewing code, prioritize bugs and regressions, cite lines when available, and propose regression tests."},
];
function configureSkill(skill) {
    const installed = window.prefs.skills.includes(skill);
    const dlg = prefDialog(installed?"Configure skill":"Install skill");
    const name = prefNode("input");
    name.placeholder = "Skill name";
    name.value = skill.name;
    name.maxLength = 70;
    const instructions = prefNode("textarea");
    instructions.rows = 6;
    instructions.maxLength = 2000;
    instructions.placeholder = "Instructions";
    instructions.value = skill.instructions;
    const enabled = prefSwitch("",skill.enabled!==false,()=>{});
    const error = prefNode("p");
    async function update(remove = false) {
        const item = {name:name.value.trim(),instructions:instructions.value.trim(),enabled:enabled.checked};
        const skills = window.prefs.skills.filter(s=>s!==skill);
        if (!remove) {
            if (!item.name || !item.instructions || skills.some(s=>s.name===item.name)) {
                error.textContent = "Enter a unique name and instructions.";return;
            }
            skills.push(item);
        }
        await savePreferences({skills});
        dlg.close();
        renderPluginsDirectory();
    }
    dlg.append(name,instructions,prefRow("Enable for chat and calls",enabled),error,prefButton(installed?"Save":"Install",()=>update()));
    if (installed) {
        dlg.append(prefButton("Remove",()=>{if(confirm("Remove this skill?"))void update(true)}));
        if (skill.enabled) {
            const task = prefNode("textarea");
            task.placeholder = "Task or text for this skill";
            dlg.append(task,prefButton("Run in new chat",async()=>{
                if (!task.value.trim()) {task.focus();return}
                dlg.close();
                closeSpaceView();
                await switchThread("__draft__");
                input.value = skill.instructions+"\n\n"+task.value;
                input.dispatchEvent(new Event("input"));
                document.querySelector("#composer").requestSubmit();
            }));
        }
    }
}
const pluginTools = pluginsViewEl.querySelector(".space-toolbar");
const pluginHeading = pluginsViewEl.querySelector(".space-header");
const pluginAdd = document.querySelector("#plugins-view-config");
pluginAdd.textContent = "Add ⌄";
pluginAdd.onclick = ()=>{
    const menu = prefDialog("Add");
    menu.append(prefButton("New skill",()=>{menu.close();configureSkill({name:"",instructions:""})}));
    for (const name of Object.keys(connectorSpecs)) menu.append(prefButton(name,()=>{menu.close();openConnector(name)}));
};
pluginHeading.querySelector(".space-header-actions").prepend(pluginsSearchEl);
const pluginFilter = prefNode("select");
pluginFilter.setAttribute("aria-label","Filter directory");
pluginFilter.add(new Option("All","all"));
pluginFilter.add(new Option("Available","available"));
pluginFilter.add(new Option("Connected","connected"));
pluginFilter.onchange = renderPluginsDirectory;
pluginTools.append(prefButton("Manage",()=>showPreferences("plugins")),pluginFilter);
function renderPluginsDirectory() {
    const skills = activePluginTab==="skills";
    const q = pluginsSearchEl.value.trim().toLowerCase();
    pluginsSearchEl.placeholder = skills?"Search skills":"Search plugins";
    pluginsDirGridEl.replaceChildren();
    function group(title,entries) {
        const visible = entries.filter(item=>(item.name+" "+item.description).toLowerCase().includes(q) &&
            (pluginFilter.value==="all" || (pluginFilter.value==="connected"?item.connected:item.available)));
        if (!visible.length) return;
        const section = prefNode("li");
        section.append(prefNode("h3",title+"  ›"));
        for (const item of visible) {
            const button = prefButton("",item.open,"directory-entry");
            const label = prefNode("span",item.name);
            label.append(prefNode("small",item.description));
            const icon = prefNode("b",item.icon||item.name.slice(0,2));
            if (item.icon) icon.dataset.service = item.name;
            button.append(icon,label,prefNode("span",item.connected?"✓":item.available?"+":"ⓘ"));
            button.title = item.connected?"Enabled":item.available?"Configure":"Unsupported";
            section.append(button);
        }
        pluginsDirGridEl.append(section);
    }
    if (skills) {
        const build = skill=>({...skill,description:skill.instructions,connected:!!skill.enabled,available:true,open:()=>configureSkill(skill)});
        group("Installed",window.prefs.skills.map(build));
        group("Suggested",skillDefaults.filter(s=>!window.prefs.skills.some(i=>i.name===s.name)).map(build));
    } else {
        for (const [title,rows] of Object.entries(directoryGroups)) {
            group(title,rows.map(([name,description,icon])=>({name,description,icon,connected:sessionConnectors.has(name),available:!!connectorSpecs[name],open:()=>openConnector(name)})));
            if (title==="New & Noteworthy") group("Workspace",pluginsCatalogData.map(item=>({
                ...item, available:true, open:()=>{
                    if (item.id==="scheduler") return document.querySelector("#more-tasks-btn").click();
                    if (item.id==="voice_tts") return showPreferences("voice");
                    if (item.id==="browser") return showPreferences("browser");
                    if (item.id==="slack" && item.connected) return document.querySelector("#profile-slack").click();
                    if (window.account) prefDialog(item.name).append(item.connected?item.description:"Server administrator configuration required.");
                    else void openSettingsDialog();
                },
            })));
        }
    }
    if (!pluginsDirGridEl.childElementCount) pluginsDirGridEl.append(prefNode("li","No matching results."));
}

// Profile panel actions share the same backend and dialogs as the main workspace.
const profileFileSearch = prefNode("input");
profileFileSearch.placeholder="Search files";
profileFileSearch.type="search";
const profileUpload = prefButton("Upload",()=>window.uploadSpaceFile());
profileFilesEmptyEl.before(profileFileSearch,profileUpload);
function filterProfileFiles() {
    const q = profileFileSearch.value.toLowerCase();
    for (const li of profileFilesListEl.children) li.hidden = !li.textContent.toLowerCase().includes(q);
}
profileFileSearch.oninput = filterProfileFiles;
async function refreshProfileFiles() {
    try {
        const {files} = await request("/api/space/files");
        profileFilesEmptyEl.hidden = !!files.length;
        profileFilesListEl.replaceChildren(...files.map(f=>{
            const li = prefNode("li");
            li.append(prefButton(f.name,()=>window.previewSpaceFile(f)));
            return li;
        }));
        filterProfileFiles();
    } catch (e) {profileFilesListEl.replaceChildren(prefNode("li",e.message))}
}
window.addEventListener("spacechange",()=>{if (!document.querySelector("#profile-tab-files").hidden)void refreshProfileFiles()});
const customization = document.querySelector("#profile-tab-customize");
customization.prepend(document.querySelector("#browser-entry"));
customization.append(
    prefButton("Character & memory",()=>showPreferences("personalization")),
    prefButton("Accent color",()=>showPreferences("appearance")),
    prefButton("Voice",()=>showPreferences("voice")),
    prefButton("Plugins",()=>openPluginsView()),
    prefButton("Tasks",()=>document.querySelector("#more-tasks-btn").click())
);
const profileTools = prefNode("div",null,"profile-tools");
profileTools.append(prefButton("•••",()=>{
    const dlg = prefDialog(assistantName);
    for (const action of assistantMenu.querySelectorAll("[data-assistant-action]")) {
        dlg.append(prefButton(action.textContent,()=>{dlg.close();action.click()}));
    }
}),prefButton("×",()=>toggleProfile()));
profileTools.firstChild.setAttribute("aria-label","Assistant actions");
profileTools.lastChild.setAttribute("aria-label","Close profile");
document.querySelector(".call-panel-content").prepend(profileTools);
const profileTasks = prefNode("div");
document.querySelector("#profile-tab-activity").prepend(profileTasks);
async function loadProfileTasks() {
    try {
        const {tasks} = await request("/api/tasks");
        profileTasks.replaceChildren(...tasks.map(task=>{
            const action = prefButton(task.title,()=>{
                const detail = prefDialog(task.title);
                detail.append(prefNode("p",task.prompt),prefNode("p",task.enabled?"Next run · "+displayTime(task.nextRunAt):"Inactive"));
                if (task.enabled) detail.append(prefButton("Add to calendar",()=>window.downloadCalendar(task)));
                if (task.lastRunAt) detail.append(prefNode("p","Last run · "+displayTime(task.lastRunAt)));
                detail.append(prefButton(task.enabled?"Pause":"Resume",async()=>{
                    await prefPost("/api/tasks",{action:"toggle",id:task.id,enabled:!task.enabled});
                    detail.close();void loadProfileTasks();
                }));
            });
            action.append(prefNode("small",task.enabled?"Scheduled":"Inactive"));
            return action;
        }));
    } catch (err) {profileTasks.textContent=err.message}
}
for (const el of document.querySelectorAll("#profile-open,#profile-identity,[data-profile-tab=activity]")) el.addEventListener("click",loadProfileTasks);
