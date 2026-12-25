import {execFileSync} from "node:child_process";
import {readFileSync, writeFileSync, readdirSync, lstatSync, copyFileSync, unlinkSync} from "node:fs";
import {join, resolve} from "node:path";

const root = resolve(process.argv[2] || ".");
const build = join(root,"guest","public-preview","build.mjs");
execFileSync(process.execPath,[build],{stdio:"inherit",env:{
  ...process.env,
  OXYGEN_PUBLIC_FIREBASE_ENTRY:"",
  OXYGEN_PUBLIC_CHAT_ORIGIN:"https://oxygen-public-text-api.onrender.com",
  OXYGEN_PUBLIC_MIC_MODE:"draft",
}});
const dist=join(root,"public-preview-dist"), guest=join(dist,"oxygen-app");
function replaceOnce(path,old,value) {
  const full=join(guest,path), bits=readFileSync(full,"utf8").split(old);
  if(bits.length!==2)throw Error("Unexpected released guest asset: "+path);
  writeFileSync(full,bits.join(value));
}
replaceOnce("index.html","connect-src https://oxygen-public-text-api.onrender.com;","connect-src 'self';");
replaceOnce("scripts/public-text.js",'"https://oxygen-public-text-api.onrender.com/v1/text"','"/v1/text"');
replaceOnce("scripts/public-mic.js",'"https://oxygen-public-text-api.onrender.com/v1/mic"','"/v1/mic"');
replaceOnce("scripts/public-mic.js",'"https://oxygen-before-login-public.onrender.com"','location.origin');
const imagesMode=process.env.OXYGEN_GUEST_IMAGES || "";
if (imagesMode && imagesMode !== "cloudflare-free") throw Error("Unknown guest image mode.");
if (imagesMode) replaceOnce("index.html",'<body class="sidebar-closed"', '<body class="sidebar-closed" data-guest-images="cloudflare-free"');
const searchMode=process.env.OXYGEN_GUEST_SEARCH || "";
if (searchMode && searchMode !== "tavily-basic") throw Error("Unknown guest search mode.");
if (searchMode) replaceOnce("index.html",'<body class="sidebar-closed"', '<body class="sidebar-closed" data-guest-search="tavily-basic"');
const researchMode=process.env.OXYGEN_GUEST_RESEARCH || "", synthesis=process.env.OXYGEN_GUEST_RESEARCH_SYNTHESIS || "";
if ((researchMode && (researchMode!=="brief" || !searchMode)) || (synthesis && (synthesis!=="groq-snippets" || !researchMode))) throw Error("Unknown guest research configuration.");
if (researchMode) replaceOnce("index.html",'<body class="sidebar-closed"', '<body class="sidebar-closed" data-guest-research="brief"');
if (synthesis) replaceOnce("index.html",'<body class="sidebar-closed"', '<body class="sidebar-closed" data-guest-synthesis="groq-snippets"');
const entryPage=join(guest,"index.html");
copyFileSync(join(root,"guest/public-preview/appearance-bootstrap.js"),join(guest,"scripts/appearance-bootstrap.js"));
copyFileSync(join(root,"guest/public-preview/guest-auth-startup.js"),join(guest,"scripts/guest-auth-startup.js"));
replaceOnce("index.html",'<link rel="stylesheet" href="./styles/oxygen.css">',
  '<script src="./scripts/appearance-bootstrap.js"></script>\n<script src="./scripts/guest-auth-startup.js"></script>\n<link rel="stylesheet" href="./styles/oxygen.css">');
// This is the production build, not the standalone offline UX fixture. Remove
// the demo chooser and its handlers from the distribution for *all* visitors.
const originalPage=readFileSync(entryPage,"utf8");
const chooser=originalPage.match(/<dialog id="demo-auth"[^>]*>[\s\S]*?<\/dialog>/g);
if (chooser?.length!==1 || !chooser[0].includes('id="demo-email-form"') ||
    !chooser[0].includes('id="demo-auth-enter"')) throw Error("Unexpected demo chooser markup");
replaceOnce("index.html",chooser[0],"");
replaceOnce("index.html",'<script src="./scripts/demo-auth.js"></script>',
  '<script src="./scripts/unified-guest-router.js"></script>');
replaceOnce("index.html",'<script src="./scripts/chooser-preview.js"></script>',"");
copyFileSync(join(root,"guest/public-preview/unified-guest-router.js"),join(guest,"scripts/unified-guest-router.js"));
for (const file of ["demo-auth.js","chooser-preview.js"]) unlinkSync(join(guest,"scripts",file));
// The standalone preview badge describes the offline build, not this site.
replaceOnce("index.html",'<span class="preview-badge">Public demo</span>',"");
replaceOnce("index.html",'placeholder="Ask anything"','placeholder="Ask ChatTPG"');
replaceOnce("index.html","<title>ChatTPG · Public demo</title>","<title>ChatTPG · Guest chat</title>");
replaceOnce("index.html",
  '<span id="conversation-disclosure" data-oxygen-text="ChatTPG can make mistakes. These replies are simulated.">ChatTPG can make mistakes. These replies are simulated.</span>',
  '<span id="conversation-disclosure" data-oxygen-text="ChatTPG can make mistakes. Verify important replies.">ChatTPG can make mistakes. Verify important replies.</span>');
