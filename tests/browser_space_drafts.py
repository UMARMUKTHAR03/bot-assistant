"""Source-backed edit, previous versions and same-file restore in web UI."""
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
                headers={"Origin":origin}
                r=ctx.request.post(origin+"/auth/register",headers=headers,data={"name":"Fixture","email":f"draft-{width}@example.test","password":secrets.token_urlsafe(20)})
                assert r.status==200
                r=ctx.request.post(origin+"/api/workspace",headers=headers,data={"action":"create","name":"editable.md","text":"Original fixture draft"})
                assert r.status==200
                fid=r.json()["id"]
                page=ctx.new_page();page.set_default_timeout(10000);page.goto(origin,wait_until="domcontentloaded")
                until(page,"() => window.account && !document.querySelector('#message').disabled")
                if touch:page.locator("#sidebar-toggle").tap()
                page.locator("#sidebar-space-btn").click()
                space=page.locator("#space-view")
                space.get_by_role("button",name="All",exact=True).click()
                space.get_by_role("button",name="More options for editable.md").click()
                options=page.locator("dialog[open]").filter(has_text="editable.md")
                options.get_by_role("button",name="Edit original").click()
                editor=page.locator("dialog[open]").filter(has_text="Edit original — editable.md")
                area=editor.get_by_role("textbox",name="Draft content")
                expect(area).to_have_value("Original fixture draft")
                area.evaluate("(el)=>{el.focus();el.setSelectionRange(0,8)}")
                editor.get_by_role("button",name="Add private note").click()
                note=editor.get_by_role("textbox",name="Private note")
                note.fill("Cancelled note")
                editor.get_by_role("button",name="Cancel note").click()
                expect(editor).to_contain_text("No private passage notes yet.")
                area.evaluate("(el)=>{el.focus();el.setSelectionRange(0,8)}")
                editor.get_by_role("button",name="Add private note").click()
                editor.get_by_role("textbox",name="Private note").fill("Check opening")
                editor.get_by_role("button",name="Save private note").click()
                expect(editor).to_contain_text("Anchored to saved revision")
                expect(editor).to_contain_text("Check opening")
                editor.get_by_role("button",name="Locate passage").click()
                assert area.evaluate("(el)=>el.value.slice(el.selectionStart,el.selectionEnd)")=="Original"
                area.fill("Updated fixture draft")
                editor.get_by_role("button",name="Save original").click()
                expect(editor).to_contain_text("Saved in the original file.")
                expect(editor).to_contain_text("Historical excerpt — revision changed")
                expect(editor.get_by_role("button",name="Locate passage")).to_have_count(0)
                assert ctx.request.get(origin+"/api/files/"+fid).body()==b"Updated fixture draft"
                editor.get_by_role("button",name="Version history").click()
                editor.get_by_role("button",name="Preview version 1").click()
                expect(editor.locator(".ws-draft-history pre")).to_contain_text("Original fixture draft")
                restore=editor.get_by_role("button",name="Restore version 1")
                page.once("dialog",lambda dialog:dialog.dismiss())
                restore.click()
                assert ctx.request.get(origin+"/api/files/"+fid).body()==b"Updated fixture draft"
                page.once("dialog",lambda dialog:dialog.accept())
                restore.click()
                expect(editor).to_contain_text("Previous version restored.")
                expect(area).to_have_value("Original fixture draft")
                expect(editor).to_contain_text("Anchored to saved revision")
                delete_note=editor.get_by_role("button",name="Delete private note")
                page.once("dialog",lambda dialog:dialog.dismiss())
                delete_note.click()
                expect(editor).to_contain_text("Check opening")
                page.once("dialog",lambda dialog:dialog.accept())
                delete_note.click()
                expect(editor).to_contain_text("No private passage notes yet.")
                assert ctx.request.get(origin+"/api/files/"+fid).body()==b"Original fixture draft"
                area.fill("Discard me")
                page.once("dialog",lambda dialog:dialog.dismiss())
                editor.get_by_role("button",name="Done").click()
                expect(area).to_have_value("Discard me")
                page.once("dialog",lambda dialog:dialog.accept())
                editor.get_by_role("button",name="Done").click()
                expect(editor).to_have_count(0)
                assert ctx.request.get(origin+"/api/files/"+fid).body()==b"Original fixture draft"
                r=ctx.request.post(origin+"/api/workspace",headers=headers,data={"action":"draft-open","id":fid,"source":"generated"})
                assert r.status==200 and len(r.json()["versions"])==2
                assert not blocked
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                print(f"PASS {width}x{height}: same-ID source edit, previous version preview, restore cancel/confirm and unsaved exit protection, exact passage notes detach/reattach/delete",flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()
if __name__=="__main__":
    run()
