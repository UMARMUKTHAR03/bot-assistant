/** Render build: package only the HTML-shell and its reviewed browser assets. Never serve the repo. */
import {copyFileSync,lstatSync,mkdirSync,readFileSync,writeFileSync} from "node:fs";
import {dirname,join,resolve} from "node:path";
import {fileURLToPath} from "node:url";
const root=fileURLToPath(new URL("../",import.meta.url));
const dir=resolve(root,"public-preview-dist");
const web=join(dir,"oxygen-app");
const chatOrigin=process.env.OXYGEN_PUBLIC_CHAT_ORIGIN || "";
const micMode=process.env.OXYGEN_PUBLIC_MIC_MODE || "";
if(micMode && (!chatOrigin || !["final","draft"].includes(micMode))) throw Error("Unexpected public Mic build mode");
if(chatOrigin && chatOrigin!=="https://oxygen-public-text-api.onrender.com") throw Error("Unexpected public text origin");
const base="before-login/", overlay="oxygen-private-preview/ui/";
const assets=[
  "assets/oxygen-mark.svg","assets/github-mark.svg","assets/google-drive.png",
  ...["cal-com","linear","neon","netlify","posthog","supabase"].map(x=>"assets/plugin-logos/"+x+".svg"),
  "data/ui-text.js","data/plugin-catalog.js","data/plugin-logo-registry.js",
  ...["connector-marks","core","sidebar","dialogs","composer","settings","images","plugins",
    "navigation","demo-auth","reply-actions"].map(x=>"scripts/"+x+".js")
];
mkdirSync(dir); // refuse existing output rather than co-mingling previous files
function copy(src,target) {
  if (!lstatSync(join(root,src)).isFile()) throw Error("Not a regular static input: "+src);
  mkdirSync(dirname(target),{recursive:true});
  copyFileSync(join(root,src),target);
}
for(const asset of assets) copy(base+asset,join(web,asset));
for(const asset of ["styles/oxygen.css","scripts/chooser-preview.js"]) copy(overlay+asset,join(web,asset));
copy("public-preview/public-demo.js",join(web,"scripts/public-demo.js"));
if(chatOrigin) copy("public-preview/public-text.js",join(web,"scripts/public-text.js"));
if(micMode) {
  for(const filename of ["public-mic.js","public-mic-worklet.js"]) copy("public-preview/"+filename,join(web,"scripts",filename));
  copy("public-preview/public-mic.css",join(web,"styles","public-mic.css"));
  const settings=join(web,"scripts","settings.js");
  const old=readFileSync(settings,"utf8");
  const phrase="Dictation preferences do not change the interface. This preview does not use your microphone.";
  const anchor='  const resetLocale=textNode("button",uiText("Reset interface language"));';
  if(old.split(phrase).length!==2 || old.split(anchor).length!==2) throw Error("Public Settings inputs changed");
  writeFileSync(settings,old.replace(phrase,"Public dictation detects the language automatically. This stored preference does not change recognition.")
    .replace(anchor,'  general.querySelector("#guest-language").disabled=true;\n'+anchor));
}

let html=readFileSync(join(root,overlay,"index.html"),"utf8");
function replaceOnce(old,next){
  const pieces=html.split(old);
  if(pieces.length!==2) throw Error("Public-shell input changed: "+old);
  html=pieces.join(next);
}
replaceOnce("Private Oxygen Chat and microphone pilot. No real account flows.",
            "Public Oxygen design demo. No real chat, microphone, account, or web search.");
replaceOnce("connect-src 'self';","connect-src "+(chatOrigin || "'none'")+"; frame-src 'none'; worker-src 'none';");
replaceOnce("<title>Oxygen Preview</title>","<title>Oxygen · Public demo</title>");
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
  replaceOnce("Public Oxygen design demo. No real chat, microphone, account, or web search.",
              "Public Oxygen text chat preview. Mic, accounts and search are off.");
  replaceOnce('aria-label="Ask Oxygen">','aria-label="Ask Oxygen" aria-describedby="public-text-disclosure">\n'
    +'<p id="public-text-disclosure" role="note" style="margin:.3rem .45rem;font-size:.8rem">Pressing Send shares your text and up to two recent chat turns with Groq for a reply. Don’t enter private or sensitive information.</p>');
  replaceOnce("Demo only. Live Chat, Mic, web search and accounts are off. Drafts stay in this tab.",
              "Limited public Chat preview. Mic, web search and accounts are off.");
  replaceOnce('<script src="./scripts/public-demo.js"></script>',
              '<script src="./scripts/public-demo.js"></script>\n<script src="./scripts/public-text.js"></script>');
}
const start=html.indexOf('            <section id="mic-inline"');
const end=html.indexOf("          </form>",start);
if(start<0 || end<=start) throw Error("Missing private audio controls");
html=html.slice(0,start)+(micMode?readFileSync(join(root,"public-preview/public-mic.html"),"utf8"):"")+html.slice(end);
if(micMode) {
  replaceOnce('<body class="sidebar-closed">','<body class="sidebar-closed" data-public-mic-mode="'+micMode+'">');
  replaceOnce('<link rel="stylesheet" href="./styles/oxygen.css">',
              '<link rel="stylesheet" href="./styles/oxygen.css">\n<link rel="stylesheet" href="./styles/public-mic.css">');
  replaceOnce(' aria-label="Dictation unavailable in public demo" aria-pressed="false" title="Dictation unavailable in public demo" disabled',
              ' aria-label="Start dictation" aria-pressed="false" title="Start dictation"');
  replaceOnce("Public Oxygen text chat preview. Mic, accounts and search are off.",
              "Public Oxygen Chat and dictation preview. Accounts and search are off.");
  replaceOnce("Limited public Chat preview. Mic, web search and accounts are off.",
              "Limited public Chat and dictation. Voice calls, web search and accounts are off.");
  replaceOnce('</body>','<script src="./scripts/public-mic.js"></script>\n</body>');
}
const scripts=[...html.matchAll(/<script src="([^"]+)"><\/script>/g)].map(x=>x[1]);
if(scripts.length!==assets.filter(x=>x.endsWith(".js")).length+2+(chatOrigin?1:0)+(micMode?1:0)
    ||scripts.some(x=>!x.startsWith("./") || !lstatSync(join(web,x)).isFile())) throw Error("Unexpected scripts");
writeFileSync(join(web,"index.html"),html);
writeFileSync(join(dir,"index.html"),`<!doctype html><html lang="en"><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=/oxygen-app/"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Oxygen · Public demo</title><body><a href="/oxygen-app/">Open Oxygen’s public demo</a></body></html>\n`);
console.log("Built allowlisted static-only Oxygen demo at public-preview-dist/");
