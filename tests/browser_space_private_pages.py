"""Private child-page navigation on desktop and touch, only synthetic loopback fixtures."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from app import Chat,Handler,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_project_catalog import until


def run():
    with TemporaryDirectory() as temp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(temp),lambda p:Chat(p,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking","--no-sandbox"])
            for width,height,touch in ((1363,936,False),(390,844,True)):
                ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch,service_workers="block")
                blocked=[]
                def guard(r):
                    if r.request.url.startswith(origin+"/"):return r.continue_()
                    blocked.append(r.request.url);return r.abort()
                ctx.route("**/*",guard)
                r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Fixture","email":f"children-{width}@example.test","password":secrets.token_urlsafe(20)})
                assert r.status==200
                def api(action,**kw):
                    r=ctx.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":action,**kw})
                    assert r.status==200,r.text()
                    return r.json()
                api("create",name="Parent.md",text="Owner draft")
                page=ctx.new_page();page.set_default_timeout(10000)
                page.goto(origin,wait_until="domcontentloaded")
                until(page,"() => window.account && !document.querySelector('#message').disabled")
                if touch:page.locator("#sidebar-toggle").tap()
                page.locator("#sidebar-space-btn").click()
                space=page.locator("#space-view")
                space.get_by_role("button",name="Browse all files").click()
                space.get_by_role("button",name="Parent.md",exact=True).click()
                last=page.locator("dialog[open]").last
                last.get_by_role("button",name="Page navigation").click()
                expect(last.get_by_text("No child pages.",exact=True)).to_be_visible()
                last.get_by_role("button",name="New child page").click()
                last.get_by_label("Child page name").fill("Field notes")
                last.get_by_label("Child page text").fill("Real child fixture.")
                last.get_by_role("button",name="Create child page").click()
                expect(last.get_by_text("Real child fixture.",exact=True)).to_be_visible()
                last.get_by_role("button",name="Page navigation").click()
                last.get_by_role("button",name="Open parent Parent.md").click()
                expect(last.get_by_text("Owner draft",exact=True)).to_be_visible()
                last.get_by_role("button",name="Page navigation").click()
                last.get_by_role("button",name="Open child Field notes.md").click()
                expect(last.get_by_text("Real child fixture.",exact=True)).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not blocked
                print(f"PASS {width}x{height}: create private child, real preview, parent and child navigation; no off-origin requests",flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()
if __name__=="__main__":
    run()
