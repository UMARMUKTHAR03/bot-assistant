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
    if (changedSession) {
        clearProfileTaskCache();
        if (recordCall && profileTasks.getClientRects().length) void loadProfileTasks();
    }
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
    syncCallTitle();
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
        emptyEl.textContent = `Your conversation with ${isDot ? data.name : "ChatTPG"} will appear here.`;
    }
    const browserEntryBtn = document.querySelector("#browser-entry");
    if (browserEntryBtn) {
        const label = browserEntryBtn.querySelector(".profile-option-label");
        if (!label) browserEntryBtn.textContent = `Your ${data.name}'s browser`;
        else browserEntryBtn.setAttribute("title", `Your ${data.name}'s browser`);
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
    pauseAction.querySelector("span").textContent = data.paused ? "Resume" : "Pause";
    pauseAction.querySelector("use").setAttribute("href",data.paused ? "#icon-resume-assistant" : "#icon-pause-assistant");
    document.querySelectorAll("[data-profile-status]").forEach(node => {
        node.textContent = data.paused ? "Paused" : data.lastActive ? "Last active " + displayTime(data.lastActive) : "No recent activity";
    });
    document.querySelector("#dot-talk").disabled = assistantPaused;
    document.querySelector("#call-open").disabled = assistantPaused;
    syncLockState();
    window.syncSearch?.();
    document.querySelector("#activity-empty").hidden = data.activity.length > 0;
    activityList.replaceChildren(...data.activity.map(({label, at}) => {
        const item = document.createElement("li");
        const time = document.createElement("time");
        time.dateTime = at;
        time.textContent = displayTime(at);
        const detail = prefButton(label, (event) => {
            event.stopPropagation();
            const dlg = prefDialog(label);
            dlg.append(prefNode("p", "Recorded · " + displayTime(at)));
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
            // Delete success is authoritative even when no generation changed.
            clearProfileTaskCache();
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
            showTurnStatus("");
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

document.querySelector("#resume-composer")?.addEventListener("click", async () => {
    const b = document.querySelector("#resume-composer");
    if (!assistantPaused || savingProfile) return;
    b.disabled = true;
    await saveProfile("resume");
    b.disabled = false;
    if (!assistantPaused && !input.disabled) input.focus({preventScroll:true});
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

function resetAssistantDisclosures(container) {
    for (const button of container.querySelectorAll(".assistant-menu-disclosure")) {
        button.setAttribute("aria-expanded", "false");
        delete button.dataset.openBy;
        const group = document.getElementById(button.getAttribute("aria-controls"));
        if (group) group.hidden = true;
    }
}
function positionAssistantAdvanced() {
    if (!assistantMenu.open) return;
    const panel = assistantMenu.querySelector(".theme-options");
    const rect = panel.getBoundingClientRect();
    const width = Math.min(240, innerWidth - 16);
    panel.dataset.submenuSide = innerWidth <= 672 ? "inline" : rect.left >= width + 12 ? "left" : innerWidth - rect.right >= width + 12 ? "right" : "inline";
}
window.addEventListener("resize", positionAssistantAdvanced);
function showAssistantDisclosure(button, container, source) {
    resetAssistantDisclosures(container);
    if (container === assistantMenu) setCallOptionsExpanded(false);
    button.setAttribute("aria-expanded", "true");
    button.dataset.openBy = source;
    document.getElementById(button.getAttribute("aria-controls")).hidden = false;
    if (container === assistantMenu) positionAssistantAdvanced();
}
function toggleAssistantDisclosure(button, container, pointerActivation = false) {
    stopAssistantHoverClose();
    if (button.getAttribute("aria-expanded") === "true") {
        if (pointerActivation && button.dataset.openBy === "hover") {
            // First explicit click pins the preview; second click dismisses.
            button.dataset.openBy = "explicit";
        } else resetAssistantDisclosures(container);
    } else showAssistantDisclosure(button,container,"explicit");
}
// On fine-pointer desktop, disclose Advanced on hover, with enough time
// to cross the small gap into the side panel. Touch and keyboard activation
// keep the explicit disclosure behavior.
const assistantFineHover = matchMedia("(hover: hover) and (pointer: fine)");
let assistantHoverClose = 0;
function stopAssistantHoverClose() {
    clearTimeout(assistantHoverClose);
    assistantHoverClose = 0;
}
function openAssistantHover(button, container) {
    stopAssistantHoverClose();
    // A deliberate Call options disclosure must not be dismissed by the
    // pointer merely passing over Advanced.
    if (container === assistantMenu && callOptionsToggle.getAttribute("aria-expanded") === "true") return;
    if (button.getAttribute("aria-expanded") !== "true") showAssistantDisclosure(button,container,"hover");
}
function wireAssistantDisclosureHover(container) {
    for (const button of container.querySelectorAll(".assistant-menu-disclosure")) {
        const group = document.getElementById(button.getAttribute("aria-controls"));
        const leave = event => {
            if (!assistantFineHover.matches || event.pointerType !== "mouse") return;
            if (button.contains(event.relatedTarget) || group.contains(event.relatedTarget)) return;
            stopAssistantHoverClose();
            assistantHoverClose = setTimeout(() => {
                if (container.isConnected && button.dataset.openBy === "hover" &&
                    !button.matches(":hover") && !group.matches(":hover") &&
                    !button.contains(document.activeElement) && !group.contains(document.activeElement)) {
                    resetAssistantDisclosures(container);
                }
            }, 250);
        };
        button.addEventListener("pointerenter", event => {
            if (assistantFineHover.matches && event.pointerType === "mouse") openAssistantHover(button,container);
        });
        button.addEventListener("pointerleave", leave);
        group.addEventListener("pointerenter", stopAssistantHoverClose);
        group.addEventListener("pointerleave", leave);
    }
}
wireAssistantDisclosureHover(assistantMenu);
function closeAssistantMenu(restoreFocus = false) {
    stopAssistantHoverClose();
    assistantMenu.open = false;
    resetAssistantDisclosures(assistantMenu);
    setCallOptionsExpanded(false);
    if (restoreFocus) assistantMenu.querySelector("summary").focus();
}
assistantMenu.addEventListener("toggle", () => {
    if (!assistantMenu.open) {
        stopAssistantHoverClose();
        resetAssistantDisclosures(assistantMenu);
        setCallOptionsExpanded(false);
    } else positionAssistantAdvanced();
});
// A disclosure is part of the normal page tab order, not a modal focus trap.
// When focus moves outside, dismiss it without stealing the new focus target.
assistantMenu.addEventListener("focusout", event => {
    if (assistantMenu.open && event.relatedTarget && !assistantMenu.contains(event.relatedTarget)) {
        closeAssistantMenu();
    }
});
assistantMenu.addEventListener("focusin", event => {
    const preview = assistantMenu.querySelector('.assistant-menu-disclosure[data-open-by="hover"]');
    if (!preview) return;
    const group = document.getElementById(preview.getAttribute("aria-controls"));
    if (!preview.contains(event.target) && !group.contains(event.target) &&
        !preview.matches(":hover") && !group.matches(":hover")) resetAssistantDisclosures(assistantMenu);
});
assistantMenu.addEventListener("click", (event) => {
    const disclosure = event.target.closest(".assistant-menu-disclosure");
    if (disclosure) {
        toggleAssistantDisclosure(disclosure, assistantMenu,
            assistantFineHover.matches && event.detail > 0 && disclosure.matches(":hover"));
        return;
    }
    const action = event.target.closest("[data-assistant-action]")?.dataset.assistantAction;
    if (action) {
        closeAssistantMenu(true);
        openAssistantEditor(action);
    }
});
assistantMenu.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && assistantMenu.open) {
        event.preventDefault();
        const disclosure = assistantMenu.querySelector(".assistant-menu-disclosure[aria-expanded=true]");
        if (assistantMenu.contains(callOptionsToggle) && callOptionsToggle.getAttribute("aria-expanded")==="true") {
            setCallOptionsExpanded(false);
            callOptionsToggle.focus();
        } else if (disclosure) {
            resetAssistantDisclosures(assistantMenu);
            disclosure.focus();
        } else closeAssistantMenu(true);
    }
});
document.addEventListener("pointerdown", (event) => {
    if (assistantMenu.open && !assistantMenu.contains(event.target)) closeAssistantMenu();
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

/* Contact ChatTPG Anywhere, Slack Webhook, Settings & Plugins, and Reminders */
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
        badge.textContent = pl.connected ? "Ready" : "Not configured";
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
    if (workspaceSessionBlocked || pluginsViewEl.hidden) return;
    const driveCheck=refreshHostedDriveState();
    renderPluginsDirectory();
    void driveCheck.then(() => {
        if (!workspaceSessionBlocked && !pluginsViewEl.hidden) renderPluginsDirectory();
    });
    void loadWorkspaceReference().then(() => {
        if (!workspaceSessionBlocked && !pluginsViewEl.hidden) renderPluginsDirectory();
    });
}

document.querySelector("#sidebar-plugins-btn")?.addEventListener("click", () => void openPluginsView());
document.querySelector("#plugins-view-back")?.addEventListener("click", closeSpaceView);

pluginsSearchEl?.addEventListener("input", () => { referencePage = 1; renderPluginsDirectory(); });
document.querySelectorAll("[data-plugin-tab]").forEach((btn) => {
    btn.setAttribute("role","tab");
    btn.setAttribute("aria-selected",String(btn.classList.contains("is-active")));
    btn.setAttribute("aria-controls","plugins-directory-grid");
    btn.tabIndex=btn.classList.contains("is-active")?0:-1;
    btn.addEventListener("keydown",event=>{
        if(!["ArrowLeft","ArrowRight","Home","End"].includes(event.key))return;
        event.preventDefault();
        const tabs=[...document.querySelectorAll("[data-plugin-tab]")],current=tabs.indexOf(btn);
        const next=event.key==="Home"?tabs[0]:event.key==="End"?tabs[tabs.length-1]:tabs[(current+(event.key==="ArrowRight"?1:-1)+tabs.length)%tabs.length];
        next.click();next.focus();
    });
    btn.addEventListener("click", () => {
        activePluginTab = btn.dataset.pluginTab || "plugins";
        document.querySelectorAll("[data-plugin-tab]").forEach(b=>{
            const selected=b===btn;b.classList.toggle("is-active",selected);b.setAttribute("aria-selected",String(selected));b.tabIndex=selected?0:-1;
        });
        pluginsSearchEl.value="";
        referencePage=1;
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

document.querySelector("#projects-toggle-btn")?.addEventListener("click", event => {
    const list = document.querySelector("#project-list");
    if (list) {
        list.hidden = !list.hidden;
        event.currentTarget.setAttribute("aria-expanded", String(!list.hidden));
    }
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
            input.placeholder = workMode === "work" ? "Work with ChatTPG (tasks, files, code)…" : "Send a message";
        }
        const heroTitle = document.querySelector("#home-hero-title");
        if (heroTitle && document.body.classList.contains("is-empty-home") && activeThreadId !== "__temp__") {
            heroTitle.textContent = workMode === "work" ? "What should we work on?" : "What's on your mind today?";
        }
    });
});

document.querySelector("#temp-chat-btn")?.addEventListener("click", async () => {
    if (typeof switchThread === "function") {
        const initial = activeThreadId;
        await window.prefsReady;
        if (initial !== "__temp__") {
            // A different device may have changed the preference since this tab opened.
            // Fail closed if the current saved privacy choice cannot be retrieved.
            try {
                const {config} = await request("/api/settings");
                window.prefs.temporaryPersonalized = JSON.parse(config.ui_prefs || "{}").temporaryPersonalized === true;
            } catch { window.prefs.temporaryPersonalized = false; }
        }
        if (activeThreadId === initial) await switchThread(initial === "__temp__" ? "__draft__" : "__temp__");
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
            t.tabIndex = active ? 0 : -1;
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
document.querySelector(".profile-tabs").addEventListener("keydown", event => {
    const tabs = [...document.querySelectorAll("[data-profile-tab]")];
    const index = tabs.indexOf(event.target);
    if (index < 0) return;
    let next;
    if (event.key === "ArrowRight") next=(index+1)%tabs.length;
    else if (event.key === "ArrowLeft") next=(index+tabs.length-1)%tabs.length;
    else if (event.key === "Home") next=0;
    else if (event.key === "End") next=tabs.length-1;
    else return;
    event.preventDefault();
    tabs[next].focus();
    tabs[next].click();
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
            if (!confirm("Delete this file from your ChatTPG workspace?")) return;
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
        actions.append(del);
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
    ++workspaceViewEpoch;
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

document.querySelector("#sidebar-space-btn")?.addEventListener("click", () => void window.openSpaceView("Suggested"));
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
const taskFilters = document.querySelector("#tasks-filters");
const taskSearch = document.querySelector("#tasks-search");
const taskForm = document.querySelector("#tasks-form");
const taskAdd = document.querySelector("#tasks-add-btn");
const taskRetry = document.querySelector("#tasks-retry-btn");
let scheduledLoading=false, scheduledLoadError=false;
function setScheduledBusy(busy,error=false){
    scheduledLoading=busy;scheduledLoadError=error;
    taskAdd.disabled=busy||error;
    document.querySelector('#tasks-run-now').disabled=busy||error;
}
function showTaskComposer(open, reset=false){
    if(reset)taskForm?.reset();
    taskForm.hidden=!open;
    taskAdd.setAttribute("aria-expanded",String(open));
    if(open)document.querySelector("#task-title-input")?.focus();
}
let scheduledRows = [], scheduledFilter = "All", scheduledGeneration=0, scheduledReadSerial=0;
window.scheduledViewGeneration=()=>scheduledGeneration;
window.clearScheduledTaskCache=window.resetScheduledView=()=>{
    scheduledGeneration++;scheduledReadSerial++;
    scheduledRows=[];scheduledFilter="All";setScheduledBusy(false);
    showTaskComposer(false,true);taskRetry.hidden=true;
    if(taskSearch)taskSearch.value="";
    for(const id of ["#task-title-input","#task-prompt-input"]){const field=document.querySelector(id);if(field)field.value="";}
    tasksStatusEl.textContent="";
    renderTasks([],scheduledGeneration);
    if(tasksDialog.open)tasksDialog.close();
    for(const editor of document.querySelectorAll("dialog.scheduled-task-editor[open]"))editor.close();
};
function scheduledCurrent(generation){return generation===scheduledGeneration;}
function taskStatus(task) {
    if (task.enabled) return "Active";
    const terminal=task.runs?.[0]?.status;
    // A finished one-shot has nextRunAt==lastRunAt. Editing a paused
    // task to a future date must not falsely classify it as completed.
    const finished=!task.intervalMinutes && task.lastRunAt && task.nextRunAt===task.lastRunAt;
    if (finished && ["Completed","Unchanged"].includes(terminal))return "Completed";
    if (finished && terminal==="Failed")return "Failed";
    return "Paused";
}
taskSearch?.addEventListener("input",()=>renderTasks(scheduledRows));
taskFilters?.addEventListener("click",event=>{
    const option=event.target.closest("[data-task-filter]");
    if(!option)return;
    scheduledFilter=option.dataset.taskFilter;
    renderTasks(scheduledRows);
});
taskAdd?.addEventListener("click",()=>showTaskComposer(taskForm.hidden));
document.querySelector("#tasks-cancel-add")?.addEventListener("click",()=>{showTaskComposer(false,true);taskAdd.focus();});

function renderTasks(tasks,generation=scheduledGeneration) {
    if (!tasksListEl || !scheduledCurrent(generation)) {
        return;
    }
    scheduledRows=tasks;
    if(scheduledLoading||scheduledLoadError)return;
    for(const option of taskFilters?.querySelectorAll("[data-task-filter]")||[]){
        option.setAttribute("aria-pressed",String(scheduledFilter===option.dataset.taskFilter));
    }
    const needle=taskSearch?.value.trim().toLocaleLowerCase()||"";
    tasks=tasks.filter(t=>(scheduledFilter==="All"||taskStatus(t)===scheduledFilter)&&
        (!needle||(t.title+" "+t.prompt).toLocaleLowerCase().includes(needle)));
    if (!tasks.length) {
        const li = document.createElement("li");
        li.className = "profile-meta tasks-empty";
        li.textContent = scheduledRows.length ? "No matching tasks." : "No scheduled tasks yet.";
        tasksListEl.replaceChildren(li);
        return;
    }
    tasksListEl.replaceChildren(...tasks.map((t) => {
        const li = document.createElement("li");
        li.className="scheduled-task-row";
        const meta = document.createElement("div");
        meta.className="scheduled-task-meta";
        const heading=prefNode("div",null,"scheduled-task-heading");
        const title = document.createElement("strong");
        title.textContent = t.title;
        const badge=prefNode("span",taskStatus(t),"scheduled-status");
        badge.dataset.status=taskStatus(t).toLowerCase();
        heading.append(title,badge);
        const sub = document.createElement("div");
        sub.className = "profile-meta";
        sub.textContent = t.prompt;
        const timing=prefNode("small",t.enabled ? "Next: "+displayTime(t.nextRunAt) : t.lastRunAt ? "Last run: "+displayTime(t.lastRunAt) : "Not run yet","scheduled-task-time");
        meta.append(heading,sub,timing);
        if (t.runs?.length) {
            const history = prefNode("details");
            history.append(prefNode("summary","History · "+t.runs[0].status));
            for (const run of t.runs) history.append(prefNode("p",displayTime(run.time)+" · "+run.status+" · "+run.detail));
            meta.append(history);
        }
        const actions = document.createElement("div");
        actions.className="scheduled-task-actions";
        const del = document.createElement("button");
        del.type = "button";
        del.textContent = "Delete";
        del.addEventListener("click", async () => {
            if (!confirm("Delete this task and its history?")) return;
            const generation=scheduledGeneration;
            try{
                const res = await request("/api/tasks", {
                    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "delete", id: t.id,generation:assistantGeneration}),
                });
                renderTasks(res.tasks,generation);
                if(scheduledCurrent(generation))void loadProfileTasks();
            }catch(error){if(scheduledCurrent(generation))tasksStatusEl.textContent=error.message;}
        });
        const toggle = prefButton(t.enabled ? "Pause" : "Resume", async () => {
            toggle.disabled=true;
            const generation=scheduledGeneration;
            try {
                const res = await prefPost("/api/tasks", {action:"toggle",id:t.id,enabled:!t.enabled,generation:assistantGeneration});
                renderTasks(res.tasks,generation); if(scheduledCurrent(generation))void loadProfileTasks();
            } catch(error) {if(scheduledCurrent(generation)){tasksStatusEl.textContent=error.message;toggle.disabled=false;}}
        });
        actions.append(prefButton("Edit",()=>window.editDotTask(t)),toggle,del);
        li.append(meta, actions);
        return li;
    }));
}

async function loadScheduledTasks(){
    setScheduledBusy(true);taskRetry.hidden=true;
    tasksStatusEl.textContent="Loading scheduled tasks…";
    tasksListEl.replaceChildren();
    const generation=scheduledGeneration,read=++scheduledReadSerial;
    const current=()=>scheduledCurrent(generation)&&read===scheduledReadSerial&&tasksDialog.open;
    try{
        const data=await request("/api/tasks");
        if(current()){setScheduledBusy(false);renderTasks(data.tasks,generation);tasksStatusEl.textContent="";}
    }catch(error){
        if(current()&&!workspaceSessionBlocked){setScheduledBusy(false,true);tasksStatusEl.textContent="Could not load scheduled tasks: "+error.message;taskRetry.hidden=false;}
    }
}
taskRetry?.addEventListener("click",()=>void loadScheduledTasks());
document.querySelector("#more-tasks-btn")?.addEventListener("click", async () => {
    if(typeof closeSidebarPopovers==="function")closeSidebarPopovers();
    if(typeof closeMobileSidebar==="function")closeMobileSidebar();
    scheduledRows=[];scheduledFilter="All";if(taskSearch)taskSearch.value="";
    showTaskComposer(false,true);
    for(const item of taskFilters?.querySelectorAll("[data-task-filter]")||[])item.setAttribute("aria-pressed",String(item.dataset.taskFilter==="All"));
    if(!tasksDialog.open)tasksDialog.showModal();
    await loadScheduledTasks();
});
tasksDialog.addEventListener("close",()=>{scheduledReadSerial++;setScheduledBusy(false);showTaskComposer(false,true);});
document.querySelector("#tasks-close-btn")?.addEventListener("click", () => tasksDialog?.close());
document.querySelector("#tasks-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const generation=scheduledGeneration;
    const submit=taskForm.querySelector("button[type=submit]");
    submit.disabled=true;
    try {
        const res = await request("/api/tasks", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                action: "add", generation:assistantGeneration,
                kind: document.querySelector("#task-kind").value,
                title: document.querySelector("#task-title-input").value,
                prompt: document.querySelector("#task-prompt-input").value,
                delayMinutes: Number(document.querySelector("#task-delay-input").value || 5),
                intervalMinutes: Number(document.querySelector("#task-interval-input").value || 0),
            }),
        });
        if(!scheduledCurrent(generation))return;
        scheduledFilter="All";if(taskSearch)taskSearch.value="";renderTasks(res.tasks,generation);
        showTaskComposer(false,true);
        tasksStatusEl.textContent = "Task scheduled.";
    } catch (error) {
        if(scheduledCurrent(generation))tasksStatusEl.textContent = error.message;
    }finally{submit.disabled=false;}
});
document.querySelector("#tasks-run-now")?.addEventListener("click", async () => {
    const generation=scheduledGeneration;
    try {
        const res = await request("/api/tasks", {
            method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "run-due",generation:assistantGeneration}),
        });
        if(!scheduledCurrent(generation))return;
        renderTasks(res.tasks,generation);
        if (activeThreadId === "dot") {
            await switchThread("dot");
        }
        if(scheduledCurrent(generation))tasksStatusEl.textContent = "Checked due tasks.";
    } catch (error) {
        if(scheduledCurrent(generation))tasksStatusEl.textContent = error.message;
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
    skyKey:"Space",skyRules:"",skySpeech:false,classicTabs:false, autoEffort:true, turnPause:"Natural", handsFree:false, suggestions:true, sendShortcut:"Enter", workspace:"Chat", theme:validTheme(savedTheme)?savedTheme:"light", accent:"Blue",
    language:"", voice:"", dotVoice:"", activityOrder:"status", nickname:"", speechLanguage:"", dictation:true, liveTranscript:true, microphone:"", speaker:"",
    contrast:"System", background:"", foreground:"", typeface:"System", motion:true, messageSize:"Default", codeSize:"Default", memory:true, personality:"Default", communication:"Default", replyLanguage:"Auto detect", skills:[], mobileTabs:null, compactMobileTabs:!window.account?.referenceCatalog, hideProjectRecents:false, temporaryPersonalized:false, customInstructionsEnabled:true, warmth:"Default", enthusiasm:"Default", structure:"Default", emojis:"Default",
};
const prefAccents = {Blue:"#039de4",Green:"#10825a",Purple:"#7951ce",Orange:"#ce6016",Pink:"#ca3881",Red:"#d43e43"};
let accountTheme=validTheme(savedAccountTheme)?savedAccountTheme:"light";
function applyEffectiveAppearance() {
    const browserTheme=window.chatTPGAppearance?.get();
    const browserOverride=validTheme(browserTheme)&&browserTheme!==accountTheme;
    // An explicit shared browser choice wins visually; do not write that
    // theme into a different account's saved server or owner-local settings.
    window.prefs.theme=validTheme(browserTheme)?browserTheme:accountTheme;
    applyTheme(window.prefs.theme,{persistAccount:!browserOverride});
    const root=document.documentElement;
    // A conflicting account-specific palette must not defeat a browser
    // mode (e.g. white canvas with Black selected). Retain the saved values;
    // apply them normally whenever the account and browser mode agree.
    const background=browserOverride?"":window.prefs.background;
    const foreground=browserOverride?"":window.prefs.foreground;
    for(const [name,value] of [["--chat-backdrop",background],["--page",background],["--ink",foreground]]) {
        root.style.setProperty(name,/^#[0-9a-f]{6}$/i.test(value)?value:"");
    }
}
function applyPreferences() {
    applyEffectiveAppearance();
    const root = document.documentElement;
    const {contrast,typeface,motion} = window.prefs;
    root.dataset.contrast = contrast;
    root.dataset.motion = motion ? "on" : "off";
    root.dataset.messageSize = ["Small","Default","Large"].includes(window.prefs.messageSize) ? window.prefs.messageSize.toLowerCase() : "default";
    root.dataset.codeSize = ["Small","Default","Large"].includes(window.prefs.codeSize) ? window.prefs.codeSize.toLowerCase() : "default";
    root.style.fontFamily = {Serif:"Georgia,serif",Mono:"monospace",Sans:"Arial,sans-serif"}[typeface] || "";
    for (const token of ["--accent", "--user"]) {
        document.documentElement.style.setProperty(token, prefAccents[window.prefs.accent] || prefAccents.Blue);
    }
    document.documentElement.lang = window.prefs.language || navigator.language;
    localizePreferences();
    window.dispatchEvent(new Event("prefchange"));
}
function applySavedPreferences(saved) {
    for (const key of Object.keys(window.prefs)) {
        if (typeof saved[key] === typeof window.prefs[key]) window.prefs[key] = saved[key];
    }
    if(Object.hasOwn(saved,"theme"))accountTheme=validTheme(saved.theme)?saved.theme:"light";
    window.prefs.theme=accountTheme;
    // In older accounts the Chat voice setting applied to Dot as well.
    // An explicitly empty Dot voice is independent System default.
    if (!Object.hasOwn(saved,"dotVoice")) {
        window.prefs.dotVoice = typeof saved.voice==="string" ? saved.voice : "";
    }
}
window.prefsReady = request("/api/settings").then(({config}) => {
    applySavedPreferences(JSON.parse(config.ui_prefs || "{}"));
}).catch(() => {}).finally(applyPreferences);
window.addEventListener("chattpg:appearancechange",()=>{
    applyEffectiveAppearance();
    // Keep visible Appearance controls in sync without rerendering unrelated
    // settings, stealing focus or issuing a server preference patch.
    document.querySelectorAll(".theme-samples [data-mode]").forEach(button=>
        button.setAttribute("aria-pressed",String(button.dataset.mode===window.prefs.theme)));
    document.querySelectorAll("select[data-browser-theme]").forEach(select=>select.value=window.prefs.theme);
});
let prefQueue = Promise.resolve();
async function savePreferences(changes) {
    // A user-selected theme is immediately a same-browser visual preference.
    // The existing explicit patch still updates only the current account.
    // Hydration/response callbacks must not overwrite a more recent choice.
    if(Object.hasOwn(changes,"theme")&&validTheme(changes.theme)&&window.chatTPGAppearance){
        window.chatTPGAppearance.choose(changes.theme);
        window.prefs.theme=changes.theme;
        applyTheme(changes.theme,{persistAccount:false});
        if(changes.background===""){document.documentElement.style.removeProperty("--page");document.documentElement.style.removeProperty("--chat-backdrop");}
        if(changes.foreground==="")document.documentElement.style.removeProperty("--ink");
    }
    const save = prefQueue.then(async () => {
        await window.prefsReady;
        const {config} = await prefPost("/api/settings", {ui_prefs_patch:changes});
        applySavedPreferences(JSON.parse(config.ui_prefs || "{}"));
        applyPreferences();
    });
    prefQueue = save.catch(err => {
        if(!workspaceSessionBlocked) prefDialog("Could not save preferences").append(prefNode("p", err.message));
    });
    return save;
}
function prefSelect(key, options, customChange) {
    const select = prefNode("select");
    if(key==="theme")select.setAttribute("data-browser-theme","");
    for (const option of options) {
        const [id, name] = Array.isArray(option) ? option : [option,option];
        select.add(new Option(name,id));
    }
    select.value = window.prefs[key];
    let committed=select.value;
    select.onfocus=()=>{if(!select.disabled) committed=select.value;};
    select.onchange=async()=>{
        const desired=select.value;select.disabled=true;
        try {if(customChange) await customChange(desired);else await savePreferences({[key]:desired});
            committed=customChange?desired:window.prefs[key];select.value=committed;
        } catch(err){select.value=committed;if(customChange&&!workspaceSessionBlocked)prefDialog("Could not save preferences").append(prefNode("p",err.message));}
        finally {select.disabled=false;}
    };
    return select;
}
function prefSwitch(key, value = window.prefs[key], change) {
    const toggle = prefNode("input");
    toggle.type = "checkbox";
    toggle.role = "switch";
    toggle.checked = value;
    toggle.onchange=async()=>{
        const desired=toggle.checked;toggle.disabled=true;
        try {if(change) await change(desired);else await savePreferences({[key]:desired});
            toggle.checked=change?desired:window.prefs[key];
        } catch {toggle.checked=change?!desired:window.prefs[key];}
        finally {toggle.disabled=false;}
    };
    return toggle;
}
// A native label makes the whole row a touch target; Space toggles the input.
function navigationPrefRow(key, name, detail) {
    const label = prefNode("label", null, "settings-row");
    const text = prefNode("span", name);
    const hint = prefNode("span", detail, "profile-meta");
    hint.id = "hint-" + key; hint.style.display = "block";
    text.append(hint);
    const toggle = prefSwitch(key);
    toggle.setAttribute("aria-label", name);
    toggle.setAttribute("aria-describedby", hint.id);
    let revision = 0;
    toggle.onchange = async () => {
        const edit = ++revision;
        label.setAttribute("aria-busy","true");
        try { await savePreferences({[key]:toggle.checked}); }
        catch { if (edit === revision) toggle.checked = window.prefs[key]; }
        finally { if (edit === revision) label.removeAttribute("aria-busy"); }
    };
    label.append(text,toggle);
    return label;
}
function referenceCatalogLink() {
    if (window.account?.referenceCatalog !== true) return null;
    return prefButton("Browse plugin directory",async()=>{
        document.querySelector('[data-plugin-tab="plugins"]')?.click(); pluginFilter.value="reference"; referenceCategory.value="all";
        referencePage=1;
        await openPluginsView();pluginFilter.focus({preventScroll:true});
    },"reference-catalog-link");
}
let settingsHintSerial=0;
function prefRow(name, control, description) {
    const row = prefNode("div", null, "settings-row");
    const label = prefNode("div", name);
    if (description) {
        const detail=prefNode("div",description,"profile-meta");
        label.append(detail);
        if(control instanceof HTMLElement && control.matches("button,input,select")) {
            detail.id="settings-hint-"+(++settingsHintSerial);
            control.setAttribute("aria-describedby",detail.id);
        }
    }
    if(control instanceof HTMLElement) {control.setAttribute("aria-label",name);control.classList.add("settings-control");}
    else if(typeof control==="string") control=prefNode("span",control,"settings-static-value");
    row.append(label,control);
    return row;
}
function localizePreferences() {
    const tamil = document.documentElement.lang.toLowerCase().startsWith("ta");
    const dictionary = {
        "New chat":"புதிய உரையாடல்", Space:"இடம்", Plugins:"செருகுநிரல்கள்", More:"மேலும்",
        "Security and login":"பாதுகாப்பு மற்றும் உள்நுழைவு", Account:"கணக்கு", Usage:"பயன்பாடு",
        Profile:"சுயவிவரம்", Notifications:"அறிவிப்புகள்", General:"பொது", Appearance:"தோற்றம்", Voice:"குரல்", Personalization:"தனிப்பயனாக்கம்", Keyboard:"விசைப்பலகை",
        "Archived chats":"காப்பக உரையாடல்கள்","File storage":"கோப்பு சேமிப்பு","Data controls":"தரவு கட்டுப்பாடுகள்",
        Browser:"உலாவி", Environments:"சூழல்கள்", Help:"உதவி", "← Back to app":"← திரும்பிச் செல்",
        Activity:"செயல்பாடு",Files:"கோப்புகள்",Customize:"தனிப்பயனாக்கு"
    };
    for (const item of document.querySelectorAll(".sidebar-nav button > span:not([data-assistant-name]),[data-settings-cat],#full-settings-back,[data-profile-tab]")) {
        const target = item.querySelector(".settings-category-label") || item;
        const source = target.dataset.originalText || target.textContent;
        if (dictionary[source]) {
            target.dataset.originalText = source;
            target.textContent = tamil ? dictionary[source] : source;
        }
    }
}
const prefAccountRow = document.querySelector(".sidebar-account-row");
const prefAccountTrigger = document.querySelector("#account-menu-trigger");
const prefMenu = prefNode("div",null,"pref-menu");
prefMenu.hidden = true;
prefMenu.id = "account-menu-panel";
prefMenu.setAttribute("aria-label","Account menu");
const accountSubmenu = prefNode("div",null,"pref-menu account-submenu");
accountSubmenu.id="account-submenu-panel";
accountSubmenu.hidden=true;
let accountSubmenuOpener=null,accountSubmenuTimer;
const prefUser = () => window.account?.name || "Local user";
const accountMenuTouch = matchMedia("(max-width: 42rem), (pointer: coarse)");
function accountMenuBounds() {
    const vp=window.visualViewport;
    return {left:vp?.offsetLeft || 0,top:vp?.offsetTop || 0,width:vp?.width || innerWidth,height:vp?.height || innerHeight};
}
function positionAccountMenu() {
    if(prefMenu.hidden)return;
    const v=accountMenuBounds(), r=prefAccountRow.getBoundingClientRect(), safe=8;
    const width=Math.min(244,v.width-2*safe);
    prefMenu.style.inset="auto";
    prefMenu.style.width=width+"px";
    prefMenu.style.maxHeight=Math.max(96,v.height-2*safe)+"px";
    prefMenu.style.left=Math.max(v.left+safe,Math.min(r.left,v.left+v.width-width-safe))+"px";
    prefMenu.style.top=Math.max(v.top+safe,Math.min(r.top-prefMenu.offsetHeight-6,v.top+v.height-prefMenu.offsetHeight-safe))+"px";
    if(accountSubmenu.hidden || accountMenuTouch.matches)return;
    const a=accountSubmenuOpener.getBoundingClientRect(), submenuWidth=Math.min(226,v.width-2*safe);
    const m=prefMenu.getBoundingClientRect();
    accountSubmenu.style.width=submenuWidth+"px";
    const right=v.left+v.width-safe;
    const availableRight=right-m.right,availableLeft=m.left-v.left-safe;
    const preferRight=availableRight>=submenuWidth+4 || availableRight>=availableLeft;
    const left=preferRight?m.right+4:m.left-submenuWidth-4;
    accountSubmenu.style.left=Math.max(v.left+safe,Math.min(left,right-submenuWidth))+"px";
    accountSubmenu.style.top=Math.max(v.top+safe,Math.min(a.top,v.top+v.height-accountSubmenu.offsetHeight-safe))+"px";
}
function closeAccountSubmenu(restore=false) {
    clearTimeout(accountSubmenuTimer);
    const old=accountSubmenuOpener;
    accountSubmenu.hidden=true;
    if(old) old.setAttribute("aria-expanded","false");
    accountSubmenuOpener=null;
    if(restore&&old?.isConnected)old.focus({preventScroll:true});
}
function setAccountMenu(open,restore=false) {
    closeAccountSubmenu();
    prefMenu.hidden = !open;
    prefAccountTrigger.setAttribute("aria-expanded",String(open));
    if (open) {
        positionAccountMenu();
        prefMenu.querySelector("button")?.focus({preventScroll:true});
    } else if (restore) prefAccountTrigger.focus({preventScroll:true});
}
function showPreferences(category) {
    setAccountMenu(false);
    settingsReturnFocus = document.activeElement;
    prefSearch.value = "";
    prefSearch.dispatchEvent(new Event("input"));
    setSettingsPicker(false);
    closeSidebarPopovers();
    closeMobileSidebar();
    closeSpaceView();
    document.querySelector(".chat").hidden = true;
    fullSettingsViewEl.hidden = false;
    void renderFullSettings(category);
    prefBack.focus({preventScroll:true});
}
let settingsReturnFocus = null;
function closeFullSettings() {
    closeSpaceView();
    const origin=settingsReturnFocus;
    settingsReturnFocus=null;
    if (origin?.isConnected && origin.getClientRects().length) origin.focus({preventScroll:true});
    else if (prefAccountTrigger.getClientRects().length) prefAccountTrigger.focus({preventScroll:true});
    else document.querySelector("#message")?.focus({preventScroll:true});
}
function accountMenuIcon(icon) {
    const glyph=document.createElementNS("http://www.w3.org/2000/svg","svg");
    glyph.classList.add("ui-icon");glyph.setAttribute("aria-hidden","true");
    const use=document.createElementNS(glyph.namespaceURI,"use");use.setAttribute("href","#icon-"+icon);glyph.append(use);
    return glyph;
}
function accountMenuItem(label, icon, action, detail="") {
    const button=prefButton("",action);
    const text=prefNode("span",label,"account-menu-label");
    if(detail)text.append(prefNode("small",detail,"account-menu-detail"));
    button.append(accountMenuIcon(icon),text);
    return button;
}
function showAccountSubmenu(opener, entries, keyboard=false) {
    if(accountSubmenuOpener===opener && !accountSubmenu.hidden) {
        if(keyboard)accountSubmenu.querySelector("button:not(:disabled)")?.focus({preventScroll:true});
        return;
    }
    closeAccountSubmenu();
    accountSubmenuOpener=opener;opener.setAttribute("aria-expanded","true");
    accountSubmenu.replaceChildren(...entries.map(([label,icon,action,current,detail])=>{
        const row=accountMenuItem(label,icon,action,detail||"");
        if(current){row.setAttribute("aria-current","true");row.append(accountMenuIcon("check"));}
        return row;
    }));
    accountSubmenu.setAttribute("aria-label",opener.getAttribute("aria-label") || opener.querySelector(".account-menu-label").textContent+" options");
    accountSubmenu.style.inset="auto";
    if(accountMenuTouch.matches){
        accountSubmenu.classList.add("account-submenu-inline");
        opener.after(accountSubmenu);
        accountSubmenu.style.width="";accountSubmenu.style.left="";accountSubmenu.style.top="";
    }else{
        accountSubmenu.classList.remove("account-submenu-inline");
        document.body.append(accountSubmenu);
    }
    accountSubmenu.hidden=false;positionAccountMenu();
    if(keyboard)accountSubmenu.querySelector("button:not(:disabled)")?.focus({preventScroll:true});
}
function accountSubmenuItem(label,icon,entries) {
    const button=accountMenuItem(label,icon,()=>{});
    button.classList.add("account-menu-submenu-trigger");
    button.append(accountMenuIcon("account-chevron"));
    button.setAttribute("aria-controls",accountSubmenu.id);
    button.setAttribute("aria-expanded","false");
    button.addEventListener("pointerenter",event=>{if(!accountMenuTouch.matches&&event.pointerType==="mouse"){clearTimeout(accountSubmenuTimer);showAccountSubmenu(button,entries);}});
    button.addEventListener("pointerleave",event=>{
        if(accountMenuTouch.matches || event.pointerType!=="mouse")return;
        clearTimeout(accountSubmenuTimer);
        accountSubmenuTimer=setTimeout(()=>{
            if(accountSubmenuOpener===button && !button.matches(":hover,:focus-visible") && !accountSubmenu.matches(":hover,:focus-within"))closeAccountSubmenu();
        },220);
    });
    button.addEventListener("click",event=>{
        if(accountMenuTouch.matches && accountSubmenuOpener===button && !accountSubmenu.hidden){
            closeAccountSubmenu();positionAccountMenu();
        }else showAccountSubmenu(button,entries,event.detail===0);
    });
    button.addEventListener("keydown",event=>{
        if(event.key==="ArrowRight"){event.preventDefault();showAccountSubmenu(button,entries,true);}
    });
    return button;
}
function addOxygenAccount() {
    setAccountMenu(false);
    closeMobileSidebar();
    const dlg=prefDialog("Add account");
    dlg.append(prefNode("p","ChatTPG uses one signed-in account per browser session. To add or use another account here, sign out first. Your saved chats stay in their own account."));
    const cancel=prefButton("Cancel",()=>dlg.close());
    const proceed=prefButton("Sign out and continue",async()=>{
        proceed.disabled=true;cancel.disabled=true;
        try {
            const res=await workspaceFetch("/auth/logout",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
            if(!res.ok)throw Error();
            location.assign(window.account?.referenceCatalog?"/auth/firebase/login":"/");
        }catch{dlg.append(prefNode("p","Could not sign out. Try again."));proceed.disabled=cancel.disabled=false;}
    });
    dlg.append(cancel,proceed);
}
function accountIdentity() {
    closeAccountSubmenu();
    const name = prefUser();
    prefAccountRow.querySelector(".user-monogram").textContent = name.slice(0,2).toUpperCase();
    prefAccountRow.querySelector(".user-meta").replaceChildren(prefNode("strong",name),prefNode("small",window.account ? "Personal":"Local"));
    const summary=prefNode("div",null,"account-menu-summary");
    const currentEntries=[[name,"settings-person",()=>setAccountMenu(false),true]];
    if(window.account)currentEntries.push(["Add account","account-add",addOxygenAccount]);
    const switcher=accountSubmenuItem(name,"settings-person",currentEntries);
    switcher.classList.add("account-menu-switcher");
    switcher.setAttribute("aria-label",name+" account options");
    switcher.querySelector(".account-menu-label").append(prefNode("small",window.account?"Personal":"Local","account-menu-detail"));
    summary.append(switcher);
    // One authenticated workspace account per browser session. Do not
    // synthesize a second signed-in profile, a paid subscription or third-party legal links.
    const upgrade=()=>{setAccountMenu(false);const dlg=prefDialog("Upgrade plan");
        dlg.append(prefNode("p","Paid subscription upgrades are not available in this independent deployment."),
            prefButton("View usage",()=>{dlg.close();showPreferences("storage");}));
    };
    const bugReport=()=>{setAccountMenu(false);const dlg=prefDialog("Report a bug");
        dlg.append(prefNode("p","Review local diagnostics before reporting. Nothing is sent automatically."),
            prefButton("Open diagnostics",()=>{dlg.close();document.querySelector("#more-diagnostics-btn").click();}));
    };
    const info=(title,paragraphs,action)=>()=>{
        setAccountMenu(false);closeMobileSidebar();
        const dlg=prefDialog(title);
        for(const text of paragraphs)dlg.append(prefNode("p",text));
        if(action)dlg.append(prefButton(action[0],()=>{dlg.close();action[1]();}));
        dlg.append(prefButton("Done",()=>dlg.close()));
    };
    const shortcutKey=/Mac|iPhone|iPad/.test(navigator.platform)?"⌘ + /":"Ctrl + /";
    prefMenu.replaceChildren(summary,
        accountMenuItem("Upgrade plan","account-plan",upgrade),
        accountMenuItem("Personalization","sliders",()=>showPreferences("personalization")),
        accountMenuItem("Profile","settings-person",()=>showPreferences("profile")),
        accountMenuItem("Settings","gear",()=>showPreferences("general")),
        accountSubmenuItem("Help","account-help",[
            ["Help center","account-help",()=>showPreferences("help")],
            ["Privacy center","lock",()=>showPreferences("privacy")],
            ["Release notes","newchat",info("Release notes",["Workspace changes: responsive navigation and menus, saved project order, chat history controls, private file selection and account settings.","Available models, connectors and browser features depend on this deployment. These notes describe this independent workspace, not another AI service."])],
            ["Download apps","download",info("Download apps",["This deployment is a web app. If your browser offers Install app or Add to Home Screen, use that browser option.","No native app-store download is published here."])],
            ["Keyboard shortcuts","account-keyboard",()=>showPreferences("keyboard"),false,shortcutKey],
            ["Terms of Service","account-help",info("Terms of Service",["This independent deployment has not published formal service terms here. Do not interpret another provider’s terms as terms for this workspace."])],
            ["Privacy Policy","settings-shield",info("Privacy Policy",["No formal privacy policy is published here. Review the data controls for your own saved chats and memories. Connected providers may have their own data practices."],["Open data controls",()=>showPreferences("privacy")])],
            ["Report a bug","gear",bugReport]
        ])
    );
    if(window.account){
        const logout=accountSubmenuItem("Log out","exit",[
            ["Log out of this account","exit",logoutAccount],
            ["Manage other sessions","lock",()=>showPreferences("security")]
        ]);
        logout.classList.add("account-menu-logout");prefMenu.append(logout);
    }
}
async function logoutAccount() {
    const res = await workspaceFetch("/auth/logout", {method:"POST", headers:{"Content-Type":"application/json"},body:"{}"});
    if (res.ok) location.reload();
    else prefDialog("Log out failed").append("Please try again.");
}
document.body.append(prefMenu,accountSubmenu);
document.querySelector("#sidebar-usage-btn")?.addEventListener("click",()=>showPreferences("storage"));
accountSubmenu.addEventListener("pointerenter",()=>clearTimeout(accountSubmenuTimer));
accountSubmenu.addEventListener("pointerleave",event=>{
    if(accountMenuTouch.matches || event.pointerType!=="mouse")return;
    clearTimeout(accountSubmenuTimer);accountSubmenuTimer=setTimeout(()=>{
        if(!accountSubmenu.matches(":hover,:focus-within") && !accountSubmenuOpener?.matches(":hover,:focus-visible"))closeAccountSubmenu();
    },220);
});
prefMenu.addEventListener("pointerover",event=>{
    if(accountMenuTouch.matches || event.pointerType!=="mouse" || accountSubmenu.contains(event.target))return;
    const row=event.target.closest("button");
    if(row && !row.classList.contains("account-menu-submenu-trigger"))closeAccountSubmenu();
});
prefAccountTrigger.setAttribute("aria-controls",prefMenu.id);
prefAccountTrigger.onclick = () => {
    const open=prefMenu.hidden;
    if(open)accountIdentity();
    setAccountMenu(open);
};
document.addEventListener("pointerdown", e => {
    if (!prefMenu.contains(e.target) && !accountSubmenu.contains(e.target) && !prefAccountRow.contains(e.target)) setAccountMenu(false);
});
for(const menu of [prefMenu,accountSubmenu]){
    menu.addEventListener("keydown",event=>{
        if(!["ArrowDown","ArrowUp","Home","End","ArrowLeft"].includes(event.key))return;
        if(event.key==="ArrowLeft" && menu===accountSubmenu){event.preventDefault();closeAccountSubmenu(true);positionAccountMenu();return;}
        if(event.target.closest(".pref-menu")!==menu)return;
        const rows=[...menu.querySelectorAll("button")].filter(b=>b.closest(".pref-menu")===menu && !b.disabled);
        if(!rows.length)return;
        event.preventDefault();event.stopPropagation();
        const i=rows.indexOf(document.activeElement);
        const n=event.key==="Home"?0:event.key==="End"?rows.length-1:(i+(event.key==="ArrowUp"?-1:1)+rows.length)%rows.length;
        rows[n].focus({preventScroll:true});rows[n].scrollIntoView({block:"nearest"});
    });
}
window.addEventListener("resize",()=>{closeAccountSubmenu();positionAccountMenu();});
window.visualViewport?.addEventListener("resize",positionAccountMenu);
document.addEventListener("keydown", e => {
    if (e.key !== "Escape" || document.querySelector("dialog[open]")) return;
    if(!accountSubmenu.hidden){e.preventDefault();closeAccountSubmenu(true);positionAccountMenu();return;}
    if(!prefMenu.hidden){e.preventDefault();setAccountMenu(false,true);return;}
    if (!fullSettingsViewEl.hidden) {
        if (prefSearch.value) {
            e.preventDefault();prefSearch.value="";prefSearch.dispatchEvent(new Event("input"));prefSearch.focus({preventScroll:true});
        } else if (prefPickerMedia.matches && prefPicker.getAttribute("aria-expanded")==="true") {
            e.preventDefault();setSettingsPicker(false);prefPicker.focus({preventScroll:true});
        } else { e.preventDefault();closeFullSettings(); }
    }
});
window.addEventListener("DOMContentLoaded", accountIdentity);
accountIdentity();
const prefSections = {
    Profile:{profile:"Profile"},
    Account:{security:"Security and login",account:"Account",storage:"Usage"},
    App:{general:"General", appearance:"Appearance",notifications:"Notifications",voice:"Voice",personalization:"Personalization",keyboard:"Keyboard"},
    "Data & Privacy":{archived:"Archived chats",files:"File storage",privacy:"Data controls"},
    Integrations:{plugins:"Plugins",browser:"Browser"},
    Coding:{coding:"Environments"},
    Support:{help:"Help"},
};
const prefNav = fullSettingsViewEl.querySelector(".settings-nav");
const prefBack = document.querySelector("#full-settings-back");
const prefSearch = prefNode("input");
prefSearch.type = "search";
prefSearch.placeholder = "Search settings";
prefSearch.id = "settings-search";
prefSearch.setAttribute("aria-controls","settings-category-list");
const prefSearchBox = prefNode("div",null,"settings-search-box");
prefSearchBox.append(accountMenuIcon("search"),prefSearch);
const prefSearchStatus = prefNode("span",null,"settings-search-status");
prefSearchStatus.setAttribute("role","status");
prefSearchBox.append(prefSearchStatus);
prefSearch.setAttribute("aria-label","Search settings");
const prefCategoryList = prefNode("div", null, "settings-category-list");
prefCategoryList.id = "settings-category-list";
const prefPicker = prefButton("Settings categories", () => {
    setSettingsPicker(prefPicker.getAttribute("aria-expanded") !== "true");
    if (prefPicker.getAttribute("aria-expanded") === "true") prefSearch.focus({preventScroll:true});
}, "settings-category-picker");
prefPicker.id = "settings-category-picker";
prefPicker.setAttribute("aria-controls",prefCategoryList.id);
const prefPickerMedia = matchMedia("(max-width:48rem)");
const settingsIcons = {profile:"settings-person",notifications:"settings-bell",security:"lock",account:"settings-person",storage:"settings-usage",general:"gear",appearance:"settings-appearance",voice:"audio",personalization:"sliders",keyboard:"account-keyboard",archived:"archive",files:"space",privacy:"settings-shield",plugins:"plugins",browser:"site",coding:"settings-code",help:"account-help"};
function setSettingsPicker(open) {
    prefNav.classList.toggle("category-expanded",open);
    prefPicker.setAttribute("aria-expanded",String(open));
}
setSettingsPicker(false);
prefNav.replaceChildren(prefBack,prefPicker,prefSearchBox,prefCategoryList);
prefBack.onclick = closeFullSettings;
for (const [section,items] of Object.entries(prefSections)) {
    const heading=prefNode("small",section);heading.setAttribute("role","heading");heading.setAttribute("aria-level","3");prefCategoryList.append(heading);
    for (const [cat,label] of Object.entries(items)) {
        const btn = prefButton(label,()=>{
            void renderFullSettings(cat);
            if(prefPickerMedia.matches) {
                prefSearch.value = "";
                prefSearch.dispatchEvent(new Event("input"));
                setSettingsPicker(false);
                prefPicker.focus({preventScroll:true});
            }
        },"sidebar-item");
        btn.dataset.settingsCat = cat;btn.dataset.settingsGroup=section;btn.dataset.settingsLabel=label;
        const glyph = document.createElementNS("http://www.w3.org/2000/svg","svg");
        glyph.classList.add("ui-icon"); glyph.setAttribute("aria-hidden","true");
        const use = document.createElementNS(glyph.namespaceURI,"use");
        use.setAttribute("href","#icon-"+settingsIcons[cat]); glyph.append(use);
        btn.replaceChildren(glyph,prefNode("span",label,"settings-category-label"));
        prefCategoryList.append(btn);
    }
}
const noSettings = prefNode("p","No matching settings.","settings-search-empty");
noSettings.hidden = true;
noSettings.setAttribute("role","status");
prefCategoryList.append(noSettings);
// Index genuine settings surfaces, not account data, unsupported services or
// guessed controls. Search locates the category containing the named option.
const settingsKeywords = Object.freeze({
    profile:"identity account name nickname greeting avatar character",
    security:"password sign in authentication sessions devices log out",
    account:"name email plan identity sign in",
    storage:"usage messages calls files storage quota database",
    general:"app language send message enter reply language suggestions compact mobile tabs hide project chats new chat work start screen nickname automatic effort reasoning AI provider install skydive",
    appearance:"color mode theme dark light system high contrast accent background foreground font animation motion message text size code text size restore defaults",
    notifications:"scheduled tasks activity delivery push email unavailable",
    voice:"chat voice TOD voice speech language pause before sending interrupt dictation live transcription recording history microphone audio output",
    personalization:"character avatar personality reply style communication warmth enthusiasm headers lists emojis custom instructions memories memory",
    keyboard:"shortcuts compose send enter new line focus copy code search sidebar attach files",
    archived:"restore archive conversation chats",
    files:"workspace storage database uploaded attachments trash draft versions private notes storage location space",
    privacy:"export conversations chats offline reader json saved memories delete assistant data reset",
    plugins:"workspace tools availability integrations connector catalog directory web search Slack voice browser scheduler",
    browser:"assistant browser public web search permissions",
    coding:"coding workspace code environment",
    help:"shortcuts personalization source setup GitHub help"
});
function matchingSettings() {
    return [...prefCategoryList.querySelectorAll("[data-settings-cat]")].filter(btn=>!btn.hidden);
}
function focusSettingsMatch(index) {
    const buttons=matchingSettings();
    if(!buttons.length)return;
    const button=buttons[(index+buttons.length)%buttons.length];
    button.focus({preventScroll:true});button.scrollIntoView({block:"nearest"});
}
prefSearch.oninput = () => {
    const query=prefSearch.value.trim().toLowerCase();
    const words=query.split(/\s+/).filter(Boolean);
    if(prefPickerMedia.matches && query) setSettingsPicker(true);
    let visible = 0;
    for (const btn of prefNav.querySelectorAll("[data-settings-cat]")) {
        const searchable=[btn.dataset.settingsGroup,btn.dataset.settingsLabel,btn.textContent,settingsKeywords[btn.dataset.settingsCat]].join(" ").toLowerCase();
        btn.hidden = !words.every(word=>searchable.includes(word));
        if (!btn.hidden) visible++;
    }
    noSettings.hidden = visible > 0;
    prefSearchStatus.textContent=query && visible ? visible+" matching "+(visible===1?"category":"categories") : "";
    for(const heading of prefCategoryList.querySelectorAll(":scope > small")) {
        let item = heading.nextElementSibling, any = false;
        while(item?.matches("[data-settings-cat]")) {
            any ||= !item.hidden;
            item = item.nextElementSibling;
        }
        heading.hidden = !any;
    }
};
prefSearch.addEventListener("keydown",event=>{
    if(!["Enter","ArrowDown","ArrowUp"].includes(event.key))return;
    if(!matchingSettings().length)return;
    event.preventDefault();
    if(event.key==="Enter") matchingSettings()[0].click();
    else focusSettingsMatch(event.key==="ArrowUp"?-1:0);
});
prefCategoryList.addEventListener("keydown",event=>{
    const target=event.target.closest("[data-settings-cat]");
    if(!target || !["ArrowDown","ArrowUp","Home","End"].includes(event.key))return;
    event.preventDefault();event.stopPropagation();
    const buttons=matchingSettings(),i=buttons.indexOf(target);
    if(event.key==="ArrowUp"&&i===0){prefSearch.focus({preventScroll:true});return;}
    focusSettingsMatch(event.key==="Home"?0:event.key==="End"?buttons.length-1:i+(event.key==="ArrowUp"?-1:1));
});
function readableChatExport(data) {
    // Text is not HTML, including assistant markup. No scripts, external assets, or clickable user-supplied URLs.
    const escape = text => String(text).replace(/[&<>]/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;"})[c]);
    const rows = data.conversations;
    const toc = rows.map((c,i) => '<li><a href="#chat-'+i+'">'+escape(c.title)+'</a></li>').join("");
    const chats = rows.map((c,i) => '<section id="chat-'+i+'"><h2>'+escape(c.title)+'</h2>' +
        c.messages.map(m => '<article><h3>'+(m.role==="user"?"You":"ChatTPG")+'</h3><p>'+escape(m.text)+'</p></article>').join("") +
        '<a href="#contents">Back to contents</a></section>').join("");
    return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'"><title>ChatTPG chat text</title>' +
        '<style>body{max-width:48rem;margin:2rem auto;padding:0 1rem;font:1rem/1.55 system-ui;color:#252525;background:white}section{border-top:1px solid #999;margin:2rem 0}h3{font-size:1rem;margin-bottom:.15rem}p{white-space:pre-wrap;overflow-wrap:anywhere;margin-top:0}a{color:#174f96}h2,li{overflow-wrap:anywhere}</style></head>' +
        '<body><main><h1>ChatTPG chat text</h1><p>Private copy. Use your browser’s Find command to search. Only the selected chat text is included.</p>' +
        '<nav id="contents" aria-label="Chat contents"><h2>Contents</h2><ol>'+toc+'</ol></nav>'+chats+'</main></body></html>';
}

function exportConversations() {
    const d = prefDialog("Export chat text");
    d.append(prefNode("p","Keep this file private. Your words and replies can contain personal information. Nothing is published or sent to another service."));
    const fields = prefNode("fieldset"), legend = prefNode("legend","Choose what to download");
    fields.append(legend);d.append(fields);
    const field = (label,node) => {
        const el=prefNode("label",label);el.className="chat-export-field";node.setAttribute("aria-label",label);el.append(node);fields.append(el);
    };
    const scope=prefNode("select"), format=prefNode("select"), archived=prefNode("input"),
        from=prefNode("input"), to=prefNode("input");
    archived.type="checkbox";from.type=to.type="date";
    field("Include archived chats",archived);field("Conversations",scope);
    field("From date (UTC, optional)",from);field("Through date (UTC, optional)",to);
    field("File format",format);
    const option=(list,label,value)=>{const item=prefNode("option",label);item.value=value;list.append(item);};
    option(format,"Offline reader (.html)","html");option(format,"Structured text (.json)","json");
    function choices(preferred) {
        scope.replaceChildren();option(scope,"Choose a conversation scope","");scope.options[0].disabled=true;
        option(scope,"All eligible saved chats","*");
        for(const c of threadListData.filter(c=>c.mode==="chat"&&!c.locked&&(archived.checked||!c.archived))){
            option(scope,c.title+(c.archived?" (archived)":""),c.id);
        }
        scope.value=[...scope.options].some(o=>o.value===preferred)?preferred:"";
    }
    choices(activeThreadId);archived.onchange=()=>choices(scope.value);
    d.append(prefNode("p","Includes the current text of ordinary saved chats. Excludes locked chats, temporary chats, TOD, calls, files, memories, old edits and account settings. Archive inclusion is optional."));
    const status=prefNode("p","");status.setAttribute("role","status");
    const actions=prefNode("div",null,"assistant-dialog-actions");
    const cancel=prefButton("Cancel",()=>d.close());
    let url=null,busy=false,controller=null;
    const prepare=prefButton("Confirm and prepare file",async()=>{
        if(busy||!d.open)return;
        if(!scope.value){status.textContent="Choose a saved chat or all eligible chats.";scope.focus();return;}
        if(from.value && to.value && from.value>to.value){status.textContent="Start date must not be after the end date.";return;}
        busy=true;fields.disabled=true;prepare.disabled=true;status.textContent="Preparing your private file…";
        controller=new AbortController();
        try {
            const payload={action:"export-text",scope:scope.value==="*"?"all":"one",threadId:scope.value==="*"?null:scope.value,
                includeArchived:archived.checked,fromDate:from.value,toDate:to.value,confirmed:true};
            const data=await request("/api/conversations",{method:"POST",headers:{"Content-Type":"application/json"},
                body:JSON.stringify(payload),signal:controller.signal});
            if(!d.open)return;
            const html=format.value==="html";
            const blob=new Blob([html?readableChatExport(data):JSON.stringify(data,null,2)],{type:html?"text/html;charset=utf-8":"application/json;charset=utf-8"});
            url=URL.createObjectURL(blob);
            const a=prefNode("a",html?"Download offline reader":"Download JSON");
            a.href=url;a.download="oxygen-chat-text."+format.value;
            // The download itself is a fresh user gesture, including on touch browsers.
            prepare.hidden=true;actions.append(a);
            status.textContent=data.conversations.length+" chat(s), "+data.messageCount+" message(s). Ready to download.";
            a.focus();
        } catch(err) {
            if(d.open){status.textContent=err.message || "Could not prepare the file.";fields.disabled=false;prepare.disabled=false;}
        } finally {busy=false;}
    });
    actions.append(cancel,prepare);d.append(status,actions);
    d.addEventListener("close",()=>{controller?.abort();if(url)URL.revokeObjectURL(url);},{once:true});
    scope.focus();
}
function chooseVoice(key="voice") {
    const title = key === "dotVoice" ? "TOD voice" : "Chat voice";
    const dlg = prefDialog(title);
    let choice = window.prefs[key];
    let saving = false, ownsPreview = false;
    const options = prefNode("div",null,"voice-choices");
    const status = prefNode("p",null,"profile-meta");
    status.setAttribute("role","status");
    function fill() {
        const voices = window.speechSynthesis?.getVoices() || [];
        const focused = options.contains(document.activeElement) ? document.activeElement.dataset.voiceUri : null;
        options.replaceChildren();
        const add = (voice) => {
            const uri = voice?.voiceURI || "";
            const option = prefButton(voice ? voice.name+" · "+voice.lang : "System default", () => {
                if (saving) return;
                choice = uri;
                for (const btn of options.querySelectorAll("[data-voice-uri]")) {
                    btn.setAttribute("aria-pressed",String(btn.dataset.voiceUri === choice));
                }
                if (typeof activeCall!=="undefined" && activeCall) {
                    status.textContent="Voice selected. End the active call to listen to a preview.";
                } else if (window.speechSynthesis) {
                    const demo = new SpeechSynthesisUtterance("Hello, I’m "+(key==="dotVoice"?assistantName:"ChatTPG")+". How can I help?");
                    if (voice) {demo.voice = voice; demo.lang = voice.lang}
                    speechSynthesis.cancel();
                    speechSynthesis.speak(demo);
                    ownsPreview=true;
                    status.textContent="";
                }
            });
            option.dataset.voiceUri = uri;
            option.setAttribute("aria-label",voice ? voice.name+" · "+voice.lang : "System default");
            option.setAttribute("aria-pressed",String(uri===choice));
            options.append(option);
            if (focused === uri) option.focus({preventScroll:true});
        };
        add(null);
        const byLanguage = new Map();
        for (const voice of voices) {
            if (!byLanguage.has(voice.lang)) byLanguage.set(voice.lang,[]);
            byLanguage.get(voice.lang).push(voice);
        }
        let displayNames;
        try {displayNames=new Intl.DisplayNames([navigator.language],{type:"language"});} catch {}
        for (const [lang, group] of [...byLanguage].sort(([a],[b])=>a.localeCompare(b))) {
            let label=lang;
            try {label=displayNames?.of(lang)||lang;} catch {}
            options.append(prefNode("h3",label));
            for (const voice of group) add(voice);
        }
        if (!voices.length) options.append(prefNode("p","No selectable voices reported by this browser."));
        else if (choice && !voices.some(v=>v.voiceURI===choice)) options.append(prefNode("p","Saved voice is not available on this device. Choose an available voice or System default."));
    }
    fill();
    window.speechSynthesis?.addEventListener("voiceschanged",fill);
    dlg.addEventListener("close",()=>{
        window.speechSynthesis?.removeEventListener("voiceschanged",fill);
        if(ownsPreview && !activeCall)window.speechSynthesis?.cancel();
    });
    const cancel=prefButton("Cancel",()=>dlg.close());
    const done=prefButton("Done",async()=>{
        if(saving)return;
        saving=true;done.disabled=cancel.disabled=true;
        try {await savePreferences({[key]:choice});if(dlg.open)dlg.close();if(!fullSettingsViewEl.hidden)void renderFullSettings("voice");}
        catch(err) {status.textContent=err.message;done.disabled=cancel.disabled=false;saving=false;}
    });
    dlg.append(prefNode("p","Choose and preview a browser voice. Provider-managed voice may be used instead when required.", "profile-meta"),options,status,cancel,done);
}
async function renderFullSettings(cat = activeSettingsCat) {
    activeSettingsCat = cat;
    const page = prefNode("section");
    const navItem = prefNav.querySelector('[data-settings-cat="'+cat+'"]');
    if(!navItem)return;
    for (const item of prefNav.querySelectorAll("[data-settings-cat]")) {
        item.classList.toggle("is-active",item===navItem);
        if(item===navItem) item.setAttribute("aria-current","page"); else item.removeAttribute("aria-current");
    }
    prefPicker.replaceChildren(accountMenuIcon(settingsIcons[cat]),prefNode("span",navItem.textContent));
    prefPicker.setAttribute("aria-label","Settings category: "+navItem.textContent);
    const title=prefNode("h2",navItem.textContent);
    title.id="settings-page-heading";
    page.setAttribute("aria-labelledby",title.id);
    page.append(title);
    const settingsSubtitles={profile:"Review your identity and customize how ChatTPG greets you.",notifications:"Review where supported updates and scheduled results appear.",general:"Choose your language and app preferences.",appearance:"Personalize colors, fonts and visual comfort.",voice:"Configure supported voice and dictation preferences.",personalization:"Manage your private memory and reply preferences.",keyboard:"Review available keyboard shortcuts.",archived:"Find and restore archived chats.",files:"Manage private files and their storage.",privacy:"Review privacy controls and export eligible chat text.",plugins:"Review actual enabled tools and connector availability.",browser:"Manage supported browser permissions.",account:"Manage your ChatTPG account.",security:"Review account security and sign-in options.",storage:"Review storage and provider usage."};
    if(settingsSubtitles[cat]) page.append(prefNode("p",settingsSubtitles[cat],"settings-page-description"));
    fullSettingsContentEl.replaceChildren(page);
    fullSettingsContentEl.scrollTop = 0;
    const row = (...args) => page.append(prefRow(...args));
    const link = (name,callback) => prefButton(name,callback);
    const group = title => page.append(prefNode("h3",title,"settings-group-heading"));
    const manage = ()=>document.querySelector("#more-memory-btn").click();
    try {
        await window.prefsReady;
        if (cat === "profile") {
            group("Your profile");
            row("Account name",prefUser());
            row("Preferred nickname",window.prefs.nickname || "Account name","Used for greetings only.");
            row("Greeting",link("Customize",()=>renderFullSettings("general")),"Change your nickname and starter suggestions.");
            group("Assistant");
            row("Character",link("Edit",()=>openAssistantEditor("avatar")),assistantName);
            row("Personalization",link("Open",()=>renderFullSettings("personalization")),"Manage reply preferences and private memory.");
        } else if (cat === "notifications") {
            group("In ChatTPG");
            row("Scheduled tasks",link("Manage",()=>document.querySelector("#more-tasks-btn").click()),"Task status and completed results are shown in TOD and Scheduled.");
            row("Task activity",link("Open TOD",async()=>{closeSpaceView();await switchThread("dot");}),"Review assistant activity inside ChatTPG.");
            group("Delivery");
            row("Push notifications","Unavailable","This web workspace does not register devices for push notifications.");
            row("Email notifications","Unavailable","ChatTPG does not send notification emails. Account verification and password reset emails are separate.");
        } else if (cat === "general") {
            group("Language and input");
            row("App language",prefSelect("language",[["","Auto detect"],["en","English"],["ta","தமிழ்"]]),"Main navigation and settings categories");
            row("Send message",prefSelect("sendShortcut",[["Enter","Enter"],["Ctrl + Enter", /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘ + Enter" : "Ctrl + Enter"]]),"Choose which shortcut submits your message.");
            row("Reply language",prefSelect("replyLanguage",["Auto detect","English","Tamil","Hindi","French","Spanish","German","Arabic","Japanese"]));
            group("Workspace");
            row("Suggestions",prefSwitch("suggestions"),"Show starter prompts on the home screen.");
            page.append(navigationPrefRow("compactMobileTabs","Compact mobile tabs","Show the bottom tab bar on small screens. Turning it off keeps your favorites and the sidebar."),
                navigationPrefRow("hideProjectRecents","Hide project chats from Recents","Keep pinned chats visible. Find other project chats in Projects, search or the sidebar filters."));
            row("Separate Chat and Work tabs",prefSwitch("classicTabs"),"Show the two workspaces on the new chat screen.");
            row("Start screen",prefSelect("workspace",["Chat","Work",["Dot","TOD"],"Space"]),"Used when opening ChatTPG without a specific conversation link.");
            const nicknameForm=prefNode("form",null,"settings-nickname");
            const nicknameInput=prefNode("input");
            nicknameInput.type="text";nicknameInput.maxLength=40;
            nicknameInput.value=window.prefs.nickname;
            nicknameInput.placeholder="Nickname";
            nicknameInput.setAttribute("aria-label","Preferred nickname");
            const nicknameSave=prefButton("Save nickname",()=>{});
            nicknameSave.type="submit";
            const nicknameStatus=prefNode("span",null,"profile-meta");
            nicknameStatus.setAttribute("role","status");
            nicknameForm.append(nicknameInput,nicknameSave,nicknameStatus);
            nicknameForm.onsubmit=async event=>{
                event.preventDefault();
                nicknameInput.disabled=nicknameSave.disabled=true;
                try {
                    await savePreferences({nickname:nicknameInput.value.trim()});
                    nicknameInput.value=window.prefs.nickname;
                    nicknameStatus.textContent=window.prefs.nickname?"Nickname saved.":"Default greeting restored.";
                } catch(err) {nicknameStatus.textContent=err.message;}
                finally {nicknameInput.disabled=nicknameSave.disabled=false;}
            };
            row("Nickname",nicknameForm,"Used for home greetings only. Does not change your account name.");
            group("Model and reasoning");
            row("Automatic effort",prefSwitch("autoEffort"),"Use more detail for complex requests on Instant.");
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
            group("App shortcuts");
            row("ChatTPG app",link("Installation",window.openInstall),"Open ChatTPG in its own window.");
            row("Skydive",link("Customize",window.skydiveSettings),"Shortcut, spoken answers and custom instructions.");
            row("Assistant",link("Customize",()=>renderFullSettings("personalization")),assistantName);
        } else if (cat === "appearance") {
            group("Visual style");
            const modes = prefNode("div",null,"theme-samples");
            for (const mode of ["system","light","dark"]) {
                const sample = prefButton("",async()=>{
                    const controls=[...modes.querySelectorAll("button")];
                    controls.forEach(control=>control.disabled=true);
                    try {
                        await savePreferences({theme:mode,background:"",foreground:""});
                        if(activeSettingsCat==="appearance"&&!fullSettingsViewEl.hidden)void renderFullSettings("appearance");
                    } catch { /* Save dialog already reports the rejected change. */ }
                    finally {controls.forEach(control=>control.disabled=false);}
                });
                sample.title=mode; sample.setAttribute("aria-label",mode);
                sample.setAttribute("aria-pressed", String(window.prefs.theme===mode));
                sample.dataset.mode=mode;
                modes.append(sample);
            }
            row("Color mode",modes,"Choose the appearance in this browser. System uses ChatTPG’s light appearance.");
            row("High contrast mode",prefSelect("contrast",["System","On","Off"]),"Make muted text, icons and controls easier to see.");
            row("Theme",prefSelect("theme",[["system","System"],["light","Light"],["dark","Dark"],["black","Pure black"]],async theme=>{
                await savePreferences({theme,background:"",foreground:""});
                renderFullSettings("appearance");
            }),"Start with a preset, then adjust its colors and fonts.");
            group("Colors");
            row("Accent",prefSelect("accent",Object.keys(prefAccents)),"Set the color for highlights and selected controls.");
            for (const [key,label,hint] of [["background","Background","Set the color behind app content."],["foreground","Foreground","Choose the main text color."]]) {
                const field=prefNode("input");
                field.type="color";
                const dark=["dark","black"].includes(window.prefs.theme);
                field.value=window.prefs[key] || (key==="background"?(dark?"#000000":"#ffffff"):(dark?"#ededed":"#14171a"));
                field.onchange=async()=>{
                    const fallback=key==="background"?(dark?"#000000":"#ffffff"):(dark?"#ededed":"#14171a");
                    field.disabled=true;
                    try {await savePreferences({[key]:field.value});}
                    catch {field.value=window.prefs[key]||fallback;}
                    finally {field.disabled=false;}
                };
                row(label,field,hint);
            }
            const advanced=prefNode("details");
            advanced.className="settings-advanced";
            advanced.append(prefNode("summary","Advanced"),prefRow("Font",prefSelect("typeface",["System","Sans","Serif","Mono"])),
                prefRow("Message text size",prefSelect("messageSize",["Small","Default","Large"]),"Adjust conversation text without changing browser zoom."),
                prefRow("Code text size",prefSelect("codeSize",["Small","Default","Large"]),"Adjust code blocks independently."),
                prefRow("Animations",prefSwitch("motion")));
            page.append(advanced);
            const restore=link("Reset",async()=>{
                restore.disabled=true;
                try {
                    await savePreferences({theme:"light",accent:"Blue",background:"",foreground:"",motion:true,typeface:"System",contrast:"System",messageSize:"Default",codeSize:"Default"});
                    if(activeSettingsCat==="appearance"&&!fullSettingsViewEl.hidden)void renderFullSettings("appearance");
                } catch { /* Save dialog already reports the rejected change. */ }
                finally {restore.disabled=false;}
            });
            row("Restore defaults",restore);
        } else if (cat === "voice") {
            group("Voices and speech");
            for (const [label,key] of [["Chat voice","voice"],["TOD voice","dotVoice"]]) {
                const voice = window.speechSynthesis?.getVoices().find(v=>v.voiceURI===window.prefs[key]);
                row(label,link(voice?.name || (window.prefs[key]?"Saved voice unavailable":"System default"),()=>chooseVoice(key)),"Select and preview a browser voice for "+(key==="dotVoice"?"TOD calls.":"chat replies and Voice mode."));
            }
            row("Speech language",prefSelect("speechLanguage",[["","Auto detect"],["en-US","English (US)"],["en-GB","English (UK)"],["ta-IN","Tamil"],["hi-IN","Hindi"],["es-ES","Spanish"],["fr-FR","French"],["de-DE","German"]]));
            row("Pause before sending",prefSelect("turnPause",["Short","Natural","Long"]),"Wait for a pause of 0.55, 0.9, or 1.6 seconds.");
            row("Interrupt by speaking",prefSwitch("handsFree"),"While replies play, listen for your voice to stop playback. Headphones recommended.");
            group("Dictation");
            row("Dictation",prefSwitch("dictation"),"Convert speech into an editable message.");
            row("Live transcription",prefSwitch("liveTranscript"),"Show partial dictation text when your configured transcription supports it. Dictation must also be enabled.");
            row("Recording history",link("Manage",()=>window.showVoiceHistory()),"Dictation clips are held in this tab until you close or reload it.");
            const devices = await navigator.mediaDevices?.enumerateDevices().catch(()=>[]) || [];
            if(devices.some(d=>d.deviceId&&d.deviceId!=="default"&&(d.kind==="audioinput"||d.kind==="audiooutput"&&HTMLMediaElement.prototype.setSinkId))) group("Browser devices");
            for (const [key,kind,label] of [["microphone","audioinput","Microphone"],["speaker","audiooutput","Audio output"]]) {
                const choices = devices.filter(d=>d.kind===kind&&d.deviceId&&d.deviceId!=="default");
                if (choices.length && (key==="microphone" || HTMLMediaElement.prototype.setSinkId))
                    row(label,prefSelect(key,[["","System default"],...choices.map((d,i)=>[d.deviceId,d.label||label+" "+(i+1)])]));
            }
        } else if (cat === "personalization") {
            group("Assistant character");
            row("Character",link("Edit",()=>openAssistantEditor("avatar")),assistantName);
            row("Personality",prefSelect("personality",["Default","Friendly","Professional","Candid","Quirky"]));
            group("Reply style");
            row("Communication",prefSelect("communication",["Default","Concise","Detailed","Step by step"]));
            row("Warmth",prefSelect("warmth",["Default","Less","More"]));
            row("Enthusiasm",prefSelect("enthusiasm",["Default","Less","More"]));
            row("Headers and lists",prefSelect("structure",["Default","Less","More"]));
            row("Emojis",prefSelect("emojis",["Default","Less","More"]));
            group("Instructions and memory");
            row("Use custom instructions",prefSwitch("customInstructionsEnabled"),"Turning this off keeps your saved instructions but does not send them with future replies. Project instructions and other preferences are separate.");
            row("Custom instructions",link("Edit",()=>openAssistantEditor("instructions")));
            row("Reference saved memories",prefSwitch("memory"));
            const {config} = await request("/api/settings");
            row("Save requested memories",prefSwitch("auto_memory",config.auto_memory==="1",checked=>prefPost("/api/settings",{auto_memory:checked?"1":"0"})),"Requires memory to be enabled.");
            row("Saved memories",link("Manage",manage));
        } else if (cat === "keyboard") {
            group("Compose");
            row("Send message",window.prefs.sendShortcut);
            row("New line","Shift + Enter");
            const modifier = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";
            group("Navigation and tools");
            row("Search",modifier + " + K");
            row("Toggle sidebar",modifier + " + Shift + S");
            row("New chat",modifier + " + Shift + O");
            row("Copy last code block",modifier + " + Shift + ;");
            row("Focus message box","Shift + Escape");
            row("Show shortcuts",modifier + " + /");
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
            group("Workspace storage");
            row("Storage location", ({remote:"Remote database",ephemeral:"Temporary server storage","server-file":"Database on ChatTPG server"})[stats.storageMode] || "Not reported", stats.storageMode === "ephemeral" ? "Data may disappear after restart." : "Storage belongs to your ChatTPG workspace; it is not necessarily stored in this browser.");
            const size = b => new Intl.NumberFormat(undefined,{style:"unit",unit:"kilobyte",maximumFractionDigits:1}).format((b||0)/1024);
            row("Database",size(stats.databaseBytes),stats.conversationsCount+" chats · "+stats.messagesCount+" messages");
            row("Generated files",size(stats.generatedFilesBytes),stats.generatedFilesCount+" files");
            row("Uploaded attachments",size(stats.uploadedBlobsBytes),stats.uploadedBlobsCount+" files");
            row("Trash",size(stats.trashFilesBytes || 0),(stats.trashFilesCount || 0)+" recoverable files; counts toward storage");
            row("Draft version history",size(stats.draftVersionsBytes || 0),(stats.draftVersionsCount || 0)+" saved revisions; counts toward storage");
            row("Private draft notes",size(stats.draftNotesBytes || 0),(stats.draftNotesCount || 0)+" notes; counts toward storage");
            row("Space",link("Manage files",()=>window.openSpaceView("All")));
        } else if (cat === "archived") {
            const {conversations} = await request("/api/conversations");
            const archived = conversations.filter(c=>c.archived);
            if (!archived.length) page.append("No archived chats.");
            for (const c of archived) row(c.title,link("Restore",async()=>{
                await prefPost("/api/conversations",{action:"archive",id:c.id,archived:false});
                await loadConversations();void renderFullSettings(cat);
            }));
        } else if (cat === "privacy") {
            group("Your information");
            row("Export conversations",link("Review export",exportConversations),"Download selected chat text as an offline reader or JSON file.");
            row("Saved memories",link("Manage",manage));
            group("Reset");
            row("Delete assistant data",link("Delete",()=>openAssistantEditor("delete")),"Review the confirmation before deleting.");
        } else if (cat === "plugins") {
            group("Directory");
            row("Plugins and skills",link("Manage",()=>openPluginsView()),"Review workspace tools, their access, and the connector directory.");
            const browse = referenceCatalogLink();
            if (browse) row("Plugin directory",browse,"Listings do not connect accounts.");
            group("Available workspace tools");
            page.append(prefNode("p","Availability below describes this installation, not a connected external account.","settings-group-description"));
            for (const p of (await request("/api/settings")).plugins) {
                const title=p.id==="browser"?"TOD browser":p.name;
                const description=p.id==="browser"?"Open public web search in the assistant browser. Hosted mode does not sign into websites or control your computer.":p.id==="slack"?"Send TOD summaries or alerts through a configured Slack channel.":p.description;
                const status=prefNode("span",p.connected?"Available":"Not configured","settings-tool-status");
                status.dataset.available=String(Boolean(p.connected));
                row(title,status,description);
            }
        } else if (cat === "security" || cat === "account") {
            group(cat==="security"?"Sign-in identity":"Account details");
            row("Name",prefUser());
            if (window.account) { if (window.account.signInMethod==="phone") row("Sign-in method","Phone"); else row("Email",window.account.email); }
            if(cat==="account") {
                row("Plan",window.account?"Personal":"Local","No subscription managed by this app.");
                row("Profile",link("Open",()=>renderFullSettings("profile")));
                row("Usage",link("Open",()=>renderFullSettings("storage")));
                row("Security and login",link("Open",()=>renderFullSettings("security")));
            }
            if (window.account && cat==="security") {
                group("Password");
                if (window.account.passwordManagement === "local") row("Password",link("Change password",()=>{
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
                else row("Password management","Original sign-in method", window.account.signInMethod === "phone" ? "Manage phone access through your original sign-in method." : "For email/password, use Forgot password on the ChatTPG sign-in page. For Google or Apple sign-in, manage your password with that provider. ChatTPG does not ask for provider passwords here.");
                group("Sessions");
                row("Other devices",link("Log out other sessions",()=>{
                    const dlg=prefDialog("Log out other sessions?");
                    const status=prefNode("p","Your current session stays signed in.");
                    status.setAttribute("role","status");
                    const cancel=link("Cancel",()=>dlg.close());
                    const confirm=link("Log out other sessions",async()=>{
                        confirm.disabled=cancel.disabled=true;
                        try {await prefPost("/auth/logout-others",{});if(dlg.open)dlg.close();if(!workspaceSessionBlocked)prefDialog("Other sessions signed out");}
                        catch(err){if(dlg.open){status.textContent=err.message;confirm.disabled=cancel.disabled=false;}}
                    });
                    dlg.append(status,cancel,confirm);
                }));
                row("Current session",link("Log out",logoutAccount));
            }
        } else if (cat === "coding") {
            group("Supported workspace");
            row("Coding workspace",link("Open",()=>document.querySelector("#more-coding-btn").click()));
        } else if (cat === "browser") {
            group("Assistant browser");
            row("Assistant browser",link("Open",async()=>{closeSpaceView();await switchThread("dot");document.querySelector("#browser-entry").click()}),"Search public sources in the bounded assistant browser. This does not grant access to your device or private web accounts.");
        } else {
            group("Help resources");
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
// A fixed registry for account-return intent and capability presentation. No arbitrary
// URL, publisher name match, token, or command may be supplied by a guest route.
const connectorDetails = Object.freeze({
    "google-drive": Object.freeze({name:"Google Drive", detail:"Choose one supported file for private Space after Google authorization. The local connector can list file names.", privacy:"Only an explicitly chosen file is imported. No automatic model access."}),
    "gmail": Object.freeze({name:"Gmail", detail:"The local connector can list mailbox labels. It does not read your messages or send emails.", privacy:"Gmail message access requires a separately authorized and reviewed integration."}),
    "google-calendar": Object.freeze({name:"Google Calendar", detail:"The local connector can list calendar names. It does not create, modify or delete events.", privacy:"Only calendar names are read by the configured local connector."}),
    "outlook": Object.freeze({name:"Outlook Email", detail:"The local connector can list recent subject lines. It does not open message bodies or send email.", privacy:"No mailbox access until the provider has authorized a connection."}),
    "github": Object.freeze({name:"GitHub", detail:"The local connector can list repositories using metadata permission. It does not clone, upload or edit repositories.", privacy:"Only authorized repository metadata is read."})
});
const connectorIntentKey = "oxygen:connector-intent:v1";
window.consumeConnectorIntent = async () => {
    if (!window.account?.sessionContext || workspaceSessionBlocked) return;
    let intent;
    try {
        const raw=sessionStorage.getItem(connectorIntentKey);
        sessionStorage.removeItem(connectorIntentKey);
        if (!raw || raw.length>256) return;
        intent=JSON.parse(raw);
    } catch {return;}
    const now=Date.now();
    if (!intent || Object.keys(intent).sort().join(",")!=="expiresAt,provider" || typeof intent.provider!=="string" ||
        !Object.hasOwn(connectorDetails,intent.provider) || !Number.isSafeInteger(intent.expiresAt) ||
        intent.expiresAt<=now || intent.expiresAt>now+30*60*1000) return;
    try {
        // Authenticated workspace request revalidates the account context before revealing a detail.
        await request("/api/session");
        if(workspaceSessionBlocked)return;
        await openPluginsView();
        if(!workspaceSessionBlocked && !pluginsViewEl.hidden) await openConnector(connectorDetails[intent.provider].name);
    } catch {}
};
// The local connector identities and the reference snapshot identities are
// intentionally separate. The latter is an explicit reviewed crosswalk, not a
// normalized-name join; a similarly named app never inherits publisher art.
const directoryGroups = {
    "Popular":[
        ["Google Drive","Choose a file for private Space","google-drive","productivity","plugin_connector_1p_ab21a553bfbc81919ea8fd1858e3ffa7"],
        ["Gmail","Read mailbox labels","gmail","communication"],
        ["Google Calendar","View calendars","google-calendar","productivity"],
        ["Outlook Email","Read recent subject lines","outlook","communication","plugin_connector_1p_6bcb5879c73c819196abc70016166099"],
        ["GitHub","List repositories","github","developer-tools","plugin_connector_1p_1a69035c238881919c4190932b2df699"],
        ["Health","Explore your health data","health","healthcare","plugin_connector_1p_e569f8b8dfd08191903c9bd2cd7da9ac"]],
    "New & Noteworthy":[
        ["Shop","Shop millions of stores","shop","business-and-operations","plugin_asdk_app_6982cfb482bc81918416ec35e7cc90e5"],
        ["Booking.com","Find stays","booking","travel","plugin_asdk_app_69272cb413a081919685ec3c88d1744e"],
        ["iCloud Mail","Read and manage iCloud email","icloud-mail","communication","plugin_connector_6a99cb6846448190875813bf1e8e5504"],
        ["iCloud Calendar","Manage iCloud events","icloud-calendar","productivity","plugin_connector_6a99cb684648819088fe4d6a0e373614"],
        ["ElevenLabs","Voice agents and media","elevenlabs","creativity","plugin_asdk_app_6a8d784b60cc81919aeafbfaeda5fbcf"],
        ["Tripsy","Plan and organize your trips","tripsy","travel","plugin_asdk_app_6a03b72913d88191b464189e99b02d38"]],
    "Entertainment":[
        ["Daily Tarot","Draw cards and reflect","daily-tarot","creativity","plugin_asdk_app_6943a2c078b0819188de39e4fe168d9b"],
        ["Flaim Fantasy","Your fantasy sports leagues","flaim-fantasy","creativity","plugin_asdk_app_69a8f78087e081919e52cacacf00ff36"],
        ["Apple Music","Build playlists and find music","apple-music","creativity","plugin_asdk_app_6938a94a61d881918ef32cb999ff937c"],
        ["Steer Astro","Your personal astrologer","steer-astro","creativity","plugin_asdk_app_69655fed917081918a100b069ceb963f"],
        ["FantasyBot Sports","Waivers and trades","fantasybot-sports","creativity","plugin_asdk_app_69d319ffb64c8191a1c1abcd30fae202"],
        ["Destiny AI Astrology","Birth charts and horoscopes","destiny-ai","creativity","plugin_asdk_app_6a53190aea1481919a9070ad976cc283"]],
    "Education":[
        ["Consensus","Search peer-reviewed research","consensus","education-and-research","plugin_asdk_app_6943e6f4a928819195962de16fb9ffe4"],
        ["Zotero","Find papers and add citations","zotero","education-and-research","Plugin_a572ec6bf27481919ce6fa6e5651eb7b"],
        ["SciSpace","Find and cite research papers","scispace","education-and-research","plugin_asdk_app_69439d715a7c8191aed9e2f6649e105f"],
        ["Scite","Search scientific literature","scite","scientific-research","plugin_asdk_app_6952b3a3f1e881918951582d59483c78"],
        ["Sider Scholar","Search papers and research","sider-scholar","education-and-research","plugin_asdk_app_6948b485f5bc8191adb4df13f369cec7"],
        ["Wolfram","Add computation and knowledge","wolfram","scientific-research","plugin_asdk_app_69fe0bf66c8481919c513d799406436e"]],
    "Security":[
        ["Codex Security","Security scanning for your codebase","codex-security","security","Plugin_1e648473be9c8191a91ac3947151af55"],
        ["Malwarebytes","Verify links, domains and phones","malwarebytes","security","plugin_asdk_app_6943d1778c8c81918f4c9ddf4849ca41"],
        ["Daybreak","Find and fix vulnerabilities","daybreak","security","plugin_connector_1p_6317a32dbf5c81919acd66de6722daf5"],
        ["PrivacyHawk","Protect your personal data","privacyhawk","security","plugin_asdk_app_69ac8cc11bf48191816e305e37953f06"],
        ["AJAXX Data Scrubber","Remove exposed personal data","ajaxx","security","plugin_asdk_app_698d2bdf0eb08191890a55606150ecc2"],
        ["Bitdefender","Digital security tools","bitdefender","security","plugin_asdk_app_6a9fda75d4188191a6e27100ffefd446"]],
    "Other":[
        ["LinkedIn","Find the right professional","linkedin","communication"],
        ["Kleinanzeigen","Echte Deals. Echte Menschen.","kleinanzeigen","business-and-operations"],
        ["Etsy","Shop home, style and more","etsy","business-and-operations"],
        ["Homey","A better smart home","homey","productivity"],
        ["Ask Tarot Cards","Tarot card readings","ask-tarot","creativity"],
        ["Astrologic","Birth charts and horoscopes","astrologic","creativity"]],
};
const workspaceReferenceCategories = new Set(["featured","new-and-noteworthy","small-business","real-estate","productivity","creativity","developer-tools","sales-curated","marketing","legal","accounting","business-and-operations","data-and-analytics","communication","education-and-research","scientific-research","security","finance","healthcare","travel","other"]);
const workspaceToolCategories = Object.freeze({web_search:"education-and-research",browser:"developer-tools",slack:"communication",scheduler:"productivity",voice_tts:"communication"});
const workspacePublisherSites = new Set(["https://www.mongodb.com/atlas","https://www.framer.com/","https://www.pinecone.io/","https://clickup.com/","https://trello.com/","https://www.airtable.com/"]);
let referencePage = 1, workspaceReference = null, referenceLoading = null, referenceFailed = false;
function loadWorkspaceReference() {
    if (workspaceReference) return Promise.resolve();
    if (referenceLoading) return referenceLoading;
    referenceLoading = (async()=>{
        // The two checked-in data scripts are served on immutable, same-origin
        // routes; no provider URL is fetched and no credential is transmitted.
        await Promise.all(["catalog","marks"].map(name=>new Promise((resolve,reject)=>{
            const script = document.createElement("script");
            script.src = "/plugin-reference/"+name+".js";
            script.onload=resolve; script.onerror=reject;
            document.head.append(script);
        })));
        if (typeof referenceManifest === "undefined" || typeof oxygenPluginLogos === "undefined") throw Error("Directory unavailable");
        const records = new Map(referenceManifest.records.map(item=>[item.id,item]));
        const categories = new Map();
        const sorted = [...referenceManifest.categories.filter(c=>!["featured","new-and-noteworthy","other"].includes(c.slug)),
            ...referenceManifest.categories.filter(c=>["featured","new-and-noteworthy","other"].includes(c.slug))];
        for (const c of sorted) for (const id of c.order) if (!categories.has(id)) categories.set(id,c.slug);
        for (const rows of Object.values(directoryGroups)) for (const row of rows)
            if (row[4] && records.has(row[4])) categories.set(row[4],row[3]);
        categories.set("plugin_asdk_app_69c18c28f1188191bf5b8445c4ab0a2e","productivity"); // Notion
        workspaceReference = {records,categories,manifest:referenceManifest,marks:oxygenPluginLogos};
        directoryCount.textContent=records.size.toLocaleString("en")+" recorded listings";
        for (const c of referenceManifest.categories) referenceCategory.add(new Option(c.name,c.slug));
    })().catch(()=>{referenceFailed=true;});
    return referenceLoading;
}
function workspaceReferenceAsset(id) {
    return workspaceReference?.marks.get(id);
}
function workspacePublisherSite(id) {
    const url=workspaceReferenceAsset(id)?.publisherSite;
    return workspacePublisherSites.has(url) ? url : null;
}
function workspaceReferenceName(item) {
    const asset=workspaceReferenceAsset(item.id);
    return asset?.listingLabel || item.name+(asset?.trademarkSuffix || "");
}
function workspacePluginMark(id, category, publisherAllowed=false) {
    const icon=prefNode("b",null,"directory-art");
    icon.setAttribute("aria-hidden","true");
    icon.dataset.referenceId=id || "";
    const art=prefNode("img");art.alt="";art.decoding="async";
    const fallback=()=> {
        icon.dataset.mark="original-category";
        art.src="/plugin-category/"+(workspaceReferenceCategories.has(category)?category:"other")+".png";
    };
    const asset=workspaceReferenceAsset(id);
    if (asset && (!asset.publisherSite || publisherAllowed) && /^\.\/assets\/(?:plugin-logos\/)?[a-z0-9-]+\.(?:png|svg)$/.test(asset.path)) {
        icon.dataset.mark="publisher";
        art.addEventListener("error",fallback,{once:true});
        art.src="/plugin-reference/"+asset.path.slice(2);
    } else fallback();
    icon.append(art);
    return icon;
}
function workspaceReferencePublisherLink(item,mark) {
    const a=prefNode("a",null,"directory-publisher-link");
    a.href=workspacePublisherSite(item.id);a.target="_blank";a.rel="noopener noreferrer";a.referrerPolicy="no-referrer";
    a.setAttribute("aria-label","Visit the publisher website for "+workspaceReferenceName(item)+" (new tab)");
    a.append(mark);
    return a;
}
function workspaceReferenceNotice(asset) {
    if (!asset?.attribution) return "";
    return asset.attribution === true ?
        "Vercel, the Vercel design, Next.js and related marks, designs and logos are trademarks or registered trademarks of Vercel, Inc. or its affiliates in the US and other countries." : asset.attribution;
}
// The recorded directory is informational. Only a reviewed exact-ID
// crosswalk may link to a separately enabled workspace connector.
function workspaceReferenceConnector(item) {
    const row=Object.values(directoryGroups).flat().find(row=>row[4]===item.id && Object.hasOwn(connectorSpecs,row[0]));
    if(!row)return null;
    const name=row[0];
    const hosted=name==="Google Drive" && hostedDriveConfigured();
    const local=manualConnectorsAllowed();
    return {name,hosted,local,canOpen:hosted||local};
}
function showWorkspaceReferenceDetail(item) {
    const dlg=prefDialog(workspaceReferenceName(item));
    const asset=workspaceReferenceAsset(item.id);
    const mark=workspacePluginMark(item.id,workspaceReference.categories.get(item.id),true);
    const site=workspacePublisherSite(item.id);
    const heading=prefNode("div",null,"directory-detail-art");
    heading.append(site?workspaceReferencePublisherLink(item,mark):mark);
    if (site) heading.append(prefNode("span","Publisher website ↗"));
    const connector=workspaceReferenceConnector(item);
    dlg.append(heading,prefNode("p",connector?.canOpen?
        "Independent reference listing. This listing does not connect your account.":
        "Service unavailable. Independent listing, not a ChatTPG integration."));
    if (site) {
        dlg.append(prefNode("p","Visit the publisher website. No account can be connected here."));
    } else {
        if (!asset) dlg.append(prefNode("p","ChatTPG category illustration."));
        if (item.referenceSummary) dlg.append(prefNode("p",item.referenceSummary));
        if(item.referenceDesktopOnly) dlg.append(prefNode("p","The saved reference marked this listing desktop only."));
    }
    if(connector){
        if(connector.hosted){
            dlg.append(prefNode("p","ChatTPG has a separate hosted Google Drive connector. Check its availability and connection status for your current login before proceeding."));
        }else if(connector.local){
            dlg.append(prefNode("p","ChatTPG has a separate local-only connector for this service in this installation. This listing does not grant access."));
        }else if(connector.name==="Google Drive"){
            dlg.append(prefNode("p","The hosted Google Drive connector is not enabled for this login. A separate local installation can list file names."));
        }else{
            dlg.append(prefNode("p","ChatTPG's separate connector for this service is available only in a local installation."));
        }
        if(connector.canOpen)dlg.append(prefButton("View ChatTPG connector",()=>{dlg.close();openConnector(connector.name);}));
    }
    const notice=workspaceReferenceNotice(asset);
    if(notice) dlg.append(prefNode("p",notice,"profile-meta"));
    dlg.append(prefNode("p","Directory information only.","profile-meta"));
}
const manualConnectorsAllowed = () => !!document.querySelector('#settings-form[data-local-personal-keys="true"]');
// Connection readiness is not the same as an active authenticated connection.
// Keep only the current document's owner-scoped boolean and byte cap, never a token.
let hostedDriveState = null, hostedDrivePending = null, hostedDriveRevision = 0;
const hostedDriveConfigured = () => !manualConnectorsAllowed() && window.account?.driveOAuth === true;
const driveLimitLabel = bytes => bytes/1024/1024 + " MiB";
function refreshHostedDriveState({afterMutation=false}={}) {
    // Catalog and detail can start in either order when Apps reopens. Share
    // just the in-flight GET, never a completed result, between current readers.
    if(afterMutation){++hostedDriveRevision;hostedDrivePending=null;}
    if(workspaceSessionBlocked || !hostedDriveConfigured() || !workspaceSessionContext) {
        ++hostedDriveRevision;hostedDriveState=hostedDrivePending=null;
        return Promise.resolve(null);
    }
    if(hostedDrivePending)return hostedDrivePending;
    const revision=hostedDriveRevision;
    hostedDriveState=null;
    hostedDrivePending=(async()=>{
        try {
            const response=await workspaceFetch("/provider-auth/drive/state",{
                mode:"same-origin",credentials:"same-origin",redirect:"error",cache:"no-store"
            });
            if(!response.ok)return null;
            const state=await response.json();
            if(typeof state.connected!=="boolean"||!Number.isSafeInteger(state.maxBytes)||state.maxBytes<1||state.maxBytes>20*1024*1024)return null;
            if(revision!==hostedDriveRevision||workspaceSessionBlocked||!hostedDriveConfigured())return null;
            hostedDriveState={connected:state.connected,maxBytes:state.maxBytes};
            return hostedDriveState;
        } catch {return null;}
        finally {if(revision===hostedDriveRevision)hostedDrivePending=null;}
    })();
    return hostedDrivePending;
}
async function openConnector(name) {
    const dlg = prefDialog(name);
    const spec = connectorSpecs[name];
    const detail=Object.values(connectorDetails).find(item=>item.name===name);
    if(detail) {
        const about=prefNode("section",null,"connector-detail");
        about.append(prefNode("h3","About"),prefNode("p",detail.detail),
                     prefNode("h3","Data access"),prefNode("p",detail.privacy));
        dlg.append(about);
    }
    if (!spec) {
        dlg.append("Service unavailable. This service needs a connector and provider authorization before it can access your data.");
        return;
    }
    if (name==="Google Drive" && hostedDriveConfigured()) {
        const status=prefNode("p"),actions=prefNode("div",null,"hosted-drive-actions");
        status.setAttribute("role","status");dlg.append(status,actions);
        async function checkStatus(afterMutation=false) {
            status.textContent="Checking this login’s Google Drive connection…";
            actions.replaceChildren();
            const state=await refreshHostedDriveState({afterMutation});
            if(workspaceSessionBlocked)return;
            if(!pluginsViewEl.hidden)renderPluginsDirectory();
            if(!dlg.open)return;
            if(!state){
                status.textContent="Connection status could not be verified. No file or account access was granted.";
                actions.append(prefButton("Retry status",()=>void checkStatus()));
                return;
            }
            status.textContent=state.connected?"Connected for this login. Choose a file or disconnect.":"Not connected. Google handles authorization; choose and confirm one file privately.";
            actions.append(prefNode("p","Current upload limit: "+driveLimitLabel(state.maxBytes)+" per file."),
                prefNode("p","Your existing workspace storage quota also applies. Google Docs, Sheets and Slides are exported to Office formats."));
            if(state.connected){
                const choose=prefButton("Choose a file",()=>location.assign("/provider-auth/drive/picker"));
                const disconnect=prefButton("Disconnect",async()=>{
                    choose.disabled=true;disconnect.disabled=true;
                    try{
                        const response=await workspaceFetch("/provider-auth/drive/disconnect",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
                        if(!response.ok || (await response.json()).disconnected!==true)throw Error();
                        await checkStatus(true);
                    }catch{
                        if(workspaceSessionBlocked)return;
                        hostedDriveState=null;
                        if(!pluginsViewEl.hidden)renderPluginsDirectory();
                        status.textContent="Disconnect could not be confirmed. Check the current connection before trying again.";
                        actions.replaceChildren(prefButton("Retry status",()=>void checkStatus(true)));
                    }
                });
                actions.append(choose,disconnect);
            }else{
                const connect=prefButton("Connect with Google",async()=>{
                    connect.disabled=true;
                    try {
                        const response=await workspaceFetch("/provider-auth/drive/start",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
                        if(!response.ok)throw Error();
                        const {url}=await response.json();
                        if(new URL(url).origin!=="https://accounts.google.com")throw Error();
                        if(dlg.open&&!workspaceSessionBlocked)location.assign(url);
                    } catch {status.textContent="Connection could not start. Check the current connection before trying again.";
                        actions.replaceChildren(prefButton("Retry status",()=>void checkStatus(true)));}
                });
                actions.append(connect);
            }
        }
        await checkStatus();
        return;
    }
    if (!manualConnectorsAllowed()) {
        dlg.append(prefNode("h3","Connection"),prefNode("p","Not connected. Service unavailable: hosted authorization for this service has not been configured. A separate provider connection and permissions review are required. Local read-only connectors are available in a local installation. Never paste provider tokens here."));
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
    if (manualConnectorsAllowed()) {
        for (const name of Object.keys(connectorSpecs)) menu.append(prefButton(name,()=>{menu.close();openConnector(name)}));
    } else menu.append(prefNode("p","Manual connections are not available on this site."));
};
pluginHeading.querySelector(".space-header-actions").prepend(pluginsSearchEl);
const pluginFilter = prefNode("select");
pluginFilter.setAttribute("aria-label","Filter directory");
pluginFilter.add(new Option("All","all"));
pluginFilter.add(new Option("Available","available"));
pluginFilter.add(new Option("Connected","connected"));
pluginFilter.add(new Option("Installed skills","installed"));
pluginFilter.add(new Option("Directory","reference"));
const directoryCount=prefNode("span",null,"directory-record-count");
directoryCount.setAttribute("aria-live","polite");
const referenceCategory=prefNode("select");
referenceCategory.setAttribute("aria-label","Directory category");
referenceCategory.add(new Option("All categories","all"));
referenceCategory.hidden=true;
referenceCategory.onchange=()=>{referencePage=1;renderPluginsDirectory();};
pluginFilter.onchange = ()=>{referencePage=1;renderPluginsDirectory();};
pluginTools.append(prefButton("Manage",()=>showPreferences("plugins")),pluginFilter,referenceCategory,directoryCount);
pluginHeading.after(prefNode("p","Directory listings describe external services. Only enabled workspace features and explicitly authorized connections can access data.","directory-disclaimer"));
const catalogNav = referenceCatalogLink();
if (catalogNav) {
    const explanation = prefNode("p","Browse listings without connecting accounts.","directory-disclaimer");
    const region = prefNode("div",null,"reference-catalog-entry");
    region.append(catalogNav,explanation);
    pluginTools.after(region);
}
function renderPluginsDirectory() {
    if (workspaceSessionBlocked) return;
    const skills = activePluginTab==="skills";
    const normalize=value=>value.normalize("NFKC").toLocaleLowerCase("en").trim().replace(/\s+/g," ");
    const q = normalize(pluginsSearchEl.value);
    pluginsSearchEl.placeholder = skills?"Search skills":"Search plugins";
    pluginsSearchEl.setAttribute("aria-label",pluginsSearchEl.placeholder);
    const installedFilter=pluginFilter.querySelector('option[value="installed"]');
    const recordedFilter=pluginFilter.querySelector('option[value="reference"]');
    installedFilter.hidden=!skills; installedFilter.disabled=!skills;
    recordedFilter.hidden=skills; recordedFilter.disabled=skills;
    if ((!skills && pluginFilter.value==="installed") || (skills && pluginFilter.value==="reference")) pluginFilter.value="all";
    const referenceOnly=!skills && pluginFilter.value==="reference";
    directoryCount.hidden=skills;
    referenceCategory.hidden=skills || !["all","reference"].includes(pluginFilter.value);
    pluginsDirGridEl.replaceChildren();
    const shownReferenceIds=new Set();
    function group(title,entries) {
        const visible = entries.filter(item=>normalize(item.name+" "+item.description).includes(q) &&
            (skills || referenceCategory.hidden || referenceCategory.value==="all" || item.category===referenceCategory.value || workspaceReference?.manifest.categories.find(c=>c.slug===referenceCategory.value)?.order.includes(item.referenceId)) &&
            (pluginFilter.value==="all" || (pluginFilter.value==="installed"?skills && title==="Installed":pluginFilter.value==="connected"?item.connected && (skills || item.manualConnector===true):item.available)));
        if (!visible.length) return;
        const section = prefNode("li");
        section.append(prefNode("h3",title+"  ›"));
        for (const item of visible) {
            if(item.referenceId) shownReferenceIds.add(item.referenceId);
            const button = prefButton("",item.open,"directory-entry");
            button.dataset.pluginId=item.id || "";
            if(item.referenceId) button.dataset.referenceId=item.referenceId;
            const label = prefNode("span",item.name);
            label.append(prefNode("small",item.description));
            if(item.status) label.append(prefNode("small",item.status));
            const icon=workspacePluginMark(item.referenceId,item.category || "productivity");
            button.append(icon,label,prefNode("span",item.connected?"✓":item.available?"+":"ⓘ"));
            button.title = item.status || (item.connected?"Enabled":item.available?"Configure":"Unavailable");
            section.append(button);
        }
        pluginsDirGridEl.append(section);
    }
    if (skills) {
        const build = skill=>({...skill,description:skill.instructions,connected:!!skill.enabled,available:true,open:()=>configureSkill(skill)});
        group("Installed",window.prefs.skills.map(build));
        group("Suggested",skillDefaults.filter(s=>!window.prefs.skills.some(i=>i.name===s.name)).map(build));
    } else if (!referenceOnly) {
        for (const [title,rows] of Object.entries(directoryGroups)) {
            group(title,rows.map(([name,description,id,category,referenceId])=>{
                const hostedDrive=name==="Google Drive" && hostedDriveConfigured();
                const local=manualConnectorsAllowed() && !!connectorSpecs[name];
                const connected=hostedDrive?hostedDriveState?.connected===true:local && sessionConnectors.has(name);
                const available=hostedDrive?!!hostedDriveState:local;
                const status=hostedDrive?(hostedDrivePending?"Checking connection…":!hostedDriveState?"Connection status unavailable":connected?"Connected for this login":"Connect with Google"):
                    !connectorSpecs[name]?"Service unavailable":!local?"Service unavailable · Local only":connected?"Connected for this tab":"Configure locally";
                return {name,description,id,category,referenceId,manualConnector:true,connected,available,status,open:()=>openConnector(name)};
            }));
            if (title==="New & Noteworthy") group("Workspace",pluginsCatalogData.map(item=>({
                ...item, category:workspaceToolCategories[item.id] || "other",available:!!item.connected, status:item.connected?"Workspace feature":"Not configured", open:()=>{
                    if (item.id==="scheduler") return document.querySelector("#more-tasks-btn").click();
                    if (item.id==="voice_tts") return showPreferences("voice");
                    if (item.id==="browser") return showPreferences("browser");
                    if (item.id==="slack" && item.connected) return slackDialog.showModal();
                    if (window.account) prefDialog(item.name).append(item.connected?item.description:"Server administrator configuration required.");
                    else void openSettingsDialog();
                },
            })));
        }
    }
    if (!skills && (referenceOnly || pluginFilter.value==="all")) {
        const section=prefNode("li",null,"directory-reference-section");
        const top=prefNode("h3","Plugin directory");
        section.append(top);
        if (!workspaceReference) {
            section.append(prefNode("p",referenceFailed?"Recorded listings are temporarily unavailable. Workspace tools are separate.":"Loading recorded listings…","directory-reference-note"));
        } else {
            const {manifest,records,marks,categories}=workspaceReference;
            const showAll=prefButton(referenceOnly?"Back to workspace tools":"Browse all "+records.size.toLocaleString("en")+" recorded listings",()=>{
                pluginFilter.value=referenceOnly?"all":"reference"; referencePage=1; renderPluginsDirectory();
                pluginFilter.focus();
            },"directory-reference-toggle");
            section.append(showAll,prefNode("p","Directory listings do not connect your accounts.","directory-reference-note"));
            let ordered;
            const cat=manifest.categories.find(c=>c.slug===referenceCategory.value);
            if(cat)ordered=cat.order.map(id=>records.get(id)).filter(Boolean);
            else if(referenceOnly || q)ordered=manifest.records;
            else {
                // Prioritize reviewed marks (including their precise ID mapping)
                // but expose the entire recorded directory in the default view.
                const reviewed=new Set(marks.keys());
                ordered=[...reviewed].map(id=>records.get(id)).filter(Boolean)
                    .concat(manifest.records.filter(item=>!reviewed.has(item.id)));
            }
            if(q) {
                const exact=[],partial=[],terms=q.split(" ");
                const snapshot=(referenceCategory.value==="all") && Object.hasOwn(manifest.exactQueries,q)?manifest.exactQueries[q]:null;
                if(snapshot) ordered=snapshot.map(id=>records.get(id)).filter(Boolean);
                else {
                    for(const item of ordered) {
                        const name=normalize(item.name);
                        if(name===q) exact.push(item);
                        else if(terms.every(term=>name.includes(term))) partial.push(item);
                    }
                    ordered=exact.concat(partial);
                }
            }
            if(!referenceOnly) ordered=ordered.filter(item=>!shownReferenceIds.has(item.id));
            const size=24,last=Math.max(1,Math.ceil(ordered.length/size));
            referencePage=Math.max(1,Math.min(last,referencePage));
            const offset=(referencePage-1)*size, visible=ordered.slice(offset,offset+size);
            const count=prefNode("p",ordered.length?"Showing "+(offset+1)+"–"+(offset+visible.length)+" of "+ordered.length+" recorded listings."+(referenceOnly?"":" Previously shown matching directory IDs are not repeated."):"No matching recorded listings.","directory-reference-note");
            count.setAttribute("role","status");section.append(count);
            const notices=new Set();
            for(const item of visible) {
                const wrapper=prefNode("div",null,"directory-reference-row");
                wrapper.dataset.referenceId=item.id;
                const asset=marks.get(item.id);
                const label=prefNode("span",workspaceReferenceName(item));
                label.append(prefNode("small",workspaceReferenceConnector(item)?.canOpen?
                    "Reference listing · Separate connector":"Service unavailable · Reference listing"));
                const button=prefButton("",()=>showWorkspaceReferenceDetail(item),"directory-reference-button");
                button.setAttribute("aria-label","About reference plugin "+item.name);
                const icon=workspacePluginMark(item.id,categories.get(item.id),true);
                if(workspacePublisherSite(item.id)) {
                    wrapper.classList.add("publisher-linked");
                    wrapper.append(workspaceReferencePublisherLink(item,icon));
                } else button.append(icon);
                button.append(label,prefNode("span","›"));wrapper.append(button);section.append(wrapper);
                const notice=workspaceReferenceNotice(asset); if(notice) notices.add(notice);
            }
            if(last>1) {
                const pager=prefNode("div",null,"directory-reference-pager");
                const move=delta=>{
                    referencePage+=delta;renderPluginsDirectory();
                    const controls=[...pluginsDirGridEl.querySelectorAll(".directory-reference-pager button")];
                    (controls[delta<0?0:1]?.disabled?controls.find(button=>!button.disabled):controls[delta<0?0:1])?.focus({preventScroll:true});
                };
                const prev=prefButton("Previous page",()=>move(-1));
                const next=prefButton("Next page",()=>move(1));
                prev.disabled=referencePage===1; next.disabled=referencePage===last;
                pager.append(prev,prefNode("span","Page "+referencePage+" of "+last),next); section.append(pager);
            }
            for(const notice of notices) section.append(prefNode("p",notice,"directory-reference-note profile-meta"));
        }
        pluginsDirGridEl.append(section);
    }
    if (!pluginsDirGridEl.childElementCount) pluginsDirGridEl.append(prefNode("li","No matching results."));
}

// Profile panel actions share the same backend and dialogs as the main workspace.
const profileFileSearch = prefNode("input");
profileFileSearch.placeholder="Search files";
profileFileSearch.setAttribute("aria-label","Search files");
profileFileSearch.type="search";
const profileUpload = prefButton("Upload",()=>window.uploadSpaceFile());
profileFilesEmptyEl.before(profileFileSearch,profileUpload);
function filterProfileFiles() {
    const q = profileFileSearch.value.toLowerCase();
    for (const li of profileFilesListEl.children) li.hidden = !li.textContent.toLowerCase().includes(q);
}
profileFileSearch.oninput = filterProfileFiles;
let profileFilesRequest = 0;
async function refreshProfileFiles() {
    const serial=++profileFilesRequest;
    profileFilesEmptyEl.hidden=false;
    profileFilesEmptyEl.textContent="Loading files…";
    profileFilesListEl.replaceChildren();
    try {
        const {files} = await request("/api/space/files");
        if(serial!==profileFilesRequest) return;
        profileFilesEmptyEl.hidden = !!files.length;
        profileFilesEmptyEl.textContent="No files yet";
        profileFilesListEl.replaceChildren(...files.map(f=>{
            const li = prefNode("li");
            li.append(prefButton(f.name,()=>window.previewSpaceFile(f)));
            return li;
        }));
        filterProfileFiles();
    } catch (error) {
        if(serial!==profileFilesRequest)return;
        profileFilesEmptyEl.textContent=error.message;
        profileFilesListEl.replaceChildren();
    }
}
window.addEventListener("spacechange",()=>{if (!document.querySelector("#profile-tab-files").hidden)void refreshProfileFiles()});
const customization = document.querySelector("#profile-tab-customize");
function profileGroup(title, ...items) {
    const group = prefNode("section", null, "profile-option-group");
    group.append(prefNode("h3", title), ...items);
    return group;
}
function profileIcon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "ui-icon");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", "#icon-" + name);
    svg.append(use);
    return svg;
}
function profileOption(button, icon, label, detail) {
    button.classList.add("profile-option-row");
    const title = prefNode("span", label, "profile-option-label");
    const hint = prefNode("small", detail, "profile-option-value");
    button.replaceChildren(profileIcon(icon), title, hint);
    button.setAttribute("aria-label", label);
    return button;
}
function openProfileDevices() {
    const dlg = prefDialog("Devices");
    dlg.classList.add("profile-device-dialog");
    dlg.append(prefNode("p", "This web browser", "profile-device-heading"),
        prefNode("p", "Browser permissions apply to this ChatTPG session. No linked native device is registered.", "profile-meta"));
    const list = prefNode("dl", null, "profile-device-status");
    function row(label, value) {
        const name = prefNode("dt", label), status = prefNode("dd", value);
        list.append(name,status);
        return status;
    }
    const micPermission = row("Microphone", navigator.mediaDevices?.getUserMedia ? "Checking permission…" : "Unavailable");
    const cameraPermission = row("Camera", navigator.mediaDevices?.getUserMedia ? "Checking permission…" : "Unavailable");
    row("Screen sharing", navigator.mediaDevices?.getDisplayMedia ? "Browser picker available" : "Unavailable");
    row("Secure browser context", window.isSecureContext ? "Yes" : "No");
    async function permission(name, status) {
        if (!navigator.mediaDevices?.getUserMedia) return;
        if (!navigator.permissions?.query) {status.textContent="Check browser settings";return;}
        try {
            const result = await navigator.permissions.query({name});
            status.textContent = ({granted:"Allowed",denied:"Blocked",prompt:"Ask before use"})[result.state] || "Check browser settings";
        } catch {status.textContent="Check browser settings";}
    }
    void permission("microphone",micPermission);
    void permission("camera",cameraPermission);
    dlg.append(list,prefButton("Voice and microphone settings",()=>{
        dlg.close();
        document.querySelector("#mobile-profile[open]")?.close();
        showPreferences("voice");
    }));
}
const identityOptions = profileGroup("Personalize",
    profileOption(document.querySelector("#prof-edit-avatar"),"settings-person","Character","Avatar and name"),
    profileOption(document.querySelector("#prof-edit-instructions"),"edit","Instructions","Custom instructions"),
    profileOption(prefButton("Devices",openProfileDevices),"site","Devices","This web browser"));
const toolOptions = profileGroup("Tools & connections",
    profileOption(prefButton("Plugins",()=>openPluginsView()),"plugins","Plugins","Review availability"));
// Browser and safety actions belong to the main More menu; workspace-wide
// memory, appearance and voice settings already have their own routed pages.
const browserEntry=document.querySelector("#browser-entry");
customization.replaceChildren(browserEntry, toolOptions,identityOptions);

// The docked profile has its own non-interactive identity while the active
// call avatar and controls remain in the draggable call card.
const dockIdentity = prefNode("div",null,"summary-dock-identity");
const dockAvatar = profileIcon("cloud");
dockAvatar.setAttribute("class","cloud-avatar");
dockAvatar.querySelector("use").setAttribute("data-assistant-avatar","");
const dockName = prefNode("h2","TOD");
dockName.setAttribute("data-assistant-name","");
const dockStatus = prefNode("p","No recent activity","profile-meta");
dockStatus.setAttribute("data-profile-status","");
dockIdentity.append(dockAvatar,dockName,dockStatus);
document.querySelector(".call-docked-profile-body")?.prepend(dockIdentity);
// Summary has one close affordance, not a second copy of the main More menu.
const profileTools = prefNode("div",null,"profile-tools");
profileTools.append(prefButton("×",()=>toggleProfile()));
profileTools.firstChild.setAttribute("aria-label","Close summary");
document.querySelector(".call-panel-content").prepend(profileTools);
const activityToolbar = prefNode("div",null,"profile-activity-toolbar");
const activityOrder = prefNode("select");
activityOrder.setAttribute("aria-label","Activity order");
activityOrder.title="Sort scheduled tasks by status or last run / creation time";
activityOrder.add(new Option("By status","status"));
activityOrder.add(new Option("By recency","recency"));
activityOrder.addEventListener("change",async event=>{
    event.stopPropagation();
    activityOrder.disabled=true;
    try {await savePreferences({activityOrder:activityOrder.value});}
    catch {activityOrder.value=window.prefs.activityOrder;}
    finally {activityOrder.disabled=false;}
});
// Sorting is a real Activity control. Scheduled actions, start screen and
// destructive assistant actions are already available from navigation/Settings.
activityToolbar.append(activityOrder);
const activityRegion=document.querySelector("#profile-tab-activity");
activityRegion.prepend(activityToolbar);
const profileTasks = prefNode("section");
profileTasks.setAttribute("aria-label", "Scheduled tasks");
activityToolbar.after(profileTasks);
profileTasks.after(prefNode("h3","Recent activity"));
let profileTasksRequest = 0;
let profileTaskData=[];
function clearProfileTaskCache() {
    // In-flight old-generation GETs may still resolve after a reset.
    // Invalidate their serials before replacing any cached private task text.
    profileTasksRequest++;
    profileTaskData=[];
    window.clearScheduledTaskCache?.();
    renderProfileTasks();
    document.querySelectorAll("dialog.profile-task-detail[open]").forEach(dialog=>dialog.close());
}
function activityTimestamp(task) {
    return Date.parse(task.lastRunAt||task.createdAt)||0;
}
function renderProfileTasks() {
    const recency=window.prefs.activityOrder==="recency";
    activityOrder.value=recency?"recency":"status";
    const rank = {Active:0, Paused:1, Completed:2, Failed:3};
    const tasks=[...profileTaskData].sort((a,b)=> recency ?
        activityTimestamp(b)-activityTimestamp(a) || b.id-a.id :
        rank[taskStatus(a)]-rank[taskStatus(b)] || Date.parse(a.nextRunAt)-Date.parse(b.nextRunAt) || a.id-b.id);
    profileTasks.replaceChildren();
    if(!tasks.length) {profileTasks.append(prefNode("p","No scheduled tasks yet.","profile-meta")); return;}
    let group="";
    for(const task of tasks) {
        const status=taskStatus(task)==="Active"?"Scheduled":taskStatus(task);
        if(!recency&&status!==group){group=status;profileTasks.append(prefNode("h3",status));}
        profileTasks.append(profileTaskButton(task,recency));
    }
}
function profileTaskButton(task, recency) {
    const action = prefButton(task.title, (event) => {
        // Open a detail above Activity. The mobile profile normally dismisses on tool navigation.
        event.stopPropagation();
        const detail = prefDialog(task.title);
        detail.classList.add("profile-task-detail");
        detail.append(prefNode("p", task.prompt), prefNode("p", task.enabled ?
            "Next run · " + displayTime(task.nextRunAt) : "Not scheduled"));
        if (task.enabled) detail.append(prefButton("Add to calendar", () => window.downloadCalendar(task)));
        detail.append(prefNode("h3", "Recent runs"));
        if (task.runs?.length) {
            const list = prefNode("ol");
            list.setAttribute("aria-label", "Recent runs, newest first");
            for (const run of task.runs) {
                const item = prefNode("li");
                const time = prefNode("time", displayTime(run.time));
                time.dateTime = run.time;
                item.append(prefNode("strong", run.status), " · ", time, prefNode("p", run.detail));
                list.append(item);
            }
            detail.append(list);
        } else {
            detail.append(prefNode("p", "No runs recorded yet."));
        }
        const feedback = prefNode("p");
        feedback.setAttribute("role", "status");
        const edit = prefButton("Edit task", () => {
            detail.close();
            window.editDotTask(task);
        });
        const toggle = prefButton(task.enabled ? "Pause" : "Resume", async () => {
            toggle.disabled = edit.disabled = true;
            try {
                await prefPost("/api/tasks", {action:"toggle", id:task.id, enabled:!task.enabled});
                if (detail.open) detail.close();
                void loadProfileTasks();
            } catch (error) {
                feedback.textContent = error.message;
                toggle.disabled = edit.disabled = false;
            }
        });
        detail.append(edit, toggle, feedback);
    });
    const status=taskStatus(task)==="Active"?"Scheduled":taskStatus(task);
    action.classList.add("profile-task-card");
    const timing=task.enabled ? "Next run · "+displayTime(task.nextRunAt) :
        task.lastRunAt ? "Last run · "+displayTime(task.lastRunAt) : "Not run yet";
    const badge=prefNode("small",status,"profile-task-status");
    badge.dataset.status=taskStatus(task).toLowerCase();
    action.append(badge,prefNode("small",recency&&activityTimestamp(task) ?
        "Updated · "+displayTime(task.lastRunAt||task.createdAt) : timing,"profile-task-timing"));
    action.dataset.taskId=String(task.id);
    return action;
}
async function loadProfileTasks() {
    const serial=++profileTasksRequest;
    try {
        const {tasks}=await request("/api/tasks");
        if(serial!==profileTasksRequest)return;
        profileTaskData=tasks;
        renderProfileTasks();
    } catch(err) {if(serial===profileTasksRequest)profileTasks.textContent=err.message;}
}
window.addEventListener("prefchange",renderProfileTasks);
for (const el of document.querySelectorAll("#profile-open,#profile-identity,[data-profile-tab=activity]")) el.addEventListener("click",loadProfileTasks);
