"""Space recency, true file actions and media labels in local desktop/touch UI."""
import base64
from functools import partial
import os
import io
import wave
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
                r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Fixture","email":f"recent-{width}@example.test","password":secrets.token_urlsafe(20)})
                assert r.status==200
                def api(action,**kw):
                    r=ctx.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":action,**kw})
                    assert r.status==200,r.text()
                    return r.json()
                api("create",name="one.txt",text="first fixture")
                api("create",name="two.txt",text="second fixture")
                audio=io.BytesIO()
                with wave.open(audio,"wb") as wav:
                    wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(8000);wav.writeframes(b"\0"*160)
                api("upload",name="audio.wav",data=base64.b64encode(audio.getvalue()).decode())
                page=ctx.new_page();page.set_default_timeout(10000);page.goto(origin,wait_until="domcontentloaded")
                until(page,"() => window.account && !document.querySelector('#message').disabled")
                if touch: page.locator("#sidebar-toggle").tap()
                page.locator("#sidebar-space-btn").click()
                space=page.locator("#space-view")
                expect(space).to_contain_text("No recently opened files yet")
                space.get_by_role("button",name="Browse all files").click()
                space.get_by_role("button",name="More options for one.txt").click()
                menu=page.locator("dialog[open]").filter(has_text="one.txt")
                expect(menu.get_by_role("button",name="Open preview")).to_be_visible()
                assert all(f["openedAt"] is None for f in api("list")["files"])
                menu.get_by_role("button",name="Open preview").click()
                expect(menu).to_contain_text("first fixture")
                menu.get_by_role("button",name="Close").click()
                space.get_by_role("button",name="Suggested").click()
                expect(space.get_by_role("button",name="one.txt",exact=True)).to_be_visible()
                expect(space.get_by_role("button",name="two.txt",exact=True)).to_have_count(0)
                space.get_by_role("button",name="All",exact=True).click()
                space.get_by_role("button",name="two.txt",exact=True).click()
                menu=page.locator("dialog[open]").filter(has_text="two.txt")
                expect(menu).to_contain_text("second fixture")
                menu.get_by_role("button",name="Close").click()
                space.get_by_role("button",name="Suggested").click()
                expect(space.locator(".ws-file-open").first).to_have_accessible_name("two.txt")
                space.get_by_role("button",name="Audio",exact=True).click()
                expect(space.get_by_role("button",name="audio.wav",exact=True)).to_be_visible()
                expect(space.get_by_role("button",name="Meetings",exact=True)).to_have_count(0)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not blocked
                print(f"PASS {width}x{height}: true menu/no incidental open, actual recency order, Audio category",flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()
if __name__=="__main__":
    run()
