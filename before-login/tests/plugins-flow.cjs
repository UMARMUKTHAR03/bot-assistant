// Signed-out Plugins browser regression against the page the user actually clicks.
'use strict';
const assert = require('node:assert/strict');
const {createServer} = require('node:http');
const {readFile} = require('node:fs/promises');
const path = require('node:path');
const {chromium, devices} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
// Run against an actual static preview build, rather than the distinct raw-source demo.
const root = path.resolve(process.env.OXYGEN_PLUGIN_PREVIEW_DIST || path.join(__dirname,'../../public-preview-dist'));
const contentType={'.html':'text/html','.js':'text/javascript','.css':'text/css','.png':'image/png','.svg':'image/svg+xml'};
const profiles=[
 ['desktop',{viewport:{width:1366,height:900}}],
 ['iPhone viewport',{...devices['iPhone 13'],viewport:{width:390,height:844}}],
 ['Android viewport',{...devices['Pixel 5'],viewport:{width:360,height:800}}]
];
const server = createServer(async(req,res)=>{
  try {
    const file=path.resolve(root,'.'+new URL(req.url,'http://localhost').pathname);
    const type=contentType[path.extname(file)];
    if(req.method!=='GET'||!file.startsWith(root+path.sep)||!type) throw Error('Unsupported local route');
    const bytes=await readFile(file);
    res.writeHead(200,{'Content-Type':type,'X-Content-Type-Options':'nosniff'}).end(bytes);
  } catch {res.writeHead(404).end();}
});

