// Read-only regression against the public, signed-out entry points. No backend or accounts.
'use strict';
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium, devices } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base = path.resolve(__dirname, '..');
const types = {'.html':'text/html', '.js':'text/javascript', '.css':'text/css', '.svg':'image/svg+xml', '.png':'image/png'};
const server = http.createServer(async (req, res) => {
  try {
    const name = decodeURIComponent(new URL(req.url, 'http://localhost').pathname);
    const file = path.resolve(base, '.'+(name === '/' ? '/index.html' : name));
    if (req.method !== 'GET' || !file.startsWith(base+path.sep) || !types[path.extname(file)]) throw Error();
    const bytes = await fs.readFile(file);
    res.writeHead(200, {'Content-Type':types[path.extname(file)], 'X-Content-Type-Options':'nosniff'}).end(bytes);
  } catch { res.writeHead(404).end(); }
});
(async () => {
 let browser;
 try {
  await new Promise((resolve,reject)=>{server.once('error',reject).listen(0,'127.0.0.1',resolve);});
  const url = 'http://127.0.0.1:'+server.address().port+'/';
  browser = await chromium.launch({headless:true, ...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{})});
  const problems = [];
  const newPage = async options => {
    const ctx = await browser.newContext(options);
    const p = await ctx.newPage();
    p.setDefaultTimeout(6000);
    p.on('pageerror',e=>problems.push('JS: '+e.message));
    p.on('console',m=>{if(m.type()==='error') problems.push('console: '+m.text());});
    p.on('response',r=>{if(r.status()>=400) problems.push('HTTP: '+r.status()+' '+r.url());});
    await ctx.route(/^https?:\/\//,r=>r.request().url().startsWith(url)?r.continue():(problems.push('Off-origin request'),r.abort()));
    return p;
  };
  const p = await newPage({viewport:{width:1366,height:900},reducedMotion:'reduce'});
  await p.goto(url+'index.html');
  const vis = async s => p.locator(s).first().waitFor({state:'visible'});
  const hid = async s => p.locator(s).first().waitFor({state:'hidden'});
  const click = s => p.locator(s).first().click();
  await vis('#composer');
  assert(await p.locator('#sidebar .brand img').evaluate(e=>e.complete&&e.naturalWidth>0));
  await click('#close-sidebar'); await vis('#collapsed-rail');
  assert.equal(await p.locator('#collapsed-rail').evaluate(e=>Math.round(e.getBoundingClientRect().width)),55);
  assert.equal(await p.locator('#rail-shortcuts > *').count(),7);
  await p.locator('#rail-open').hover(); await vis('#rail-open .rail-expand-glyph');
  await click('#rail-open'); await vis('#close-sidebar'); console.log('PASS desktop rail, hover, shortcuts, and Oxygen artwork');
  await click('#sidebar [data-panel=settings]'); await p.locator('#guest-theme').selectOption('dark');
  assert.equal(await p.locator('html').getAttribute('data-theme'),'dark');
  await p.locator('#guest-interface-language').selectOption('ta');
  await p.waitForFunction(()=>document.documentElement.lang === 'ta');
  await click('#guest-interface-reset'); await p.waitForFunction(()=>document.documentElement.lang === 'en');
  await click('#guest-settings-privacy'); await p.waitForURL('**/*panel=privacy*');
  await p.goBack(); await vis('#guest-theme');
  await p.goForward(); await p.waitForURL('**/*panel=privacy*');
  await click('#sidebar .brand'); await vis('#composer'); console.log('PASS settings changes, language reset, Back/Forward and Home');
  await click('#more'); await click('#search-mode'); await vis('#search-chip'); await click('#search-chip'); await hid('#search-chip');
  await p.locator('#photo-input').setInputFiles(path.join(base,'assets','google-drive.png'));
  await vis('#photo-preview'); await click('#view-photo'); await vis('#info[open]'); await p.keyboard.press('Escape'); await hid('#info[open]');
  await click('#remove-photo'); await hid('#photo-preview');
  // Reduced-motion mode intentionally renders a complete sample at once. Test Stop in streaming mode.
  await p.emulateMedia({reducedMotion:'no-preference'});
  await p.locator('#prompt').fill('Oxygen preview test'); await click('#send'); await click('#stop'); await vis('#retry-sample');
  await click('#retry-sample'); await p.locator('#messages .assistant .reply-action').last().waitFor({state:'visible'});
  await click('#new-chat'); await p.waitForFunction(()=>document.getElementById('messages').childElementCount===0);
  console.log('PASS tools, local image preview/remove, demo Send/Stop/Retry and new conversation');
  await click('#sidebar [data-sidebar-research]'); await vis('#sidebar-research-popover');
  await p.keyboard.press('Escape'); await hid('#sidebar-research-popover');
  await click('#sidebar [data-panel=images]'); await vis('#panel-title');
  await click('#sidebar [data-panel=plugins]'); await vis('#guest-plugin-search');
  await p.locator('#guest-plugin-search').fill('GitHub');
  assert.match(await p.locator('#guest-plugin-results').innerText(),/GitHub/i);
  await p.getByRole('link',{name:'Browse verified reference names'}).click();
  await vis('#reference-plugins-search');
  const snapshot = await p.evaluate(()=>({count:referenceManifest.records.length, ids:new Set(referenceManifest.records.map(x=>x.id)).size, categories:referenceManifest.categories.length}));
  assert.deepEqual(snapshot,{count:1316,ids:1316,categories:21});
  await p.locator('#reference-plugins-search').fill('GitHub'); await click('#reference-plugins-submit');
  await click('#reference-results button[data-tool]'); await vis('#panel .plugin-detail-article');
  const name = await p.locator('#panel-title').innerText(); assert(name.length>0);
  await click('#plugin-detail-login'); await vis('#demo-auth[open]'); await click('#demo-auth-close'); await hid('#demo-auth[open]');
  await click('.plugin-detail-back'); await vis('#reference-results');
  console.log('PASS research popover, Images, directory search, reference totals, plugin detail, sign-in gate and Back');
  for (const [family,device,width,height] of [['IOS','iPhone 13',390,844],['AND','Pixel 5',360,800]]) {
    const {defaultBrowserType, ...descriptor} = devices[device];
    const m = await newPage({...descriptor,viewport:{width,height}});
    await m.goto(url+'phone-check.html');
    await m.locator('#report').waitFor({state:'visible',timeout:22000});
    const code = await m.locator('#code').innerText();
    assert.equal(code,'OXY1-'+family+'-'+width+'x'+height+'-PPPPP',await m.locator('#summary').innerText());
    console.log('PASS phone UI (Chromium emulation): '+code);
    await m.context().close();
  }
  assert.deepEqual(problems,[]);
  console.log('PASS no script/CSP/HTTP errors or off-origin requests.');
 } finally { if(browser) await browser.close(); if(server.listening) await new Promise(r=>server.close(r)); }
})().catch(e=>{console.error(e);process.exitCode=1;});