copyFileSync(join(root,"guest/public-preview/guest-voice.js"),join(guest,"scripts/guest-voice.js"));
// The unified runtime provisions bounded guest chat + mic together. Keep the
// button inert until its controller really initializes; don't inherit the
// standalone demo's stale "unavailable" label.
replaceOnce("index.html",' aria-label="Voice unavailable in public demo" title="Voice unavailable in public demo" disabled',
  ' aria-label="Voice loading" title="Voice loading" disabled');

replaceOnce("index.html",'<script src="./scripts/public-responsive.js"></script>', '<script src="./scripts/guest-voice.js"></script>\n<script src="./scripts/public-responsive.js"></script>');
// Own, decorative research illustration. It contains no remote image, provider
// mark, user information or claim that research has already been performed.
replaceOnce("index.html",'<h2 id="sidebar-research-title">',`<div class="research-popover-art" aria-hidden="true"><svg viewBox="0 0 340 118" focusable="false"><defs><linearGradient id="chattpg-research-paper" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#d9f0ff"/><stop offset="1" stop-color="#a5dcd7"/></linearGradient></defs><rect x="0" y="0" width="340" height="118" fill="url(#chattpg-research-paper)"/><g stroke="#397d93" stroke-width="1.5" fill="none" opacity=".7"><path d="M45 86 93 31 132 80 185 28 224 73 292 39"/><circle cx="45" cy="86" r="3" fill="#397d93"/><circle cx="292" cy="39" r="3" fill="#397d93"/></g><g transform="translate(114 18)"><rect x="0" y="0" width="90" height="80" rx="10" fill="#f9feff" stroke="#367383" stroke-width="2"/><path d="M16 23h56M16 35h40M16 47h48M16 59h29" stroke="#6ba0a5" stroke-width="3" stroke-linecap="round"/><circle cx="84" cy="55" r="24" fill="#f1fcff" stroke="#245c7a" stroke-width="4"/><path d="m101 73 19 19" stroke="#245c7a" stroke-width="8" stroke-linecap="round"/><path d="m73 56 7 7 13-16" fill="none" stroke="#348a82" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></g><g fill="#fff" opacity=".8"><path d="M65 17h2v12h-2zM60 22h12v2H60zM274 86h2v12h-2zM269 91h12v2h-12z"/></g></svg></div><h2 id="sidebar-research-title">`);
const markup=readFileSync(entryPage,"utf8");
if (!markup.includes('href="#login"')) throw Error("Missing released login links");
// Resolve literal gates in the HTML too: users can activate links before JS runs
// or open them in another tab. Only the opt-in signup runtime unhides signup.
writeFileSync(entryPage,markup
  .replace('<html lang="en">', '<html lang="en" data-theme="light">')
  .replace('<body class="sidebar-closed"', '<body class="sidebar-closed" data-guest-auth="login"')
  .replaceAll('href="#login"', 'href="/auth/firebase/login"')
  .replace('href="#login?view=chat-search" aria-haspopup="dialog"','href="/auth/firebase/login"')
  .replaceAll('href="#signup"','hidden data-signup-gate href="/auth/firebase/login"')
  .replaceAll("Try the demo sign-in flow. This preview does not browse, compare sources or save research reports.","Guest research briefs are off in this build. Signing in does not run research.")
  .replaceAll("Learn more about preview data","Data use")
  .replaceAll("Make ChatTPG yours","Keep your conversations")
  .replaceAll("Try a sample workspace without creating an account.","Log in to save and revisit chats in your ChatTPG workspace.")
  .replace("Public ChatTPG Chat and dictation preview. Accounts and search are off.","Public ChatTPG guest chat, dictation and account sign-in.")
  .replace("Limited public Chat and dictation. Voice calls, web search and accounts are off.",'<a href="https://github.com/UMARMUKTHAR03/bot-assistant" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">ChatTPG</a> · <span data-oxygen-text="Independent, not an OpenAI service.">Independent, not an OpenAI service.</span>'));


// Public ownership proof supplied by this deployment's owner. The unified guest
// root sends a 303 to /oxygen-app/; the static distribution also has a root stub.
// Add the marker only to these public entry documents, never auth or QR pages.
const verification = '<meta name="google-site-verification" content="iFFlpB0a1oGagKmPK-S5Nhvbxm_atff78yzqtI_WcKU" />';
for (const file of [join(dist,"index.html"), entryPage]) {
  const html = readFileSync(file,"utf8");
  const charset = '<meta charset="utf-8">';
  if (html.split(charset).length !== 2 || html.includes('name="google-site-verification"'))
    throw Error("Unexpected public entry metadata");
  writeFileSync(file,html.replace(charset,charset+"\n"+verification));
}

const files=[];
function walk(relative=""){
  for(const name of readdirSync(join(guest,relative)).sort()){
    if(!/^[A-Za-z0-9][A-Za-z0-9_.-]*$/.test(name))throw Error("Unexpected asset filename");
    const path=relative+name, st=lstatSync(join(guest,path));
    if(st.isDirectory()){walk(path+"/");continue;}
    if(!st.isFile() || !/\.(html|js|css|png|svg)$/.test(name))throw Error("Unexpected guest asset type");
    files.push(path);
  }
}
walk();
writeFileSync(join(dist,"single-host-manifest.json"),JSON.stringify(files)+"\n",{flag:"wx"});
