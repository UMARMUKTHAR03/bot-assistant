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
        Sites:["sidebar","#f07945",()=>openSpaceView("Sites")],
        Memory:["bulb","#e09521",()=>$("#more-memory-btn").click()],
        Slides:["slides","#f05948",()=>openSpaceView("Slides")],
        Sheets:["space","#19ad6b",()=>openSpaceView("Sheets")],
        Voice:["voice","#427ee5",()=>showPreferences("voice")],
        Search:["search","#8b65e1",()=>window.searchChats()],
        Skydive:["skydive","#3389eb",()=>window.openSkydive()],
        "Model & API":["gear","#14a885",()=>window.openProvider()],
        Install:["sidebar","#5778f2",()=>window.openInstall()]
    };
    const nav = node("nav","phone-tabs");
    nav.setAttribute("aria-label","Main tabs");
    const more = node("section","phone-more");
    more.setAttribute("aria-label","More");
    more.hidden = true;
    const top = node("header","");
    top.append(control("Close More","menu",()=>leave()),control("Settings","gear",()=>run(()=>showPreferences("general"))));
    const grid = node("div","phone-grid");
    const hint = node("p","","Touch and hold a tool to pin it to the tab bar");
    const finder = node("label","phone-finder");
    const query = node("input","");
    query.type = "search";
    query.placeholder = "Search";
    query.setAttribute("aria-label","Search tools");
    finder.append(svg("search"),query);
    more.append(top,hint,grid,finder);
    document.body.append(more,nav);
    const pinKey = "oxygen:tabs:"+(window.account?.storageKey || window.account?.email || "local");
    let pinned = [];
    try {
        const list = JSON.parse(localStorage.getItem(pinKey));
        if (Array.isArray(list)) pinned = [...new Set(list.filter(k=>Object.hasOwn(actions,k)))].slice(0,2);
    } catch { /* Session-only shortcuts if storage is disabled. */ }
    function changePins(list) {
        pinned = list;
        try {localStorage.setItem(pinKey, JSON.stringify(list));} catch { /* still usable */ }
        renderTabs();
    }
    function pinMenu(name) {
        const popup = prefDialog(name);
        const option = (text,list)=>popup.append(prefButton(text,()=>{changePins(list);popup.close();}));
        if (pinned.includes(name)) option("Unpin from tab bar",pinned.filter(k=>k!==name));
        else if (pinned.length < 2) option("Pin to tab bar",[...pinned,name]);
        else for (const old of pinned) option("Replace "+old,pinned.map(k=>k===old ? name : k));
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
            if (!name.toLowerCase().includes(query.value.trim().toLowerCase())) continue;
            const tile=control(name,icon,()=>run(cb));
            tile.prepend(node("span","",name));
            tile.style.setProperty("--tile",color);
            longPress(tile,name);
            grid.append(tile);
        }
        if (!grid.children.length) grid.append(node("p","","No tools found"));
    }
    query.oninput=tiles;
    function renderTabs() {
        const home=control("Home","home",()=>run(()=>{if(activeThreadId==="dot") newChatBtn.click();}));
        const dot=control(assistantName,"dot",()=>run(()=>dotModeBtn.click()));
        const browse=control("More","more",()=>{
            more.hidden=!more.hidden;
            query.value="";
            tiles();
            renderTabs();
        });
        const selected=!more.hidden ? browse : activeThreadId==="dot" ? dot : home;
        selected.setAttribute("aria-current","page");
        nav.replaceChildren(home,dot);
        for (const name of pinned) {
            const [icon,,cb]=actions[name];
            const tab=control(name,icon,()=>run(cb));
            longPress(tab,name);
            nav.append(tab);
        }
        nav.append(browse);
    }
    const startVoice=control("Start Voice","voice",()=>callOpen.click());
    startVoice.id="phone-voice";
    $(".header-actions").append(startVoice);
    const intro=node("section","phone-intro");
    $(".chat").append(intro);
    const time=new Date().getHours();
    const greeting=time<12 ? "Good morning" : time<18 ? "Good afternoon" : "Good evening";
    const title=node("h1","",greeting+" 👋");
    const subtitle=node("p","","What are we tackling today?");
    const tips=node("div","phone-tips");
    intro.append(title,subtitle,tips);
    const toggle=$("#sidebar-toggle");
    const stack=$(".composer-stack");
    const syncInput=()=>{
        const expanded=stack.matches(":focus-within") || !!input.value || !!selectedFiles.length ||
            !$("#dictation-bar").hidden || !$("#reply-preview").hidden || !$(".model-select").hidden;
        stack.classList.toggle("phone-expanded",expanded);
        if (phone.matches && activeThreadId==="__draft__" && !input.disabled) input.placeholder="Ask anything";
        document.body.classList.toggle("editing-draft", expanded && activeThreadId==="__draft__");
        startVoice.disabled=!chatReady || input.disabled;
    };
    input.addEventListener("input",syncInput);
    stack.addEventListener("focusin",syncInput);
    stack.addEventListener("focusout",()=>requestAnimationFrame(syncInput));
    new MutationObserver(syncInput).observe(stack,{attributes:true,attributeFilter:["hidden","disabled"],subtree:true});
    window.refreshPhone=()=>{
        document.body.classList.toggle("phone-home",activeThreadId==="__draft__" && workMode!=="work");
        if (phone.matches) {
            tips.replaceChildren();
            for (const [index,source] of [...$("#home-suggestions").children].entries()) {
                const name=source.lastChild.textContent;
                const tip=control(name,["mail","slides","week"][index],()=>source.click());
                tip.append(name);
                tips.append(tip);
            }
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
