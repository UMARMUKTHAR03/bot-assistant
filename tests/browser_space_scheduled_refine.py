"""Real local workspace fixtures: Space routing, loading/retry, Scheduled list/editor."""
import base64,io,os,secrets
from PIL import Image
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from functools import partial
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.browser_project_catalog import until

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking","--no-sandbox"])
            out=Path("/tmp/oxygen-task10-visual");out.mkdir(exist_ok=True)
            for w,h in ((1363,936),(500,856),(390,844),(320,568)):
                touch=w<600
                ctx=b.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",reduced_motion="reduce")
                blocked=[];fail_space=[False];fail_tasks=[False]
                def guard(route):
                    url=route.request.url
                    if not url.startswith(origin+"/"):
                        blocked.append(url);return route.abort()
                    if fail_space[0] and url==origin+"/api/workspace" and route.request.post_data_json.get("action")=="list":
                        fail_space[0]=False;return route.fulfill(status=503,content_type="application/json",body='{"error":"Fixture temporarily unavailable"}')
                    if fail_tasks[0] and route.request.method=="GET" and url==origin+"/api/tasks":
                        fail_tasks[0]=False;return route.fulfill(status=503,content_type="application/json",body='{"error":"Fixture temporarily unavailable"}')
                    return route.continue_()
                ctx.route("**/*",guard)
                def post(path,**kw):
                    r=ctx.request.post(origin+path,headers={"Origin":origin},data=kw)
                    assert r.ok,(path,r.text());return r.json()
                post("/auth/register",name="Workspace fixture",email=f"space-schedule-{w}@example.test",password=secrets.token_urlsafe(20))
                post("/api/workspace",action="create",name="Fixture note.txt",text="test note")
                image=io.BytesIO();Image.new("RGB",(40,30),(30,90,140)).save(image,format="PNG")
                post("/api/workspace",action="upload",name="Fixture photo.png",data=base64.b64encode(image.getvalue()).decode())
                post("/api/tasks",action="add",kind="reminder",title="Review fixture",prompt="Review local notes",delayMinutes=60,intervalMinutes=0)
                p=ctx.new_page();p.set_default_timeout(10000);p.goto(origin)
                until(p,"() => window.account && !document.querySelector('#message').disabled")
                p.evaluate("window.prefsReady")
                def snap(name):
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    p.screenshot(path=str(out/f"{w}-{name}.png"),animations="disabled",caret="hide")
                def sidebar():
                    if touch and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
                        p.locator("#sidebar-toggle").click()
                sidebar();p.locator("#sidebar-more-btn").click()
                p.locator("#sidebar-more-menu").get_by_role("button",name="Images",exact=True).click()
                space=p.locator("#space-view")
                expect(space.get_by_role("button",name="Images",exact=True)).to_have_attribute("aria-pressed","true")
                expect(space.get_by_role("button",name="Fixture photo.png",exact=True)).to_be_visible()
                expect(space.get_by_role("button",name="Fixture note.txt",exact=True)).to_have_count(0)
                space.get_by_label("Image source").select_option("uploaded")
                expect(space.get_by_role("button",name="Fixture photo.png",exact=True)).to_be_visible();snap("images")
                space.get_by_label("Image source").select_option("created")
                expect(space).to_contain_text("No images yet")
                space.get_by_role("button",name="Back to chat").click()
                fail_space[0]=True;sidebar();p.locator("#sidebar-space-btn").click()
                expect(space.get_by_role("button",name="Suggested",exact=True)).to_have_attribute("aria-pressed","true")
                expect(space).to_contain_text("Could not load Space")
                expect(space.get_by_role("button",name="Fixture photo.png",exact=True)).to_have_count(0)
                snap("space-error")
                space.get_by_role("button",name="Retry",exact=True).click()
                expect(space).to_contain_text("No recently opened files yet")
                space.get_by_role("button",name="Browse all files").click()
                expect(space.get_by_role("button",name="Fixture note.txt",exact=True)).to_be_visible()
                space.get_by_role("button",name="Grid view").click();snap("grid")
                space.get_by_role("button",name="Create",exact=True).click()
                d=p.locator("dialog[open]").filter(has_text="Create a file")
                expect(d.get_by_role("button",name="Page",exact=True)).to_be_visible()
                snap("create-menu");d.get_by_role("button",name="Close",exact=True).click()
                space.get_by_role("button",name="Back to chat").click()
                fail_tasks[0]=True;sidebar();p.locator("#sidebar-more-btn").click();p.locator("#more-tasks-btn").click()
                tasks=p.locator("#tasks-dialog")
                expect(tasks).to_contain_text("Could not load scheduled tasks")
                expect(tasks.locator("#tasks-form")).to_be_hidden()
                snap("tasks-error")
                tasks.get_by_role("button",name="Retry",exact=True).click()
                expect(tasks).to_contain_text("Review fixture")
                expect(tasks.locator(".scheduled-status")).to_have_text("Active")
                snap("tasks-list")
                tasks.get_by_role("button",name="Add scheduled task").click()
                expect(tasks.locator("#tasks-form")).to_be_visible()
                tasks.locator("#task-title-input").fill("Unsaved fixture");snap("task-add")
                tasks.get_by_role("button",name="Cancel",exact=True).click()
                expect(tasks.locator("#tasks-form")).to_be_hidden()
                assert len(ctx.request.get(origin+"/api/tasks").json()["tasks"])==1
                tasks.get_by_role("button",name="Add scheduled task").click()
                expect(tasks.locator("#task-title-input")).to_have_value("")
                tasks.locator("#task-title-input").fill("New fixture")
                tasks.locator("#task-prompt-input").fill("Read synthetic fixture")
                tasks.locator("#task-delay-input").fill("60")
                tasks.get_by_role("button",name="Schedule",exact=True).click()
                expect(tasks.locator("#tasks-form")).to_be_hidden()
                expect(tasks).to_contain_text("New fixture")
                row=tasks.locator(".scheduled-task-row").filter(has_text="New fixture")
                row.get_by_role("button",name="Pause",exact=True).click()
                expect(row.locator(".scheduled-status")).to_have_text("Paused")
                tasks.get_by_role("button",name="Paused",exact=True).click()
                expect(tasks.locator(".scheduled-task-row")).to_have_count(1);snap("task-paused")
                row.get_by_role("button",name="Resume",exact=True).click()
                expect(tasks).to_contain_text("No matching tasks")
                tasks.get_by_role("button",name="Close",exact=True).click()
                assert not blocked,blocked
                print(f"PASS {w}x{h}: Images route/reset, real provenance, error/retry, create menu, Scheduled list/editor/cancel/persist/pause/resume",flush=True)
                ctx.close()
            b.close()
        finally:
            server.shutdown();server.server_close()
if __name__=="__main__":run()
