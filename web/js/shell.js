// Workspace chrome, saved drafts, and keyboard navigation.
(() => {
    const modifier = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";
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
    const key = suffix => "assistant:" + (window.account?.storageKey || window.account?.email || "local") + ":" + suffix;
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
    function labelRail() {
        const collapsed = document.body.classList.contains("sidebar-collapsed") && !mobileCall.matches;
        const title = collapsed ? "Expand sidebar" : "Close sidebar";
        sidebarCloseBtn.title = title + "  " + modifier + "+Shift+S";
        sidebarCloseBtn.setAttribute("aria-label",title);
        sidebarCloseBtn.setAttribute("aria-expanded",String(!collapsed));
        for (const action of document.querySelectorAll(".sidebar-nav .sidebar-item")) {
            const label = action.querySelector("span")?.textContent;
            if (!label) continue;
            action.title = label;
            action.setAttribute("aria-label",label);
        }
    }
    window.saveSidebar = () => {
        save("collapsed", document.body.classList.contains("sidebar-collapsed"));
        labelRail();
    };
    mobileCall.addEventListener("change",labelRail);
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
        return (window.projectCatalog || []).map(item => item.name);
    }
    function activeProject() {
        if (["dot","__temp__"].includes(activeThreadId)) return null;
        const catalog = window.projectCatalog || [];
        if (activeThreadId === "__draft__") return catalog.find(p => p.id === window.draftProjectId) || null;
        const meta = threadListData.find(item => item.id === activeThreadId);
        return catalog.find(p => p.name === meta?.space) || null;
    }
    function setDraftProject(name) {
        window.draftProject = name === "General" ? "" : name;
        window.draftProjectId = (window.projectCatalog || []).find(item => item.name === name)?.id || null;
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
            dialog.onclose = () => resolve(dialog.returnValue === "confirm" ? (destructive || (project ? field.value.trim().replace(/\s+/g, " ") : field.value.trim())) : null);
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
        if (name && name !== "General" && !projects().includes(name)) {
            await post("conversations", {action:"project-create", name});
            await loadConversations();
        }
        setDraftProject(name);
        syncShell();
    }
    const projectIcons = [
        ["space","Folder"], ["newchat","Chat"], ["bulb","Idea"],
        ["images","Images"], ["site","Website"], ["scheduled","Schedule"]
    ];
    const projectColors = [
        ["neutral","Default"], ["blue","Blue"], ["green","Green"],
        ["purple","Purple"], ["amber","Amber"], ["rose","Rose"]
    ];
    function projectGlyph(project) {
        const glyph = icon(projectIcons.some(([id]) => id === project?.icon) ? project.icon : "space");
        glyph.classList.add("project-glyph");
        glyph.dataset.projectColor = projectColors.some(([id]) => id === project?.color) ? project.color : "neutral";
        return glyph;
    }
    function projectEditor(project) {
        return new Promise(resolve => {
            const dialog = modal(project ? "Rename project" : "New project");
            dialog.classList.add("project-editor");
            const description = make("p","Keep related chats, files and project instructions together.");
            dialog.append(description);
            const form = make("form");
            const nameLabel = make("label","Project name");
            nameLabel.htmlFor = "project-editor-name";
            const field = make("input");
            field.id = nameLabel.htmlFor;
            field.value = project?.name || "";
            field.placeholder = "e.g. Learning, Work, Travel";
            field.maxLength = 40;
            field.setAttribute("aria-describedby","project-editor-status");
            const preview = make("div","","project-editor-name");
            let selectedIcon = project?.icon || "space", selectedColor = project?.color || "neutral";
            const glyph = projectGlyph({icon:selectedIcon,color:selectedColor});
            preview.append(glyph,field);
            form.append(nameLabel,preview);
            const iconChoices = make("div","","project-editor-choices");
            iconChoices.setAttribute("role","group");
            iconChoices.setAttribute("aria-label","Project icon");
            const colorChoices = make("div","","project-editor-choices");
            colorChoices.setAttribute("role","group");
            colorChoices.setAttribute("aria-label","Project color");
            const updateAppearance = () => {
                const next = projectGlyph({icon:selectedIcon,color:selectedColor});
                glyph.replaceChildren(...next.childNodes);
                glyph.dataset.projectColor = next.dataset.projectColor;
                for (const b of iconChoices.querySelectorAll("button")) b.setAttribute("aria-pressed",String(b.dataset.choice===selectedIcon));
                for (const b of colorChoices.querySelectorAll("button")) b.setAttribute("aria-pressed",String(b.dataset.choice===selectedColor));
            };
            for (const [id,label] of projectIcons) {
                const b = button("",()=>{selectedIcon=id;updateAppearance();});
                b.dataset.choice=id;b.title=label;b.setAttribute("aria-label",label);
                b.append(icon(id));iconChoices.append(b);
            }
            for (const [id,label] of projectColors) {
                const b = button("",()=>{selectedColor=id;updateAppearance();});
                b.dataset.choice=id;b.title=label;b.setAttribute("aria-label",label);
                const swatch = make("span","","project-swatch");
                swatch.dataset.projectColor=id;b.append(swatch);colorChoices.append(b);
            }
            form.append(make("p","Icon"),iconChoices,make("p","Color"),colorChoices,
                make("p","Project instructions guide new replies here. Linked files are available to attach when you choose.","project-context-help"));
            const status = make("p","","project-editor-status");
            status.id="project-editor-status";
            status.setAttribute("role","status");
            form.append(status);
            const footer = make("footer");
            const cancel = button("Cancel",()=>dialog.close());
            const confirm = make("button",project?"Save":"Create","confirm");
            footer.append(cancel,confirm); form.append(footer);
            dialog.append(form);
            let saving=false, result=null;
            const normalized = () => field.value.trim().replace(/\s+/g," ");
            const validate = () => {
                const name=normalized();
                let issue = "";
                if (!name) issue="Enter a project name.";
                else if ([...name].length>40 || /[\x00-\x1f]/.test(name)) issue="Use 1–40 characters.";
                else if (name.toLowerCase()==="general") issue="General is reserved for unassigned chats.";
                else if ((window.projectCatalog||[]).some(p=>p.id!==project?.id && p.name===name)) issue="A project with that name already exists.";
                confirm.disabled=Boolean(issue)||saving;
                status.textContent=issue;
                field.setAttribute("aria-invalid",String(Boolean(issue)&&Boolean(field.value)));
                return !issue;
            };
            field.addEventListener("input",validate);
            dialog.addEventListener("cancel",e=>{if(saving)e.preventDefault();});
            dialog.addEventListener("click",e=>{if(saving&&e.target===dialog)e.stopImmediatePropagation();},true);
            dialog.onclose=()=>resolve(result);
            form.onsubmit=async e=>{
                e.preventDefault();
                if(saving||!validate())return;
                saving=true;
                const data={name:normalized(),icon:selectedIcon,color:selectedColor};
                field.disabled=cancel.disabled=confirm.disabled=true;
                for(const b of [...iconChoices.children,...colorChoices.children])b.disabled=true;
                status.textContent="Saving…";
                try {
                    await post("conversations",{action:project?"project-rename":"project-create",...(project?{id:project.id}:{}),...data});
                    result=data;dialog.close();
                } catch(error) {
                    saving=false;
                    field.disabled=cancel.disabled=false;
                    for(const b of [...iconChoices.children,...colorChoices.children])b.disabled=false;
                    validate(); status.textContent=error.message;
                    field.focus();
                }
            };
            updateAppearance();validate();
            dialog.showModal();
            field.focus();field.select();
        });
    }
    $("#new-project-btn").addEventListener("click", async () => {
        try {
            const created = await projectEditor(null);
            if (!created) return;
            await loadConversations();
            await switchThread("__draft__");
            setDraftProject(created.name);
            $("#project-list").hidden = false;
            $("#projects-toggle-btn").setAttribute("aria-expanded","true");
            syncShell();
        } catch (error) {showTurnStatus(error.message, true);}
    });
    async function editProject(name, remove) {
        const project = (window.projectCatalog || []).find(item => item.name === name);
        if (!project) return;
        let next = "General";
        try {
            if (remove) {
                if (!await chatConfirm("Delete project?", "Chats in “" + name + "” will move to General.")) return;
                await post("conversations", {action:"project-delete", id:project.id, name:next, confirm:true});
            } else {
                const edited = await projectEditor(project);
                if (!edited) return;
                next = edited.name;
            }
            if (window.draftProject === name) {
                window.draftProject = next === "General" ? "" : next;
                if (remove) window.draftProjectId = null;
            }
            if (sidebarSearchInput.value === name) sidebarSearchInput.value = "";
        } catch (error) {showTurnStatus(error.message, true);}
        finally {await loadConversations();}
    }
    async function editProjectInstructions(id) {
        const fresh = await request("/api/conversations");
        const project = (fresh.projects || []).find(item => item.id === id);
        if (!project) throw Error("Project no longer exists.");
        const d = modal("Project instructions");
        d.append(make("p", project.name), make("p",
            "These instructions guide new replies in this project only, including chats moved here. Existing replies are unchanged. The configured AI can receive these instructions; do not include secrets."));
        const editor = make("textarea");
        editor.rows = 7;
        editor.maxLength = 4000;
        editor.value = project.instructions || "";
        editor.setAttribute("aria-label","Project instructions for " + project.name);
        const status=make("p");
        status.setAttribute("role","status");
        d.append(editor,status);
        const footer=make("footer");
        const saveBtn=button("Save", async () => {
            saveBtn.disabled=true;
            status.textContent="Saving…";
            try {
                await post("conversations", {action:"project-instructions", id,
                    instructions:editor.value, expectedInstructions:project.instructions || ""});
                d.close();
                await loadConversations();
                showTurnStatus("Project instructions saved.");
            } catch (error) {status.textContent=error.message;}
            finally {saveBtn.disabled=false;}
        },"confirm");
        footer.append(button("Cancel",()=>d.close()),saveBtn);
        d.append(footer);
        d.showModal();
        editor.focus();
    }
    window.renderProjects = () => {
        const list = $("#project-list");
        const ordered=[...(window.projectCatalog || [])];
        const manual=read("projectSort","updated")==="manual";
        const saved=read("projectManualOrder",[]);
        const ids=Array.isArray(saved)?saved:[];
        const order=new Map(ids.map((id,i)=>[id,i]));
        const latest=project=>Math.max(Date.parse(project.createdAt)||0,...threadListData.filter(c=>c.space===project.name).map(c=>Date.parse(c.updatedAt)||0));
        const byUpdated=(a,b)=>latest(b)-latest(a)||a.name.localeCompare(b.name);
        ordered.sort(manual?(a,b)=>(order.get(a.id)??Infinity)-(order.get(b.id)??Infinity)||byUpdated(a,b):byUpdated);
        const names=ordered.map(p=>p.name);
        list.replaceChildren(...names.map((name,index) => {
            const li = make("li", "", "project-row");
            const open = button(name, async () => {
                sidebarSearchWrap.hidden = false;
                sidebarSearchInput.value = name;
                await switchThread("__draft__");
                setDraftProject(name);
                syncShell();
            }, "sidebar-item");
            const project = (window.projectCatalog || []).find(item => item.name === name);
            open.prepend(projectGlyph(project));
            li.append(open);
            if (project) {
                const instructions = button("", () => editProjectInstructions(project.id), "icon-btn");
                instructions.title = "Project instructions for " + name;
                instructions.setAttribute("aria-label", instructions.title);
                instructions.append(icon("sliders"));
                li.append(instructions);
            }
            for (const remove of [false, true]) {
                const edit = button("", () => editProject(name, remove), "icon-btn");
                edit.title = (remove ? "Delete " : "Rename ") + name;
                edit.setAttribute("aria-label", edit.title);
                edit.append(icon(remove ? "close" : "edit"));
                li.append(edit);
            }
            if(manual && project){
                for(const dir of [-1,1]){
                    const label=(dir<0?"Move up ":"Move down ")+name;
                    const move=button("",()=>{
                        const next=ordered.map(p=>p.id),i=index+dir;
                        if(i<0 || i>=next.length)return;
                        [next[index],next[i]]=[next[i],next[index]];
                        save("projectManualOrder",next);window.renderProjects();
                        [...list.querySelectorAll("button")].find(b=>b.getAttribute("aria-label")===label)?.focus({preventScroll:true});
                    },"icon-btn project-order-btn");
                    const glyph=icon("chevron-right");glyph.style.transform="rotate("+(dir<0?-90:90)+"deg)";
                    move.append(glyph);move.title=label;move.setAttribute("aria-label",label);
                    move.disabled=index+dir<0 || index+dir>=ordered.length;
                    li.append(move);
                }
            }
            return li;
        }));
        if (!names.length) list.append(make("li", "No projects", "sidebar-item"));
    };

    document.body.append(threadContextMenu);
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
        dialog.classList.add("workspace-search");
        const query = make("input");
        query.type = "search";
        query.placeholder = "Search chats, projects, files and actions";
        query.setAttribute("aria-label", query.placeholder);
        const results = make("div", "", "search-results");
        results.setAttribute("aria-live","polite");
        const tabs = make("footer");
        tabs.classList.add("search-filters");
        let category = "All";
        let revision = 0, searching = false;
        let timer;
        const render = () => {
            const current = ++revision;
            clearTimeout(timer);
            const filter = query.value.trim();
            searching = false;
            const add = (name, type, cb, detail) => {
                const option = button(name, () => {dialog.close(); return cb();});
                option.prepend(icon(type));
                if (detail) option.append(make("small", detail));
                results.append(option);
            };
            const resolve = (kind,id,source) => post("conversations",{action:"search-result",kind,id,source});
            const addChat = c => add(c.title + (c.archived ? " · Archived" : ""), "newchat",
                async () => {const fresh=await resolve("chat",c.id);return switchThread(fresh.id);}, c.excerpt);
            const addProject = p => add(p.name,"space",
                async () => {const fresh=await resolve("project",p.id);return openProjectById(fresh.id);},"Project");
            const addFile = f => add(f.name,f.image ? "images":"space",
                async () => {const fresh=await resolve("file",f.id,f.source);return window.previewSpaceFile(fresh);},
                f.image?"Image · Space":"File · Space");
            const section=(heading,rows,fn)=>{
                if(rows.length){results.append(make("small",heading));rows.forEach(fn);}
            };
            results.replaceChildren();
            for (const t of tabs.children) {
                t.classList.toggle("selected", t.textContent === category);
                if (t.textContent !== "Close") t.setAttribute("aria-pressed",String(t.textContent===category));
            }
            if (["All","Chats"].includes(category) && !filter) {
                const list = threadListData.filter(c => c.id !== "dot" && !c.locked && !c.archived);
                section("Recent chats",list,addChat);
            }
            if (["All","Actions"].includes(category)) {
                const actions = [["New chat", newChatBtn], [assistantName, dotModeBtn], ["Space", sidebarSpaceBtn],
                    ["Plugins", sidebarPluginsBtn], ["Coding workspace",$("#more-coding-btn")],
                    ["Scheduled tasks",$("#more-tasks-btn")], ["Memory",$("#more-memory-btn")],
                    ["Diagnostics",$("#more-diagnostics-btn")], ["Contact anywhere",$("#more-contact-btn")],
                    ["New project",$("#new-project-btn")]];
                for (const [name, action] of actions) {
                    if (name.toLowerCase().includes(filter.toLowerCase())) add(name, "chevron-right", () => action.click());
                }
                for (const [id,name] of Object.entries(Object.assign({}, ...Object.values(prefSections)))) {
                    if (("settings " + name).toLowerCase().includes(filter.toLowerCase()))
                        add("Settings · " + name,"gear", () => showPreferences(id));
                }
            }
            if (filter && category !== "Actions") {
                searching=true;
                const pending = make("small","Searching your saved content…");
                results.prepend(pending);
                const requestCategory=category.toLowerCase();
                timer = setTimeout(async () => {
                    try {
                        const data = await post("conversations",{action:"global-search",category:requestCategory,query:filter});
                        if (current !== revision || !dialog.open) return;
                        searching=false;
                        pending.remove();
                        const actions = [...results.children];
                        results.replaceChildren();
                        section("Chats",data.results || [],addChat);
                        section("Projects",data.projects || [],addProject);
                        section("Images",(data.files || []).filter(f=>f.image),addFile);
                        section("Files",(data.files || []).filter(f=>!f.image),addFile);
                        results.append(...actions);
                        if (!results.children.length) results.append(make("p","No results"));
                    } catch (error) {
                        if(current===revision && dialog.open){searching=false;pending.textContent=error.message;}
                    }
                },120);
            } else if (!results.children.length) results.append(make("p",filter?"No results":"Enter a search term"));
        };
        query.maxLength = 160;
        for (const type of ["All", "Chats", "Projects", "Files", "Images", "Actions"])
            tabs.append(button(type, () => {category = type; render(); query.focus();}));
        tabs.append(button("Close", () => dialog.close()));
        query.oninput = render;
        dialog.addEventListener("close",()=>{++revision;clearTimeout(timer);});
        dialog.onkeydown = e => {
            if (e.key === "Escape") {
                e.preventDefault();dialog.close();return;
            }
            const buttons = [...results.querySelectorAll("button")];
            if (e.key === "Enter" && e.target === query) {
                e.preventDefault();
                if (!searching) buttons[0]?.click();
            }
            if (["ArrowUp","ArrowDown"].includes(e.key) && buttons.length) {
                e.preventDefault();
                const i = buttons.indexOf(document.activeElement);
                buttons[e.key === "ArrowUp" ? (i <= 0 ? buttons.length-1 : i-1) : (i+1)%buttons.length].focus();
            }
        };
        dialog.append(query, results, tabs);
        render();
        dialog.showModal();
        query.focus();
    }
    sidebarSearchBtn.title = "Search  " + modifier + "+K";
    sidebarSearchBtn.setAttribute("aria-label","Search chats, projects and files");
    sidebarSearchBtn.addEventListener("click", e => {
        e.stopImmediatePropagation();
        if (!sidebarSearchWrap.hidden) {
            sidebarSearchWrap.hidden = true;
            sidebarSearchInput.value = "";
            renderFilteredConversations();
        } else searchChats();
    }, true);

    const extraItems = [
        ["Images", "sidebar-images", () => openSpaceView("Images")],
        ["Sites", "sidebar-sites", () => openSpaceView("Sites")],
        ["Scheduled", "sidebar-scheduled", () => $("#more-tasks-btn").click()],
        ["Deep research", "sidebar-research", openDeepResearch],
        ["Memory", "bulb", () => $("#more-memory-btn").click()],
    ];
    // More matches the observed sidebar order. Existing private workspace
    // actions remain accessible through search, Settings and mobile navigation,
    // not extra rows in this menu. No pretend map capability.
    const extraMenuOptions = new Map();
    const actionBank=make("div","","workspace-action-bank");actionBank.hidden=true;
    for(const id of ["more-coding-btn","more-memory-btn","more-research-btn","more-contact-btn","more-diagnostics-btn"])actionBank.append($("#"+id));
    document.body.append(actionBank);
    for(const [name,glyph,open] of extraItems.slice(0,2)){
        const option=button(name,()=>{closeSidebarPopovers();return open();});
        option.prepend(icon(glyph));extraMenuOptions.set(name,option);
        sidebarMoreMenu.append(option);
    }
    const scheduled=$("#more-tasks-btn");
    scheduled.replaceChildren(icon("sidebar-scheduled"),make("span","Scheduled"));
    extraMenuOptions.set("Scheduled",scheduled);
    sidebarMoreMenu.append(scheduled);
    const maps=make("button","","unavailable-menu-option");maps.type="button";maps.disabled=true;
    maps.setAttribute("aria-label","Maps (unavailable)");
    maps.append(icon("sidebar-map"),make("span","Maps"),make("small","Unavailable"));
    sidebarMoreMenu.append(maps);
    async function openDeepResearch(){
        closeSidebarPopovers();closeMobileSidebar();closeSpaceView();
        await switchThread("__draft__");research(true);
    }
    const deep=button("Deep research",openDeepResearch);deep.prepend(icon("sidebar-research"));
    deep.title="Prepare a research question using your configured provider";
    extraMenuOptions.set("Deep research",deep);sidebarMoreMenu.append(deep);
    // Fixed overlays are outside the sidebar's scroll/clipping container.
    function positionSidebarMenu(menu,opener) {
        if(menu.hidden) return;
        const r=opener.getBoundingClientRect(), vp=window.visualViewport;
        const left=vp?.offsetLeft||0,top=vp?.offsetTop||0,width=vp?.width||innerWidth,height=vp?.height||innerHeight;
        const right=left+width,bottom=top+height,safe=8,gap=5;
        menu.style.inset="auto";
        menu.style.maxHeight=Math.max(44,Math.min(450,height-2*safe))+"px";
        const sidebarRight=$("#sidebar").getBoundingClientRect().right;
        const touch=mobileCall.matches || matchMedia("(pointer: coarse)").matches;
        let y=r.top;
        if(touch){
            // Preserve a tappable opener even when a long menu cannot fit.
            // Measure the menu first, then clamp to the actual side of the
            // opener and let the menu itself scroll.
            const above=Math.max(0,r.top-top-safe-gap);
            const below=Math.max(0,bottom-safe-r.bottom-gap);
            const preferBelow=menu.offsetHeight<=below || below>=above;
            menu.style.maxHeight=Math.max(0,Math.min(450,preferBelow?below:above))+"px";
            y=preferBelow?r.bottom+gap:r.top-gap-menu.offsetHeight;
        }
        const w=menu.offsetWidth,h=menu.offsetHeight;
        const anchorRight=Math.max(r.right,sidebarRight);
        let x=touch?r.left:anchorRight+4;
        if(x+w>right-safe) x=touch?right-w-safe:r.left-w-6;
        if(x<left+safe)x=left+safe;
        menu.style.left=Math.max(left+safe,Math.min(x,right-w-safe))+"px";
        menu.style.top=Math.max(top+safe,Math.min(y,bottom-h-safe))+"px";
    }
    document.body.append(sidebarMoreMenu,organizeMenu);
    // Keyboard traversal for nested disclosures. Only rows directly in this
    // level participate; focus never jumps into a closed sibling submenu.
    function navigateSidebarRows(event,menu) {
        if(!["ArrowDown","ArrowUp","Home","End"].includes(event.key))return;
        const rows=[...menu.querySelectorAll(":scope > button:not([hidden]):not(:disabled)")];
        if(!rows.length)return;
        event.preventDefault();event.stopPropagation();
        const current=rows.indexOf(document.activeElement);
        const i=event.key==="Home"?0:event.key==="End"?rows.length-1:
            (current+(event.key==="ArrowDown"?1:-1)+rows.length)%rows.length;
        rows[i].focus({preventScroll:true});rows[i].scrollIntoView({block:"nearest"});
    }
    function keyboardNest(event,menu,close,opener){
        if(["ArrowLeft","Escape"].includes(event.key)){
            event.preventDefault();event.stopPropagation();close();opener.focus({preventScroll:true});
        }else navigateSidebarRows(event,menu);
    }
    function positionNestedSidebarMenu(menu,panel,trigger){
        const vp=window.visualViewport;
        const x=vp?.offsetLeft||0,y=vp?.offsetTop||0;
        const right=x+(vp?.width||innerWidth),bottom=y+(vp?.height||innerHeight);
        const main=menu.getBoundingClientRect(),r=trigger.getBoundingClientRect();
        panel.style.inset="auto";
        panel.style.maxHeight=Math.max(44,bottom-y-16)+"px";
        const w=panel.offsetWidth;
        const availableRight=right-main.right-8,availableLeft=main.left-x-8;
        const preferRight=availableRight>=w+4 || availableRight>=availableLeft;
        const px=preferRight?main.right+4:main.left-w-4;
        panel.style.left=Math.max(x+8,Math.min(px,right-w-8))+"px";
        panel.style.top=Math.max(y+8,Math.min(r.top,bottom-panel.offsetHeight-8))+"px";
    }
    const projectSortBtn=button("",e=>{
        e.stopPropagation();const open=projectSortMenu.hidden;
        closeSidebarPopovers();
        if(!open)return;
        projectSortMenu.hidden=false;projectSortBtn.setAttribute("aria-expanded","true");
        for(const option of projectSortMenu.querySelectorAll("[data-project-sort]"))option.setAttribute("aria-pressed",String(option.dataset.projectSort===read("projectSort","updated")));
        positionSidebarMenu(projectSortMenu,projectSortBtn);
        if(e.detail===0)projectSortGroup.focus();
    },"icon-btn");
    projectSortBtn.id="project-sort-btn";projectSortBtn.title="Sort projects";
    projectSortBtn.setAttribute("aria-label","Sort projects");projectSortBtn.setAttribute("aria-expanded","false");projectSortBtn.setAttribute("aria-controls","project-sort-menu");projectSortBtn.setAttribute("aria-haspopup","true");
    projectSortBtn.append(icon("sliders"));
    const projectActions=make("div","","recents-actions");
    $("#new-project-btn").before(projectActions);projectActions.append(projectSortBtn,$("#new-project-btn"));
    const projectSortMenu=make("div","","sidebar-popover");projectSortMenu.id="project-sort-menu";projectSortMenu.hidden=true;
    projectSortMenu.setAttribute("aria-label","Sort chats by");
    const projectSortGroup=make("button","Sort chats by","organize-group-trigger");
    projectSortGroup.type="button";projectSortGroup.append(icon("chevron-right"));
    projectSortGroup.setAttribute("aria-controls","project-sort-submenu");projectSortGroup.setAttribute("aria-expanded","false");
    const projectSortPanel=make("div","","sidebar-popover project-sort-submenu");projectSortPanel.id="project-sort-submenu";projectSortPanel.hidden=true;
    projectSortMenu.append(projectSortGroup,projectSortPanel);
    let projectSortTimer;
    const resetProjectSort=()=>{
        clearTimeout(projectSortTimer);projectSortPanel.hidden=true;projectSortGroup.setAttribute("aria-expanded","false");
    };
    function openProjectSortOptions(focus=false){
        clearTimeout(projectSortTimer);
        projectSortPanel.hidden=false;projectSortGroup.setAttribute("aria-expanded","true");
        const touch=mobileCall.matches || matchMedia("(pointer: coarse)").matches;
        projectSortPanel.classList.toggle("organize-submenu-inline",touch);
        projectSortPanel.style.inset="auto";
        if(touch)positionSidebarMenu(projectSortMenu,projectSortBtn);
        else positionNestedSidebarMenu(projectSortMenu,projectSortPanel,projectSortGroup);
        if(focus)projectSortPanel.querySelector("button")?.focus({preventScroll:true});
    }
    projectSortGroup.addEventListener("pointerenter",e=>{if(fineHover.matches&&e.pointerType==="mouse")openProjectSortOptions();});
    projectSortGroup.addEventListener("click",e=>{
        e.stopPropagation();
        if(fineHover.matches&&e.detail!==0){openProjectSortOptions();return;}
        if(!projectSortPanel.hidden)resetProjectSort();else openProjectSortOptions(e.detail===0);
        positionSidebarMenu(projectSortMenu,projectSortBtn);
    });
    projectSortGroup.addEventListener("keydown",e=>{if(e.key==="ArrowRight"){e.preventDefault();openProjectSortOptions(true);}});
    for(const node of [projectSortGroup,projectSortPanel]){
        node.addEventListener("pointerenter",()=>clearTimeout(projectSortTimer));
        node.addEventListener("pointerleave",e=>{
            if(!fineHover.matches||e.pointerType!=="mouse")return;
            clearTimeout(projectSortTimer);projectSortTimer=setTimeout(()=>{
                if(!projectSortGroup.matches(":hover,:focus-visible")&&!projectSortPanel.matches(":hover,:focus-within"))resetProjectSort();
            },220);
        });
    }
    for(const [id,label] of [["updated","Last updated"],["manual","Manual order"]]){
        const option=button(label,()=>{
            if(id==="manual" && !Array.isArray(read("projectManualOrder",null))){
                const current=[...$("#project-list").querySelectorAll(".project-row .sidebar-item")].map(row=>row.textContent.trim());
                save("projectManualOrder",current.map(name=>(window.projectCatalog||[]).find(p=>p.name===name)?.id).filter(Boolean));
            }
            save("projectSort",id);window.renderProjects();window.closeProjectSort();projectSortBtn.focus({preventScroll:true});
        });
        option.dataset.projectSort=id;option.setAttribute("aria-pressed","false");projectSortPanel.append(option);
    }
    document.body.append(projectSortMenu);
    window.closeProjectSort=()=>{resetProjectSort();projectSortMenu.hidden=true;projectSortBtn.setAttribute("aria-expanded","false");};
    projectSortPanel.addEventListener("keydown",e=>keyboardNest(e,projectSortPanel,resetProjectSort,projectSortGroup));
    projectSortMenu.addEventListener("keydown",e=>{
        if(e.key==="Escape"){e.preventDefault();e.stopPropagation();
            if(!projectSortPanel.hidden){resetProjectSort();projectSortGroup.focus();}
            else {window.closeProjectSort();projectSortBtn.focus();}
        }else navigateSidebarRows(e,projectSortMenu);
    });
    projectSortBtn.addEventListener("keydown",e=>{
        if(e.key==="ArrowDown"||e.key==="ArrowRight"){
            e.preventDefault();if(projectSortMenu.hidden)projectSortBtn.click();projectSortGroup.focus();
        }
    });
    function repositionProjectSort(){
        if(projectSortMenu.hidden)return;
        positionSidebarMenu(projectSortMenu,projectSortBtn);
        if(!projectSortPanel.hidden)openProjectSortOptions();
    }
    window.addEventListener("resize",repositionProjectSort);
    window.visualViewport?.addEventListener("resize",repositionProjectSort);
    // Space create is a real action through the existing private-workspace menu,
    // independently focusable rather than a nested interactive button.
    const spaceMain=$("#sidebar-space-btn"),spaceWrapper=make("div","","sidebar-space-wrap");
    spaceMain.before(spaceWrapper);spaceWrapper.append(spaceMain);
    const spaceCreate=button("",async()=>{
        closeSidebarPopovers();await window.openSpaceView("Suggested");$("#space-view .ws-primary")?.click();
    },"icon-btn sidebar-space-create");
    spaceCreate.title="Create in Space";spaceCreate.setAttribute("aria-label","Create in Space");spaceCreate.append(icon("plus"));
    spaceWrapper.append(spaceCreate);
    function syncThreadListFade(){
        const moreBelow=threadListEl.scrollHeight-threadListEl.clientHeight-threadListEl.scrollTop>2;
        threadListEl.classList.toggle("has-scroll-fade",!threadListEl.hidden&&moreBelow);
    }
    threadListEl.addEventListener("scroll",syncThreadListFade,{passive:true});
    new ResizeObserver(syncThreadListFade).observe(threadListEl);
    new MutationObserver(syncThreadListFade).observe(threadListEl,{childList:true,attributes:true,attributeFilter:["hidden"]});
    window.positionOrganizeMenu=()=>positionSidebarMenu(organizeMenu,recentsOrganizeBtn);
    recentsOrganizeBtn.setAttribute("aria-controls",organizeMenu.id);
    recentsOrganizeBtn.setAttribute("aria-expanded","false");
    recentsOrganizeBtn.setAttribute("aria-haspopup","true");
    // Sort and Filter groups open sideways after mouse hover or explicit
    // keyboard/touch activation; the options retain their original action IDs.
    let activeOrganizeGroup=null,organizeTimer;
    function resetOrganizeSubmenu(){
        clearTimeout(organizeTimer);
        if(activeOrganizeGroup){
            activeOrganizeGroup.trigger.setAttribute("aria-expanded","false");
            activeOrganizeGroup.panel.hidden=true;
            activeOrganizeGroup=null;
        }
    }
    window.resetOrganizeSubmenu=resetOrganizeSubmenu;
    function positionOrganizeSubmenu(panel,trigger) {
        if(mobileCall.matches || matchMedia("(pointer: coarse)").matches) {
            panel.classList.add("organize-submenu-inline");panel.style.inset="auto";
            positionSidebarMenu(organizeMenu,recentsOrganizeBtn);
            return;
        }
        panel.classList.remove("organize-submenu-inline");
        positionNestedSidebarMenu(organizeMenu,panel,trigger);
    }
    function addOrganizeGroup(label,selector){
        const trigger=make("button",label,"organize-group-trigger");trigger.type="button";
        trigger.dataset.organizeGroup=label;
        trigger.append(icon("chevron-right"));
        const panel=make("div","","sidebar-popover organize-submenu");
        panel.id="organize-submenu-"+label.toLowerCase().replace(/\s+/g,"-");
        trigger.setAttribute("aria-controls",panel.id);trigger.setAttribute("aria-expanded","false");
        panel.hidden=true;
        const options=[...organizeMenu.querySelectorAll(selector)];
        for(const option of options)panel.append(option);
        organizeMenu.append(trigger,panel);
        const group={trigger,panel};
        function show(focus=false){
            clearTimeout(organizeTimer);
            if(activeOrganizeGroup!==group)resetOrganizeSubmenu();
            activeOrganizeGroup=group;panel.hidden=false;trigger.setAttribute("aria-expanded","true");
            positionOrganizeSubmenu(panel,trigger);
            if(focus)panel.querySelector("button")?.focus({preventScroll:true});
        }
        trigger.addEventListener("pointerenter",e=>{if(fineHover.matches && e.pointerType==="mouse")show();});
        trigger.addEventListener("click",e=>{
            e.stopPropagation();
            if(fineHover.matches && e.detail!==0){show();return;}
            if(activeOrganizeGroup===group)resetOrganizeSubmenu();else show(e.detail===0);
        });
        trigger.addEventListener("keydown",e=>{if(e.key==="ArrowRight"){e.preventDefault();show(true);}});
        panel.addEventListener("keydown",e=>keyboardNest(e,panel,resetOrganizeSubmenu,trigger));
        for(const node of [trigger,panel]){
            node.addEventListener("pointerenter",()=>clearTimeout(organizeTimer));
            node.addEventListener("pointerleave",e=>{
                if(!fineHover.matches || e.pointerType!=="mouse")return;
                clearTimeout(organizeTimer);organizeTimer=setTimeout(()=>{
                    if(activeOrganizeGroup===group && !trigger.matches(":hover,:focus-visible") && !panel.matches(":hover,:focus-within"))resetOrganizeSubmenu();
                },220);
            });
        }
    }
    organizeMenu.querySelectorAll(".attach-section-label,.menu-divider").forEach(e=>e.remove());
    addOrganizeGroup("Sort by","[data-sort]");
    addOrganizeGroup("Filter by","[data-filter],#filter-archived-btn");
    organizeMenu.addEventListener("keydown",e=>{
        if(e.key==="Escape"){e.preventDefault();e.stopPropagation();
            if(activeOrganizeGroup){const trigger=activeOrganizeGroup.trigger;resetOrganizeSubmenu();trigger.focus();}
            else {closeSidebarPopovers();recentsOrganizeBtn.focus();}
        }else navigateSidebarRows(e,organizeMenu);
    });
    recentsOrganizeBtn.addEventListener("keydown",e=>{
        if(e.key==="ArrowDown"||e.key==="ArrowRight"){e.preventDefault();if(organizeMenu.hidden)recentsOrganizeBtn.click();organizeMenu.querySelector(":scope > button")?.focus();}
    });
    function repositionOrganize(){window.positionOrganizeMenu();if(activeOrganizeGroup)positionOrganizeSubmenu(activeOrganizeGroup.panel,activeOrganizeGroup.trigger);}
    window.addEventListener("resize",repositionOrganize);
    window.visualViewport?.addEventListener("resize",repositionOrganize);
    function positionMore() {
        if (sidebarMoreMenu.hidden) return;
        const r = sidebarMoreBtn.getBoundingClientRect();
        positionSidebarMenu(sidebarMoreMenu,sidebarMoreBtn);
    }
    sidebarMoreBtn.setAttribute("aria-controls",sidebarMoreMenu.id);
    sidebarMoreBtn.setAttribute("aria-haspopup","true");
    const fineHover=matchMedia("(hover: hover) and (pointer: fine)");
    let moreTimer;
    function openMore(focus=false) {
        clearTimeout(moreTimer);
        if(sidebarMoreMenu.hidden) {
            closeSidebarPopovers();
            sidebarMoreMenu.hidden=false;
            sidebarMoreBtn.setAttribute("aria-expanded","true");
        }
        positionMore();
        if(focus) sidebarMoreMenu.querySelector("button:not([hidden]):not(:disabled)")?.focus({preventScroll:true});
    }
    sidebarMoreBtn.addEventListener("pointerenter",event=>{
        if(fineHover.matches && event.pointerType==="mouse") openMore();
    });
    function leaveMore(event) {
        if(!fineHover.matches || event.pointerType!=="mouse") return;
        clearTimeout(moreTimer);
        moreTimer=setTimeout(()=>{
            if(!sidebarMoreBtn.matches(":hover") && !sidebarMoreMenu.matches(":hover,:focus-within")) {
                sidebarMoreMenu.hidden=true;
                sidebarMoreBtn.setAttribute("aria-expanded","false");
            }
        },220);
    }
    sidebarMoreBtn.addEventListener("pointerleave",leaveMore);
    sidebarMoreMenu.addEventListener("pointerleave",leaveMore);
    sidebarMoreMenu.addEventListener("pointerenter",()=>clearTimeout(moreTimer));
    sidebarMoreBtn.addEventListener("click",event=>{
        event.stopPropagation();
        if(fineHover.matches && event.detail!==0){openMore();return;}
        if(sidebarMoreMenu.hidden)openMore(event.detail===0);
        else closeSidebarPopovers();
    });
    sidebarMoreBtn.addEventListener("keydown",event=>{
        if(event.key==="ArrowRight" || event.key==="ArrowDown"){event.preventDefault();openMore(true);}
        else if(event.key==="Escape" && !sidebarMoreMenu.hidden){event.stopPropagation();event.preventDefault();closeSidebarPopovers();}
    });
    sidebarMoreMenu.addEventListener("keydown",event=>{
        if(event.key==="Escape"){event.preventDefault();event.stopPropagation();closeSidebarPopovers();sidebarMoreBtn.focus();return;}
        if(!["ArrowDown","ArrowUp","Home","End"].includes(event.key))return;
        const rows=[...sidebarMoreMenu.querySelectorAll("button:not([hidden]):not(:disabled)")];
        if(!rows.length)return;
        event.preventDefault();
        const i=rows.indexOf(document.activeElement);
        const next=event.key==="Home"?0:event.key==="End"?rows.length-1:(i+(event.key==="ArrowDown"?1:-1)+rows.length)%rows.length;
        rows[next].focus({preventScroll:true});rows[next].scrollIntoView({block:"nearest"});
    });
    window.addEventListener("resize",positionMore);
    window.visualViewport?.addEventListener("resize",positionMore);
    function renderPins() {
        const names = read("sidebarPins",[]);
        document.querySelectorAll(".sidebar-shortcut").forEach(item=>item.remove());
        for (const [name,option] of extraMenuOptions) option.hidden=Array.isArray(names) && names.includes(name);
        for (const [name,image,open] of extraItems) {
            if (!Array.isArray(names) || !names.includes(name)) continue;
            const pin=button("",()=>{closeMobileSidebar();open();},"sidebar-item sidebar-shortcut");
            pin.append(icon(image),make("span",name));
            $(".sidebar-more-wrap").before(pin);
        }
        labelRail();
    }
    const customize = button("Customize sidebar",()=>{
        closeSidebarPopovers();
        const dialog = modal("Customize sidebar");
        const names = read("sidebarPins",[]);
        const pins = new Set(Array.isArray(names) ? names : []);
        dialog.append(make("p","Choose extra shortcuts for this browser."));
        for (const [name,image] of extraItems) {
            const option=button("",()=>{
                if (pins.has(name)) pins.delete(name); else pins.add(name);
                option.setAttribute("aria-pressed",String(pins.has(name)));
                save("sidebarPins",[...pins]);
                renderPins();
            },"pin-option");
            option.setAttribute("aria-pressed",String(pins.has(name)));
            option.append(icon(image),make("span",name),icon("check"));
            dialog.append(option);
        }
        dialog.append(button("Done",()=>dialog.close(),"confirm"));
        dialog.showModal();
    },"customize-sidebar");
    customize.prepend(icon("sliders"));
    sidebarMoreMenu.append(customize);
    const brand = $(".sidebar-brand");
    window.searchChats = searchChats;
    async function openProjectById(projectId) {
        const data=await request("/api/conversations");
        const entry=(data.projects||[]).find(p=>p.id===projectId);
        if(!entry)throw Error("Project no longer exists.");
        window.projectCatalog=data.projects || [];
        const project=modal(entry.name);
        const chats=make("div","","search-results");
        for (const c of (data.conversations||[]).filter(t=>t.space===entry.name && !t.archived && !t.locked)) {
            chats.append(button(c.title,async()=>{
                const fresh=await post("conversations",{action:"search-result",kind:"chat",id:c.id});
                project.close();return switchThread(fresh.id);
            }));
        }
        if (!chats.children.length) chats.append(make("p","No chats yet"));
        project.append(button("Project files",()=>{project.close();return window.openProjectFiles(entry);}));
        project.append(button("Project instructions",()=>{project.close();return editProjectInstructions(entry.id);}));
        project.append(chats,button("Start chat",async()=>{
            const fresh=await post("conversations",{action:"search-result",kind:"project",id:entry.id});
            project.close();
            await switchThread("__draft__");
            window.draftProject=fresh.name;
            window.draftProjectId=fresh.id;
            syncShell();
        },"confirm"),button("Close",()=>project.close()));
        project.showModal();
    }
    window.openProjects = () => {
        const dialog = modal("Projects");
        const list = make("div","","search-results");
        for (const entry of window.projectCatalog || []) {
            list.append(button(entry.name,async()=>{dialog.close();return openProjectById(entry.id);}));
        }
        if (!list.children.length) list.append(make("p","No projects yet"));
        dialog.append(list,button("New project",()=>{dialog.close(); $("#new-project-btn").click();},"confirm"),button("Close",()=>dialog.close()));
        dialog.showModal();
    };
    const switcher = button(brand.textContent.trim(), () => {apps.hidden = !apps.hidden;}, "sidebar-brand");
    switcher.append(icon("chevron-right"));
    const apps = make("div", "", "sidebar-popover app-modes");
    apps.hidden = true;
    apps.append(button(brand.textContent.trim(), () => {apps.hidden = true; newChatBtn.click();}), button("Coding workspace", () => {
        apps.hidden = true;
        $("#more-coding-btn").click();
    }));
    apps.firstChild.append(make("small","Chat, create files and talk to Dot"));
    apps.children[1].append(make("small","Open the local coding workspace"));
    brand.replaceWith(switcher, apps);
    document.addEventListener("keydown", e => {
        // Keep app-level keys out of native dialogs, IME and other editing surfaces.
        const usable = !e.defaultPrevented && !e.repeat && !e.isComposing && e.keyCode!==229 &&
            !e.altKey && !$("dialog[open]") && !chatRootEl.hidden && !document.querySelector(".phone-more:not([hidden])");
        if (usable && (e.ctrlKey || e.metaKey) && !e.shiftKey && e.key==="/") {
            e.preventDefault();showPreferences("keyboard");return;
        }
        if (usable && e.shiftKey && !e.ctrlKey && !e.metaKey && e.key==="Escape" && !input.disabled &&
                !activeCall && (!e.target.matches?.("textarea,input,[contenteditable=true]") || e.target===input)) {
            e.preventDefault();closeSidebarPopovers();setAttachmentMenu(false);input.focus();return;
        }
        if ((e.ctrlKey || e.metaKey) && e.shiftKey && !$("dialog[open]") && !e.repeat) {
            if (e.key.toLowerCase() === "s") {e.preventDefault(); toggleSidebar();}
            if (e.key.toLowerCase() === "o") {e.preventDefault(); newChatBtn.click();}
        }
        if (e.key === "Escape") {
            closeSidebarPopovers();
            setAttachmentMenu(false);
            apps.hidden = true;
            closeModelMenu(true);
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
    const pick = () => {
        const epoch = threadEpoch, thread = activeThreadId;
        return window.pickSpaceFile ? window.pickSpaceFile(file => {
            if (epoch === threadEpoch && thread === activeThreadId) addFiles([file]);
        }) : sidebarSpaceBtn.click();
    };
    const prefix = value => {
        const draft=input.value.replace(/^(?:Deep research: |Search online: )+/i,"");
        setInput(value+draft);
    };
    const research = deep => {
        prefix(deep ? "Deep research: " : "Search online: ");
        if (window.personalProvider ? window.personalProvider.search === "off" : !profile?.onlineResearch) openResearchSettings();
    };
    function tool(name, hint, symbol, cb, existing) {
        const item = existing || button("", () => {setAttachmentMenu(false); return cb();});
        const label = make("span", null, "tool-label");
        label.append(make("span", name, "tool-name"), make("small",hint));
        item.replaceChildren(icon(symbol), label);
        item.dataset.toolSymbol = symbol;
        if (["Create image","Web search","Deep research","Sketch","Capture a tab or window"].includes(name))
            item.dataset.toolAccent = name.toLowerCase().replace(/[^a-z]+/g,"-");
        attachmentMenu.append(item);
        return item;
    }
    const createImage = $("#menu-create-image");
    attachmentMenu.replaceChildren();
    tool("Add photos & files", "Upload from computer", "plus", null, attachFiles);
    attachFiles.append(make("kbd",modifier + "+U"));
    const cameraQuick = tool("Camera", "Take a photo (if your browser supports it)", "video", () => chooseQuickAttachment("camera"));
    const photosQuick = tool("Photos", "Choose photos from your device", "images", () => chooseQuickAttachment("photos"));
    cameraQuick.id = "dot-attach-camera";
    photosQuick.id = "dot-attach-photos";
    attachmentMenu.prepend(cameraQuick, photosQuick);
    window.syncAttachmentChoices = () => {
        const phoneDot = activeThreadId === "dot" && matchMedia("(max-width:42rem)").matches;
        cameraQuick.hidden = photosQuick.hidden = !phoneDot;
        attachFiles.querySelector(".tool-name").textContent = phoneDot ? "Files" : "Add photos & files";
        attachFiles.querySelector("small").textContent = phoneDot ? "Choose a document or media file" : "Upload from computer";
    };
    window.syncAttachmentChoices();
    window.addEventListener("threadchange", window.syncAttachmentChoices);
    window.addEventListener("resize", window.syncAttachmentChoices);
    tool("Add Space files", "Browse your account library", "space", pick);
    const projectFileTool = tool("Project files", "Link, remove or attach files in this project", "space", () => {
        const project=activeProject(), epoch=threadEpoch, thread=activeThreadId;
        if (!project) throw Error("Choose a project first.");
        return window.openProjectFiles(project, file => {
            if(epoch===threadEpoch && thread===activeThreadId && activeProject()?.id===project.id) addFiles([file]);
        });
    });
    projectFileTool.id = "project-files-tool";
    projectFileTool.hidden = true;
    tool("Create image", "Use the configured image tools", "edit", null, createImage);
    const canCapture = typeof navigator.mediaDevices?.getDisplayMedia === "function";
    const captureTool = tool("Capture a tab or window", canCapture ? "Choose what to share" : "Not available in this browser", "sidebar", async () => {
        if (!navigator.mediaDevices?.getDisplayMedia) throw Error("Screen sharing is unavailable in this browser.");
        const epoch=threadEpoch, thread=activeThreadId;
        const current=()=>epoch===threadEpoch && thread===activeThreadId;
        const canvas=make("canvas");
        const stream=await navigator.mediaDevices.getDisplayMedia({video:true,audio:false});
        try {
            if (!current()) return;
            const video=make("video");
            video.muted=true;video.srcObject=stream;
            await video.play();
            if (!current()) return;
            canvas.width=video.videoWidth;canvas.height=video.videoHeight;
            if (!canvas.width || !canvas.height) throw Error("The shared surface has no video frame.");
            canvas.getContext("2d").drawImage(video,0,0);
        } finally {stream.getTracks().forEach(t=>t.stop());}
        const blob=await new Promise(resolve=>canvas.toBlob(resolve,"image/png"));
        if (!current()) return;
        if (!blob || !blob.size) throw Error("Could not encode the shared frame.");
        addFiles([new File([blob],"capture.png",{type:"image/png"})]);
    });
    captureTool.disabled = !canCapture;
    tool("Web search", "Prepare a query for online research", "search", () => research(false));
    tool("Work in a project", "Start a chat in a project", "space", chooseProject);
    tool("Deep research", "Prepare a research question", "bulb", () => research(true));
    tool("Sketch", "Draw and attach an image", "edit", showSketch);
    tool("Skydive", "Get help with your screen", "skydive", () => window.openSkydive());
    // Saved chats keep one boolean in their owner's workspace. Temporary and unsent
    // drafts keep it in memory only; never put study topics in browser storage here.
    let ephemeralStudy = false, studyPending = false;
    const studyChip = $("#study-chip"), studySuggestion = $("#study-suggestion");
    const studyMeta = () => threadListData.find(c => c.id === activeThreadId);
    const studyAllowed = () => {
        if (typeof workMode === "undefined" || !chatReady || workMode !== "chat" || handleCallText || activeCall) return false;
        if (activeThreadId === "__temp__") return true;
        if (activeThreadId === "__draft__") return !window.draftProject || window.draftProject === "General";
        const c = studyMeta();
        return c?.mode === "chat" && c.space === "General" && !c.locked && !c.archived;
    };
    window.studyForThisTurn = () => !studyAllowed() ? undefined :
        (["__draft__", "__temp__"].includes(activeThreadId) ? ephemeralStudy : !!studyMeta()?.studyMode);
    window.studyChanging = () => studyPending;
    const studyTool = tool("Study and learn", "Learn with hints and practice in this chat", "bulb", () => toggleStudy(!window.studyForThisTurn()));
    const mention = /^@study(?=\s|$)/i;
    const refreshStudy = () => {
        const mode = window.studyForThisTurn();
        const busy = studyPending || !!activeSendingTurn() || readingFiles;
        studyTool.hidden = mode === undefined;
        studyTool.disabled = busy;
        studyTool.setAttribute("aria-pressed", String(mode === true));
        studyChip.hidden = mode !== true;
        studyChip.disabled = busy;
        studySuggestion.hidden = mode !== false || !mention.test(input.value);
        studySuggestion.disabled = busy;
    };
    async function toggleStudy(enabled, consumeMention = false) {
        if (!studyAllowed() || studyPending || activeSendingTurn() || readingFiles) return;
        const id = activeThreadId, epoch = threadEpoch, before = input.value;
        if (["__temp__", "__draft__"].includes(id)) ephemeralStudy = enabled;
        else {
            studyPending = true;
            refreshStudy();
            try {
                const result = await post("conversations", {action:"study", id, enabled});
                if (threadEpoch !== epoch || activeThreadId !== id) return;
                threadListData = result.conversations;
            } finally {
                studyPending = false;
                refreshStudy();
            }
        }
        if (consumeMention && input.value === before && mention.test(before)) {
            input.value = before.replace(/^@study[ \t]?/i, "");
            input.setSelectionRange(0,0);
            input.dispatchEvent(new Event("input",{bubbles:true}));
        }
        refreshStudy();window.syncPlanMode?.();resizeComposer();
        input.focus({preventScroll:true});
    }
    const changeStudy=(...args)=>toggleStudy(...args).catch(err=>showTurnStatus(err.message,true));
    studyChip.onclick=()=>changeStudy(false);
    studySuggestion.onclick=()=>changeStudy(true,true);
    input.addEventListener("input", refreshStudy);
    input.addEventListener("keydown", e => {
        if (e.isComposing || e.keyCode === 229 || e.altKey || e.metaKey || e.ctrlKey || e.shiftKey) return;
        if (!studySuggestion.hidden && !studySuggestion.disabled && (e.key === "Tab" || (e.key === "Enter" && /^@study\s*$/i.test(input.value)))) {
            e.preventDefault();e.stopImmediatePropagation();changeStudy(true,true);
        } else if (e.key === "Backspace" && !studyChip.hidden && !studyChip.disabled &&
                input.selectionStart === 0 && input.selectionEnd === 0) {
            e.preventDefault();e.stopImmediatePropagation();changeStudy(false);
        }
    },true);
    window.addEventListener("threadchange",()=>{ephemeralStudy=false;refreshStudy();});
    window.syncStudyMode=refreshStudy;
    let planSelected = false;
    const planChip = $("#plan-chip");
    const planAllowed = () => {
        if (!chatReady || activeCall || handleCallText || window.studyForThisTurn?.() || ["dot","__temp__"].includes(activeThreadId)) return false;
        if (activeThreadId === "__draft__") return true;
        const c = studyMeta();
        return c?.mode === "chat" && !c.locked && !c.archived;
    };
    const planTool = tool("Plan first", "Review a proposed approach before taking action", "bulb", () => {
        if (planAllowed() && !activeSendingTurn() && !readingFiles) {
            planSelected = !planSelected; refreshPlan();resizeComposer();input.focus({preventScroll:true});
        }
    });
    const refreshPlan = () => {
        const allowed = planAllowed();
        if (!allowed) planSelected = false;
        const busy = !!activeSendingTurn() || readingFiles;
        planTool.hidden = !allowed;
        planTool.disabled = busy;
        planTool.setAttribute("aria-pressed", String(planSelected));
        planChip.hidden = !planSelected;
        planChip.disabled = busy;
    };
    window.planForThisTurn = () => planSelected && planAllowed();
    window.clearPlanSelection = () => {planSelected=false;refreshPlan();};
    window.syncPlanMode = refreshPlan;
    planChip.onclick=()=>{window.clearPlanSelection();resizeComposer();input.focus({preventScroll:true});};
    window.addEventListener("threadchange",window.clearPlanSelection);

    const flashcardTool = tool("Flashcards", "Create or review private study cards", "bulb", () => window.openStudyCards());
    const documentTool = tool("Documents", "Generate a downloadable PDF", "space", () => prefix("Create a PDF about "));
    window.fitTools = menu => {
        const r = $(".composer-stack").getBoundingClientRect();
        const vv = window.visualViewport;
        const top = vv?.offsetTop ?? 0;
        const height = vv?.height ?? innerHeight;
        const above = Math.max(0, r.top-top-12);
        const below = Math.max(0, top+height-r.bottom-12);
        // At home, align the Plus panel immediately below the entire composer;
        // near the keyboard or a bottom-pinned conversation, flip above.
        // Other menus keep their existing compact placement.
        const isAttachment = menu === attachmentMenu;
        const homeBelow = isAttachment && document.body.classList.contains("is-empty-home") && below >= 150;
        const down = homeBelow || below >= above;
        menu.classList.toggle("below", down);
        const room = down ? below : above;
        menu.style.maxHeight = Math.max(0, Math.min(room, isAttachment ? 376 : height*.62)) + "px";
        if (isAttachment) {
            const left = vv?.offsetLeft ?? 0, width = vv?.width ?? innerWidth;
            const x = Math.max(left + 4, Math.min(r.left, left + width - 4));
            const w = Math.max(0, Math.min(r.width, left + width - 4 - x));
            // Fixed positioning when neither side fits one row keeps the
            // scroll panel inside the visual viewport, not under a keyboard.
            if (room < 44) {
                menu.style.position="absolute";
                menu.style.left=(x-r.left)+"px";menu.style.width=w+"px";
                menu.style.top=(top+4-r.top)+"px";menu.style.bottom="auto";
                menu.style.maxHeight=Math.max(0,height-8)+"px";
            } else {
                menu.style.position="";
                menu.style.left=(x-r.left)+"px"; menu.style.width=w+"px";
                menu.style.top=""; menu.style.bottom="";
            }
        }
    };

    const repositionTools = () => {
        if (!attachmentMenu.hidden) {
            fitTools(attachmentMenu);
            window.positionAdditionalTools?.();
        }
        const modelMenu = $(".model-select");
        if (modelMenu && !modelMenu.hidden) fitTools(modelMenu);
    };
    window.addEventListener("resize", repositionTools);
    window.visualViewport?.addEventListener("resize", repositionTools);
    window.visualViewport?.addEventListener("scroll", repositionTools);

    const models = make("div", "", "sidebar-popover model-select");
    models.hidden = true;
    models.id = "configured-model-menu";
    models.setAttribute("role","group");
    models.setAttribute("aria-label","Configured model and effort");
    $(".composer-stack").append(models);
    const pill = $("#composer-model-pill");
    const label = $("#composer-model-label");
    pill.setAttribute("aria-controls",models.id);
    pill.setAttribute("aria-expanded","false");
    const closeModelMenu = restore => {
        const wasOpen = !models.hidden;
        models.hidden = true;
        pill.setAttribute("aria-expanded","false");
        if (wasOpen && restore) pill.focus();
    };
    label.textContent = "Instant";
    const showModel = window.refreshModel = ({config = {}, modelStatus = {}}) => {
        const id = modelStatus.model || config[config.provider + "_model"];
        const effort = {fast:"Instant",medium:"Medium",high:"High",thinking:"Thinking"}[modelStatus.reasoning || config.reasoning] || "Instant";
        label.dataset.effort = modelStatus.personal ? id : effort;
        label.dataset.id = id || "";
        label.textContent = document.body.classList.contains("work-home") && id ? id : label.dataset.effort;
        pill.title = [modelStatus.provider || config.provider, id || modelStatus.message].filter(Boolean).join(" · ") || "Select AI model";
    };
    const configure = async data => {
        closeModelMenu(true);
        const value = await post("settings", data);
        showModel(value);
        chatReady = Boolean(value.modelStatus?.ready);
        syncLockState();
        showTurnStatus(chatReady ? "" : value.modelStatus?.message || "Model is unavailable.", !chatReady);
    };
    const openModels = async () => {
        if (!models.hidden) {closeModelMenu(true);return;}
        models.hidden = false;
        pill.setAttribute("aria-expanded","true");
        fitTools(models);
        models.replaceChildren(make("small","Checking models…"));
        try {
            const value = await request("/api/settings");
            const {config, modelStatus: status} = value;
            showModel(value);
            const levels = ["fast","medium","high"];
            const names = ["Instant","Medium","High"];
            if (status.capabilities?.includes("thinking")) {
                levels.push("thinking");
                names.push("Thinking");
            }
            const slider = make("input");
            slider.type = "range";
            slider.min = 0;
            slider.max = levels.length - 1;
            slider.value = Math.max(0,levels.indexOf(status.reasoning || config.reasoning));
            slider.setAttribute("aria-label","Response effort");
            const title = make("strong");
            const details = make("small");
            const preview = () => {
                title.textContent = names[slider.value];
                details.textContent = ["Quick replies","More detail for complex questions","Structured answers with examples","Native model reasoning"][slider.value];
                slider.setAttribute("aria-valuetext",title.textContent);
            };
            preview();
            slider.oninput = preview;
            slider.onchange = () => configure({reasoning:levels[slider.value]}).catch(e=>showTurnStatus(e.message,true));
            const list = make("div");
            list.hidden = true;
            list.id = "configured-model-options";
            const pickModel = button((status.model || status.provider || "Model") + "  ›",()=>{
                list.hidden=!list.hidden;
                pickModel.setAttribute("aria-expanded",String(!list.hidden));
                fitTools(models);
            });
            pickModel.setAttribute("aria-controls",list.id);
            pickModel.setAttribute("aria-expanded","false");
            for (const id of status.installedOllamaModels || []) {
                if (window.account && status.provider !== "ollama") break;
                list.append(button(id + (id === status.model ? " ✓" : ""), () => configure({provider:"ollama", ollama_model:id,reasoning:"fast"})));
            }
            if (!list.children.length) list.append(make("small",status.message || "Only one configured model."));
            const effortLabel = make("span","Response effort","model-effort-label");
            const effortScale = make("div","","model-effort-scale");
            for (const name of names) effortScale.append(make("span",name));
            models.replaceChildren(pickModel,list,effortLabel,title,slider,effortScale,details);
            fitTools(models);
        } catch (error) {models.replaceChildren(make("small",error.message));}
        models.append(button("Model & API settings", () => {closeModelMenu(false); window.openProvider();}));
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
        if (!models.contains(e.target) && !pill.contains(e.target)) closeModelMenu(false);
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
    const scheduledTool = tool("Scheduled tasks","View reminders and runs","check",()=>tasksBtn.click());
    const workHistoryTool = tool("Work history","Review progress and completed tasks","reply",()=>historyBtn.click());
    const secondaryTools = make("div","","secondary-tools");
    secondaryTools.id = "secondary-composer-tools";
    secondaryTools.hidden = true;
    secondaryTools.setAttribute("role","group");
    secondaryTools.setAttribute("aria-label","Additional composer tools");
    secondaryTools.append(studyTool,planTool,flashcardTool,documentTool,scheduledTool,workHistoryTool);
    const desktopToolHover = matchMedia("(min-width:60rem) and (hover:hover) and (pointer:fine)");
    let moreHoverTimer = 0, morePinned = false;
    function positionAdditionalTools() {
        if (secondaryTools.hidden || attachmentMenu.hidden) return;
        const vv = window.visualViewport;
        const vx = vv?.offsetLeft ?? 0, vy = vv?.offsetTop ?? 0;
        const vw = vv?.width ?? innerWidth, vh = vv?.height ?? innerHeight;
        const menuBounds = attachmentMenu.getBoundingClientRect();
        const row = moreTools.getBoundingClientRect();
        const panelWidth = 272, gap = 4;
        const rightSpace = vx + vw - menuBounds.right - gap;
        const leftSpace = menuBounds.left - vx - gap;
        const side = desktopToolHover.matches && typeof secondaryTools.showPopover === "function" &&
            Math.max(rightSpace,leftSpace) >= panelWidth + 4;
        if (!side) {
            if (typeof secondaryTools.hidePopover === "function" && secondaryTools.matches(":popover-open")) secondaryTools.hidePopover();
            secondaryTools.removeAttribute("popover");
            secondaryTools.style.cssText = "";
            return;
        }
        if (!secondaryTools.hasAttribute("popover")) {
            secondaryTools.setAttribute("popover","manual");
            secondaryTools.showPopover();
        }
        const left = rightSpace >= panelWidth + 4 ? menuBounds.right + gap : menuBounds.left - panelWidth - gap;
        const maxHeight = Math.max(72, Math.min(vh-16, 336));
        secondaryTools.style.cssText = "position:fixed;inset:auto;margin:0;width:"+panelWidth+"px;max-height:"+maxHeight+
            "px;left:"+left+"px;top:"+Math.max(vy+8,Math.min(row.top,vy+vh-maxHeight-8))+"px";
        const h=secondaryTools.getBoundingClientRect().height;
        secondaryTools.style.top=Math.max(vy+8,Math.min(row.top,vy+vh-h-8))+"px";
    }
    function setMoreTools(open) {
        clearTimeout(moreHoverTimer);
        if (!open) {
            morePinned=false;
            if (typeof secondaryTools.hidePopover === "function" && secondaryTools.matches(":popover-open")) secondaryTools.hidePopover();
            secondaryTools.removeAttribute("popover");
            secondaryTools.style.cssText="";
        }
        secondaryTools.hidden=!open;
        moreTools.setAttribute("aria-expanded",String(open));
        if (!attachmentMenu.hidden) fitTools(attachmentMenu);
        if (open) positionAdditionalTools();
    }
    const moreTools = button("", () => {
        if (desktopToolHover.matches) {
            // A hover-open menu is pinned by the first click instead of
            // unexpectedly closing beneath the mouse.
            if (morePinned) setMoreTools(false);
            else {morePinned=true;setMoreTools(true);}
        } else setMoreTools(secondaryTools.hidden);
    },"more-composer-tools");
    moreTools.id = "more-composer-tools";
    moreTools.setAttribute("aria-controls",secondaryTools.id);
    moreTools.setAttribute("aria-expanded","false");
    moreTools.append(icon("more"),make("span","More tools","tool-name"),icon("chevron-right"));
    attachmentMenu.append(moreTools,secondaryTools);
    window.resetAdditionalTools=()=>setMoreTools(false);
    window.positionAdditionalTools=positionAdditionalTools;
    function scheduleMoreClose() {
        clearTimeout(moreHoverTimer);
        if (morePinned || !desktopToolHover.matches) return;
        moreHoverTimer=setTimeout(()=>{
            if (!moreTools.matches(":hover") && !secondaryTools.matches(":hover,:focus-within") && !morePinned) {
                setMoreTools(false);
            }
        },180);
    }
    moreTools.addEventListener("pointerenter",event=>{
        if (desktopToolHover.matches && event.pointerType==="mouse") setMoreTools(true);
    });
    moreTools.addEventListener("pointerleave",scheduleMoreClose);
    secondaryTools.addEventListener("pointerenter",()=>clearTimeout(moreHoverTimer));
    secondaryTools.addEventListener("pointerleave",scheduleMoreClose);
    moreTools.addEventListener("keydown",event=>{
        if(event.key==="ArrowRight"){
            event.preventDefault();morePinned=true;setMoreTools(true);
            secondaryTools.querySelector("button:not([hidden]):not(:disabled)")?.focus({preventScroll:true});
        }
    });
    secondaryTools.addEventListener("keydown",event=>{
        if(event.key==="ArrowLeft"){
            event.preventDefault();setMoreTools(false);moreTools.focus({preventScroll:true});
        }
    });
    attachmentMenu.addEventListener("scroll",positionAdditionalTools,{passive:true});
    // Connector shortcuts are actual informational/authorization surfaces,
    // never a promise that a recorded publisher listing is an installed tool.
    // Exact reviewed crosswalk only; user names and similarly named listings
    // never supply artwork. Gmail has no reviewed publisher mark in this
    // registry, so its hosted directory listing is not promoted to a shortcut.
    const quickConnectorRows = ["google-drive","github","gmail"].map(id=>{
        const [name,, , category, referenceId] = directoryGroups.Popular.find(row=>row[2]===id);
        const btn=tool(name,"Check connection and availability","plugins",()=>openConnector(name));
        btn.dataset.composerConnector=id;
        btn.hidden=true;
        return {name,id,category,referenceId,btn};
    });
    window.syncComposerConnectorRows = () => {
        const isEnabled=()=>Boolean(window.account && activeThreadId!=="dot" && !workspaceSessionBlocked);
        function draw() {
            const enabled=isEnabled(), local=enabled && manualConnectorsAllowed();
            for (const {name,id,category,referenceId,btn} of quickConnectorRows) {
                btn.hidden=!enabled || (id==="gmail" && !local);
                if (btn.hidden) continue;
                const hostedDrive=id==="google-drive" && hostedDriveConfigured();
                const hint=hostedDrive ? (hostedDrivePending?"Checking availability…":!hostedDriveState?"Status unavailable · View details":
                    hostedDriveState.connected?"Connected for this login":"Connect with Google · Choose file") :
                    local ? (sessionConnectors.has(name)?"Connected for this tab":"Configure locally · Read-only") :
                    "Service unavailable here · View details";
                btn.querySelector("small").textContent=hint;
                btn.title=hint;
                const mark=workspacePluginMark(referenceId,category);
                mark.classList.add("composer-provider-mark");
                btn.firstElementChild.replaceWith(mark);
            }
        }
        draw();
        if (!isEnabled()) return;
        // Only first menu opening lazily loads existing same-origin assets.
        // No off-origin connector request or automatic sign-in.
        void loadWorkspaceReference().then(()=>{if (!attachmentMenu.hidden && !workspaceSessionBlocked) draw()});
        if (hostedDriveConfigured()) {
            const check=refreshHostedDriveState();draw();
            void check.then(()=>{if (!attachmentMenu.hidden && !workspaceSessionBlocked)draw()});
        }
    };
    tool("Plugins and integrations","Browse ChatTPG tools and check availability","plugins",()=>pluginsBtn.click());
    const classic = button("Switch layout",async () => {
        apps.hidden=true;
        const workDefault = window.prefs.workspace === "Work";
        await savePreferences({classicTabs:!(window.prefs.classicTabs || workDefault),
            ...(workDefault ? {workspace:"Chat"} : {})});
    });
    apps.append(classic);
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
        ["envelope", "Draft a follow-up email"],
        ["space", "Create a presentation about solar energy"],
        ["reminder", "Help me plan my week"]
    ];
    const suggestionsForWork = [
        ["space","Create a PDF study roadmap for Python and SQL."],
        ["space","Create a spreadsheet for my monthly budget."],
        ["space","Create a presentation about sustainable energy."]
    ];
    const tempSettings = button("", () => {
        const d = modal("Temporary chat settings");
        d.classList.add("temporary-settings-popover");
        tempSettings.setAttribute("aria-expanded","true");
        d.addEventListener("close",()=>{
            tempSettings.setAttribute("aria-expanded","false");
            if (!tempSettings.hidden && !document.documentElement.classList.contains("workspace-session-required")) tempSettings.focus({preventScroll:true});
        },{once:true});
        for (const [mode,name,hint] of [[true,"Personalized","Use your instructions and relevant saved memories."],
            [false,"Unpersonalized","Ignore your instructions and memories."]]) {
            const choose = button(name,async()=>{
                const epoch = threadEpoch;
                for (const control of d.querySelectorAll("button")) control.disabled = true;
                try {
                    await window.prefsReady;
                    await savePreferences({temporaryPersonalized:mode});
                    if (activeThreadId === "__temp__" && epoch === threadEpoch) {
                        window.tempPersonalized=mode;
                        syncShell();
                    }
                    if (d.open) d.close();
                } catch {
                    // Keep the current privacy mode unchanged if persistence fails.
                    if (d.open) for (const control of d.querySelectorAll("button")) control.disabled = false;
                }
            }, "temp-option"+(mode === !!window.tempPersonalized ? " selected" : ""));
            choose.setAttribute("aria-pressed",String(mode === !!window.tempPersonalized));
            choose.append(make("small",hint));
            d.append(choose);
        }
        d.append(make("p","ChatTPG remembers your choice for future Temporary chats on this account."));
        d.append(button("Done",()=>d.close(),"confirm"));
        d.showModal();
    },"temp-options");
    tempSettings.setAttribute("aria-haspopup","dialog");
    tempSettings.setAttribute("aria-expanded","false");
    const keep = button("Save chat",async () => {
        if (activeSendingTurn() || !visibleMessages.length) return;
        const d = modal("Save this chat?");
        d.append(make("p","A copy of the text will appear in your chat history. Attachments and source cards are excluded."));
        const confirm = button("Save chat",async () => {
            confirm.disabled=true;
            try {
                const {id}=await post("conversations",{action:"save-temporary",messages:visibleMessages.map(({role,content})=>({role,content}))});
                d.close();
                await loadConversations();
                await switchThread(id);
            } catch (error) {confirm.disabled=false; d.append(make("p",error.message));}
        },"confirm");
        d.append(button("Cancel",()=>d.close()),confirm);
        d.showModal();
    },"temp-options");
    temp.before(tempSettings,keep);
    let greeting = 0;
    window.syncShell = () => {
        projectFileTool.hidden = !activeProject();
        const draft = activeThreadId === "__draft__";
        const temporary = activeThreadId === "__temp__";
        const dot = activeThreadId === "dot";
        const isHome = document.body.classList.contains("is-empty-home");
        const separate = Boolean(window.prefs?.classicTabs || window.prefs?.workspace === "Work");
        if (!separate) {
            workMode = "chat";
            for (const b of document.querySelectorAll("[data-work-mode]")) {
                b.classList.toggle("is-active", b.dataset.workMode === "chat");
                b.setAttribute("aria-selected",String(b.dataset.workMode === "chat"));
            }
        }
        refreshStudy();refreshPlan();
        classic.textContent = separate ? "Combine Chat and Work" : "Show Chat and Work tabs";
        const work = separate && draft && isHome && workMode === "work";
        document.body.classList.toggle("classic-tabs",separate);
        tempSettings.hidden = !temporary || !isHome;
        tempSettings.textContent = window.tempPersonalized ? "Personalized ⌄" : "Unpersonalized ⌄";
        keep.hidden = !temporary || !visibleMessages.length || !!activeSendingTurn();
        const active = !draft && !temporary && !dot;
        document.body.classList.toggle("work-home", work);
        document.body.classList.toggle("temp-home", temporary);
        newChatBtn.classList.toggle("is-active", draft || temporary);
        threadHeaderTitle.hidden = !active;
        $("#mode-switch").hidden = !(separate && draft && isHome);
        shareThread.hidden = !active;
        temp.hidden = !(draft || temporary);
        temp.title = temporary ? "Exit temporary chat" : "Temporary chat";
        temp.setAttribute("aria-label", temp.title);
        workBar.hidden = !work && !(draft && window.draftProject);
        projectBtn.textContent = window.draftProject || "Choose project";
        projectBtn.prepend(icon("space"));
        label.textContent = work && label.dataset.id ? label.dataset.id : label.dataset.effort || "Instant";
        if (!input.disabled || !chatReady) input.placeholder = work ? "Work with ChatTPG" : dot ? "Send a message" : "Ask ChatTPG";
        const name = window.prefs?.nickname?.trim() || window.account?.name?.split(" ")[0];
        const greetings = name ? ["Where should we begin?", "How can I help, " + name + "?", "Good to see you, " + name + "."] :
            ["Where should we begin?", "What’s on your mind today?", "How can I help?"];
        $("#home-hero-title").textContent = temporary ? "Temporary chat" : work ? "What should we work on?" : greetings[greeting % greetings.length];
        $("#home-hero-sub").hidden = !temporary;
        $("#home-hero-sub").textContent = window.tempPersonalized
            ? "This chat can use your memories and instructions. It won’t appear in history unless saved."
            : "This chat ignores memories and instructions. It won’t appear in history unless saved." ;
        $("#home-hero-sub").title = "Your model provider’s retention policy still applies.";
        const suggestionKey = work ? "dismissed-work-suggestions" : "dismissed-chat-suggestions";
        const dismissed = read(suggestionKey,[]);
        const available = (work ? suggestionsForWork : suggestionsForChat).filter(([,title])=>!Array.isArray(dismissed)||!dismissed.includes(title));
        suggestions.hidden = !draft || !isHome || window.prefs?.suggestions === false;
        if (!suggestions.hidden) {
            suggestions.replaceChildren(...available.map(([symbol,title]) => {
                const choice = button(title, () => {setInput(input.value.trim() ? input.value + "\n" + title : title);},"suggestion-choice");
                choice.dataset.symbol = symbol;
                choice.prepend(icon(symbol));
                const dismiss = button("×",()=>{
                    save(suggestionKey,[...(Array.isArray(dismissed)?dismissed:[]),title]);
                    syncShell();
                    const visibleTarget = mobileCall.matches ? $(".phone-tips") : suggestions;
                    visibleTarget?.querySelector(".suggestion-dismiss,.suggestion-restore")?.focus({preventScroll:true});
                },"suggestion-dismiss");
                dismiss.setAttribute("aria-label","Dismiss suggestion: "+title);
                dismiss.title="Dismiss suggestion";
                const row = make("div","","home-suggestion-row");
                row.append(choice,dismiss);
                return row;
            }));
            if (Array.isArray(dismissed) && dismissed.length) suggestions.append(button("Restore suggestions",()=>{
                save(suggestionKey,[]);syncShell();
            },"suggestion-restore"));
        }
        window.refreshPhone?.();
        syncVoiceButton();
        resizeComposer();
    };
    for (const b of document.querySelectorAll("[data-work-mode]")) b.addEventListener("click", syncShell);
    newChatBtn.addEventListener("click", () => {greeting++; syncShell();});
    window.addEventListener("prefchange", syncShell);
    window.addEventListener("threadchange", () => {
        const url = new URL(location.href);
        // Launch shortcuts are one-shot. Preserve the actual conversation on refresh.
        url.searchParams.delete("view");
        if (!["__temp__","__draft__"].includes(activeThreadId)) url.searchParams.set("thread",activeThreadId);
        else url.searchParams.delete("thread");
        history.replaceState(null, "", url);
    });
    window.addEventListener("DOMContentLoaded", async () => {
        await window.prefsReady;
        document.body.classList.toggle("sidebar-collapsed", !!read("collapsed", false));
        renderPins();
        if (!savedTheme && !window.prefs?.theme) applyTheme("light");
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
        actions.append(makeActionButton("#icon-envelope", "Draft email", () => window.emailDraft(text)));
        const message = visibleMessages[index];
        const sourceThread = activeThreadId;
        const meta = threadListData.find(item => item.id === sourceThread);
        if (message?.id && meta?.mode === "chat" && !meta.locked) {
            const branch = makeActionButton("#icon-newchat", "Branch from here", async () => {
                if (activeCall || activeSendingTurn())
                    return showTurnStatus("Finish or stop the current turn before branching.", true);
                branch.disabled = true;
                const epoch = threadEpoch;
                try {
                    const data = await post("conversations", {action:"branch", id:sourceThread, replyId:message.id});
                    await loadConversations();
                    if (epoch === threadEpoch && activeThreadId === sourceThread) {
                        await switchThread(data.id);
                        input.focus();
                    }
                } catch (error) {
                    if (epoch === threadEpoch) showTurnStatus(error.message, true);
                } finally { branch.disabled = false; }
            });
            branch.title = "New private chat with messages and file references through this reply";
            actions.append(branch);
            const project = (window.projectCatalog || []).find(p => p.name === meta.space);
            if (project && message.role === "assistant" && message.content) {
                const saveSource = makeActionButton("#icon-space", "Save reply to project sources", () => {
                    const d=modal("Save reply to project sources");
                    d.append(make("p", "Save a private text copy of this reply in “"+project.name+"”. It will appear in project files and Space; it will not be automatically attached."));
                    const footer=make("footer"), status=make("p");
                    status.setAttribute("role","status");
                    const saveBtn=button("Save",async()=>{
                        if (activeThreadId !== sourceThread) {status.textContent="The conversation changed. Reopen the reply.";return;}
                        saveBtn.disabled=true;
                        try {
                            const result=await post("workspace",{action:"project-file-save-response",projectId:project.id,
                                threadId:sourceThread,replyId:message.id,expectedText:message.content});
                            d.close();
                            showTurnStatus("Saved to project sources: "+result.name);
                        } catch(error) {status.textContent=error.message;}
                        finally {saveBtn.disabled=false;}
                    },"confirm");
                    footer.append(button("Cancel",()=>d.close()),saveBtn);
                    d.append(status,footer);d.showModal();
                });
                actions.append(saveSource);
            }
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
