"""Model Fetch §3.2 null-Origin behavior in Chromium + real loopback auth checks.
Not Safari/WebKit certification; actual browser WebKit engine setup may be unavailable.
"""
from functools import partial
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from tests.browser_workspace_entry import Quiet
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs

RULE="""
window.legacyOriginFailures=0;
const rawFetch=window.fetch.bind(window);
window.fetch=(path,options={})=>{
  const u=new URL(path,location.href),method=(options.method||'GET').toUpperCase();
  if(u.origin===location.origin&&method!=='GET'&&method!=='HEAD' &&
     (options.mode!=='same-origin'||options.referrerPolicy!=='same-origin'||options.referrer!==location.origin+'/')){
    window.legacyOriginFailures++;
    return Promise.resolve(new Response(JSON.stringify({error:"Open the assistant from its own site."}),{status:403,headers:{"Content-Type":"application/json"}}));
  }
  return rawFetch(path,options);
};
"""
def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        observed=[]
        class Probe(Quiet):
            def do_POST(self):
                observed.append((self.path,self.headers.get("Origin"),self.headers.get("Referer")))
                super().do_POST()
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Probe,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f"http://127.0.0.1:{server.server_port}"
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.accounts.origin=origin;server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h,touch in ((1363,936,False),(390,844,True)):
                observed.clear();c=b.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",locale="en-US")
                c.add_init_script(RULE)
                blocked=[]
                def route(r):
                    if r.request.url.startswith(origin+"/"):return r.continue_()
                    blocked.append(r.request.url);return r.abort()
                c.route("**/*",route)
                p=c.new_page();p.set_default_timeout(12000);p.goto(origin)
                p.locator("input[name=name]").fill("Origin fixture")
                p.locator("input[name=email]").fill(f"origin-{w}@example.test")
                p.locator("input[name=password]").fill("synthetic-fixture-only")
                p.get_by_role("button",name="Create account",exact=True).click()
                p.wait_for_selector("#message:enabled",timeout=12000)
                p.locator("#message").fill("Origin fixture question")
                p.locator("#send").click()
                expect(p.locator("#messages .assistant").last).to_contain_text("Origin fixture question")
                p.evaluate("""async()=>{await request('/api/workspace',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'create',name:'origin-note.txt',text:'fixture only'})})}""")
                p.locator("#attachments").set_input_files({"name":"fixture-origin.txt","mimeType":"text/plain","buffer":b"attachment fixture"})
                p.locator("#message").fill("Origin attachment question");p.locator("#send").click()
                expect(p.locator("#messages .assistant").last).to_contain_text("Origin attachment question")
                assert p.evaluate("window.legacyOriginFailures")==0
                assert {"/auth/register","/api/chat","/api/workspace","/api/attachments"} <= {path for path,_,_ in observed}
                assert all(o==origin and ref==origin+"/" for _,o,ref in observed),observed
                assert not blocked
                # Server still rejects a forged cross-origin write.
                bad=c.request.post(origin+"/api/workspace",headers={"Origin":"https://example.invalid"},data={"action":"list"})
                assert bad.status==403
                print(f"PASS {w}x{h}: register, chat, Space write, upload/send; actual exact-origin and root-only referrer; mismatched origin denied",flush=True)
                c.close()
            b.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
