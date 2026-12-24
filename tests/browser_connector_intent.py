"""Synthetic signed-in return intent, not a live provider or Firebase login test."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import os
from playwright.sync_api import sync_playwright, expect
from app import Chat, Handler, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TranscriptionJobs, TestTranscriptionAdapter


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"),args=["--no-sandbox"])
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f"http://127.0.0.1:{server.server_port}"
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            for i,(provider,ttl,expected) in enumerate([
                ("gmail",300_000,"Gmail"),("google-drive",300_000,"Google Drive"),
                ("github",-1000,None),("https://evil.invalid",300_000,None),
                ("outlook",30*60*1000+10_000,None),("constructor",300_000,None),
                ("gmail",300_000,"reject-extra"),(None,0,None)
            ]):
                ctx=browser.new_context(service_workers="block")
                ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                page=ctx.new_page();page.goto(origin)
                if provider:
                    page.evaluate("([id,ttl,extra]) => sessionStorage.setItem('oxygen:connector-intent:v1',JSON.stringify({provider:id,expiresAt:Date.now()+ttl,...(extra?{returnURL:'https://evil.invalid'}:{})}))",[provider,ttl,expected=="reject-extra"])
                # Local disposable signup establishes account; return happens in same tab.
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Fixture","email":f"connect{i}@example.test","password":"fixture-test-only"}).status==200
                page.reload()
                page.wait_for_function("()=> typeof window.consumeConnectorIntent === 'function' && !sessionStorage.getItem('oxygen:connector-intent:v1')")
                if expected and expected!="reject-extra":
                    dialog=page.get_by_role("dialog",name=expected)
                    expect(dialog).to_be_visible()
                    expect(dialog).to_contain_text("About")
                    expect(dialog).to_contain_text("Not connected")
                    assert dialog.locator("input").count()==0
                    assert dialog.get_by_role("button",name="Connect").count()==0
                    page.reload()
                    page.wait_for_function("()=>typeof window.consumeConnectorIntent==='function'")
                    expect(page.get_by_role("dialog",name=expected)).to_have_count(0)
                else:
                    assert page.locator("dialog[open]").count()==0
                ctx.close()
        finally:
            server.shutdown();server.server_close();browser.close()

if __name__=="__main__":
    run()
    print("PASS connector intent: valid exact slugs, stale/foreign/overlong/unknown rejected, one-shot login handoff; no provider requests")
