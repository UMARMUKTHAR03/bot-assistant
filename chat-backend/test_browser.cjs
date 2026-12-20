"use strict";
// Actual Chromium composer against the local Qwen service: no response fixtures.
const {chromium}=require("playwright"), assert=require("node:assert/strict");
const url = new URL(process.argv[2] || "http://127.0.0.1:8779/");
if (url.protocol !== "http:" || url.hostname !== "127.0.0.1") throw Error("Loopback URL only");
const route = "/oxygen/chat/stream";
(async () => {
  const browser = await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH});
  const check = name => console.log("PASS",name);
  let page;
  try {
    let offOrigin = 0;
    async function newProfile(profile) {
      const p = await browser.newPage(profile);
      await p.route("**/*",r=>{
        if (new URL(r.request().url()).origin !== url.origin) { offOrigin++; return r.abort(); }
        return r.continue();
      });
      await p.goto(url.href,{waitUntil:"domcontentloaded"});return p;
    }
    async function send(text) {
      await page.locator("#prompt").fill(text);
      await page.locator("#send").click();
    }
    const reply = () => page.waitForResponse(r=>r.url().endsWith(route)&&r.request().method()==="POST",{timeout:106000});
    async function result(response) {
      const r = await response;
      assert.equal(r.status(),200); assert.match(r.headers()["content-type"],/x-ndjson/);
      // CDP may not retain streamed response bodies. The app only adds reply
      // actions after validating terminal metadata and the exact visible text.
      await page.waitForFunction(()=>!document.querySelector(".assistant[aria-busy='true']"),null,{timeout:99000});
      const last = page.locator(".assistant").last();
      const answer = await last.locator(".message-text").innerText();
      assert.equal(await last.locator(".reply-actions").count(),1,answer);
      assert.ok(answer.trim());
      return {answer,request:r.request().postDataJSON()};
    }
    page = await newProfile({viewport:{width:1366,height:900}});
    // Observe actual composer DOM while the network turn is still active.
    await page.evaluate(() => {
      window.observedLive = [];
      new MutationObserver(() => {
        const node=document.querySelector(".assistant[aria-busy='true'] .message-text");
        const now=node?.textContent || "";
        if (now && now !== window.observedLive.at(-1)) window.observedLive.push(now);
      }).observe(document.querySelector("#messages"),{subtree:true,childList:true,characterData:true});
    });
    const prompt = "My test codeword is saffron. In two short English sentences explain evaporation and condensation.";
    const issued = page.waitForRequest(r=>r.url().endsWith(route)&&r.method()==="POST");
    await send(prompt);await issued;
    if (process.env.OXYGEN_LIVE_STOP_AFTER_PARTIAL !== "no") {
      await page.waitForFunction(()=>window.observedLive.length>=2,null,{timeout:95000});
      check("two growing Qwen text updates were visible before completion");
    } else {
      await page.waitForTimeout(500);
    }
    await page.locator("#stop").click();
    await page.waitForFunction(()=>document.querySelector(".assistant")?.dataset.stopState==="acknowledged",null,{timeout:20000});
    assert.equal(await page.locator(".assistant .message-text").innerText(),"Response stopped.");
    check("actual Qwen Stop acknowledged by server");

    let response = reply(), start = Date.now();
    await page.locator("#retry-sample").click();
    const retried = await result(response);
    assert.equal(retried.request.message,prompt);
    assert.match(retried.answer,/condens/i);
    assert.equal(await page.locator(".assistant").count(),1);
    assert.equal(await page.locator(".user.message").count(),1);
    check("Retry real reply in "+(Date.now()-start)+"ms and no duplicate message pair");

    response = reply();
    await send("What exact test codeword did I tell you? Reply with the codeword only.");
    const follow = await result(response);
    assert.equal(follow.request.history.length,2);
    assert.equal(follow.request.history[0].content,prompt);
    assert.match(follow.answer,/saffron/i);
    check("Qwen follow-up correctly used prior turn");

    await page.locator("#new-chat").click();
    assert.equal(await page.locator("#messages .message").count(),0);
    response = reply(); await send("What is 2 plus 4? Just the number.");
    const fresh = await result(response);
    assert.equal(fresh.request.history.length,0);
    assert.match(fresh.answer,/\b6\b/);
    check("New Chat cleared the page and sent zero context");

    await page.close();
    assert.equal(offOrigin,0);check("zero off-origin browser requests");
  } finally {
    await browser.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1;});
