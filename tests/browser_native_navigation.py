"""iPhone reference web equivalents verified through actual local UI, not physical iOS."""
import os,secrets,sqlite3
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
            for w,h in ((1363,936),(390,844),(320,568)):
                touch=w<600
                ctx=b.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",reduced_motion="reduce")
                blocked=[]; held=[]; delay_tasks=[False]
                def guard(route):
                    if delay_tasks[0] and route.request.method=="GET" and route.request.url==origin+"/api/tasks":
                        delay_tasks[0]=False
                        held.append((route,route.fetch()))
                        return
                    if route.request.url.startswith(origin+"/"):return route.continue_()
                    blocked.append(route.request.url);return route.abort()
                ctx.route("**/*",guard)
                def post(path,**kw):
                    r=ctx.request.post(origin+path,headers={"Origin":origin},data=kw)
                    assert r.ok,(path,r.text())
                    return r.json()
                post("/auth/register",name="Native fixture",email=f"native-{w}@example.test",password=secrets.token_urlsafe(20))
                doc=post("/api/workspace",action="create",name="Favorite fixture.txt",text="Private test")["id"]
                r=ctx.request.post(origin+"/api/attachments",headers={"Origin":origin,"X-File-Name":"Attachment fixture.txt","X-Chat-Upload":"1"},data=b"Attached text")
                assert r.ok,r.text()
                reply=post("/api/chat",threadId="__draft__",message="Native thread needle",attachments=[r.json()])
                cid=reply["threadId"]
                post("/api/tasks",action="add",kind="reminder",title="Active fixture",prompt="Read",delayMinutes=60,intervalMinutes=0)
                rows=post("/api/tasks",action="add",kind="reminder",title="Paused fixture",prompt="Review",delayMinutes=60,intervalMinutes=30)["tasks"]
                post("/api/tasks",action="toggle",id=next(t["id"] for t in rows if t["title"]=="Paused fixture"),enabled=False)
                completed=post("/api/tasks",action="add",kind="reminder",title="Completed fixture",prompt="Delivered fixture",delayMinutes=60,intervalMinutes=0)["tasks"]
                completed_id=next(t["id"] for t in completed if t["title"]=="Completed fixture")
                # Move only the synthetic fixture due time into the past, then
                # run the real scheduler API to create actual terminal history.
                # No externally scheduled work, providers or user data involved.
                for path in Path(tmp).glob("*.sqlite3"):
                    if path.name=="accounts.sqlite3":continue
                    with sqlite3.connect(path) as db:
                        db.execute("UPDATE scheduled_tasks SET next_run_at=? WHERE id=? AND title=?",("2000-01-01T00:00:00+00:00",completed_id,"Completed fixture"))
                assert next(t for t in post("/api/tasks",action="run-due")["tasks"] if t["id"]==completed_id)["runs"][0]["status"]=="Completed"
                p=ctx.new_page();p.set_default_timeout(12000);p.goto(origin)
                until(p,"() => window.account && !document.querySelector('#message').disabled")
                p.evaluate("window.prefsReady")
                def act(loc):
                    loc.tap() if touch else loc.click()
                def sidebar():
                    if touch and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
                        act(p.locator("#sidebar-toggle"))
                if touch:
                    act(p.locator(".phone-tabs").get_by_role("button",name="More",exact=True))
                    grid=p.locator(".phone-grid")
                    assert grid.get_by_role("button").evaluate_all("(buttons)=>buttons.slice(0,8).map(b=>b.getAttribute('aria-label'))")==["Space","Projects","Images","Scheduled","Coding workspace","Plugins","Customize","Sites"]
                    act(grid.get_by_role("button",name="Space",exact=True))
                else:
                    act(p.locator("#sidebar-space-btn"))
                s=p.locator("#space-view")
                expect(s).to_be_visible()
                act(s.get_by_role("button",name="Favorites",exact=True))
                expect(s).to_contain_text("No favorite files yet")
                act(s.get_by_role("button",name="All",exact=True))
                act(s.get_by_role("button",name="Favorite Favorite fixture.txt",exact=True))
                expect(s.get_by_role("button",name="Remove favorite Favorite fixture.txt",exact=True)).to_be_visible()
                act(s.get_by_role("button",name="Favorites",exact=True))
                expect(s.get_by_role("button",name="Favorite fixture.txt",exact=True)).to_be_visible()
                expect(s.get_by_role("button",name="Attachment fixture.txt",exact=True)).to_have_count(0)
                assert next(f for f in post("/api/workspace",action="list")["files"] if f["id"]==doc)["favorite"] is True
                act(s.get_by_role("button",name="Remove favorite Favorite fixture.txt",exact=True))
                expect(s).to_contain_text("No favorite files yet")
                act(s.get_by_role("button",name="Back to chat"))
                sidebar()
                p.locator("#thread-list .thread-select").first.click()
                expect(p.locator("#conversation")).to_contain_text("Native thread needle")
                if touch:
                    tabs=p.locator(".phone-tabs");expect(tabs).to_be_visible()
                    nav=tabs.bounding_box();composer=p.locator("#composer").bounding_box()
                    assert composer["y"]+composer["height"]<=nav["y"]+1,(composer,nav)
                    act(p.locator("#message"));expect(tabs).to_be_hidden()
                    p.locator("#message").blur();expect(tabs).to_be_visible()
                    nav=tabs.bounding_box();composer=p.locator("#composer").bounding_box()
                    assert composer["y"]+composer["height"]<=nav["y"]+1,(composer,nav)
                trigger=p.locator("#phone-chat-more" if touch else "#thread-header-title")
                act(trigger)
                menu=p.locator("#thread-context-menu")
                expect(menu).to_be_visible()
                expect(menu.get_by_role("button",name="Find in chat")).to_be_visible()
                box=menu.bounding_box()
                assert box["x"]>=0 and box["x"]+box["width"]<=w+1,box
                act(menu.get_by_role("button",name="Find in chat"))
                d=p.get_by_role("dialog",name="Find in chat")
                d.get_by_role("searchbox").fill("thread needle")
                expect(d.get_by_role("button",name="You: Native thread needle")).to_be_visible()
                act(d.get_by_role("button",name="You: Native thread needle"))
                expect(d).to_have_count(0)
                assert p.evaluate("document.activeElement.dataset.savedMessageId") is not None
                act(trigger);act(menu.get_by_role("button",name="Uploaded files"))
                d=p.get_by_role("dialog",name="Uploaded files")
                expect(d.get_by_role("button",name="Attachment fixture.txt")).to_be_visible()
                d.get_by_role("searchbox").fill("unknown")
                expect(d).to_contain_text("No matching attachments.")
                act(d.get_by_role("button",name="Close"));act(trigger);act(menu.get_by_role("button",name="New chat"))
                until(p,"() => activeThreadId==='__draft__'")
                # Existing task entry from sidebar remains; mobile More tested above.
                sidebar();act(p.locator("#sidebar-more-btn"));act(p.locator("#more-tasks-btn"))
                tasks=p.locator("#tasks-dialog")
                expect(tasks).to_contain_text("Active fixture")
                expect(tasks).to_contain_text("Paused fixture")
                act(tasks.get_by_role("button",name="Active",exact=True))
                expect(tasks).to_contain_text("Active fixture");expect(tasks).not_to_contain_text("Paused fixture")
                act(tasks.get_by_role("button",name="Paused",exact=True))
                expect(tasks).not_to_contain_text("Active fixture");expect(tasks).to_contain_text("Paused fixture")
                tasks.get_by_role("searchbox").fill("nonexistent")
                expect(tasks).to_contain_text("No matching tasks")
                act(tasks.get_by_role("button",name="Completed",exact=True))
                expect(tasks).to_contain_text("No matching tasks")
                tasks.get_by_role("searchbox").fill("")
                expect(tasks).to_contain_text("Completed fixture")
                expect(tasks).not_to_contain_text("Active fixture")
                expect(tasks).not_to_contain_text("Paused fixture")
                act(tasks.get_by_role("button",name="Close",exact=True))
                # A delayed old GET must not resurrect cached prompts after
                # explicit assistant reset. Hook is also invoked by applyProfile
                # in the integrated settings lane.
                delay_tasks[0]=True
                sidebar();act(p.locator("#sidebar-more-btn"));act(p.locator("#more-tasks-btn"))
                for _ in range(80):
                    if held:break
                    p.wait_for_timeout(50)
                assert held
                old_generation=p.evaluate("assistantGeneration")
                post("/api/profile",action="delete",confirmation="DELETE")
                p.evaluate("window.clearScheduledTaskCache()")
                for route,response in held:route.fulfill(response=response)
                expect(tasks).to_be_hidden()
                p.wait_for_timeout(150)
                assert p.evaluate("scheduledRows.length===0")
                assert not p.locator("#tasks-list").text_content().count("Completed fixture")
                assert ctx.request.post(origin+"/api/tasks",headers={"Origin":origin},
                    data={"action":"add","title":"Old task","prompt":"Old prompt","generation":old_generation}).status==400
                assert ctx.request.get(origin+"/api/tasks").json()["tasks"]==[]
                assert not blocked,blocked
                assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
                print(f"PASS {w}x{h}: actual Space favorite toggles, chat menu search/jump/attachments/new chat, task status/search filters, touch bounds",flush=True)
                ctx.close()
            b.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
