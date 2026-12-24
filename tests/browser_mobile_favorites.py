"""Durable mobile-web favorite ordering in disposable accounts (not a native-app test)."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from tests.browser_workspace_entry import Quiet
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h in ((390,844),(320,568)):
                creds={"name":"Favorites fixture","email":f"favorites-{w}@example.test","password":secrets.token_urlsafe(20)}
                def setup(register,who,legacy=False):
                    c=b.new_context(viewport={"width":w,"height":h},has_touch=True,is_mobile=True,locale="en-US",service_workers="block")
                    blocked=[]
                    def route(r):
                        if r.request.url.startswith(origin+"/"):return r.continue_()
                        blocked.append(r.request.url);return r.abort()
                    c.route("**/*",route)
                    if legacy:
                        c.add_init_script("localStorage.setItem("+repr("oxygen:tabs:"+who["email"])+", '[\"Projects\"]');")
                    path="/auth/register" if register else "/auth/login"
                    assert c.request.post(origin+path,headers={"Origin":origin},data=who).ok
                    p=c.new_page();p.set_default_timeout(12000);p.goto(origin)
                    p.wait_for_function("() => (window.account && window.prefsReady && !document.querySelector('#message').disabled)")
                    p.evaluate("window.prefsReady")
                    return c,p,blocked
                def tabs(p):
                    return p.locator(".phone-tabs button").evaluate_all("(x)=>x.map(e=>e.getAttribute('aria-label'))")
                def edit(p):
                    if not p.locator(".phone-more").is_visible():p.locator(".phone-tabs").get_by_role("button",name="More").click()
                    p.get_by_role("button",name="Edit favorites").click()
                    dialog=p.get_by_role("dialog",name="Edit favorites");expect(dialog).to_be_visible();return dialog
                c,p,blocked=setup(True,creds,True)
                expect(p.locator(".phone-tabs").get_by_role("button",name="Projects",exact=True)).to_be_visible()
                d=edit(p);d.get_by_role("button",name="Pin Images",exact=True).click();d.get_by_role("button",name="Save favorites").click();expect(d).to_have_count(0)
                assert tabs(p)[2:4]==["Projects","Images"],tabs(p)
                d=edit(p);d.get_by_role("button",name="Move Images earlier").click();d.get_by_role("button",name="Save favorites").click();expect(d).to_have_count(0)
                assert tabs(p)[2:4]==["Images","Projects"],tabs(p)
                d=edit(p);d.get_by_role("button",name="Unpin Images").click();d.get_by_role("button",name="Cancel",exact=True).click();expect(d).to_have_count(0)
                assert tabs(p)[2:4]==["Images","Projects"],tabs(p)
                # Reopen in a separate context, no copied storage; API owns the saved order.
                c2,p2,blocked2=setup(False,creds)
                expect(p2.locator(".phone-tabs").get_by_role("button",name="Images",exact=True)).to_be_visible()
                assert tabs(p2)[2:4]==["Images","Projects"],tabs(p2)
                # Destination works, not decorative icon.
                p2.locator(".phone-tabs").get_by_role("button",name="Images",exact=True).click()
                expect(p2.locator("#space-view")).to_be_visible()
                expect(p2.locator("#space-view").get_by_label("Image source")).to_be_visible()
                # Other owner has no pins.
                c3,p3,blocked3=setup(True,{"name":"Other","email":f"other-favorites-{w}@example.test","password":secrets.token_urlsafe(20)})
                assert tabs(p3)[2:]==["More"],tabs(p3)
                # Reject malformed preferences rather than persisting an arbitrary action name.
                response=c2.request.post(origin+"/api/settings",headers={"Origin":origin},data={"ui_prefs":'{"mobileTabs":["unsupported", "Images"]}'})
                assert response.status==400
                assert not(blocked+blocked2+blocked3)
                print(f"PASS {w}x{h}: legacy migration, explicit pin/order/cancel, same-owner reopen, isolated other owner, real Images shortcut",flush=True)
                for ctx in (c,c2,c3):ctx.close()
            b.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
