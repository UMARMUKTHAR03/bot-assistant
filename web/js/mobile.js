// The compact shell uses the same actions, composer and active thread as desktop.
(() => {
    const phone = matchMedia("(max-width:42rem)");
    const $ = selector => document.querySelector(selector);
    const node = (tag, cls, text) => {
        const el = document.createElement(tag);
        el.className = cls;
        if (text) el.textContent = text;
        return el;
    };
    const shapes = {
        home:'<path d="M3 10 12 3l9 7v9a2 2 0 0 1-2 2h-4v-7H9v7H5a2 2 0 0 1-2-2Z"/>',
        dot:'<path d="M7 4a6 6 0 0 1 10 0q5 0 4 6 3 5-2 8-2 5-7 3-5 2-7-3-5-2-3-8Q1 4 7 4Z"/><path d="M10 10v1m4-1v1"/>',
        more:'<circle cx="7" cy="7" r="3.3"/><circle cx="17" cy="7" r="3.3"/><circle cx="7" cy="17" r="3.3"/><circle cx="17" cy="17" r="3.3"/>',
        folder:'<path d="M3 5q0-1 2-1h5l2 3h8q1 0 1 2v9q0 2-2 2H5q-2 0-2-2ZM3 10h18"/>',
        photo:'<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="9" cy="9" r="2"/><path d="m4 18 6-5 3 3 4-5 4 4"/>',
        clock:'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l-3 4"/>',
        code:'<rect x="2" y="3" width="20" height="18" rx="5"/><path d="m6 8 4 4-4 4m7 0h5"/>',
        voice:'<path d="M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4"/>',
        menu:'<path d="M4 8h16M4 15h9"/>',
        mail:'<rect x="2" y="5" width="20" height="14" rx="3"/><path d="m3 7 9 6 9-6"/>',
        slides:'<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M12 17v5M8 22h8M12 2v2"/>',
        week:'<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M4 10h16"/>'
    };
    const svg = name => {
        const el = document.createElementNS("http://www.w3.org/2000/svg","svg");
        el.setAttribute("viewBox","0 0 24 24");
        el.setAttribute("class","ui-icon");
        el.setAttribute("aria-hidden","true");
        el.innerHTML = shapes[name] || '<use href="#icon-'+name+'"/>';
        return el;
    };
    function control(label, icon, cb) {
        const el = node("button","phone-action");
        el.type = "button";
        el.setAttribute("aria-label",label);
        el.title = label;
        el.append(svg(icon));
        el.onclick = cb;
        return el;
    }
    const actions = {
        Space:["space","#e9af10",()=>openSpaceView("Suggested")],
        Projects:["folder","#17a8ed",()=>window.openProjects()],
        Images:["photo","#1e9df4",()=>openSpaceView("Images")],
        Scheduled:["clock","#9956eb",()=>$("#more-tasks-btn").click()],
        Codex:["code","#3074ff",()=>$("#more-coding-btn").click()],
        Plugins:["plugins","#10b99a",()=>sidebarPluginsBtn.click()],
        Customize:["sliders","#9956eb",()=>showPreferences("personalization")],
        Sites:["sidebar","#17a8ed",()=>openSpaceView("Sites")],
        Memory:["bulb","#e09521",()=>$("#more-memory-btn").click()],
        Slides:["slides","#f05948",()=>openSpaceView("Slides")],
        Sheets:["space","#19ad6b",()=>openSpaceView("Sheets")],
        Voice:["voice","#427ee5",()=>showPreferences("voice")],
        Search:["search","#8b65e1",()=>window.searchChats()],
        Skydive:["skydive","#3389eb",()=>window.openSkydive()],
        Diagnostics:["gear","#5778f2",()=>$("#more-diagnostics-btn").click()],
        "Model & API":["gear","#14a885",()=>window.openProvider()],
        Install:["sidebar","#5778f2",()=>window.openInstall()]
    };
    const toolLabel = name=>name==="Codex" ? "Coding workspace" : name;
    const nav = node("nav","phone-tabs");
    nav.setAttribute("aria-label","Main tabs");
    const more = node("section","phone-more");
    more.setAttribute("aria-label","More");
    more.hidden = true;
    const top = node("header","");
    top.append(control("Close More","menu",()=>leave()),control("Settings","gear",()=>run(()=>showPreferences("general"))));
    const grid = node("div","phone-grid");
    const hint = node("p","phone-pin-hint","Touch and hold a tool to pin it.");
    const finder = node("label","phone-finder");
    const query = node("input","");
    query.type = "search";
    query.placeholder = "Search";
    query.setAttribute("aria-label","Search tools");
    finder.append(svg("search"),query);
    more.append(top,grid,hint,finder);
    const editTabs=node("button","phone-edit-tabs","Edit favorites");
    editTabs.type="button"; editTabs.onclick=()=>void editFavorites(); top.append(editTabs);
    document.body.append(more,nav);
    const pinKey = "oxygen:tabs:"+(window.account?.storageKey || window.account?.email || "local");
    const normalizePins = list => Array.isArray(list) ? [...new Set(list.filter(k=>typeof k==="string" && Object.hasOwn(actions,k)))].slice(0,2) : [];
    let legacyPins=[];
    try {legacyPins=normalizePins(JSON.parse(localStorage.getItem(pinKey)));} catch {}
    let pinned=legacyPins, pinsBusy=false;
    function syncPins() {
        const off = window.prefs.compactMobileTabs === false;
        const displaced = off && (nav.contains(document.activeElement) || more.contains(document.activeElement));
        document.body.classList.toggle("compact-tabs-off",off);
        nav.hidden = off;
        if (off) {more.hidden=true;query.value="";}
        if (displaced && phone.matches) $("#sidebar-toggle")?.focus({preventScroll:true});
        pinned=window.prefs.mobileTabs===null ? legacyPins : normalizePins(window.prefs.mobileTabs);
        renderTabs();
    }
    window.addEventListener("prefchange",syncPins);
    window.prefsReady.then(syncPins);
    async function changePins(list) {
        await window.prefsReady;
        if(pinsBusy)return false;
        pinsBusy=true;
        try {
            await savePreferences({mobileTabs:normalizePins(list)});
            try{localStorage.removeItem(pinKey);}catch{}
            legacyPins=[];
            return true;
        }catch{return false;}finally{pinsBusy=false;}
    }
    async function pinMenu(name) {
        await window.prefsReady;
        const popup=prefDialog(toolLabel(name));
        const option=(text,list)=>popup.append(prefButton(text,async()=>{if(await changePins(list))popup.close();}));
        if(pinned.includes(name)) {
            option("Unpin from tab bar",pinned.filter(k=>k!==name));
            if(pinned.length===2)option("Move "+(pinned[0]===name?"later":"earlier"),[...pinned].reverse());
        }else if(pinned.length<2)option("Pin to tab bar",[...pinned,name]);
        else for(const old of pinned)option("Replace "+toolLabel(old),pinned.map(k=>k===old?name:k));
    }
    async function editFavorites(){
        await window.prefsReady;
        const popup=prefDialog("Edit favorites");
        let draft=[...pinned];
        const body=node("div","phone-favorites-editor");
        const status=node("p","","Choose up to two shortcuts. Changes apply when saved.");status.setAttribute("role","status");
        const saveBtn=prefButton("Save favorites",async()=>{
            popup.querySelectorAll("button").forEach(b=>b.disabled=true);
            if(await changePins(draft))popup.close();else popup.querySelectorAll("button").forEach(b=>b.disabled=false);
        });
        const cancel=prefButton("Cancel",()=>popup.close());
        function draw(focusLabel){
            body.replaceChildren();
            if(!draft.length)body.append(node("p","","No favorites pinned."));
            draft.forEach((name,i)=>{
                const line=node("div","phone-favorite-row");line.append(node("strong","",toolLabel(name)));
                const remove=prefButton("Unpin "+name,()=>{draft=draft.filter(k=>k!==name);draw("Pin "+name);});line.append(remove);
                if(draft.length===2){const label="Move "+name+" "+(i===0?"later":"earlier");const move=prefButton(label,()=>{draft.reverse();draw("Move "+name+" "+(i===0?"earlier":"later"));});line.append(move);}
                body.append(line);
            });
            const options=node("div","phone-favorites-options");
            if(draft.length<2){
                for(const name of Object.keys(actions))if(!draft.includes(name)) options.append(prefButton("Pin "+name,()=>{draft.push(name);draw("Unpin "+name);}));
            }else options.append(node("p","","Both shortcut slots are filled. Unpin one to add another."));
            body.append(options);
            if(focusLabel){const target=[...body.querySelectorAll("button")].find(b=>b.textContent===focusLabel);(target||saveBtn).focus({preventScroll:true});}
        }
        popup.append(status,body,cancel,saveBtn);draw();
    }
    function longPress(el,name) {
        let timer, suppress=false;
        const cancel = () => clearTimeout(timer);
        const menu = () => {
            cancel();
            if (!suppress) pinMenu(name);
            suppress=true;
        };
        el.onpointerdown = e => {
            suppress=false;
            if (e.button===0) timer=setTimeout(menu,500);
        };
        el.onpointerup=el.onpointerleave=el.onpointercancel=cancel;
        el.oncontextmenu=e=>{e.preventDefault();menu();};
        el.addEventListener("click",e=>{
            if (suppress && e.detail) {e.preventDefault();e.stopImmediatePropagation();}
            suppress=false;
        },true);
    }
    function leave() {
        more.hidden=true;
        query.value="";
        renderTabs();
    }
    function run(cb) {
        leave();
        closeMobileSidebar();
        closeSpaceView();
        cb();
    }
    function tiles() {
        grid.replaceChildren();
        for (const [name,[icon,color,cb]] of Object.entries(actions)) {
            if (!(name+" "+toolLabel(name)).toLowerCase().includes(query.value.trim().toLowerCase())) continue;
            const tile=control(toolLabel(name),icon,()=>run(cb));
            tile.prepend(node("span","",toolLabel(name)));
            tile.style.setProperty("--tile",color);
            longPress(tile,name);
            grid.append(tile);
        }
        if (!grid.children.length) grid.append(node("p","","No tools found"));
    }
    query.oninput=tiles;
    function toggleMore() {
        closeMobileSidebar();
        more.hidden=!more.hidden;
        query.value="";
        tiles();
        renderTabs();
    }
    // A bottom-bar TOD entry, when enabled, is another launcher for the same
    // call. Keep its small marker on that entry only and do not redraw tabs
    // or change the selected workspace when a media callback arrives.
    window.syncTodTabCallIndicator = () => {
        const tab = nav.querySelector(".phone-tod-tab");
        if (!tab) return;
        const badge = tab.querySelector(".phone-tod-call");
        const active = dotModeBtn.hasAttribute("data-active-call");
        badge.hidden = !active;
        tab.setAttribute("aria-label",active ? dotModeBtn.getAttribute("aria-label") : assistantName);
        tab.title = active ? dotModeBtn.title : assistantName;
    };
    function renderTabs() {
        const home=control("Home","home",()=>run(()=>{if(activeThreadId==="dot") newChatBtn.click();}));
        const dot=control(assistantName,"dot",()=>run(()=>dotModeBtn.click()));
        dot.classList.add("phone-tod-tab");
        const badge=document.createElement("span");badge.className="phone-tod-call";badge.hidden=true;
        badge.setAttribute("aria-hidden","true");badge.append(svg("phone"));dot.append(badge);
        const browse=control("More","more",toggleMore);
        const selected=!more.hidden ? browse : activeThreadId==="dot" ? dot : home;
        selected.setAttribute("aria-current","page");
        nav.replaceChildren(home,dot);
        for (const name of pinned) {
            const [icon,,cb]=actions[name];
            const tab=control(toolLabel(name),icon,()=>run(cb));
            longPress(tab,name);
            nav.append(tab);
        }
        nav.append(browse);
        window.syncTodTabCallIndicator();
    }
    const threadMore=control("Chat actions","more",event=>{
        event.stopPropagation();
        const meta=threadListData.find(c=>c.id===activeThreadId);
        if(meta)openThreadContextMenu(meta,threadMore);
    });
    threadMore.id="phone-chat-more";
    threadMore.hidden=true;
    threadMore.setAttribute("aria-controls","thread-context-menu");
    threadMore.setAttribute("aria-expanded","false");
    $(".header-actions").append(threadMore);
    const startVoice=control("Start Voice","voice",()=>callOpen.click());
    startVoice.id="phone-voice";
    $(".header-actions").append(startVoice);
    const intro=node("section","phone-intro");
    $(".chat").append(intro);
    const title=node("h1","","Happy "+new Intl.DateTimeFormat(undefined,{weekday:"long"}).format(new Date()));
    const subtitle=node("p","","What’s on your mind today?");
    const tips=node("div","phone-tips");
    intro.append(title,subtitle,tips);
    const toggle=$("#sidebar-toggle");
    const stack=$(".composer-stack");
    let holdingExpandedTap=false, tapFallback;
    const syncInput=()=>{
        // A tap from the editor to another composer control can move focus
        // before Chromium dispatches its click. Freeze only an already expanded
        // layout for that gesture, not ordinary keyboard focus or collapsed taps.
        const expanded=document.activeElement===input || holdingExpandedTap || !!input.value || !!selectedFiles.length ||
            !$("#dictation-bar").hidden || !$("#reply-preview").hidden || !$(".model-select").hidden;
        stack.classList.toggle("phone-expanded",expanded);
        const keyboardOpen=window.visualViewport && window.visualViewport.scale===1 &&
            innerHeight-window.visualViewport.height>120;
        // Keep the saved chat's bottom navigation only while the keyboard
        // and composer controls are inactive. Recompute padding after state
        // changes, including desktop viewport and mobile keyboard rotation.
        const inComposer=document.activeElement===input || holdingExpandedTap || keyboardOpen ||
            !$("#dictation-bar").hidden || !$(".model-select").hidden || !$("#attachment-menu").hidden;
        const changed=document.body.classList.contains("phone-composer-engaged")!==Boolean(inComposer);
        document.body.classList.toggle("phone-composer-engaged",Boolean(inComposer));
        if(changed)requestAnimationFrame(resizeComposer);
        if (phone.matches && activeThreadId==="__draft__" && !input.disabled) input.placeholder="Ask anything";
        document.body.classList.toggle("editing-draft", expanded && activeThreadId==="__draft__");
        startVoice.disabled=!chatReady || input.disabled;
    };
    const releaseTap=()=>{
        clearTimeout(tapFallback);
        if (!holdingExpandedTap) return;
        holdingExpandedTap=false;
        syncInput();
    };
    stack.addEventListener("pointerdown",event=>{
        if (!phone.matches || event.button!==0 || !stack.classList.contains("phone-expanded")) return;
        clearTimeout(tapFallback);
        holdingExpandedTap=true;
    },true);
    // A touch click can follow pointerup/focus in a later browser task. Keep
    // the fallback short for gestures whose click is canceled (e.g. dragging).
    window.addEventListener("pointerup",()=>{
        if (holdingExpandedTap) tapFallback=setTimeout(releaseTap,400);
    },true);
    window.addEventListener("pointercancel",releaseTap,true);
    stack.addEventListener("click",()=>requestAnimationFrame(releaseTap));
    window.visualViewport?.addEventListener("resize",syncInput);
    input.addEventListener("input",syncInput);
    stack.addEventListener("focusin",syncInput);
    stack.addEventListener("focusout",()=>requestAnimationFrame(syncInput));
    new MutationObserver(syncInput).observe(stack,{attributes:true,attributeFilter:["hidden","disabled"],subtree:true});
    window.refreshPhone=()=>{
        document.body.classList.toggle("phone-home",activeThreadId==="__draft__" && workMode!=="work");
        threadMore.hidden=!phone.matches || !threadListData.some(c=>c.id===activeThreadId) || activeThreadId==="dot";
        if (phone.matches) {
            title.textContent="Happy "+new Intl.DateTimeFormat(undefined,{weekday:"long"}).format(new Date())+(window.prefs?.nickname?.trim()?", "+window.prefs.nickname.trim():"");
            tips.replaceChildren();
            for (const item of $("#home-suggestions").querySelectorAll(".home-suggestion-row")) {
                const source=item.querySelector(".suggestion-choice");
                const name=source.textContent;
                const tip=control(name,({envelope:"mail",space:"slides",reminder:"week"})[source.dataset.symbol]||"mail",()=>source.click());
                tip.classList.add("suggestion-choice");
                tip.dataset.symbol=source.dataset.symbol;
                tip.append(name);
                const dismiss=control(item.querySelector(".suggestion-dismiss").getAttribute("aria-label"),"close",()=>item.querySelector(".suggestion-dismiss").click());
                dismiss.classList.add("suggestion-dismiss");
                const row=node("div","home-suggestion-row");
                row.append(tip,dismiss);tips.append(row);
            }
            const restore=$("#home-suggestions .suggestion-restore");
            if(restore){const button=node("button","suggestion-restore",restore.textContent);button.type="button";button.onclick=()=>restore.click();tips.append(button);}
            tips.hidden=$("#home-suggestions").hidden;
        }
        syncInput();
        renderTabs();
    };
    function adapt() {
        leave();
        toggle.replaceChildren(svg(phone.matches ? "menu":"sidebar"));
        $("#profile-identity").setAttribute("aria-controls",phone.matches ? "mobile-profile" : "call-panel");
        window.syncShell();
    }
    phone.addEventListener("change",adapt);
    window.addEventListener("threadchange",leave);
    document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!$("dialog[open]")) leave();});
    window.addEventListener("DOMContentLoaded",adapt);
})();
