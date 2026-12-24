"""Local synthetic signed-in workspace: hosted vs local key-entry dialogs. No external requests."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import os
from playwright.sync_api import sync_playwright, expect
from app import Chat, Handler, ThreadingHTTPServer, local_personal_keys_allowed
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TranscriptionJobs, TestTranscriptionAdapter

def run():
    with TemporaryDirectory() as tmp, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"),args=["--no-sandbox"])
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f"http://127.0.0.1:{server.server_port}"
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            for is_local in (False,True):
                server.local_personal_keys=local_personal_keys_allowed("127.0.0.1",{} if is_local else {"RENDER":"true"})
                ctx=browser.new_context(service_workers="block")
                ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Fixture", "email":f"qa{int(is_local)}@example.test","password":"fixture-test-only"}).status==200
                page=ctx.new_page();page.goto(origin);page.wait_for_function("() => (typeof window.openProvider==='function' && typeof openConnector==='function')")
                page.evaluate("window.openProvider()")
                if is_local:
                    expect(page.get_by_placeholder("Paste your API key")).to_be_visible()
                else:
                    expect(page.get_by_role("heading",name="Hosted model")).to_be_visible()
                    assert page.get_by_placeholder("Paste your API key").count()==0
                    assert page.locator("#settings-form").count()==0
                page.evaluate("document.querySelector('dialog[open]').close()")
                page.evaluate("openConnector('Gmail')")
                dialog=page.locator("dialog[open]")
                if is_local:
                    expect(dialog.locator("input[type=password]")).to_be_visible()
                else:
                    expect(dialog).to_contain_text("only in a local ChatTPG installation")
                    assert dialog.locator("input").count()==0
                ctx.close()
        finally:
            server.shutdown();server.server_close();browser.close()

if __name__=="__main__":
    run()
    print("PASS: hosted workspace shows neither key nor connector token inputs; both remain available on local install.")
