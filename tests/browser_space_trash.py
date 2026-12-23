"""Private Trash confirmation and exact restoration through desktop/touch Space."""
from functools import partial
import os,secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from app import Chat,Handler,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_project_catalog import until


def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda p:Chat(p,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking","--no-sandbox"])
            for width,height,touch in ((1363,936,False),(390,844,True)):
                ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch,service_workers="block")
                blocked=[]
                def guard(route):
                    if not route.request.url.startswith(origin+"/"):
                        blocked.append(route.request.url);return route.abort()
                    return route.continue_()
                ctx.route("**/*",guard)
                r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Fixture","email":f"trash-{width}@example.test","password":secrets.token_urlsafe(20)})
                assert r.status==200
                def api(action,**kw):
                    r=ctx.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":action,**kw})
                    assert r.status==200,r.text()
                    return r.json()
                fid=api("create",name="restore fixture.txt",text="Original fixture bytes")["id"]
                untouched=api("create",name="keep.txt",text="Unchanged")["id"]
                page=ctx.new_page();page.set_default_timeout(10000);page.goto(origin,wait_until="domcontentloaded")
                until(page,"() => window.account && !document.querySelector('#message').disabled")
                if touch:page.locator("#sidebar-toggle").tap()
                page.locator("#sidebar-space-btn").click()
                space=page.locator("#space-view")
                space.get_by_role("button",name="All",exact=True).click()
                file=space.get_by_role("button",name="restore fixture.txt",exact=True)
                expect(file).to_be_visible()
                def trash_menu():
                    space.get_by_role("button",name="More options for restore fixture.txt").click()
                    return page.locator("dialog[open]").filter(has_text="restore fixture.txt")
                d=trash_menu()
                page.once("dialog",lambda dialog:dialog.dismiss())
                d.get_by_role("button",name="Move to Trash").click()
                expect(d).to_be_visible()
                assert api("trash-list")["files"]==[]
                page.once("dialog",lambda dialog:dialog.accept())
                d.get_by_role("button",name="Move to Trash").click()
                expect(file).to_have_count(0)
                assert ctx.request.get(origin+"/api/files/"+fid).status==404
                space.get_by_role("button",name="Trash",exact=True).click()
                expect(space).to_contain_text("Restore items for up to 30 days")
                restore=space.get_by_role("button",name="Restore restore fixture.txt")
                expect(restore).to_be_visible()
                page.once("dialog",lambda dialog:dialog.dismiss())
                restore.click()
                expect(restore).to_be_visible()
                page.once("dialog",lambda dialog:dialog.accept())
                restore.click()
                expect(restore).to_have_count(0)
                assert ctx.request.get(origin+"/api/files/"+fid).body()==b"Original fixture bytes"
                space.get_by_role("button",name="All",exact=True).click()
                expect(file).to_be_visible()
                d=trash_menu()
                page.once("dialog",lambda dialog:dialog.accept())
                d.get_by_role("button",name="Move to Trash").click()
                expect(file).to_have_count(0)
                space.get_by_role("button",name="Trash",exact=True).click()
                forever=space.get_by_role("button",name="Delete forever restore fixture.txt")
                expect(forever).to_be_visible()
                page.once("dialog",lambda dialog:dialog.dismiss())
                forever.click()
                expect(forever).to_be_visible()
                page.once("dialog",lambda dialog:dialog.accept())
                forever.click()
                expect(forever).to_have_count(0)
                assert ctx.request.get(origin+"/api/files/"+fid).status==404
                assert ctx.request.get(origin+"/api/files/"+untouched).body()==b"Unchanged"
                assert not blocked
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                print(f"PASS {width}x{height}: move/cancel/restore exact bytes/delete forever confirm, unaffected live file",flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()
if __name__=="__main__":
    run()
