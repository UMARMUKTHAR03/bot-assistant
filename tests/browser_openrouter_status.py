"""Current account-status UI in the actual local workspace; all provider paths mocked."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright
from tests.browser_assistant_controls import Quiet, ready
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        origin=f"http://127.0.0.1:{server.server_port}"
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h in ((1363,936),(320,568)):
                touch=w<600
                ctx=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
                outside=[]; provider_posts=[]; errors=[]; calls=[]
                ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else outside.append(r.request.url) or r.abort())
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={
                    "name":"Router fixture","email":secrets.token_hex(6)+"@example.test","password":secrets.token_urlsafe(18)}).ok
                p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin,wait_until="domcontentloaded");ready(p,"window.account&&!document.querySelector('#message').disabled")
                # Model server-provisioned eligibility and read-only endpoint
                # states. No actual authorization URL is opened and POSTs
                # are captured/aborted if any branch accidentally attempts one.
                state={"allowed":True,"status":200,"personal":None}
                conn={"provider":"openrouter","model":"openrouter/free","models":["openrouter/free"],"search":"off","speech":"","revision":"fixture-rev-1"}
                p.evaluate("window.account.openRouterOAuth=true")
                def oauth(route):
                    if route.request.method!="GET":
                        provider_posts.append(route.request.url);return route.abort()
                    assert route.request.url==origin+"/provider-auth/status"
                    calls.append("capability")
                    route.fulfill(status=state["status"],json={"openrouter":state["allowed"]} if state["status"]==200 else {"error":"Provider connections unavailable."})
                def status(route):
                    calls.append("status")
                    route.fulfill(json={"ready":True,"personal":state["personal"],"model":"fixture","message":"fixture"})
                ctx.route(origin+"/provider-auth/**",oauth);ctx.route(origin+"/api/status",status)
                def open_dialog():
                    p.locator("#composer-model-pill").click()
                    p.get_by_role("button",name="Model & API settings",exact=True).click()
                    d=p.get_by_role("dialog",name="Model & API")
                    expect(d).to_be_visible();return d
                def close(d):
                    d.get_by_role("button",name="Close",exact=True).click()
                    expect(d).to_have_count(0)
                d=open_dialog()
                expect(d.get_by_role("button",name="Connect with OpenRouter")).to_be_visible()
                expect(d).to_contain_text("Not connected.")
                expect(d).to_contain_text("No voice, images, web tools or paid fallback.")
                close(d)
                p.evaluate("c=>window.setPersonalProvider(c)",conn)
                state["personal"]=conn
                d=open_dialog();expect(d.get_by_role("button",name="Disconnect",exact=True)).to_be_visible()
                state["personal"]={**conn,"revision":"fixture-rev-2"}
                d.get_by_role("button",name="Disconnect",exact=True).click()
                expect(d).to_contain_text("changed while this dialog was open");close(d)
                d=open_dialog();expect(d).to_contain_text("changed in another tab");expect(d.get_by_role("button",name="Refresh workspace")).to_be_visible()
                expect(d.get_by_role("button",name="Disconnect",exact=True)).to_have_count(0)
                close(d)
                state["personal"]=None
                d=open_dialog();expect(d).to_contain_text("ended or expired");expect(d.get_by_role("button",name="Refresh workspace")).to_be_visible()
                expect(d.get_by_role("button",name="Connect with OpenRouter")).to_have_count(0)
                close(d)
                assert p.evaluate("window.personalProvider.revision")==conn["revision"],"must not silently switch stale tab to host model"
                state["allowed"]=False
                d=open_dialog();expect(d).to_contain_text("no longer available");close(d)
                state["status"]=404
                d=open_dialog();expect(d).to_contain_text("unavailable for this login");close(d)
                assert len(calls)>=12 and not provider_posts and not outside and not errors,(calls,provider_posts,outside,errors)
                ctx.close();print(f"PASS {w}×{h}: explicit current-session availability, connected/disconnected, stale tab/revoked status, no provider POST or remote access",flush=True)
            browser.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
