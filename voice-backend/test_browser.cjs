"use strict";
const {chromium,devices}=require("playwright"),A=require("node:assert/strict"),fs=require("node:fs");
(async()=>{
 const url=process.argv[2],layout=process.argv[3]||"desktop",base=new URL(url).origin;
 const fixture=process.env.OXYGEN_PUBLIC_MIC_FIXTURE;
 A(fixture&&fs.existsSync(fixture),"Set OXYGEN_PUBLIC_MIC_FIXTURE to a licensed public WAV, never private audio.");
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH,args:[
  "--no-sandbox","--use-fake-ui-for-media-stream","--use-fake-device-for-media-stream",
  "--use-file-for-fake-audio-capture="+fixture
 ]});
 try{
 const c=await browser.newContext({permissions:["microphone"],...(layout==="ios-size"?devices["iPhone 13"]:{viewport:{width:1366,height:900}})});
 const p=await c.newPage();p.setDefaultTimeout(30000);
 const errors=[],other=[],posts=[];
 p.on("pageerror",e=>errors.push(String(e)));
 p.on("request",r=>{if(r.method()==="POST")posts.push(new URL(r.url()).pathname)});
 await p.route("**/*",r=>{if(new URL(r.request().url()).origin!==base){other.push(r.request().url());return r.abort();}return r.continue();});
 await p.addInitScript(()=>{
  window.oxygenTracks=[];
  const fn=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia=async(...a)=>{const s=await fn(...a);window.oxygenTracks.push(...s.getTracks());return s;};
 });
 await p.goto(url);
 const field=p.locator("#prompt"),mic=p.locator("#dictate");
 const id=name=>p.locator("#oxygen-whisper-"+name);
 async function start(){
  await mic.click();await p.getByText("Choose Start when you are ready.",{exact:true}).waitFor();
  await id("language").selectOption("te");await id("start").click();
  await p.waitForFunction(()=>document.querySelector("#dictate").getAttribute("aria-pressed")==="true");
 }
 await field.fill("Existing draft");await start();
 await p.getByText("fixture partial",{exact:true}).waitFor();
 A.equal(await mic.getAttribute("aria-pressed"),"true");
 A.equal(await field.inputValue(),"Existing draft");
 await id("stop").click();await id("confirm").waitFor();
 A.equal(await field.inputValue(),"Existing draft");
 await id("confirm").click();await id("mic").waitFor({state:"detached"});
 A.equal(await field.inputValue(),"Existing draft fixture transcript");
 await field.fill("An edited draft");await start();
 const canceled=p.waitForResponse(r=>new URL(r.url()).pathname==="/oxygen/whisper/cancel");
 await id("cancel").click();A.equal((await (await canceled).json()).canceled,true);
 A.equal(await field.inputValue(),"An edited draft");
 A.deepEqual(await p.evaluate(()=>oxygenTracks.map(t=>t.readyState)),["ended","ended"]);
 A(posts.every(path=>path.startsWith("/oxygen/whisper/")));A.deepEqual(errors,[]);A.deepEqual(other,[]);
 const status=await p.getByRole("link",{name:"Log in",exact:true}).count();
 A(status>0,"Demo login controls remain present");
 console.log(layout+": public WAV captured through AudioWorklet; fixture partial/final; Confirm, Cancel, no chat send, no off-origin.");
 } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
