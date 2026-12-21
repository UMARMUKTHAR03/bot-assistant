import {execFileSync} from "node:child_process";
import {readFileSync, writeFileSync, readdirSync, lstatSync} from "node:fs";
import {join, resolve} from "node:path";

const root = resolve(process.argv[2] || ".");
const build = join(root,"public-preview","build.mjs");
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
const entryPage=join(guest,"index.html");
const markup=readFileSync(entryPage,"utf8");
if (!markup.includes('href="#login"')) throw Error("Missing released login links");
writeFileSync(entryPage,markup.replaceAll('href="#login"','href="/auth/firebase/login"'));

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
