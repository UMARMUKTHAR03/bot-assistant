"""Private account-scoped layout choices, through Settings and the real workspace."""
import json
import os
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(Path(tmp), lambda path: Chat(path, MockAdapter()))
        server.local_personal_keys = False
        origin = f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"), args=["--disable-background-networking"])
            for width,height in ((390,844),(1363,936)):
                mobile = width < 600
                creds = dict(name="Nav fixture",email=f"nav-{width}@example.test",password=secrets.token_urlsafe(20))
                blocked = []
                def context():
                    c = browser.new_context(viewport=dict(width=width,height=height), has_touch=mobile, is_mobile=mobile,
                                            reduced_motion="reduce", service_workers="block")
                    def guard(r):
                        if r.request.url.startswith(origin+"/"): return r.continue_()
                        blocked.append(r.request.url); return r.abort()
                    c.route("**/*",guard)
                    return c
                def post(c,path,payload):
                    r=c.request.post(origin+path,headers={"Origin":origin},data=payload)
                    assert r.status == 200, (path,r.status);return r.json()
                def open_page(c):
                    p=c.new_page();p.set_default_timeout(6000);p.goto(origin)
                    expect(p.locator("#message")).to_be_enabled()
                    p.evaluate("window.prefsReady"); return p
                def sidebar(p):
                    if mobile and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
                        p.locator("#sidebar-toggle").tap()
                def settings(p):
                    sidebar(p)
                    p.get_by_role("button",name="Account menu").press("Enter")
                    p.locator("#account-menu-panel").get_by_role("button",name="Settings",exact=True).click()
                def back(p):
                    p.locator("#full-settings-back").click()
                c=context();post(c,"/auth/register",creds)
                for title,space,flag in (("Ordinary","General",None),("Field notes","Orchard",None),
                                         ("Pinned ledger","Orchard","pin"),("Locked ledger","Orchard","lock"),
                                         ("Archived ledger","Orchard","archive")):
                    cid=post(c,"/api/conversations",dict(action="create",title=title,space=space))["created"]["id"]
                    if flag:post(c,"/api/conversations",{"action":flag,"id":cid,
                        {"pin":"pinned","lock":"locked","archive":"archived"}[flag]:True})
                post(c,"/api/settings",{"ui_prefs_patch":{"mobileTabs":["Projects"]}})
                p=open_page(c);bar=p.get_by_role("navigation",name="Main tabs")
                if mobile: expect(bar.get_by_role("button",name="Projects",exact=True)).to_be_visible()
                else:expect(bar).to_be_hidden()
                base=p.locator(".composer-wrap").evaluate("el=>getComputedStyle(el).paddingBottom")
                sidebar(p);recent=p.locator("#thread-list")
                expect(recent).to_contain_text("Field notes")
                settings(p);compact=p.get_by_role("switch",name="Compact mobile tabs")
                hide=p.get_by_role("switch",name="Hide project chats from Recents")
                expect(compact).to_be_checked();expect(hide).not_to_be_checked()
                if mobile:compact.locator("..").tap()
                else:compact.press("Space");expect(compact).to_be_focused()
                hide.press("Space");expect(hide).to_be_focused()
                expect(compact.locator("..")).not_to_have_attribute("aria-busy","true")
                expect(hide.locator("..")).not_to_have_attribute("aria-busy","true")
                assert p.evaluate("!window.prefs.compactMobileTabs && window.prefs.hideProjectRecents")
                back(p);expect(bar).to_be_hidden()
                now=p.locator(".composer-wrap").evaluate("el=>getComputedStyle(el).paddingBottom")
                assert (float(now[:-2]) < float(base[:-2])) if mobile else now==base,(base,now)
                sidebar(p);expect(recent).to_contain_text("Ordinary");expect(recent).to_contain_text("Pinned ledger")
                expect(recent).not_to_contain_text("Field notes");expect(recent).not_to_contain_text("Locked ledger")
                expect(p.locator("#project-list")).to_contain_text("Orchard")
                def org(selector):
                    p.locator("#recents-organize-btn").click()
                    p.locator("#organize-menu [data-organize-group='Filter by']").click()
                    p.locator("#organize-menu "+selector).click()
                org('[data-filter="pinned"]');expect(recent).to_contain_text("Pinned ledger");expect(recent).not_to_contain_text("Ordinary")
                org('[data-filter="locked"]');expect(recent).to_contain_text("Locked ledger");expect(recent).not_to_contain_text("Ordinary")
                org('[data-filter="all"]');org("#filter-archived-btn");expect(recent).to_contain_text("Archived ledger")
                org("#filter-archived-btn");expect(recent).not_to_contain_text("Archived ledger")
                p.keyboard.press("Control+k");d=p.locator("dialog[open]")
                d.get_by_role("searchbox").fill("Field notes");expect(d.get_by_role("button",name="Field notes",exact=False)).to_be_visible()
                d.get_by_role("searchbox").fill("Locked ledger");expect(d).to_contain_text("No results")
                p.keyboard.press("Escape")
                # Role-scoped prefs persist in a fresh browser context and reject non-booleans.
                c2=context();post(c2,"/auth/login",creds);p2=open_page(c2);settings(p2)
                expect(p2.get_by_role("switch",name="Compact mobile tabs")).not_to_be_checked()
                expect(p2.get_by_role("switch",name="Hide project chats from Recents")).to_be_checked()
                for key in ("compactMobileTabs","hideProjectRecents"):
                    for invalid in ("true",1,None,[]):
                        r=c2.request.post(origin+"/api/settings",headers={"Origin":origin},data={"ui_prefs_patch":{key:invalid}})
                        assert r.status==400,(key,r.status)
                rs=json.loads(c2.request.get(origin+"/api/settings").json()["config"]["ui_prefs"])
                assert rs["compactMobileTabs"] is False and rs["hideProjectRecents"] is True
                # Check a second owner before any preference writes for that owner.
                c3=context();post(c3,"/auth/register",{**creds,"email":f"other-nav-{width}@example.test"})
                p3=open_page(c3);settings(p3)
                expect(p3.get_by_role("switch",name="Compact mobile tabs")).to_be_checked()
                expect(p3.get_by_role("switch",name="Hide project chats from Recents")).not_to_be_checked()
                assert not json.loads(c3.request.get(origin+"/api/settings").json()["config"]["ui_prefs"] or "{}").get("mobileTabs")
                p2.get_by_role("switch",name="Compact mobile tabs").press("Space")
                p2.get_by_role("switch",name="Hide project chats from Recents").press("Space")
                for sw in p2.get_by_role("switch").all():
                    expect(sw.locator("..")).not_to_have_attribute("aria-busy","true")
                assert p2.evaluate("window.prefs.compactMobileTabs && !window.prefs.hideProjectRecents"), p2.evaluate("[window.prefs.compactMobileTabs,window.prefs.hideProjectRecents]")
                back(p2)
                if mobile:expect(p2.get_by_role("navigation",name="Main tabs").get_by_role("button",name="Projects",exact=True)).to_be_visible()
                else:expect(p2.get_by_role("navigation",name="Main tabs")).to_be_hidden()
                sidebar(p2);expect(p2.locator("#thread-list")).to_contain_text("Field notes")
                assert not blocked,blocked
                for ctx in (c,c2,c3):ctx.close()
                print(f"PASS {width}x{height}: touch/keyboard, favorites, recents, search, filters, persisted prefs, owner isolation",flush=True)
            browser.close()
        finally:
            server.shutdown();server.server_close()


if __name__=="__main__":run()
