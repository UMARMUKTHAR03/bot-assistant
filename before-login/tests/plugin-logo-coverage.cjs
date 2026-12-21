"use strict";
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm"),A=require("node:assert/strict");
const {createHash}=require("node:crypto");
const root=path.resolve(__dirname,"..");
const get=f=>fs.readFileSync(path.join(root,f),"utf8");
const ctx=vm.createContext({});
vm.runInContext(get("data/plugin-catalog.js"),ctx);
vm.runInContext(get("data/plugin-logo-registry.js"),ctx);
const {m,a}=vm.runInContext("({m:referenceManifest,a:oxygenPluginLogoRecords})",ctx);
const ids=new Set(m.records.map(x=>x.id)),by=new Map(a.map(r=>[r.id,r]));
A.equal(ids.size,6900);A.equal(by.size,a.length);
for (const r of a) {
  A(ids.has(r.id),r.id);
  A.match(r.path,/^\.\/assets\/(?:plugin-logos\/)?[a-z0-9-]+\.(?:png|webp|svg)$/);
  const asset=path.join(root,r.path);
  A(fs.statSync(asset).isFile());
  if (r.status==="verified") {
    for (const u of [r.source,r.rights,r.publisher]) A.equal(new URL(u).protocol,"https:");
    A.match(r.sha256,/^[0-9a-f]{64}$/);
    A.equal(createHash("sha256").update(fs.readFileSync(asset)).digest("hex"),r.sha256,r.path);
  }
}
function count(ids){const out={total:ids.length,existing:0,verified:0,missing:0};for(const id of ids)out[by.get(id)?.status||"missing"]++;return out;}
const out={unique:count([...ids]),placements:count(m.categories.flatMap(x=>x.order)),categories:m.categories.map(c=>({name:c.name,...count(c.order)}))};
console.log(JSON.stringify(out,null,2));
