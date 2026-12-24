"use strict";

// Public capabilities only. No account status, endpoint credentials or unsupported catalog cards.
window.oxygenPluginDirectory = Object.freeze([
    {id:"github", name:"GitHub", group:"Connectors", icon:"github", kind:"Read-only access",
        summary:"List repositories you authorize.", detail:"When configured, the signed-in connector lists recent repositories with read-only Metadata permission. It does not clone, modify, or upload repositories."},
    {id:"google-drive", name:"Google Drive", guestName:"Google Drive™", group:"Connectors", icon:"folder", kind:"Read-only access",
        summary:"List the names of recent Drive files.", detail:"When configured, the signed-in connector lists file names with Drive metadata permission. It does not download or edit files."},
    {id:"gmail", name:"Gmail", group:"Connectors", icon:"mail", kind:"Read-only access",
        summary:"List your Gmail labels.", detail:"When configured, the signed-in connector uses Gmail labels permission. It does not read message bodies or send email."},
    {id:"google-calendar", name:"Google Calendar", group:"Connectors", icon:"calendar", kind:"Read-only access",
        summary:"View the names of your calendars.", detail:"When configured, the signed-in connector lists calendar names with read-only access. It does not add, edit, or delete events."},
    {id:"outlook", name:"Outlook Email", group:"Connectors", icon:"inbox", kind:"Read-only access",
        summary:"List recent Outlook subject lines.", detail:"When configured, the signed-in connector reads subject lines with Mail.ReadBasic. It does not open message bodies or send email."},
    {id:"web_search", name:"Web Search", group:"Workspace tools", icon:"globe", kind:"Built in",
        summary:"Find dated articles and reference sources.", detail:"Guest web search requires a host-configured search provider. In the signed-in workspace, built-in research also uses Wikipedia. Additional search providers require host configuration."},
    {id:"browser", name:"Assistant browser", group:"Workspace tools", icon:"panel", kind:"Workspace tool",
        summary:"Open the workspace’s Chromium browser.", detail:"The signed-in browser depends on the host’s Chromium installation. Opening these details does not start a browser session."},
    {id:"scheduler", name:"Reminders & Background Tasks", group:"Workspace tools", icon:"clock", kind:"Workspace tool",
        summary:"Create and review scheduled work.", detail:"Manage reminders and scheduled work in the workspace. Opening these details does not create or run a task."},
    {id:"voice_tts", name:"Multilingual Voice", group:"Workspace tools", icon:"voice", kind:"Workspace tool",
        summary:"Manage available text-to-speech voices.", detail:"Voice availability depends on the host and your settings. It is separate from guest browser dictation."},
    {id:"slack", name:"Slack Webhook", group:"Workspace tools", icon:"plugin", kind:"Host setup",
        summary:"Send explicitly requested messages to a configured channel.", detail:"Requires a Slack incoming webhook configured for the workspace or hosting environment. This page does not add a webhook or send anything to Slack."},
].map(Object.freeze));

// Secondary provider marks, used only with the named integration. See ../README.md.
const oxygenGlyphs = Object.freeze({
    info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/>',
    folder:'<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>',
    mail:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/>',
    inbox:'<path d="M20 12v6a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-6l3-7h10l3 7Z"/><path d="M4 12h5l1 2h4l1-2h5"/>',
    calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v5m8-5v5M3 10h18m-12 5h.01m5 0h.01"/>',
    globe:'<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
    panel:'<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M9 5v14"/>',
    clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    voice:'<path d="M4 10v4m4-8v12m4-15v18m4-15v12m4-8v4"/>',
    plugin:'<path d="M8 8V4m8 4V4M5 8h14m-1 0v3a6 6 0 0 1-12 0V8m6 9v4"/>',
    skill:'<path d="M12 3c.7 4.8 3 7.1 8 9-5 1.9-7.3 4.2-8 9-.7-4.8-3-7.1-8-9 5-1.9 7.3-4.2 8-9Z"/>',
});
// Original ChatTPG category artwork (not a publisher's logo). Only immutable,
 // locally bundled names can enter the image URL; no per-listing remote fetch.
const oxygenCategoryIcons = new Set(["featured","new-and-noteworthy","small-business","real-estate","productivity","creativity","developer-tools","sales-curated","marketing","legal","accounting","business-and-operations","data-and-analytics","communication","education-and-research","scientific-research","security","finance","healthcare","travel","other"]);
window.oxygenCategoryMark = function(id, category) {
    const mark = document.createElement("span");
    mark.className = "provider-mark provider-mark-category";
    mark.setAttribute("aria-hidden","true");
    mark.dataset.provider = id || "generic";
    mark.dataset.mark = "original-category";
    const img=document.createElement("img");
    img.alt="";
    img.src="./assets/plugin-category-icons/"+(oxygenCategoryIcons.has(category)?category:"other")+".png";
    mark.append(img);
    img.addEventListener("error",()=>{
        mark.textContent="i";
        mark.dataset.mark="category-image-unavailable";
    },{once:true});
    return mark;
};
const oxygenToolCategories = Object.freeze({github:"developer-tools",folder:"productivity",mail:"communication",inbox:"communication",calendar:"productivity",globe:"education-and-research",panel:"developer-tools",clock:"productivity",voice:"communication",plugin:"business-and-operations",skill:"education-and-research"});
window.oxygenDirectoryMark = function(entry, placement) {
    const mark = document.createElement("span");
    mark.className = "provider-mark";
    mark.setAttribute("aria-hidden","true");
    mark.dataset.provider = entry?.id || "generic";
    const source = entry?.id === "github" ? "./assets/github-mark.svg"
        : entry?.id === "google-drive" && ["guest-catalog","drive-action"].includes(placement) ? "./assets/google-drive.png" : "";
    function generic() {
        mark.classList.remove("provider-mark-official");
        mark.dataset.mark = "original";
        if (placement === "guest-catalog") {
            const fallback=window.oxygenCategoryMark(entry?.id,oxygenToolCategories[entry?.icon] || "other");
            mark.classList.add("provider-mark-category");
            mark.dataset.mark=fallback.dataset.mark;
            mark.replaceChildren(...fallback.childNodes);
            return;
        }
        const path = oxygenGlyphs[entry?.icon === "github" ? "info" : entry?.icon] || oxygenGlyphs.info;
        mark.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + path + '</svg>';
    }
    if (source) {
        const asset = document.createElement("img");
        asset.alt = "";
        asset.addEventListener("error",generic,{once:true});
        asset.src = source;
        mark.dataset.mark = "official";
        mark.classList.add("provider-mark-official");
        mark.append(asset);
    } else generic();
    return mark;
};
