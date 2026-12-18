"use strict";

const memoryDialog = document.querySelector("#memory-dialog");
const memoryList = document.querySelector("#memory-list");
const memoryNote = document.querySelector("#memory-note");
const memoryStatus = document.querySelector("#memory-status");
const memorySave = document.querySelector("#memory-save");
const researchDialog = document.querySelector("#research-dialog");
const researchStatus = document.querySelector("#research-status");
const researchToggle = document.querySelector("#research-toggle");
const memorySearch = document.createElement("input");
memorySearch.type = "search";
memorySearch.placeholder = "Search memories";
memorySearch.setAttribute("aria-label", memorySearch.placeholder);
memoryList.before(memorySearch);
function filterMemory() {
    for (const item of memoryList.children) {
        item.hidden = !item.textContent.toLowerCase().includes(memorySearch.value.toLowerCase());
    }
}
memorySearch.addEventListener("input", filterMemory);
let selectedMemory = null;
let writingMemory = false;

function showMemories(memories) {
    memoryList.replaceChildren();
    if (!memories.length) {
        const item = document.createElement("li");
        item.textContent = "No saved notes.";
        memoryList.append(item);
    }
    for (const memory of memories) {
        const item = document.createElement("li");
        const text = document.createElement("p");
        text.textContent = memory.note;
        const edit = document.createElement("button");
        edit.type = "button";
        edit.textContent = "Edit";
        edit.addEventListener("click", () => {
            selectedMemory = memory.id;
            memoryNote.value = memory.note;
            memoryNote.focus();
        });
        const forget = document.createElement("button");
        forget.type = "button";
        forget.textContent = "Forget";
        forget.addEventListener("click", () => {
            void changeMemory({action: "forget", id: memory.id});
        });
        item.append(text, edit, forget);
        memoryList.append(item);
    }
    filterMemory();
}

function clearMemoryEditor() {
    selectedMemory = null;
    memoryNote.value = "";
}

async function changeMemory(body) {
    if (writingMemory) {
        return;
    }
    writingMemory = true;
    memorySave.disabled = true;
    try {
        const data = await request("/api/memory", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(body),
        });
        if (body.action === "save" || selectedMemory === body.id) {
            clearMemoryEditor();
        }
        showMemories(data.memories);
        memoryStatus.textContent = body.action === "save" ? "Memory saved." : "Memory forgotten.";
    } catch (error) {
        memoryStatus.textContent = error.message;
    } finally {
        writingMemory = false;
        memorySave.disabled = false;
    }
}

document.querySelector("#more-memory-btn")?.addEventListener("click", async () => {
    if (typeof closeSidebarPopovers === "function") {
        closeSidebarPopovers();
    }
    if (typeof closeMobileSidebar === "function") {
        closeMobileSidebar();
    }
    memoryList.replaceChildren();
    clearMemoryEditor();
    memoryStatus.textContent = "Loading memory…";
    memorySearch.value = "";
    memoryDialog.showModal();
    try {
        showMemories((await request("/api/memory")).memories);
        memoryStatus.textContent = "";
    } catch (error) {
        memoryStatus.textContent = error.message;
    }
});

document.querySelector("#memory-new").addEventListener("click", () => {
    clearMemoryEditor();
    memoryNote.focus();
});

document.querySelector("#memory-form").addEventListener("submit", (event) => {
    event.preventDefault();
    void changeMemory({action: "save", note: memoryNote.value, id: selectedMemory});
});

function showResearchStatus() {
    researchStatus.textContent = profile?.onlineResearch ? "Online research is on." : "Online research is off.";
    researchToggle.textContent = profile?.onlineResearch ? "Disable online research" : "Enable online research";
}

function openResearchSettings() {
    if (typeof closeSidebarPopovers === "function") {
        closeSidebarPopovers();
    }
    if (typeof closeMobileSidebar === "function") {
        closeMobileSidebar();
    }
    if (window.personalProvider) return window.openProvider();
    showResearchStatus();
    researchDialog.showModal();
}

document.querySelector("#more-research-btn")?.addEventListener("click", openResearchSettings);
document.querySelector("#research-indicator").addEventListener("click", openResearchSettings);
researchToggle.addEventListener("click", async () => {
    researchToggle.disabled = true;
    try {
        const result = await request("/api/profile", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({action: "online-research", enabled: !profile?.onlineResearch}),
        });
        profileRequest++;
        applyProfile(result);
        showResearchStatus();
    } catch (error) {
        researchStatus.textContent = error.message;
    } finally {
        researchToggle.disabled = false;
    }
});
