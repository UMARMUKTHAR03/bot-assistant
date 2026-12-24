"""Real signed-in browser project/Library journey using synthetic local accounts."""
from functools import partial
import os
from pathlib import Path
import secrets
import time
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright
from app import Chat, Handler, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs


def until(page, predicate):
    for _ in range(100):
        if page.evaluate(predicate): return
        time.sleep(.1)
    raise AssertionError(predicate)


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda p:Chat(p,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking","--no-sandbox"])
            for width,height,touch in ((1363,936,False),(390,844,True)):
                ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch,
                                        locale="en-US",reduced_motion="reduce",service_workers="block")
                blocked=[]
                def guard(route):
                    if route.request.url.startswith(origin+"/"): return route.continue_()
                    blocked.append(route.request.url);return route.abort()
                ctx.route("**/*",guard)
                r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
                    data={"name":"Fixture","email":f"projects-{width}@example.test","password":secrets.token_urlsafe(20)})
                assert r.status==200
                r=ctx.request.post(origin+"/api/workspace",headers={"Origin":origin},
                    data={"action":"create","name":"fixture-note.txt","text":"Only synthetic fixture bytes."})
                assert r.status==200
                r=ctx.request.post(origin+"/api/workspace",headers={"Origin":origin},
                    data={"action":"create","name":"project-reference.txt","text":"Explicit project file fixture."})
                assert r.status==200
                # Limit fixture locator waits so failures surface promptly.
                page=ctx.new_page();page.set_default_timeout(8000);page.goto(origin,wait_until="domcontentloaded")
                until(page,"() => window.account && !document.querySelector('#message').disabled")
                if touch: page.locator("#sidebar-toggle").click()
                new=page.locator("#new-project-btn")
                if not new.is_visible(): page.locator("#sidebar-toggle").click()
                new.click()
                dialog=page.get_by_role("dialog",name="New project")
                expect(dialog.get_by_role("button",name="Create",exact=True)).to_be_disabled()
                dialog.get_by_role("textbox",name="Project name").fill("general")
                expect(dialog.get_by_role("button",name="Create",exact=True)).to_be_disabled()
                expect(dialog).to_contain_text("General is reserved")
                dialog.get_by_role("textbox",name="Project name").fill("Fixture project")
                dialog.get_by_role("button",name="Idea",exact=True).click()
                dialog.get_by_role("button",name="Purple",exact=True).click()
                expect(dialog.get_by_role("button",name="Idea",exact=True)).to_have_attribute("aria-pressed","true")
                expect(dialog.get_by_role("button",name="Purple",exact=True)).to_have_attribute("aria-pressed","true")
                dialog.get_by_role("button",name="Create",exact=True).click()
                until(page,"() => window.draftProject === 'Fixture project'")
                expect(page.locator("#project-list")).to_contain_text("Fixture project")
                expect(page.locator("#project-list .project-glyph")).to_have_attribute("data-project-color","purple")
                expect(page.locator("#project-list .project-glyph use")).to_have_attribute("href","#icon-bulb")
                # Edit the real per-project setting; cancel must not write.
                if touch and not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
                    page.locator("#sidebar-toggle").click()
                ctl=page.get_by_role("button",name="Project instructions for Fixture project")
                if not touch: page.locator(".project-row").first.hover()
                ctl.click()
                editor=page.get_by_role("dialog",name="Project instructions")
                expect(editor).to_contain_text("in this project only")
                editor.get_by_role("textbox").fill("Cancelled instructions")
                editor.get_by_role("button",name="Cancel").click()
                ctl.click()
                expect(editor.get_by_role("textbox")).to_have_value("")
                editor.get_by_role("textbox").fill("Synthetic project guidance")
                editor.get_by_role("button",name="Save").click()
                until(page,"() => window.projectCatalog?.some(x=>x.instructions==='Synthetic project guidance')")
                # Side panel closes on mobile when starting a chat.
                if touch and page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
                    page.locator("#sidebar-close-btn").click()
                page.locator("#attach").click()
                page.get_by_role("button",name="Add Space files",exact=False).click()
                picker=page.locator("dialog").filter(has_text="Add from Space")
                expect(picker).to_be_visible()
                picker.get_by_role("searchbox").fill("No such file")
                expect(picker).to_contain_text("No matching files")
                picker.get_by_role("button",name="Cancel").click()
                expect(page.locator("#selected-files > *")).to_have_count(0)
                page.locator("#attach").click()
                page.get_by_role("button",name="Add Space files",exact=False).click()
                picker=page.locator("dialog").filter(has_text="Add from Space")
                picker.get_by_role("searchbox").fill("fixture-note")
                picker.get_by_role("button",name="fixture-note.txt").click()
                expect(page.locator("#selected-files")).to_contain_text("fixture-note.txt")
                # Project linking is explicit and does not attach until selected.
                page.locator("#attach").click()
                page.locator("#project-files-tool").click()
                pfiles=page.locator("dialog").filter(has_text="Project files — Fixture project")
                expect(pfiles).to_contain_text("No files linked yet.")
                with page.expect_file_chooser() as chooser:
                    pfiles.get_by_role("button",name="Upload a project file").click()
                chooser.value.set_files([])
                expect(pfiles).to_contain_text("No files linked yet.")
                with page.expect_file_chooser() as chooser:
                    pfiles.get_by_role("button",name="Upload a project file").click()
                chooser.value.set_files({"name":"direct-browser.txt","mimeType":"text/plain","buffer":b"direct project browser fixture"})
                expect(pfiles.get_by_role("button",name="Preview direct-browser.txt")).to_be_visible()
                expect(page.locator("#selected-files > *")).to_have_count(1)
                pfiles.get_by_role("button",name="Preview direct-browser.txt").click()
                preview=page.locator("dialog").filter(has_text="direct project browser fixture")
                expect(preview).to_be_visible()
                preview.get_by_role("button",name="Close").click()
                with page.expect_download() as download:
                    pfiles.get_by_role("button",name="Download direct-browser.txt").click()
                assert download.value.path().read_bytes()==b"direct project browser fixture"
                pfiles.get_by_role("button",name="Remove link to direct-browser.txt").click()
                expect(pfiles).to_contain_text("No files linked yet.")
                pfiles.get_by_role("button",name="Link saved file from Space").click()
                pfiles.get_by_role("searchbox",name="Search Space files").fill("project-reference")
                pfiles.get_by_role("button",name="Link project-reference.txt").click()
                expect(pfiles.get_by_role("button",name="Attach project-reference.txt")).to_be_visible()
                expect(page.locator("#selected-files > *")).to_have_count(1)
                pfiles.get_by_role("button",name="Remove link to project-reference.txt").click()
                expect(pfiles).to_contain_text("No files linked yet.")
                pfiles.get_by_role("button",name="Link saved file from Space").click()
                pfiles.get_by_role("searchbox",name="Search Space files").fill("project-reference")
                pfiles.get_by_role("button",name="Link project-reference.txt").click()
                pfiles.get_by_role("button",name="Attach project-reference.txt").click()
                expect(page.locator("#selected-files")).to_contain_text("project-reference.txt")
                expect(page.locator("#selected-files > *")).to_have_count(2)
                page.locator("#message").fill("Hello")
                page.locator("#send").click()
                until(page,"() => activeThreadId !== '__draft__' && window.draftProject === ''")
                result=ctx.request.get(origin+"/api/conversations").json()
                assert any(c["space"]=="Fixture project" and c["mode"]=="chat" for c in result["conversations"]),result
                pid=next(p["id"] for p in result["projects"] if p["name"]=="Fixture project")
                page.get_by_role("button",name="More response actions").last.click()
                save_source=page.get_by_role("button",name="Save reply to project sources")
                expect(save_source).to_be_visible()
                save_source.click()
                review=page.get_by_role("dialog",name="Save reply to project sources")
                review.get_by_role("button",name="Cancel").click()
                linked=ctx.request.post(origin+"/api/workspace",headers={"Origin":origin},
                    data={"action":"project-files","projectId":pid}).json()["files"]
                assert [f["name"] for f in linked]==["project-reference.txt"]
                save_source.click()
                review.get_by_role("button",name="Save",exact=True).click()
                expect(review).to_be_hidden()
                page.reload(wait_until="domcontentloaded")
                until(page,"() => window.projectCatalog?.some(x=>x.name==='Fixture project' && x.instructions==='Synthetic project guidance')")
                pid=next(p["id"] for p in result["projects"] if p["name"]=="Fixture project")
                linked=ctx.request.post(origin+"/api/workspace",headers={"Origin":origin},
                    data={"action":"project-files","projectId":pid}).json()["files"]
                assert len(linked)==2 and any(f["name"].startswith("Reply-") for f in linked) and any(f["name"]=="project-reference.txt" for f in linked)
                item=next(p for p in ctx.request.get(origin+"/api/conversations").json()["projects"] if p["id"]==pid)
                assert (item["icon"],item["color"])==("bulb","purple")
                assert not blocked
                print(f"PASS {width}x{height}: create, scoped instructions save/cancel/reload, saved file search/cancel/attach/send, explicit project file upload/preview/download/link/remove/attach and save-reply cancel/save",flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()


if __name__ == "__main__":
    run()
