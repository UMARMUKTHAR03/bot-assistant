"""Local signed-in global search on desktop and touch-sized browser."""
from functools import partial
import base64,io,json,os,secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from PIL import Image
from playwright.sync_api import expect,sync_playwright
from app import Chat,Handler,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_project_catalog import until


def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda p:Chat(p,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking","--no-sandbox"])
            for width,height,touch in ((1363,936,False),(390,844,True)):
                ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch,service_workers="block")
                blocked=[];held=[]
                def guard(route):
                    if not route.request.url.startswith(origin+"/"):
                        blocked.append(route.request.url);return route.abort()
                    if route.request.url.endswith("/api/conversations") and route.request.method=="POST":
                        data=json.loads(route.request.post_data or "{}")
                        if data.get("action")=="global-search" and data.get("query")=="stale alpha":
                            held.append(route);return
                    return route.continue_()
                ctx.route("**/*",guard)
                r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Fixture","email":f"search-{width}@example.test","password":secrets.token_urlsafe(20)})
                assert r.status==200
                def api(path,action,**fields):
                    r=ctx.request.post(origin+"/api/"+path,headers={"Origin":origin},data={"action":action,**fields})
                    assert r.status==200,r.text()
                    return r.json()
                api("conversations","project-create",name="Needle project")
                api("conversations","create",title="Needle chat")
                api("workspace","create",name="Needle document.txt",text="Exact preview fixture")
                api("workspace","create",name="Stale alpha.txt",text="Old-query fixture")
                deleted=api("workspace","create",name="Needle deleted.txt",text="Will be deleted")["id"]
                png=io.BytesIO();Image.new("RGB",(2,2),"red").save(png,format="PNG")
                api("workspace","upload",name="Needle image.png",data=base64.b64encode(png.getvalue()).decode())
                page=ctx.new_page();page.set_default_timeout(10000);page.goto(origin,wait_until="domcontentloaded")
                until(page,"() => window.account && !document.querySelector('#message').disabled")
                def open_search():
                    if touch and not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
                        page.locator("#sidebar-toggle").tap()
                    page.locator("#sidebar-search-btn").click()
                    d=page.get_by_role("dialog",name="Search",exact=True)
                    expect(d).to_be_visible()
                    return d
                d=open_search();query=d.get_by_role("searchbox")
                query.fill("stale alpha")
                for _ in range(80):
                    if held:break
                    page.wait_for_timeout(50)
                assert held,"delayed search did not start"
                query.fill("Needle")
                expect(d.locator(".search-results")).to_contain_text("Needle project")
                expect(d.locator(".search-results")).to_contain_text("Needle document.txt")
                expect(d.locator(".search-results")).to_contain_text("Needle image.png")
                for route in held:route.continue_()
                page.wait_for_timeout(300)
                expect(d.locator(".search-results")).not_to_contain_text("Stale alpha.txt")
                d.get_by_role("button",name="Projects",exact=True).click()
                expect(d.locator(".search-results")).to_contain_text("Needle project")
                expect(d.locator(".search-results button")).to_have_count(1)
                d.locator(".search-results button").click()
                project=page.get_by_role("dialog",name="Needle project",exact=True)
                expect(project).to_be_visible()
                expect(project).to_contain_text("Project files")
                project.get_by_role("button",name="Close",exact=True).click()
                d=open_search();d.get_by_role("button",name="Files",exact=True).click()
                d.get_by_role("searchbox").fill("Needle document")
                expect(d.locator(".search-results button")).to_have_count(1)
                d.locator(".search-results button").click()
                preview=page.locator("dialog[open]").filter(has_text="Needle document.txt")
                expect(preview).to_contain_text("Exact preview fixture")
                preview.get_by_role("button",name="Close").click()
                d=open_search();d.get_by_role("button",name="Images",exact=True).click()
                d.get_by_role("searchbox").fill("Needle")
                expect(d.locator(".search-results button")).to_have_count(1)
                expect(d.locator(".search-results")).to_contain_text("Needle image.png")
                d.locator(".search-results button").click()
                preview=page.locator("dialog[open]").filter(has_text="Needle image.png")
                expect(preview.locator("img")).to_be_visible()
                until(page,"() => document.querySelector('dialog[open] img')?.naturalWidth===2")
                preview.get_by_role("button",name="Close").click()
                d=open_search();d.get_by_role("searchbox").fill("Needle deleted")
                expect(d.locator(".search-results button")).to_have_count(1)
                api("workspace","delete",id=deleted,source="generated")
                d.locator(".search-results button").click()
                expect(page.locator("dialog[open]").filter(has_text="Needle deleted.txt")).to_have_count(0)
                until(page,"() => document.body.textContent.includes('Result is no longer available')")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not blocked
                print(f"PASS {width}x{height}: typed search, stale query discarded, exact project/text/image opening, deleted selection denied",flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()
if __name__=="__main__":
    run()
