"""Local browser acceptance for authenticated history. No real model/accounts or external network."""
from functools import partial
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter,ReplyCancelled
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet


class SlowOnce(MockAdapter):
    def __init__(self):
        self.started=threading.Event(); self.cancelled=threading.Event()
    def reply(self,messages,**kw):
        if messages[-1]["content"]=="Interrupt fixture" and not self.started.is_set():
            self.started.set()
            for _ in range(300):
                if kw.get("cancelled") and kw["cancelled"]():
                    self.cancelled.set()
                    raise ReplyCancelled("Stopped.")
                time.sleep(.025)
        return super().reply(messages,**kw)


def exercise(page,model,mobile):
    page.wait_for_function("() => (window.account && !document.querySelector('#message').disabled)")
    box=page.locator("#message"); heading=page.locator("#thread-header-title")
    messages=page.locator("#messages .message.assistant")
    def shot(name):
        output=os.getenv("OXYGEN_TASK5_SCREENSHOTS")
        if output:
            target=Path(output) / (("phone-" if mobile else "desktop-")+name+".png")
            page.screenshot(path=str(target),animations="disabled")
    def say(text):
        box.fill(text);page.get_by_role("button",name="Send message",exact=True).click()
    def actions(kind):
        heading.click()
        page.locator('#thread-context-menu [data-ctx="'+kind+'"]').click()
    def search(text):
        page.keyboard.press("Control+k")
        d=page.locator("dialog[open]").last
        d.get_by_role("searchbox").fill(text)
        return d
    say("Original first")
    expect(messages.last).to_contain_text("Mock reply: Original first")
    say("later Straße and தமிழ்")
    expect(messages.last).to_contain_text("Mock reply: later Straße")
    shot("chat-replies")
    heading.click()
    expect(page.locator('#thread-context-menu [data-ctx=delete] use')).to_have_attribute("href","#icon-trash")
    expect(page.locator('#thread-context-menu [data-ctx=archive] use')).to_have_attribute("href","#icon-archive")
    shot("chat-actions");page.keyboard.press("Escape")
    expect(page.locator('#thread-context-menu')).to_be_hidden()
    actions("rename"); d=page.locator("dialog[open]")
    d.get_by_role("textbox").fill("Original");d.get_by_role("button",name="Save",exact=True).click()
    expect(heading).to_have_text("Original")
    actions("pin")
    for _ in range(100):
        if page.evaluate("threadListData.some(c=>c.id===activeThreadId && c.pinned)"): break
        time.sleep(.1)
    assert page.evaluate("threadListData.some(c=>c.id===activeThreadId && c.pinned)")
    heading.click();expect(page.locator('#thread-context-menu [data-ctx=pin]')).to_contain_text("Unpin")
    expect(page.locator('#thread-context-menu [data-ctx=pin] use')).to_have_attribute("href","#icon-unpin")
    page.locator('#thread-context-menu [data-ctx=pin]').click()
    more=messages.first.get_by_role("button",name="More response actions")
    branch=messages.first.get_by_role("button",name="Branch from here")
    expect(branch).to_be_hidden()
    more.click()
    expect(branch).to_be_visible()
    shot("response-more-actions")
    more.press("Escape")
    expect(branch).to_be_hidden()
    more.click()
    branch.click()
    expect(heading).to_have_text("Branch: Original");expect(messages).to_have_count(1)
    expect(messages.first).to_contain_text("Original first")
    shot("chat-branch")
    say("Branch marker");expect(messages.last).to_contain_text("Mock reply: Branch marker")
    d=search("STRASSE")
    d.get_by_role("button",name="Original",exact=False).click()
    expect(heading).to_have_text("Original");expect(messages).to_have_count(2)
    expect(page.locator("#messages")).not_to_contain_text("Branch marker")
    say("Interrupt fixture")
    expect(page.get_by_role("button",name="Stop",exact=True)).to_be_visible()
    assert model.started.wait(4)
    page.get_by_role("button",name="Stop",exact=True).click()
    retry=page.get_by_role("button",name="Retry",exact=True)
    expect(retry).to_be_visible()
    assert model.cancelled.wait(6)
    retry.click()
    expect(messages.last).to_contain_text("Mock reply: Interrupt fixture")
    expect(messages).to_have_count(3)
    actions("archive")
    expect(heading).to_be_hidden()
    d=search("STRASSE")
    d.get_by_role("button",name="Original · Archived",exact=False).click()
    expect(heading).to_have_text("Original")
    actions("archive")
    actions("delete")
    d=page.locator("dialog[open]");expect(d.get_by_role("checkbox")).not_to_be_checked();shot("chat-delete-confirm");d.get_by_role("checkbox").check();d.get_by_role("button",name="Cancel").click()
    expect(heading).to_have_text("Original")
    actions("delete");page.locator("dialog[open]").get_by_role("button",name="Delete chat",exact=True).click()
    expect(heading).to_be_hidden()
    d=search("STRASSE");expect(d).to_contain_text("No results");page.keyboard.press("Escape")
    d=search("Branch marker");d.get_by_role("button",name="Branch: Original",exact=False).click()
    expect(heading).to_have_text("Branch: Original")
    print("phone-sized" if mobile else "desktop","branch, stop/retry, search, rename/pin/archive/restore/delete succeeded",flush=True)


def run():
    with tempfile.TemporaryDirectory() as d,sync_playwright() as pw:
        models=[]
        def factory(path):
            m=SlowOnce();models.append(m);return Chat(path,m)
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(d),factory);server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for width,height in ((1363,936),(390,844)):
                ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=width<500,is_mobile=width<500,
                                        reduced_motion="reduce",service_workers="block")
                external=[]
                def route(r):
                    if r.request.url.startswith(origin+"/"): return r.continue_()
                    external.append("external request blocked");return r.abort()
                ctx.route("**/*",route)
                response=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={
                    "name":"Fixture", "email":f"history-{width}@example.test", "password":secrets.token_urlsafe(20)})
                assert response.status==200
                page=ctx.new_page();page.set_default_timeout(6500);page.goto(origin,wait_until="domcontentloaded")
                page.wait_for_function("() => (window.account && !document.querySelector('#message').disabled)")
                exercise(page,models[-1],width<500);assert not external
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()

if __name__=="__main__":run()
