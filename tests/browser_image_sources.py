"""Private Space image categories use real ingress metadata, not storage-table guesses."""
import base64
from contextlib import closing
from functools import partial
import io
import os
from pathlib import Path
import secrets
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4
from datetime import datetime, timezone
from PIL import Image
from playwright.sync_api import expect, sync_playwright
from tests.browser_workspace_entry import Quiet
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend import storage

def run():
    buf=io.BytesIO();Image.new("RGB",(3,3),(32,130,190)).save(buf,format="PNG");png=buf.getvalue()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path: Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h,touch in ((1363,936,False),(390,844,True)):
                c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,locale="en-US",service_workers="block")
                blocked=[]
                def guard(route):
                    if route.request.url.startswith(origin+"/"):return route.continue_()
                    blocked.append(route.request.url);return route.abort()
                c.route("**/*",guard)
                email=f"image-{w}@example.test"
                assert c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Image fixture","email":email,"password":secrets.token_urlsafe(20)}).ok
                uploaded=c.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":"upload","name":"uploaded-fixture.png","data":base64.b64encode(png).decode()})
                assert uploaded.ok
                with sqlite3.connect(server.accounts.db) as db:
                    owner=db.execute("SELECT id FROM accounts WHERE email=?",(email,)).fetchone()[0]
                chat=server.accounts.workspace(owner)
                with chat.state.lock,closing(storage.connect(chat.database)) as db,db:
                    chat._store_generated_files(db,[("created-fixture.png","image/png",png)],origin_thread="dot")
                    db.execute("INSERT INTO generated_files(id,filename,mime_type,size_bytes,data,created_at) VALUES(?,?,?,?,?,?)",
                               (str(uuid4()),"unknown-fixture.png","image/png",len(png),png,datetime.now(timezone.utc).isoformat()))
                p=c.new_page();p.set_default_timeout(12000);p.goto(origin)
                p.wait_for_function("() => (window.account && !document.querySelector('#message').disabled)")
                if touch:p.locator("#sidebar-toggle").click()
                p.locator("#sidebar-space-btn").click()
                space=p.locator("#space-view")
                space.get_by_role("button",name="Images",exact=True).click()
                results=space.locator(".ws-results")
                expect(results.locator(".ws-row")).to_have_count(3)
                chooser=space.get_by_label("Image source")
                for value,name in (("created","created-fixture.png"),("uploaded","uploaded-fixture.png"),("unknown","unknown-fixture.png")):
                    chooser.select_option(value)
                    expect(results.locator(".ws-row")).to_have_count(1)
                    expect(results.get_by_role("button",name=name,exact=True)).to_be_visible()
                chooser.select_option("all")
                expect(results.locator(".ws-row")).to_have_count(3)
                space.get_by_role("button",name="All",exact=True).click()
                chooser=space.get_by_label("File source")
                for value,name in (("created","created-fixture.png"),("uploaded","uploaded-fixture.png"),("unknown","unknown-fixture.png")):
                    chooser.select_option(value)
                    expect(results.locator(".ws-row")).to_have_count(1)
                    expect(results.get_by_role("button",name=name,exact=True)).to_be_visible()
                chooser.select_option("all")
                expect(results.locator(".ws-row")).to_have_count(3)
                assert space.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                expect(space.get_by_role("button",name="All",exact=True)).to_have_attribute("aria-pressed","true")
                assert not blocked
                print(f"PASS {w}x{h}: actual created/uploaded/unknown image filters, no off-origin requests",flush=True)
                c.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()
if __name__=="__main__":run()
