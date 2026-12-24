"""Local synthetic web UI test; no real provider, Chromium navigation or uploads."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from tests.browser_assistant_controls import Quiet, MEDIA, ready
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs

FIXTURE = """
const original=request;
window.searchFixture={actions:[],state:{active:false,restricted:true,control:"dot"},defer:false,fail:false,empty:false};
request=async(path,opts)=>{
 if(path!=="/api/browser")return original(path,opts);
 const fx=window.searchFixture;
 if(!opts)return {...fx.state};
 const body=JSON.parse(opts.body);fx.actions.push(body);
 if(body.action==="search"){
   if(fx.httpQuota)return original(path,opts);
   if(fx.fail)throw Error("The configured search provider could not return valid results.");
   const value={...fx.state,search:{query:body.query,source:"Wikipedia article search (limited; not general web search)",results:fx.empty?[]:[
   {title:"<script>literal</script>",publisher:"Wikipedia (EN)",detail:"provider snippet",url:"https://docs.python.org/3/",browserAllowed:true},
   {title:"Outside",detail:"informational only",url:"https://other.example/",browserAllowed:false}]}};
   if(fx.defer)return new Promise(resolve=>fx.finish=()=>resolve(value));
   return value;
 }
 if(body.action==="navigate")fx.state={active:true,restricted:true,url:body.url,control:"dot",width:800,height:600};
 return {...fx.state};
};
"""

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        origin=f"http://127.0.0.1:{server.server_port}"
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h in ((1363,936),(320,568)):
                touch=w<600
                ctx=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
                outside=[]
                ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else outside.append(r.request.url) or r.abort())
                ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={
                    "name":"Browser fixture","email":secrets.token_hex(6)+"@example.test","password":secrets.token_urlsafe(18)}).ok
                p=ctx.new_page();errors=[];p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin,wait_until="domcontentloaded");ready(p,"window.account&&!document.querySelector('#message').disabled")
                p.evaluate("() => {"+FIXTURE+"}")
                l=p.locator
                if touch:l(".phone-tabs").get_by_role("button",name="TOD",exact=True).tap()
                else:l("#dot-mode-btn").click()
                def openpane():
                    l("#assistant-menu summary").click();l("#assistant-computer").click()
                    expect(l("#browser-form")).to_be_visible()
                openpane()
                address=l("#browser-url");results=l("#browser-search-results")
                address.fill("Oxygen keyword test");address.press("Enter")
                expect(results).to_be_visible()
                expect(results.locator("h3")).to_be_focused()
                expect(results).to_contain_text("<script>literal</script>")
                expect(results).to_contain_text("Wikipedia article search (limited; not general web search)")
                expect(results).to_contain_text("Wikipedia (EN)")
                expect(results.locator("script")).to_have_count(0)
                expect(results.get_by_role("button",name="Open in TOD browser")).to_have_count(1)
                expect(results).to_contain_text("Outside the managed browser")
                expect(l("#browser-control-bar")).to_be_hidden()
                assert p.evaluate("searchFixture.actions[0].action==='search'")
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                results.get_by_role("button",name="Open in TOD browser").click()
                expect(results).to_be_hidden()
                ready(p,"searchFixture.actions.some(x=>x.action==='navigate'&&x.url==='https://docs.python.org/3/')")
                address.fill("docs.python.org/3/tutorial/index.html")
                address.press("Enter")
                ready(p,"searchFixture.actions.filter(x=>x.action==='navigate').length===2")
                p.evaluate("searchFixture.empty=true")
                address.fill("empty query");l("#browser-search-submit").click()
                expect(results).to_contain_text("No displayable matches")
                results.get_by_role("button",name="Return to browser page").click()
                expect(results).to_be_hidden()
                expect(address).to_be_focused()
                p.evaluate("searchFixture.fail=true")
                address.fill("failed query");address.press("Enter")
                expect(l("#browser-status")).to_contain_text("could not return valid results")
                expect(results).to_be_hidden()
                p.evaluate("searchFixture.fail=false;searchFixture.empty=false")
                before=p.evaluate("searchFixture.actions.length")
                address.fill("x"*161);address.press("Enter")
                expect(l("#browser-status")).to_contain_text("1–160 characters")
                assert p.evaluate("searchFixture.actions.length")==before
                # Exercise the real workspace request() JSON error handling,
                # with a synthetic HTTP quota response and no remote request.
                def quota(route):
                    assert route.request.post_data_json=={"action":"search","query":"quota","manual":False}
                    route.fulfill(status=429,json={"error":"Shared free web search limit reached.","retryAfter":2})
                p.route(origin+"/api/browser",quota)
                p.evaluate("searchFixture.httpQuota=true")
                address.fill("quota");address.press("Enter")
                expect(l("#browser-status")).to_contain_text("Try searching again in about")
                expect(l("#browser-search-submit")).to_be_disabled()
                expect(l("#browser-form button[type=submit]:not(#browser-search-submit)")).to_be_enabled()
                expect(l("#browser-search-submit")).to_be_enabled(timeout=5000)
                p.unroute(origin+"/api/browser",quota)
                p.evaluate("searchFixture.httpQuota=false;searchFixture.defer=true")
                before=p.evaluate("searchFixture.actions.length")
                address.fill("private late fixture")
                p.evaluate("""() => {const form=document.querySelector('#browser-form');
                    form.requestSubmit(); form.dispatchEvent(new Event('submit',{cancelable:true}));}""")
                ready(p,"typeof searchFixture.finish==='function'")
                assert p.evaluate("searchFixture.actions.length")==before+1
                expect(l("#browser-form")).to_have_attribute("aria-busy","true")
                l("#browser-close").click();expect(l("#browser-pane")).to_be_hidden()
                assert address.input_value()==""
                p.evaluate("searchFixture.finish()")
                p.evaluate("searchFixture.defer=false")
                openpane()
                expect(results).to_be_hidden()
                assert "private late fixture" not in results.inner_text()
                assert not outside and not errors,(outside,errors)
                ctx.close()
                print(f"PASS {w}×{h}: keyword search, literal provider data, allowlist, URL navigation, empty/error, quota wait, focus, validation, duplicate submit, late response isolation, no external requests",flush=True)
            browser.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
