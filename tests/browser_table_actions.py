"""Actual signed-in local response table interactions, no provider or real clipboard."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright
from tests.browser_workspace_entry import Quiet
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs

TABLE = """| Label | Count | Delta |
|---|---:|---:|
| Alpha | 12 | -4 |
| =1+1 | 6 | 2 |
| <img src=x onerror=alert(1)> | 3 | 0 |"""

class TableModel(MockAdapter):
    def reply(self,messages,**kwargs):
        callback=kwargs.get("progress")
        if callback: callback({"fragment":TABLE})
        return TABLE

def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path: Chat(path,TableModel()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h,touch in ((1363,936,False),(390,844,True),(320,568,True)):
                ctx=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,locale="en-US",service_workers="block")
                blocked=[]
                def guard(route):
                    if route.request.url.startswith(origin+"/"): return route.continue_()
                    blocked.append(route.request.url);return route.abort()
                ctx.route("**/*",guard)
                ctx.add_init_script("""window.fixtureClipboard='';Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async t=>{window.fixtureClipboard=t}}});""")
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Table fixture","email":f"table-{w}@example.test","password":secrets.token_urlsafe(20)}).ok
                p=ctx.new_page();p.set_default_timeout(12000);p.goto(origin)
                p.wait_for_function("() => (window.account && !document.querySelector('#message').disabled)")
                p.locator("#message").fill("Show a fixture table")
                p.locator("#send").click()
                card=p.locator(".md-table-card").last
                expect(card.locator("table tr")).to_have_count(4)
                expect(card.locator("table img")).to_have_count(0)
                copy=card.get_by_role("button",name="Copy table",exact=True)
                copy.click()
                expect(card.get_by_role("status")).to_have_text("Table copied")
                exported=p.evaluate("fixtureClipboard")
                assert "Label\tCount\tDelta" in exported and "'=1+1\t6\t2" in exported and "Alpha\t12\t-4" in exported
                expand=card.get_by_role("button",name="Expand table")
                expand.click();dialog=p.get_by_role("dialog",name="Expanded table")
                expect(dialog).to_be_visible();expect(dialog.locator("table tr")).to_have_count(4)
                dialog.get_by_role("button",name="Copy table").click()
                expect(dialog.get_by_role("status")).to_have_text("Table copied")
                p.keyboard.press("Escape");expect(dialog).to_have_count(0);expect(expand).to_be_focused()
                toggle=card.get_by_role("button",name="Chart",exact=True)
                toggle.click();expect(toggle).to_have_attribute("aria-expanded","true")
                expect(card.locator(".md-chart-row")).to_have_count(3)
                card.get_by_label("Chart column").select_option("2")
                expect(card.locator(".md-chart-bar.negative")).to_have_count(1)
                # Rows show both original value and human-readable label.
                expect(card.locator(".md-chart-row").first).to_contain_text("-4")
                toggle.click();expect(card.locator(".md-table-chart")).to_be_hidden()
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), (w,h)
                assert not blocked, blocked
                print(f"PASS {w}x{h}: copy safe TSV, expand/focus, numeric column chart, no HTML execution or external request",flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()

if __name__=="__main__":run()
