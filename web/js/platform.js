(() => {
    const root = document.documentElement;
    const device = navigator.userAgentData?.platform || navigator.platform || "";
    const ios = /iPhone|iPod|iPad/i.test(navigator.userAgent) || /Mac/.test(device) && navigator.maxTouchPoints > 1;
    const mac = /Mac/.test(device) && !ios;
    const android = /Android/.test(navigator.userAgent);
    root.dataset.platform = ios ? "ios" : mac ? "mac" : android ? "android" : /Win/.test(device) ? "windows" : "web";
    const standalone = matchMedia("(display-mode: standalone)");
    const sync = () => root.classList.toggle("installed", standalone.matches || Boolean(navigator.standalone));
    standalone.addEventListener("change",sync);
    sync();
    let install;
    window.addEventListener("beforeinstallprompt",event => { event.preventDefault(); install = event; });
    window.addEventListener("appinstalled",() => {install = null;});
    if (isSecureContext && "serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(()=>{});
    window.openInstall = () => {
        const dialog = prefDialog("Install Oxygen");
        const details = prefNode("p");
        details.textContent = root.classList.contains("installed") ? "Oxygen is already running as an app."
            : ios ? "In Safari, tap Share, choose Add to Home Screen and turn on Open as Web App if shown."
            : android ? "In Chrome, open the menu, tap Add to Home screen and choose Install."
            : mac ? "In Safari, choose File → Add to Dock. In Chrome, use the install icon in the address bar."
            : "Open the browser menu in Edge or Chrome and choose Apps → Install Oxygen or Install page as app.";
        dialog.append(details, prefNode("p","Chats and calls need a connection. Keep the app open for microphone access."));
        if (install) dialog.append(prefButton("Install", async () => {
            const prompt = install;
            install = null;
            await prompt?.prompt();
            dialog.close();
        }));
    };
    document.querySelector("#dot-talk").onclick = () => document.querySelector("#call-open").click();
    document.querySelector("#dot-api").onclick = () => {
        document.querySelector("#assistant-menu").open = false;
        window.openProvider();
    };
})();
