"""Local fixture project editor visual and persistence checks across four viewports."""
from functools import partial
from pathlib import Path
import os
import secrets
import tempfile
import time
from threading import Thread
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet


def until(page, predicate):
    for _ in range(100):
        if page.evaluate(predicate): return
        time.sleep(.1)
    raise AssertionError(predicate)


def run():
    output = os.environ.get("OXYGEN_TASK5_SCREENSHOTS")
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        server = ThreadingHTTPServer(("127.0.0.1",0), partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(Path(tmp), lambda p: Chat(p,MockAdapter()))
        server.local_personal_keys = False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"), args=["--disable-background-networking","--no-sandbox"])
            for width,height,touch in ((1363,936,False),(500,744,True),(390,844,True),(320,568,True)):
                ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch, locale="en-US",reduced_motion="reduce",service_workers="block")
                blocked=[]
                def guard(route):
                    if route.request.url.startswith(origin+"/"): return route.continue_()
                    blocked.append(route.request.url); return route.abort()
                ctx.route("**/*",guard)
                r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
                    data={"name":"Project fixture","email":f"appearance-{width}@example.test","password":secrets.token_urlsafe(20)})
                assert r.status==200,r.text()
                page=ctx.new_page();page.set_default_timeout(10000)
                page.goto(origin,wait_until="domcontentloaded")
                until(page,"window.account && !document.querySelector('#message').disabled")
                def open_sidebar():
                    if touch and not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
                        page.locator("#sidebar-toggle").click()
                def shot(name):
                    if output:
                        Path(output).mkdir(parents=True,exist_ok=True)
                        page.screenshot(path=str(Path(output)/f"{width}-{name}.png"),animations="disabled")
                open_sidebar()
                page.locator("#new-project-btn").click()
                d=page.get_by_role("dialog",name="New project")
                field=d.get_by_role("textbox",name="Project name")
                create=d.get_by_role("button",name="Create",exact=True)
                expect(create).to_be_disabled()
                expect(field).to_be_focused()
                shot("empty-project")
                field.fill(" General ")
                expect(create).to_be_disabled()
                field.fill("Study plans")
                d.get_by_role("button",name="Idea",exact=True).click()
                d.get_by_role("button",name="Purple",exact=True).click()
                expect(d.get_by_role("button",name="Idea",exact=True)).to_have_attribute("aria-pressed","true")
                expect(d.get_by_role("button",name="Purple",exact=True)).to_have_attribute("aria-pressed","true")
                assert d.evaluate("(el)=>el.scrollWidth<=el.clientWidth+1")
                shot("chosen-project-appearance")
                d.get_by_role("button",name="Cancel").click()
                assert ctx.request.get(origin+"/api/conversations").json()["projects"]==[]
                page.locator("#new-project-btn").click()
                d.get_by_role("textbox",name="Project name").fill("Study plans")
                d.get_by_role("button",name="Idea",exact=True).click()
                d.get_by_role("button",name="Purple",exact=True).click()
                create.click()
                expect(d).to_be_hidden()
                until(page,"window.draftProject==='Study plans'")
                open_sidebar()
                glyph=page.locator("#project-list .project-glyph")
                expect(glyph).to_have_attribute("data-project-color","purple")
                expect(glyph.locator("use")).to_have_attribute("href","#icon-bulb")
                shot("saved-project")
                page.locator("#new-project-btn").click()
                d.get_by_role("textbox",name="Project name").fill("Study plans")
                expect(create).to_be_disabled()
                expect(d).to_contain_text("already exists")
                d.get_by_role("button",name="Cancel").click()
                if not touch: page.locator(".project-row").first.hover()
                page.get_by_role("button",name="Rename Study plans",exact=True).click()
                edit=page.get_by_role("dialog",name="Rename project")
                expect(edit.get_by_role("button",name="Purple",exact=True)).to_have_attribute("aria-pressed","true")
                edit.get_by_role("button",name="Website",exact=True).click()
                edit.get_by_role("button",name="Green",exact=True).click()
                shot("edit-appearance")
                edit.get_by_role("button",name="Save",exact=True).click()
                expect(edit).to_be_hidden()
                expect(glyph).to_have_attribute("data-project-color","green")
                expect(glyph.locator("use")).to_have_attribute("href","#icon-site")
                page.reload(wait_until="domcontentloaded")
                until(page,"window.account && window.projectCatalog?.some(p=>p.name==='Study plans' && p.icon==='site' && p.color==='green')")
                open_sidebar()
                expect(glyph).to_have_attribute("data-project-color","green")
                shot("persisted-project")
                assert not blocked,blocked
                ctx.close()
                print(f"PASS {width}x{height}: validation, cancel, appearance create/edit/persistence and bounded dialog",flush=True)
            browser.close()
        finally:
            server.shutdown(); server.server_close()


if __name__=="__main__":
    run()
