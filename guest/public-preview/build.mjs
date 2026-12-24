/** Render build: package only the HTML-shell and its reviewed browser assets. Never serve the repo. */
import {copyFileSync,lstatSync,mkdirSync,readFileSync,writeFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {dirname,join,resolve} from "node:path";
import {fileURLToPath} from "node:url";
const root=fileURLToPath(new URL("../../",import.meta.url));
const dir=resolve(root,"public-preview-dist");
const web=join(dir,"oxygen-app");
const chatOrigin=process.env.OXYGEN_PUBLIC_CHAT_ORIGIN || "";
const micMode=process.env.OXYGEN_PUBLIC_MIC_MODE || "";
const firebaseEntry=process.env.OXYGEN_PUBLIC_FIREBASE_ENTRY || "";
const guestFiles=process.env.OXYGEN_PUBLIC_GUEST_FILES || "";
if(guestFiles && guestFiles!=="bounded") throw Error("Unexpected public guest file configuration");
const authHost="https://oxygen-public-text-api.onrender.com";
if(firebaseEntry && firebaseEntry!=="pilot") throw Error("Unexpected public account pilot configuration");
if(micMode && (!chatOrigin || !["final","draft"].includes(micMode))) throw Error("Unexpected public Mic build mode");
if(chatOrigin && chatOrigin!=="https://oxygen-public-text-api.onrender.com") throw Error("Unexpected public text origin");
const base="guest/before-login/", overlay="guest/oxygen-private-preview/ui/";
const categoryIcons = ["featured","new-and-noteworthy","small-business","real-estate","productivity","creativity","developer-tools","sales-curated","marketing","legal","accounting","business-and-operations","data-and-analytics","communication","education-and-research","scientific-research","security","finance","healthcare","travel","other"];
const assets=[
  ...categoryIcons.map(x=>"assets/plugin-category-icons/"+x+".png"),
  "assets/oxygen-mark.svg","assets/github-mark.svg","assets/google-drive.png",
  ...["cal-com","figma","hugging-face","linear","neon","netlify","posthog","redis","clickup","framer","supabase","vercel"].map(x=>"assets/plugin-logos/"+x+".svg"),
  "assets/plugin-logos/firecrawl.png","assets/plugin-logos/metabase.png","assets/plugin-logos/prisma.png",
  "assets/plugin-logos/mongodb-atlas.png","assets/plugin-logos/pinecone.png","assets/plugin-logos/trello.png","assets/plugin-logos/airtable.png",
  "data/ui-text.js","data/plugin-catalog.js","data/plugin-logo-registry.js",
  ...["connector-marks","core","sidebar","dialogs","composer","settings","images","plugins",
    "navigation","demo-auth","reply-actions"].map(x=>"scripts/"+x+".js")
];
// Keep logo delivery small and deterministic. Never crawl a directory or download at build time.
const marks=assets.filter(x=>x.startsWith("assets/plugin-logos/"));
const rows=[...readFileSync(join(root,base,"data/plugin-logo-registry.js"),"utf8")
  .matchAll(/^  Object\.freeze\((\{"id":.+\})\),$/gm)].map(m=>JSON.parse(m[1]));
const reviewed=new Map(rows.map(row=>[row.path,row.sha256]));
if(marks.length+2>64 || new Set(marks).size!==marks.length || marks.length!==reviewed.size ||
    rows.length!==reviewed.size || new Set(rows.map(x=>x.id)).size!==rows.length) throw Error("Review logo registry size and IDs");
let markBytes=0;
for(const name of marks) {
  const path=join(root,base,name), st=lstatSync(path);
  if(!st.isFile() || st.size>256*1024 || (markBytes+=st.size)>4*1024*1024 ||
      createHash("sha256").update(readFileSync(path)).digest("hex")!==reviewed.get("./"+name))
    throw Error("Review bundled logo file: "+name);
}
mkdirSync(dir); // refuse existing output rather than co-mingling previous files
function copy(src,target) {
  if (!lstatSync(join(root,src)).isFile()) throw Error("Not a regular static input: "+src);
  mkdirSync(dirname(target),{recursive:true});
  copyFileSync(join(root,src),target);
}
for(const asset of assets) copy(base+asset,join(web,asset));
for(const asset of ["styles/oxygen.css","scripts/chooser-preview.js"]) copy(overlay+asset,join(web,asset));
copy("guest/public-preview/public-demo.js",join(web,"scripts/public-demo.js"));
if(firebaseEntry) {
  copy("guest/public-preview/firebase-pilot.css",join(web,"styles/firebase-pilot.css"));
  const settings=join(web,"scripts/settings.js");
  const source=readFileSync(settings,"utf8");
  const demo="The login preview is a demo. No account settings are connected.";
  if(source.split(demo).length!==2) throw Error("Public pilot Settings input changed");
  writeFileSync(settings,source.replace(demo,"Verified email sign-in is available only to the approved pilot inbox. Guest settings stay in this browser."));
}
copy("guest/public-preview/public-responsive.css",join(web,"styles","public-responsive.css"));
copy("guest/public-preview/public-responsive.js",join(web,"scripts","public-responsive.js"));
copy("guest/public-preview/public-features.js",join(web,"scripts","public-features.js"));
if(chatOrigin) copy("guest/public-preview/public-text.js",join(web,"scripts/public-text.js"));
if(micMode) {
  for(const filename of ["public-mic.js","public-mic-worklet.js"]) copy("guest/public-preview/"+filename,join(web,"scripts",filename));
  copy("guest/public-preview/public-mic.css",join(web,"styles","public-mic.css"));
  const settings=join(web,"scripts","settings.js");
  const old=readFileSync(settings,"utf8").replaceAll("\r\n","\n");
  const phrase="Dictation preferences do not change the interface. This preview does not use your microphone.";
  const anchor='  const resetLocale=textNode("button",uiText("Reset interface language"));';
  if(old.split(phrase).length!==2 || old.split(anchor).length!==2) throw Error("Public Settings inputs changed");
  writeFileSync(settings,old.replace(phrase,"Public dictation detects the language automatically. This stored preference does not change recognition.")
    .replace(anchor,'  general.querySelector("#guest-language").disabled=true;\n'+anchor));
}

let html=readFileSync(join(root,overlay,"index.html"),"utf8").replaceAll("\r\n","\n");
function replaceOnce(old,next){
  const pieces=html.split(old);
  if(pieces.length!==2) throw Error("Public-shell input changed: "+old);
  html=pieces.join(next);
}
replaceOnce("Private ChatTPG Chat and microphone pilot. No real account flows.",
            "Public ChatTPG design demo. No real chat, microphone, account, or web search.");
replaceOnce("connect-src 'self';","connect-src "+(chatOrigin || "'none'")+"; frame-src 'none'; worker-src 'none';");
replaceOnce("<title>ChatTPG Preview</title>","<title>ChatTPG · Public demo</title>");
replaceOnce('width=device-width,initial-scale=1,viewport-fit=cover',
            'width=device-width,initial-scale=1,viewport-fit=cover,interactive-widget=resizes-content');
replaceOnce('<link rel="stylesheet" href="./styles/oxygen.css">',
            '<link rel="stylesheet" href="./styles/oxygen.css">\n<link rel="stylesheet" href="./styles/public-responsive.css">');
replaceOnce('<span data-oxygen-text="Private test · Chat &amp; Mic">Private test · Chat &amp; Mic</span>',"Public demo");
replaceOnce("Private test. Use public test messages only.",
            "Demo only. Live Chat, Mic, web search and accounts are off. Drafts stay in this tab.");
replaceOnce(' aria-label="Start dictation" aria-pressed="false" title="Start dictation"',
            ' aria-label="Dictation unavailable in public demo" aria-pressed="false" title="Dictation unavailable in public demo" disabled');
replaceOnce(' aria-label="Start Voice" title="Start Voice"',
            ' aria-label="Voice unavailable in public demo" title="Voice unavailable in public demo" disabled');
replaceOnce('<script src="/mic-preview.js" defer></script>\n<script src="./scripts/pilot-mic-dialog.js" defer></script>\n<script src="./scripts/oxygen-text-chat.js" defer></script>',
            '<script src="./scripts/public-demo.js"></script>');
replaceOnce('            <section id="mic-inline"','            <!-- public preview: audio controls omitted -->\n            <section id="mic-inline"');
if(chatOrigin) {
  replaceOnce("Public ChatTPG design demo. No real chat, microphone, account, or web search.",
              "Public ChatTPG text chat preview. Mic, accounts and search are off.");
  replaceOnce('<form class="composer" id="composer" aria-label="Ask ChatTPG">',
    '<form class="composer public-guest-composer" id="composer" aria-label="Ask ChatTPG">');
  replaceOnce('<h3 class="guest-tools-label">','<a id="public-data-use" class="nav-item" href="#?panel=data-use" data-panel="data-use">Privacy and data use</a><h3 class="guest-tools-label">');
  replaceOnce("Demo only. Live Chat, Mic, web search and accounts are off. Drafts stay in this tab.",
              "Limited public Chat preview. Mic, web search and accounts are off.");
  replaceOnce('<script src="./scripts/public-demo.js"></script>',
              '<script src="./scripts/public-demo.js"></script>\n<script src="./scripts/public-text.js"></script>');
}
const start=html.indexOf('            <section id="mic-inline"');
const end=html.indexOf("          </form>",start);
if(start<0 || end<=start) throw Error("Missing private audio controls");
html=html.slice(0,start)+(micMode?readFileSync(join(root,"guest/public-preview/public-mic.html"),"utf8").replaceAll("\r\n","\n"):"")+html.slice(end);
if(micMode) {
  replaceOnce('<body class="sidebar-closed">','<body class="sidebar-closed" data-public-mic-mode="'+micMode+'">');
  replaceOnce('<link rel="stylesheet" href="./styles/oxygen.css">',
              '<link rel="stylesheet" href="./styles/oxygen.css">\n<link rel="stylesheet" href="./styles/public-mic.css">');
  replaceOnce(' aria-label="Dictation unavailable in public demo" aria-pressed="false" title="Dictation unavailable in public demo" disabled',
              ' aria-label="Start dictation" aria-pressed="false" title="Start dictation"');
  replaceOnce("Public ChatTPG text chat preview. Mic, accounts and search are off.",
              "Public ChatTPG Chat and dictation preview. Accounts and search are off.");
  replaceOnce("Limited public Chat preview. Mic, web search and accounts are off.",
              "Limited public Chat and dictation. Voice calls, web search and accounts are off.");
  replaceOnce('</body>','<script src="./scripts/public-mic.js"></script>\n</body>');
}
replaceOnce('</body>','<script src="./scripts/public-features.js"></script>\n<script src="./scripts/public-responsive.js"></script>\n</body>');
if(guestFiles) replaceOnce('<body class="sidebar-closed"','<body class="sidebar-closed" data-guest-files="bounded"');
if(firebaseEntry) {
  replaceOnce('<link rel="stylesheet" href="./styles/oxygen.css">',
              '<link rel="stylesheet" href="./styles/oxygen.css">\n<link rel="stylesheet" href="./styles/firebase-pilot.css">');
  replaceOnce('<section class="demo-auth-card">','<section class="demo-auth-card" data-verified-pilot-entry>');
  replaceOnce('aria-labelledby="demo-auth-title" aria-describedby="demo-auth-copy"',
              'aria-labelledby="demo-auth-title" aria-describedby="verified-pilot-description"');
  replaceOnce('<div id="demo-auth-choice" class="demo-auth-choice">',
    '<section id="verified-pilot-entry" aria-label="Verified ChatTPG pilot account">'
    +'<p id="verified-pilot-description">This separate email sign-in is for the approved pilot inbox. It does not log you into main ChatTPG.</p>'
    +'<a class="pill primary" rel="noreferrer" href="'+authHost+'/oxygen-account/login">Log in with email</a>'
    +'<a class="pill" rel="noreferrer" href="'+authHost+'/oxygen-account/signup">Create a preview account</a>'
    +'<p>Google, Apple, Microsoft, phone and QR are not connected.</p></section>'
    +'<div id="demo-auth-choice" class="demo-auth-choice" inert>');
  replaceOnce('<section id="demo-auth-step" class="demo-auth-step"','<section id="demo-auth-step" class="demo-auth-step" inert');
  html=html.replaceAll("No real chat, microphone, account, or web search.", "Chat, dictation and web search are off in this build. Separate account pilot link only.")
    .replaceAll("Mic, accounts and search are off.","Mic and search are off. Separate approved account pilot available.")
    .replaceAll("Mic, web search and accounts are off.","Mic and web search are off. Separate approved account pilot available.")
    .replaceAll("Accounts and search are off.","Search is off. Separate approved account pilot available.")
    .replaceAll("Voice calls, web search and accounts are off.","Voice calls and web search are off. Separate approved account pilot available.")
    .replaceAll("Live Chat, Mic, web search and accounts are off.","Live Chat, Mic and web search are off. Separate approved account pilot available.");
}
const scripts=[...html.matchAll(/<script src="([^"]+)"><\/script>/g)].map(x=>x[1]);
if(scripts.length!==assets.filter(x=>x.endsWith(".js")).length+4+(chatOrigin?1:0)+(micMode?1:0)
    ||scripts.some(x=>!x.startsWith("./") || !lstatSync(join(web,x)).isFile())) throw Error("Unexpected scripts");
writeFileSync(join(web,"index.html"),html);
writeFileSync(join(dir,"index.html"),`<!doctype html><html lang="en"><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=/oxygen-app/"><meta name="viewport" content="width=device-width, initial-scale=1"><title>ChatTPG · Public demo</title><body><a href="/oxygen-app/">Open ChatTPG’s public demo</a></body></html>\n`);
console.log("Built allowlisted static-only ChatTPG demo at public-preview-dist/");
