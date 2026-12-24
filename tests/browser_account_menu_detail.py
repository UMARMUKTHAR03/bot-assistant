"""Synthetic desktop and touch account-menu hierarchy. No live account/provider."""
from pathlib import Path
from functools import partial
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
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            for touch,w,h in [(False,1363,936),(True,390,844),(True,320,568)]:
                ctx=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
                ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Fixture","email":f"menu{w}@example.test","password":"fixture-test-only"}).status==200
                page=ctx.new_page();page.goto(origin)
                page.wait_for_function("()=>typeof window.account==='object' && document.querySelector('#account-menu-panel')")
                account=page.locator("#account-menu-trigger")
                if touch and not page.locator("body").evaluate("e=>e.classList.contains('mobile-sidebar-open')"): page.locator("#sidebar-toggle").click()
                expect(account).to_be_visible()
                account.click()
                menu=page.locator("#account-menu-panel")
                submenu=page.locator("#account-submenu-panel")
                expect(menu).to_be_visible()
                assert [b.inner_text().strip() for b in menu.locator(":scope > button").all()]==["Upgrade plan","Personalization","Profile","Settings","Help","Log out"]
                assert menu.locator(":scope > button").first.evaluate("e=>e.getBoundingClientRect().height") >= (44 if touch else 36)
                expand=menu.get_by_role("button",name="Fixture account options",exact=True)
                if touch:expand.click()
                else:expand.hover()
                expect(submenu).to_be_visible()
                expect(expand).to_have_attribute("aria-expanded","true")
                if not touch:
                    a=menu.bounding_box();b=submenu.bounding_box()
                    assert b["x"]>=a["x"]+a["width"]-1, (a,b)
                else:
                    assert menu.evaluate("e=>e.contains(document.querySelector('#account-submenu-panel'))")
                for box in [menu.bounding_box(),submenu.bounding_box()]:
                    assert box["x"]>=-1 and box["x"]+box["width"]<=w+1 and box["y"]>=-1 and box["y"]+box["height"]<=h+1, box
                expect(submenu.get_by_role("button",name="Fixture",exact=True)).to_have_attribute("aria-current","true")
                expect(submenu.get_by_role("button",name="Add account",exact=True)).to_be_visible()
                submenu.get_by_role("button",name="Add account",exact=True).click()
                dlg=page.get_by_role("dialog",name="Add account")
                expect(dlg).to_be_visible()
                expect(dlg).to_contain_text("one signed-in account per browser session")
                dlg.get_by_role("button",name="Cancel",exact=True).click()
                assert ctx.request.get(origin+"/api/session").status==200
                if touch and not page.locator("body").evaluate("e=>e.classList.contains('mobile-sidebar-open')"):page.locator("#sidebar-toggle").click()
                account.click()
                helpbtn=menu.get_by_role("button",name="Help",exact=True)
                if touch:helpbtn.click()
                else:helpbtn.hover()
                expect(submenu.get_by_role("button",name="Help center",exact=True)).to_be_visible()
                expect(submenu.get_by_role("button",name="Privacy center",exact=True)).to_be_visible()
                expect(submenu.get_by_role("button",name="Report a bug",exact=True)).to_be_visible()
                expect(submenu.get_by_role("button",name="Keyboard shortcuts")).to_be_visible()
                assert [b.locator(".account-menu-label").evaluate("e=>e.childNodes[0].textContent") for b in submenu.locator("button").all()]==[
                    "Help center","Privacy center","Release notes","Download apps","Keyboard shortcuts","Terms of Service","Privacy Policy","Report a bug"]
                if not touch:
                    submenu.get_by_role("button",name="Help center",exact=True).focus()
                    page.keyboard.press("ArrowDown");expect(submenu.get_by_role("button",name="Privacy center",exact=True)).to_be_focused()
                    page.keyboard.press("Escape");expect(submenu).to_be_hidden();expect(helpbtn).to_be_focused();expect(menu).to_be_visible()
                    page.keyboard.press("ArrowRight");expect(submenu).to_be_visible()
                # No synthetic links to other companies' legal/desktop endpoints.
                submenu.get_by_role("button",name="Download apps",exact=True).click()
                about=page.get_by_role("dialog",name="Download apps");expect(about).to_contain_text("No native app-store download")
                about.get_by_role("button",name="Done").click();expect(about).to_be_hidden()
                if touch and not page.locator("body").evaluate("e=>e.classList.contains('mobile-sidebar-open')"):page.locator("#sidebar-toggle").click()
                account.click()
                if touch:helpbtn.click()
                else:helpbtn.hover()
                submenu.get_by_role("button",name="Terms of Service",exact=True).click()
                legal=page.get_by_role("dialog",name="Terms of Service");expect(legal).to_contain_text("has not published formal service terms")
                legal.get_by_role("button",name="Done").click();expect(legal).to_be_hidden()
                if touch and not page.locator("body").evaluate("e=>e.classList.contains('mobile-sidebar-open')"):page.locator("#sidebar-toggle").click()
                account.click()
                if touch:helpbtn.click()
                else:helpbtn.hover()
                submenu.get_by_role("button",name="Keyboard shortcuts").click()
                expect(page.locator("#full-settings-view")).to_be_visible()
                expect(page.locator("#full-settings-content")).to_contain_text("Keyboard")
                ctx.close()
                print(f"PASS {w}x{h} account menu, real nested actions, viewport bounds, safe Add account cancel and help route")
        finally:
            server.shutdown();server.server_close();browser.close()

if __name__=="__main__":run()
