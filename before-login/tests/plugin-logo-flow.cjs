"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict");
const http=require("node:http"),fs=require("node:fs"),path=require("node:path");
const root=path.resolve(__dirname,"..");
const srv=http.createServer((q,r)=>{
 const dest=path.resolve(root,"."+new URL(q.url,"http://127.0.0.1").pathname);
 if(!dest.startsWith(root+"/")||!fs.existsSync(dest)||!fs.statSync(dest).isFile())return r.writeHead(404).end();
 r.setHeader("Content-Type",({".html":"text/html",".js":"application/javascript",".css":"text/css",".png":"image/png",".svg":"image/svg+xml"})[path.extname(dest)]||"text/plain");
 r.end(fs.readFileSync(dest));
});
(async()=>{
 await new Promise(ok=>srv.listen(0,"127.0.0.1",ok));
 const app="http://127.0.0.1:"+srv.address().port;
 const b=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,headless:true});
 const p=await b.newPage(); const errs=[]; p.on("pageerror",e=>errs.push(String(e)));let ext=0;
 await p.route("**/*",r=>{if(!r.request().url().startsWith(app+"/")){ext++;return r.abort();}return r.continue();});
 const github="plugin_connector_1p_1a69035c238881919c4190932b2df699",drive="plugin_connector_1p_ab21a553bfbc81919ea8fd1858e3ffa7",linkedIn="plugin_asdk_app_69cdf9990c90819185974d8727ef9d73";
 const to=(cat)=>app+"/index.html#?panel=plugins&category=ref%3A"+cat;
 const mark=id=>p.locator('#reference-results .directory-card[data-tool="'+id+'"] .provider-mark').first();
 await p.goto(to("featured"));
 for(const id of [github,drive]){const m=mark(id);await m.locator('img').evaluate(e=>e.decode());assert.equal(await m.getAttribute("data-logo-status"),"existing");}
 await p.goto(to("marketing")+"&q=LinkedIn+Ads");const notBrand=mark(linkedIn);await notBrand.waitFor();assert.equal(await notBrand.getAttribute("data-logo-status"),"placeholder");assert.equal(await notBrand.locator("img").count(),0);
 for(const [name,id] of [
 ["Supabase","plugin_asdk_app_69d3e5ee6a708191baa733f7b8931995"],["PostHog","plugin_asdk_app_699caef2d680819188727b0ddbb349dd"],
 ["Linear","plugin_asdk_app_69a089a326dc8191b32a3f2553f5be2c"],["Neon","plugin_asdk_app_69e0086d87088191a3edc052fa50c29f"],["Netlify","plugin_asdk_app_691f1f8f72408191afdbbdf8242bdf86"],["Cal.com","plugin_asdk_app_6a5fadc929c081918a3bdc5543120088"]]){
  await p.goto(to("all")+"&q="+encodeURIComponent(name));
  const m=mark(id); await m.locator("img").evaluate(e=>e.decode()); assert.equal(await m.getAttribute("data-logo-status"),"verified");
  await p.locator('#reference-results .directory-card[data-tool="'+id+'"]').first().click();
  const detail=p.locator(".plugin-detail-mark");
  await detail.locator("img").evaluate(e=>e.decode()); assert.equal(await detail.getAttribute("data-logo-status"),"verified");
  assert.match(await p.locator(".plugin-detail-support").innerText(), /does not connect/);
  console.log("PASS exact list + detail: "+name);
 }
 await p.route("**/assets/github-mark.svg",r=>r.fulfill({status:404,body:"fixture"}));
 await p.goto(to("featured"));await p.reload();
 await p.locator('#reference-results [data-tool="'+github+'"] [data-logo-status="missing-file"]').first().waitFor();assert.equal(await mark(github).locator("img").count(),0);
 assert.deepEqual(errs,[]);assert.equal(ext,0);await b.close();console.log("PASS: 8 total branded entries (2 existing, 6 new); LinkedIn Ads placeholder; broken file falls back; no off-origin requests.");
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(()=>srv.close());
