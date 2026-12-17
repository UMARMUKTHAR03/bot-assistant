// Workspace chrome, saved drafts, and keyboard navigation.
(() => {
    const $ = selector => document.querySelector(selector);
    const make = (tag, text, cls) => {
        const node = document.createElement(tag);
        if (text) node.textContent = text;
        if (cls) node.className = cls;
        return node;
    };
    const button = (label, click, cls) => {
        const node = make("button", label, cls);
        node.type = "button";
        node.addEventListener("click", event => Promise.resolve().then(() => click(event)).catch(err => showTurnStatus(err.message, true)));
        return node;
    };
    const icon = name => {
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.setAttribute("aria-hidden", "true");
        svg.classList.add("ui-icon");
        const use = document.createElementNS(svg.namespaceURI, "use");
        use.setAttribute("href", "#icon-" + name);
        svg.append(use);
        return svg;
    };
    const post = (path, data) => request("/api/" + path, {
        method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(data)
    });
    const key = suffix => "assistant:" + (window.account?.email || "local") + ":" + suffix;
    const read = (suffix, fallback = "") => {
        try {return JSON.parse(localStorage.getItem(key(suffix))) ?? fallback;} catch {return fallback;}
    };
    const save = (suffix, value) => {
        try {
            if (value === "") localStorage.removeItem(key(suffix));
            else localStorage.setItem(key(suffix), JSON.stringify(value));
        } catch {showTurnStatus("Browser storage unavailable. Drafts will not survive a reload.", true);}
    };
    const saveDraft = () => {
        if (activeThreadId !== "__temp__") save("draft:" + activeThreadId, input.value);
    };
    input.addEventListener("input", saveDraft);
    window.changeDraft = thread => {
        input.value = thread === "__temp__" ? "" : read("draft:" + thread);
        resizeComposer();
    };
    window.clearSentDraft = () => {
        if (activeThreadId !== "__temp__") save("draft:" + activeThreadId, "");
    };
    window.saveSidebar = () => save("collapsed", document.body.classList.contains("sidebar-collapsed"));
    window.forgetDraft = id => {
        save("draft:" + id, "");
        save("work", read("work", []).filter(task => task.thread !== id));
    };
    window.migrateDraft = previous => {
        save("draft:" + previous, "");
        saveDraft();
    };
    const setInput = value => {
        input.value = value;
        input.dispatchEvent(new Event("input", {bubbles: true}));
        input.focus();
    };
    const addFiles = files => {
        if (readingFiles) return;
        const next = selectedFiles.concat([...files]);
        try {
            validateFiles(next);
            selectedFiles = next;
            renderAttachments();
            syncSendButton();
            showTurnStatus("");
        } catch (err) {showTurnStatus(err.message, true);}
    };
    input.addEventListener("paste", e => {
        if (e.clipboardData.files.length) {
            e.preventDefault();
            addFiles(e.clipboardData.files);
        }
    });
    chatRootEl.addEventListener("dragover", e => {
        if (e.dataTransfer.types.includes("Files")) {
            e.preventDefault();
            form.classList.add("dragging");
        }
    });
    chatRootEl.addEventListener("dragleave", e => {
        if (!chatRootEl.contains(e.relatedTarget)) form.classList.remove("dragging");
    });
    chatRootEl.addEventListener("drop", e => {
        e.preventDefault();
        form.classList.remove("dragging");
        addFiles(e.dataTransfer.files);
    });

    function modal(title) {
        const dialog = make("dialog", "", "shell-dialog");
        dialog.setAttribute("aria-label", title);
        dialog.append(make("h2", title));
        document.body.append(dialog);
        dialog.addEventListener("close", () => dialog.remove(), {once:true});
        dialog.addEventListener("click", e => {if (e.target === dialog) dialog.close();});
        return dialog;
    }
    function projects() {
        return [...new Set([...read("projects", []), ...threadListData.map(c => c.space)].filter(x => x && x !== "General"))];
    }
    function ask(title, initial, label, project, destructive) {
        return new Promise(resolve => {
            const dialog = modal(title);
            const fields = make("form");
            const field = make("input");
            field.value = initial || "";
            field.setAttribute("aria-label", title);
            field.maxLength = project ? 40 : 120;
            field.required = !project;
            if (project) {
                const options = make("datalist");
                options.id = "project-options";
                options.append(...["General", ...projects()].map(name => new Option(name,name)));
                field.setAttribute("list", options.id);
                fields.append(options);
            }
            fields.append(destructive ? make("p", initial) : field);
            const actions = make("footer");
            const confirm = make("button", label, destructive ? "destructive" : "confirm");
            actions.append(button("Cancel", () => dialog.close()), confirm);
            fields.append(actions);
            fields.onsubmit = e => {
                e.preventDefault();
                if (!destructive && !project && !field.value.trim()) return;
                dialog.close("confirm");
            };
            dialog.append(fields);
            dialog.onclose = () => resolve(dialog.returnValue === "confirm" ? (destructive || field.value.trim()) : null);
            dialog.showModal();
            if (!destructive) field.select();
        });
    }
    window.chatPrompt = ask;
    window.chatConfirm = (title, description) => ask(title, description, "Delete", false, true);

    async function chooseProject() {
        const name = await ask("Choose project", window.draftProject || "", "Choose", true);
        if (name == null) return;
        if (activeThreadId !== "__draft__") await switchThread("__draft__");
        window.draftProject = name === "General" ? "" : name;
        syncShell();
    }
    window.moveDraft = async (id, space) => {
        try {
            await post("conversations", {action:"move", id, space});
            await loadConversations();
        } catch (error) {showTurnStatus(error.message, true);}
    };
    $("#new-project-btn").addEventListener("click", async () => {
        const name = await ask("New project", "", "Create", true);
        if (!name || name === "General") return;
        save("projects", [...new Set([...projects(), name])]);
        await switchThread("__draft__");
        window.draftProject = name;
        $("#project-list").hidden = false;
        syncShell();
    });
    async function editProject(name, remove) {
        const next = remove ? "General" : await ask("Rename project", name, "Save", true);
        if (!next || next === name) return;
        if (remove && !await chatConfirm("Delete project?", "Chats in “" + name + "” will move to General.")) return;
        const names = projects().filter(p => p !== name);
        try {
            for (const c of threadListData.filter(c => c.space === name)) {
                await post("conversations", {action:"move", id:c.id, space:next});
            }
            save("projects", [...new Set([...names, next])].filter(p => p !== "General"));
            if (window.draftProject === name) window.draftProject = next === "General" ? "" : next;
            if (sidebarSearchInput.value === name) sidebarSearchInput.value = "";
        } finally {await loadConversations();}
    }
    window.renderProjects = () => {
        const list = $("#project-list");
        const names = projects();
        list.replaceChildren(...names.map(name => {
            const li = make("li", "", "project-row");
            const open = button(name, async () => {
                sidebarSearchWrap.hidden = false;
                sidebarSearchInput.value = name;
                await switchThread("__draft__");
                window.draftProject = name;
                syncShell();
            }, "sidebar-item");
            open.prepend(icon("space"));
            li.append(open);
            for (const remove of [false, true]) {
                const edit = button("", () => editProject(name, remove), "icon-btn");
                edit.title = (remove ? "Delete " : "Rename ") + name;
                edit.setAttribute("aria-label", edit.title);
                edit.append(icon(remove ? "close" : "edit"));
                li.append(edit);
            }
            return li;
        }));
        if (!names.length) list.append(make("li", "No projects", "sidebar-item"));
    };

    document.body.append(threadContextMenu);
    const link = make("button");
    link.type = "button";
    link.dataset.ctx = "link";
    link.append(icon("copy"), "Copy link");
    link.title = "Private link accessible only to this account";
    $('[data-ctx="share"]').after(link);
    $('[data-ctx="space"] span').textContent = "Move to project";
    threadHeaderTitle.setAttribute("role","button");
    threadHeaderTitle.tabIndex = 0;
    threadHeaderTitle.onclick = e => {
        e.stopPropagation();
        const meta = threadListData.find(c => c.id === activeThreadId);
        if (meta) openThreadContextMenu(meta, threadHeaderTitle);
    };
    threadHeaderTitle.onkeydown = e => {if (["Enter"," "].includes(e.key)) threadHeaderTitle.click();};
    const shareThread = button("", () => openShareDialog(visibleMessages.map(m => (m.role === "user" ? "You" : assistantName) + ": " + m.content).join("\n\n")), "icon-btn");
    shareThread.title = "Share conversation";
    shareThread.setAttribute("aria-label", shareThread.title);
    shareThread.append(icon("share"));
    $(".header-actions").append(shareThread);
    shareThread.hidden = true;

    function searchChats() {
        const dialog = modal("Search");
        const query = make("input");
        query.type = "search";
        query.placeholder = "Search chats and actions";
        query.setAttribute("aria-label", query.placeholder);
        const results = make("div", "", "search-results");
        const tabs = make("footer");
        let category = "All";
        const render = () => {
            const options = [];
            const filter = query.value.trim().toLowerCase();
            const add = (name, type, cb) => {
                if (!name.toLowerCase().includes(filter)) return;
                const option = button(name, () => {dialog.close(); cb();});
                option.prepend(icon(type));
                options.push(option);
            };
            if (category !== "Chats") {
                for (const [name, action] of [["New chat", newChatBtn], [assistantName, dotModeBtn], ["Space", sidebarSpaceBtn], ["Plugins", sidebarPluginsBtn], ["Settings", $("#settings-open")], ["Coding workspace",$("#more-coding-btn")]]) {
                    add(name, "chevron-right", () => action.click());
                }
            }
            if (category !== "Actions") for (const c of threadListData.filter(c => c.id !== "dot")) {
                add(c.title + (c.archived ? " · Archived" : ""), "newchat", () => switchThread(c.id));
            }
            results.replaceChildren(...(options.length ? options : [make("p", "No results")]));
            for (const t of tabs.children) t.classList.toggle("selected", t.textContent === category);
        };
        for (const type of ["All", "Chats", "Actions"]) tabs.append(button(type, () => {category = type; render(); query.focus();}));
        tabs.append(button("Close", () => dialog.close()));
        query.oninput = render;
        query.onkeydown = e => {if (e.key === "Enter") results.querySelector("button")?.click();};
        dialog.append(query, results, tabs);
        render();
        dialog.showModal();
    }
    sidebarSearchBtn.title = "Search  Ctrl+K";
    sidebarSearchBtn.addEventListener("click", e => {
        e.stopImmediatePropagation();
        if (!sidebarSearchWrap.hidden) {
            sidebarSearchWrap.hidden = true;
            sidebarSearchInput.value = "";
            renderFilteredConversations();
        } else searchChats();
    }, true);

    const brand = $(".sidebar-brand");
    const switcher = button(brand.textContent.trim(), () => {apps.hidden = !apps.hidden;}, "sidebar-brand");
    switcher.append(icon("chevron-right"));
    const apps = make("div", "", "sidebar-popover app-modes");
    apps.hidden = true;
    apps.append(button(brand.textContent.trim(), () => {apps.hidden = true; newChatBtn.click();}), button("Codex", () => {
        apps.hidden = true;
        $("#more-coding-btn").click();
    }));
    brand.replaceWith(switcher, apps);
    document.addEventListener("keydown", e => {
        if (e.key === "Escape") {
            closeSidebarPopovers();
            setAttachmentMenu(false);
            apps.hidden = models.hidden = true;
            if (!$("dialog[open]")) closeMobileSidebar();
        }
        if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && !$("dialog[open]")) {
            if (e.key.toLowerCase() === "k") {e.preventDefault(); searchChats();}
            if (e.key.toLowerCase() === "u" && !chatRootEl.hidden) {e.preventDefault(); attachmentPicker.click();}
        }
    });
    function showSketch() {
        const d = modal("Sketch");
        const canvas = make("canvas");
        canvas.width = 900;
        canvas.height = 540;
        const ctx = canvas.getContext("2d");
        const clear = () => {
            ctx.fillStyle = "white";
            ctx.fillRect(0,0,canvas.width,canvas.height);
            ctx.lineWidth = 4;
            ctx.lineCap = "round";
        };
        clear();
        const draw = e => {
            const r = canvas.getBoundingClientRect();
            const x = (e.clientX-r.left)*canvas.width/r.width;
            const y = (e.clientY-r.top)*canvas.height/r.height;
            if (e.type === "pointerdown") {
                canvas.setPointerCapture(e.pointerId);
                ctx.beginPath();
                ctx.moveTo(x,y);
            }
            if (canvas.hasPointerCapture(e.pointerId)) {
                ctx.lineTo(x,y);
                ctx.stroke();
            }
        };
        canvas.onpointerdown = canvas.onpointermove = draw;
        const footer = make("footer");
        footer.append(button("Cancel", () => d.close()), button("Clear", clear), button("Attach", () => {
            canvas.toBlob(blob => {
                if (!d.open) return;
                if (blob) addFiles([new File([blob], "sketch.png", {type:"image/png"})]);
                else showTurnStatus("Could not encode your sketch.", true);
                d.close();
            });
        }, "confirm"));
        d.append(canvas,footer);
        d.showModal();
    }
    const pick = () => window.pickSpaceFile ? window.pickSpaceFile(file => addFiles([file])) : sidebarSpaceBtn.click();
    const prefix = value => setInput(value + input.value);
    const research = deep => {
        prefix(deep ? "Deep research: " : "Search online: ");
        if (!profile?.onlineResearch) openResearchSettings();
    };
    function tool(name, hint, symbol, cb, existing) {
        const item = existing || button("", () => {setAttachmentMenu(false); return cb();});
        item.replaceChildren(icon(symbol), make("span", name), make("small",hint));
        attachmentMenu.append(item);
    }
    const createImage = $("#menu-create-image");
    attachmentMenu.replaceChildren();
    tool("Add photos & files", "Upload from computer", "plus", null, attachFiles);
    attachFiles.append(make("kbd","Ctrl+U"));
    tool("Add Space files", "Browse and search your files", "space", pick);
    tool("Create image", "Visualize anything", "edit", null, createImage);
    tool("Add browser tabs", "Capture a tab or window", "sidebar", async () => {
        if (!navigator.mediaDevices?.getDisplayMedia) throw Error("Screen sharing is unavailable in this browser.");
        const stream = await navigator.mediaDevices.getDisplayMedia({video:true});
        try {
            const video = make("video");
            video.srcObject = stream;
            await video.play();
            const canvas = make("canvas");
            canvas.width = video.videoWidth;
            canvas.height = video.videoHeight;
            canvas.getContext("2d").drawImage(video,0,0);
            canvas.toBlob(blob => addFiles([new File([blob], "capture.png", {type:"image/png"})]));
        } finally {stream.getTracks().forEach(t => t.stop());}
    });
    tool("Web search", "Find real-time news and info", "search", () => research(false));
    tool("Work in a project", "Start a chat in a project", "space", chooseProject);
    tool("Deep research", "Get a detailed report", "bulb", () => research(true));
    tool("Sketch", "Draw and attach an image", "edit", showSketch);
    tool("Study and learn", "Work through questions step by step", "bulb", () => prefix("Teach me step by step using short quizzes: "));
    tool("Documents", "Generate a downloadable PDF", "space", () => prefix("Create a PDF about "));
    for (const name of ["GitHub","Gmail","Vercel","LinkedIn"]) {
        tool(name, "View integration settings", "plugins", () => sidebarPluginsBtn.click());
    }
    window.fitTools = menu => {
        const r = $(".composer-stack").getBoundingClientRect();
        const below = innerHeight-r.bottom-10;
        const down = below > 195 || below > r.top;
        menu.classList.toggle("below", down);
        menu.style.maxHeight = Math.max(90, down ? below : r.top-10) + "px";
    };

    const models = make("div", "", "sidebar-popover model-select");
    models.hidden = true;
    $(".composer-stack").append(models);
    const pill = $("#composer-model-pill");
    const label = $("#composer-model-label");
    label.textContent = "Instant";
    const showModel = ({config = {}, modelStatus = {}}) => {
        const id = modelStatus.model || config[config.provider + "_model"];
        const effort = config.reasoning === "thinking" ? "Thinking" : "Instant";
        label.dataset.effort = effort;
        label.dataset.id = id || "";
        label.textContent = document.body.classList.contains("work-home") && id ? id : effort;
        pill.title = [modelStatus.provider || config.provider, id || modelStatus.message].filter(Boolean).join(" · ") || "Select AI model";
    };
    const configure = async data => {
        models.hidden = true;
        const value = await post("settings", data);
        showModel(value);
        chatReady = Boolean(value.modelStatus?.ready);
        syncLockState();
        showTurnStatus(chatReady ? "" : value.modelStatus?.message || "Model is unavailable.", !chatReady);
    };
    const openModels = async () => {
        models.hidden = !models.hidden;
        if (models.hidden) return;
        fitTools(models);
        models.replaceChildren(make("small","Checking models…"));
        try {
            const value = await request("/api/settings");
            const {config, modelStatus: status} = value;
            showModel(value);
            models.replaceChildren(make("small", status.message || "Models"));
            if (status.capabilities?.includes("thinking")) {
                for (const level of ["fast","thinking"]) models.append(button((level === "fast" ? "Instant" : "Thinking") + (level === (config.reasoning || "fast") ? " ✓" : ""), () => configure({reasoning:level})));
            }
            for (const id of status.installedOllamaModels || []) {
                models.append(button(id + (id === status.model ? " ✓" : ""), () => configure({provider:"ollama", ollama_model:id})));
            }
        } catch (error) {models.replaceChildren(make("small",error.message));}
        models.append(button("Model & API settings", () => {models.hidden = true; openSettingsDialog();}));
    };
    pill.addEventListener("click", openModels);
    $("#settings-dialog").addEventListener("close", async () => {
        try {
            const data = await request("/api/settings");
            showModel(data);
            if (chatReady) showTurnStatus("");
        } catch (e) {showTurnStatus(e.message,true);}
    });
    document.addEventListener("pointerdown", e => {
        if (!apps.contains(e.target) && !switcher.contains(e.target)) apps.hidden = true;
        if (!models.contains(e.target) && !pill.contains(e.target)) models.hidden = true;
    });

    $(".ui-defs").insertAdjacentHTML("beforeend", '<symbol id="icon-regen" viewBox="0 0 24 24"><path d="M20 10a8 8 0 1 0-.8 6M20 4v6h-6"/></symbol>');
    const home = $("#home-hero");
    const suggestions = $("#home-suggestions");
    const workBar = make("div","","work-bar");
    const projectBtn = button("Choose project", chooseProject);
    const filesBtn = button("Files", pick);
    const pluginsBtn = button("Plugins", () => sidebarPluginsBtn.click());
    const tasksBtn = button("Tasks", () => $("#more-tasks-btn").click());
    filesBtn.prepend(icon("space"));
    pluginsBtn.prepend(icon("plugins"));
    tasksBtn.prepend(icon("check"));
    // Store timestamps and conversation references only. Content remains in the account database.
    window.recordWork = (turn, status, thread) => {
        turn.workStatus = status;
        const history = read("work", []);
        const task = history.find(item => item.id === turn.id) || {id:turn.id, events:[]};
        task.events.push({status, at:Date.now()});
        if (thread) task.thread = thread;
        save("work", [task, ...history.filter(item => item.id !== turn.id)].slice(0,100));
        const label = document.querySelector('[data-pending-turn="' + turn.id + '"] .turn-status');
        if (label) label.textContent = status;
    };
    const historyBtn = button("History", () => {
        const dialog = modal("Work history");
        const history = read("work", []);
        if (!history.length) dialog.append(make("p","No work runs on this device yet."));
        for (const task of history) {
            const meta = threadListData.find(t => t.id === task.thread);
            const details = make("details");
            const last = task.events.at(-1);
            const lost = !task.thread && !pendingTextTurns.has(task.id) && !["Failed","Cancelled"].includes(last.status);
            details.append(make("summary",(meta?.title || new Date(last.at).toLocaleString()) + " · " + (lost ? "Interrupted" : last.status)));
            for (const step of task.events) {
                details.append(make("p",new Date(step.at).toLocaleTimeString() + " · " + step.status));
            }
            if (meta) details.append(button("Open conversation", () => {dialog.close(); switchThread(meta.id);}, "confirm"));
            dialog.append(details);
        }
        dialog.append(button("Close", () => dialog.close()));
        dialog.showModal();
    });
    workBar.append(projectBtn,filesBtn,pluginsBtn,historyBtn,tasksBtn);
    $(".composer-stack").after(workBar);
    form.prepend(home);
    $("#mode-switch [data-work-mode='work']").title = "Get tasks done with your files and apps";
    $("#mode-switch [data-work-mode='chat']").title = "Chat with your assistant";
    const temp = $("#temp-chat-btn");
    temp.innerHTML = '<svg class="ui-icon" aria-hidden="true" viewBox="0 0 24 24"><path d="M3 10h18M6 10l2-7h8l2 7M10 16h4"/><circle cx="6.5" cy="16" r="3.5"/><circle cx="17.5" cy="16" r="3.5"/></svg>';
    const voice = button("", () => $("#call-open").click(), "composer-icon");
    voice.id = "voice-shortcut";
    voice.title = "Start a voice call";
    voice.setAttribute("aria-label",voice.title);
    voice.innerHTML = '<svg class="ui-icon" aria-hidden="true" viewBox="0 0 24 24"><path d="M4 10v4m4-8v12m4-15v18m4-15v12m4-8v4"/></svg>';
    send.after(voice);
    window.syncVoiceButton = () => {
        voice.hidden = Boolean(input.value.trim() || selectedFiles.length || activeSendingTurn() ||
            !$("#dictation-bar").hidden || activeThreadId === "__temp__" || activeThreadId === "dot" ||
            document.body.classList.contains("call-active") || !chatReady || input.disabled);
        send.hidden = !voice.hidden;
    };
    input.addEventListener("input", syncVoiceButton);
    new MutationObserver(syncVoiceButton).observe(document.body,{attributes:true,attributeFilter:["class"]});
    new MutationObserver(syncVoiceButton).observe(attachmentArea,{attributes:true,attributeFilter:["hidden"]});
    const suggestionsForChat = [
        ["📁", "Create an open-book MATLAB exam cheat sheet"],
        ["🧩", "Create a site to practice MATLAB open-book exam preparation"]
    ];
    const suggestionsForWork = [
        ["📄","Create a PDF study roadmap for Python and SQL."],
        ["📊","Create a spreadsheet for my monthly budget."],
        ["📑","Create a presentation about sustainable energy."]
    ];
    let greeting = 0;
    window.syncShell = () => {
        const draft = activeThreadId === "__draft__";
        const temporary = activeThreadId === "__temp__";
        const dot = activeThreadId === "dot";
        const isHome = document.body.classList.contains("is-empty-home");
        const work = draft && isHome && workMode === "work";
        const active = !draft && !temporary && !dot;
        document.body.classList.toggle("work-home", work);
        document.body.classList.toggle("temp-home", temporary);
        newChatBtn.classList.toggle("is-active", draft || temporary);
        threadHeaderTitle.hidden = !active;
        $("#mode-switch").hidden = !(draft && isHome);
        shareThread.hidden = !active;
        temp.hidden = !(draft || temporary);
        temp.title = temporary ? "Exit temporary chat" : "Temporary chat";
        workBar.hidden = !work && !(draft && window.draftProject);
        projectBtn.textContent = window.draftProject || "Choose project";
        projectBtn.prepend(icon("space"));
        label.textContent = work && label.dataset.id ? label.dataset.id : label.dataset.effort || "Instant";
        if (!input.disabled || !chatReady) input.placeholder = work ? "Work with Oxygen" : dot ? "Send a message" : "Ask Oxygen";
        const name = window.account?.name?.split(" ")[0];
        const greetings = name ? ["What’s on your mind today?", "How can I help, " + name + "?", "Good to see you, " + name + "."] :
            ["What’s on your mind today?", "Where should we begin?", "How can I help?"];
        $("#home-hero-title").textContent = temporary ? "Temporary chat" : work ? "What should we work on?" : greetings[greeting % greetings.length];
        $("#home-hero-sub").hidden = !temporary;
        $("#home-hero-sub").textContent = "This chat won’t appear in history or use memory. Your model provider’s retention policy still applies.";
        suggestions.hidden = !draft || !isHome || window.prefs?.suggestions === false;
        if (!suggestions.hidden) {
            suggestions.replaceChildren(...(work ? suggestionsForWork : suggestionsForChat).map(([symbol,title]) => {
                const choice = button(title, () => {setInput(title); form.requestSubmit();});
                choice.prepend(make("span",symbol));
                return choice;
            }));
        }
        syncVoiceButton();
        resizeComposer();
    };
    for (const b of document.querySelectorAll("[data-work-mode]")) b.addEventListener("click", syncShell);
    newChatBtn.addEventListener("click", () => {greeting++; syncShell();});
    window.addEventListener("prefchange", syncShell);
    window.addEventListener("threadchange", () => {
        const url = new URL(location.href);
        if (!["__temp__","__draft__","dot"].includes(activeThreadId)) url.searchParams.set("thread",activeThreadId);
        else url.searchParams.delete("thread");
        history.replaceState(null, "", url);
    });
    window.addEventListener("DOMContentLoaded", async () => {
        await window.prefsReady;
        document.body.classList.toggle("sidebar-collapsed", !!read("collapsed", false));
        if (!savedTheme && !window.prefs?.theme) applyTheme("black");
        syncShell();
        try {showModel(await request("/api/settings"));} catch { /* The model menu reports provider errors. */ }
    });
    window.assistantActions = (actions, text, index) => {
        if (text) {
            const readBtn = makeActionButton("#icon-audio", "Read aloud", async () => {
                if (activeCall) return showTurnStatus("End the call before reading aloud.", true);
                const stopping = readBtn.getAttribute("aria-label") === "Stop reading";
                stopReading();
                if (stopping) return;
                const controller = readController = new AbortController();
                readBtn.setAttribute("aria-label","Stop reading");
                readBtn.querySelector("use").setAttribute("href","#icon-stop");
                try {
                    for (const sentence of splitCallSentences(text)) {
                        for (const chunk of sentence.match(/[\s\S]{1,800}/gu) || []) {
                            if (controller.signal.aborted) return;
                            const notice = await speakCallSentence(chunk, callVoice(chunk), controller.signal, () => {});
                            if (notice) return showTurnStatus(notice, true);
                        }
                    }
                } finally {
                    if (readController === controller) readController = null;
                    readBtn.setAttribute("aria-label","Read aloud");
                    readBtn.querySelector("use").setAttribute("href","#icon-audio");
                }
            });
            actions.append(readBtn);
        }
        const user = visibleMessages[index-1];
        if (index === visibleMessages.length - 1 && user?.role === "user" && user.id) {
            actions.append(makeActionButton("#icon-regen","Regenerate", () => {
                if (input.disabled) return;
                submitTextTurn({id: crypto.randomUUID(), message:user.content, attachments:[],files:[],
                    reuseAttachmentsFrom:user.id,editMessageId:user.id});
            }));
        }
    };
    window.highlightCode = (el, code, language) => {
        if (code.length > 50000 || !/^(javascript|js|ts|typescript|python|py|java|go|c|cpp|rust|ruby|json|bash|sh|sql)$/i.test(language)) return;
        const regex = /("([^"\\\n]|\\.)*"|'([^'\\\n]|\\.)*'|\/\/[^\n]*|#[^\n]*|\b(?:function|async|return|await|const|let|var|def|class|import|from|for|in|while|if|else|elif|try|catch|except|new|true|false|null|None|select|where|\d+)\b)/gi;
        let offset = 0;
        const out = document.createDocumentFragment();
        for (const m of code.matchAll(regex)) {
            out.append(code.slice(offset,m.index),make("span",m[0],/^["']/.test(m[0]) ? "string" : /^[#/]/.test(m[0]) ? "comment" : "keyword"));
            offset=m.index+m[0].length;
        }
        out.append(code.slice(offset));
        el.replaceChildren(out);
    };
})();
