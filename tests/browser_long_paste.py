"""Long-paste acceptance in isolated headless Chromium; synthetic workspace, no external network."""
from functools import partial
import os
from pathlib import Path
import secrets
import tempfile
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet


def check(page,width):
    page.wait_for_function("() => (window.account && !document.querySelector('#message').disabled)")
    editor=page.locator("#message");chips=page.locator("#selected-files li")
    status=page.locator("#turn-status")
    undo=page.get_by_role("button",name="Show Pasted text.txt in text field",exact=True)
    network=[]
    page.on("request",lambda req: network.append(req.url.split("/")[-1]) if req.method=="POST" else None)
    def paste(text):
        # Chromium's isolated virtual clipboard, not a desktop/user clipboard.
        editor.focus();page.evaluate("s=>navigator.clipboard.writeText(s)",text);editor.press("Control+v")
    payload="a"*9998+"தமிழ்"
    editor.fill("");paste("a"*10000)
    expect(editor).to_have_value("a"*10000);expect(chips).to_have_count(0)
    editor.fill("");paste("🙂"*5001)
    expect(editor).to_have_value("🙂"*5001);expect(chips).to_have_count(0)
    editor.fill("keep XX later");editor.evaluate("e=>e.setSelectionRange(5,7)")
    paste(payload);expect(undo).to_be_visible();expect(editor).to_have_value("keep XX later")
    assert page.evaluate("v=>!JSON.stringify(localStorage).includes(v)",payload)
    undo.click();expect(editor).to_have_value("keep "+payload+" later");expect(chips).to_have_count(0)
    editor.fill("");paste(payload);expect(chips).to_have_count(1)
    editor.fill("edited");editor.evaluate("e=>e.setSelectionRange(2,5)")
    undo.click();expect(editor).to_have_value("edite"+payload+"d")
    editor.fill("");paste(payload);expect(chips).to_have_count(1)
    editor.fill("z"*15000);undo.click()
    expect(chips).to_have_count(1);expect(status).to_contain_text("still attached")
    editor.fill("");undo.click();expect(chips).to_have_count(0);expect(editor).to_have_value(payload)
    editor.fill("untouched");paste("x"*21000)
    expect(editor).to_have_value("untouched");expect(chips).to_have_count(0);expect(status).to_contain_text("smaller section")
    # Within textarea capacity, outside single-file parse capacity: native raw text, not truncation.
    editor.fill("");paste("x"*17000);expect(editor).to_have_value("x"*17000);expect(chips).to_have_count(0)
    editor.fill("");editor.dispatch_event("compositionstart");paste(payload);expect(chips).to_have_count(0)
    editor.dispatch_event("compositionend")
    editor.fill("");paste(payload);expect(chips).to_have_count(1);paste(payload);expect(chips).to_have_count(2)
    expect(page.get_by_role("button",name="Show Pasted text (2).txt in text field",exact=True)).to_be_visible()
    if width<600:page.locator("#sidebar-toggle").click()
    page.locator("#new-chat-btn").click();expect(chips).to_have_count(0)
    assert "attachments" not in network and "chat" not in network and "workspace" not in network,network
    # Explicit Send is the first point the attached file may leave the local draft.
    editor.fill("Read this fixture");paste(payload);expect(chips).to_have_count(1)
    expect(page.locator("#messages li.message")).to_have_count(0)
    page.get_by_role("button",name="Send message",exact=True).click()
    expect(page.locator("#messages .message.assistant")).to_contain_text("Mock reply:")
    assert network.count("attachments")==1 and network.count("chat")==1,network
    expect(chips).to_have_count(0)
    print(width,"long paste: threshold/IME/private attachment/edit-aware restore/thread reset/explicit send passed",flush=True)


def main():
    with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for width,height in ((1363,936),(390,844)):
                ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=width<600,is_mobile=width<600,
                                        service_workers="block",reduced_motion="reduce")
                ctx.grant_permissions(["clipboard-read","clipboard-write"],origin=origin)
                external=[]
                def route(r):
                    if r.request.url.startswith(origin+"/"):return r.continue_()
                    external.append(True);return r.abort()
                ctx.route("**/*",route)
                r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"email":f"paste{width}@example.test","name":"Fixture","password":secrets.token_urlsafe(20)})
                assert r.status==200
                page=ctx.new_page();page.set_default_timeout(6000);page.goto(origin,wait_until="domcontentloaded");check(page,width)
                assert not external;ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()
if __name__=="__main__":main()