async function run() {
  let browser;
  try {
    await new Promise((resolve,reject)=>server.once('error',reject).listen(0,'127.0.0.1',resolve));
    const url='http://127.0.0.1:'+server.address().port+'/oxygen-app/index.html';
    browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{})});
    const failures=[];
    for(const [label,{defaultBrowserType,...profile}] of profiles) {
      const p=await browser.newPage({...profile,reducedMotion:'reduce'});
      const errors=[];
      await p.route(/^https?:\/\//,route=>{
        const req=route.request();
        if(new URL(req.url()).origin===new URL(url).origin && req.method()==='GET') return route.continue();
        errors.push('Unexpected off-origin or non-GET request');return route.abort();
      });
      p.on('pageerror',e=>errors.push(e.message));
      p.on('console',m=>{if(m.type()==='error') errors.push(m.text());});
      p.on('response',r=>{if(r.status()>=400) errors.push(r.status()+' '+r.url());});
      p.setDefaultTimeout(20000);
      const waitFocus=(selector)=>p.waitForFunction(s=>document.activeElement?.matches(s),selector);
      const count=async(selector)=>p.locator(selector).count();
      const readHash=()=>new URL(p.url()).hash;
      const title=()=>p.locator('#panel-title').innerText();
      let checks=0;
      try {
        await p.goto(url);
        await p.locator(profile.isMobile?'#open-sidebar':'#rail-open').click();
        await p.locator('#sidebar a[data-panel="plugins"]').click();
        await p.locator('#panel-title').waitFor({state:'visible'});
        await waitFocus('#panel-title');
        assert.equal(await p.locator('#sidebar a[data-panel="plugins"]').getAttribute('aria-current'),'page');
        assert(!await p.locator('body').evaluate(e=>e.classList.contains('mobile-open')));
        const initialLanding=await title();
        assert.match(readHash(),/category=ref%3Aall/);
        if(!profile.isMobile) {
          await p.locator('#close-sidebar').click();
          await p.locator('#rail-shortcuts a[data-panel="plugins"]').click();
          assert.match(readHash(),/category=ref%3Aall/);
          await p.locator('#rail-open').click();
        }
        const search=p.locator('#reference-plugins-search');
        await search.waitFor(); checks++;
        // The stage must not scroll sideways; confirm the heading and search are inside it.
        assert(await p.locator('#stage').evaluate(e=>e.scrollWidth <= e.clientWidth + 1));
        const sections=await count('#reference-results > .directory-section');
        assert.equal(sections,21);
        const popular=p.getByRole('link',{name:'See more: Popular',exact:true});
        await popular.click();
        assert.equal(await title(),'Popular');
        const categoryHash=readHash(); assert.match(categoryHash,/featured/); checks++;
        const next=p.getByRole('link',{name:'Next page',exact:true});
        await next.click();
        assert.match(readHash(),/page=2/);
        await p.goBack();
        await p.waitForURL(u=>u.hash===categoryHash); checks++;
        // Local category-scoped search and empty state.
        assert.equal(await search.getAttribute('placeholder'),'Search popular plugins');
        const visibleCards=await count('#reference-results .directory-card');
        await search.fill('Unsubmitted search');
        assert.equal(readHash(),categoryHash);
        assert.equal(await count('#reference-results .directory-card'),visibleCards);
        const clear=p.getByRole('button',{name:'Clear search',exact:true});
        await clear.click(); assert.equal(await search.inputValue(),'');
        assert.equal(readHash(),categoryHash);
        if(profile.isMobile) {
          const {width,height}=await p.locator('#reference-plugins-submit').boundingBox();
          assert(width>=44 && height>=44);
        }
        await search.fill('qQt-Definitely-No-Plugin-903890');
        await search.press('Enter');
        await p.waitForURL(u=>new URLSearchParams(u.hash.slice(1)).has('q'));
        assert.match(await p.locator('#panel [role=status]').first().innerText(),/No match/);
        assert.equal(await count('#reference-results .directory-card'),0);
        await clear.click();
        await p.waitForURL(u=>u.hash===categoryHash); await waitFocus('#reference-plugins-search'); checks++;
        const gitHub=p.getByRole('link',{name:'About reference plugin GitHub',exact:true}).first();
        const drive=p.getByRole('link',{name:'About reference plugin Google Drive',exact:true}).first();
        const usingGitHub=await gitHub.count()>0;
        const tool=usingGitHub?gitHub:drive;
        const listConnect=p.getByRole('link',{name:usingGitHub?'Preview Oxygen login for GitHub':'Preview Oxygen login for Google Drive',exact:true}).first();
        assert.equal(await listConnect.innerText(),'Preview login');
        const listConnectId=await listConnect.getAttribute('id');
        const observedDetail=await tool.getAttribute('href');
        await listConnect.click(); await p.locator('#demo-auth[open]').waitFor();
        assert.match(await p.locator('#demo-auth-copy').innerText(),/No account is created or service connected/);
        assert.equal(new URLSearchParams(readHash().split('?')[1]).get('return'),observedDetail);
        await p.locator('#demo-auth-close').click(); await p.waitForURL(u=>u.hash===categoryHash);
        await p.waitForFunction(id=>document.activeElement?.id===id,listConnectId); checks++;
        await tool.click(); await p.locator('.plugin-detail-article').waitFor();
        const detailHash=readHash();
        assert.equal(await p.locator('.plugin-detail-mark img').evaluate(async e=>{await e.decode();return e.naturalWidth>0}),true);
        const connect=p.locator('#plugin-detail-connect');
        await connect.click();
        await p.locator('#demo-auth[open]').waitFor();
        assert.equal(await p.locator('#demo-auth input').count(),0,'Public demo asks for no real credential');
        assert.equal(await p.locator('#demo-auth .demo-email-example bdi').innerText(),'guest@example.test');
        await p.getByRole('button',{name:'Continue with demo email',exact:true}).click();
        assert.match(await p.locator('#demo-step-copy').innerText(),/No email or verification code is sent/);
        await p.keyboard.press('Escape');
        await p.waitForURL(u=>u.hash===detailHash);
        await waitFocus('#plugin-detail-connect'); checks++;
        await p.locator('.plugin-detail-back').click();
        await p.waitForURL(u=>u.hash===categoryHash);
        const id=new URLSearchParams(detailHash.slice(1)).get('tool');
        await waitFocus('#reference-results .directory-card[data-tool="'+id+'"]'); checks++;
        // A catalog-only record must not pretend to connect.
        const disabledTool = await p.evaluate(()=>{
          const marked=new Set(referenceManifest.records.filter(r=>r.oxygen).map(r=>r.id));
          return [...document.querySelectorAll('#reference-results [data-tool]')].find(n=>!marked.has(n.dataset.tool))?.dataset.tool;
        });
        assert(disabledTool);
        await p.locator('#reference-results [data-tool="'+disabledTool+'"]').click();
        assert.match(await p.locator('.plugin-detail-support').innerText(), /does not connect/);
        const gated=p.locator('#plugin-detail-connect');
        await gated.click(); await p.locator('#demo-auth[open]').waitFor();
        await p.locator('#demo-auth-close').click();
        await waitFocus('#plugin-detail-connect'); checks++;
        // Direct load of a plugin detail must have a viable in-app back path.
        await p.reload();
        await p.locator('.plugin-detail-back').click();
        await p.waitForURL(u=>u.hash===categoryHash);
        await search.waitFor(); checks++;
        assert.deepEqual(errors,[]);
        console.log(`PASS ${label}: ${checks} Plugins flow groups; sidebar lands on ${initialLanding}; ${sections} reference sections`);
      } catch(e) { failures.push(label+': '+e.stack+(errors.length?' ['+errors.join('; ')+']':'')); }
      finally {await p.close();}
    }
    assert.deepEqual(failures,[]);
  } finally { if(browser) await browser.close(); if(server.listening) await new Promise(r=>server.close(r)); }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
