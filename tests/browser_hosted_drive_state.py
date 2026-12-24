"""Real HTTPS workspace, Drive state, account and native-identity gates. Synthetic data only.

Delay successful HTTP writes so the authentic catalog and detail compete on re-entry;
do not replace fetch/Drive responses, use a provider credential, or initiate OAuth.
"""
from contextlib import closing
from functools import partial
import os
from pathlib import Path
import secrets
import sqlite3
import ssl
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
from types import SimpleNamespace
from unittest.mock import Mock

from playwright.sync_api import expect, sync_playwright

from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts, digest, workspace_context
from backend.firebase_native import NativeFirebaseExchange
from backend.hosted_oauth import HostedOAuth
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from tests.browser_workspace_entry import Quiet

STATE = "/provider-auth/drive/state"


def run():
    with TemporaryDirectory() as directory, sync_playwright() as pw:
        root = Path(directory)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=localhost", "-keyout", str(root/"tls.key"), "-out", str(root/"tls.crt")],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(root/"tls.crt", root/"tls.key")
        release_settings, release_state, saw_settings, saw_state = [Event() for _ in range(4)]
        release_settings.set()
        release_state.set()
        state_reads, provider_actions = [], []

        class Probe(Quiet):
            def _json(self, status, value):
                # Observe status only, after actual authenticated handler completed.
                if self.path == "/api/settings" and self.command == "GET" and not release_settings.is_set():
                    saw_settings.set()
                    assert release_settings.wait(20)
                if self.path == STATE and self.command == "GET":
                    state_reads.append((status, self.headers.get("X-Oxygen-Workspace-Context") == tag))
                    saw_state.set()
                    assert release_state.wait(20)
                if self.path.startswith("/provider-auth/") and self.path != STATE:
                    provider_actions.append(self.path)
                return super()._json(status, value)

        server = ThreadingHTTPServer(("127.0.0.1",0), partial(Probe,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        origin = f"https://127.0.0.1:{server.server_port}"
        ac = server.accounts = Accounts(root/"accounts",lambda path: Chat(path,MockAdapter()))
        ac.origin = origin
        server.local_personal_keys = False
        project = "drive-state-fixture"
        server.oxygen_unified = UnifiedEntry(guest=SimpleNamespace(assets={}),exchange=SimpleNamespace(project=project),origin=origin)
        email, owner = "drive-state@example.test", "a"*32
        provider = Mock()
        manager = server.hosted_oauth = HostedOAuth(origin,drive={"client_id":"fixture","client_secret":"fixture",
            "picker_key":"fixture","project_number":"42"},drive_test_emails=email,client=provider)
        NativeFirebaseExchange.initialize(ac.db)
        with closing(sqlite3.connect(ac.db)) as db, db:
            db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)",(owner,email,"Drive fixture",b"",b"",int(time.time())))
            db.execute("INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)",(project,"drive-test-user",owner))
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for width,height,touch in ((1363,936,False),(390,844,True)):
                cookie=secrets.token_urlsafe(32)
                tag=workspace_context(cookie)
                with closing(sqlite3.connect(ac.db)) as db, db:
                    db.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(cookie),owner,int(time.time())+900))
                ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch,
                    ignore_https_errors=True,reduced_motion="reduce",service_workers="block")
                ctx.add_cookies([{"name":"bot_session","value":cookie,"url":origin,"httpOnly":True,"secure":True,"sameSite":"Lax"}])
                outbound=[]
                def network(route):
                    if route.request.url.startswith(origin+"/"): return route.continue_()
                    outbound.append("off-origin request");return route.abort()
                ctx.route("**/*",network)
                page=ctx.new_page()
                page.goto(origin)
                page.wait_for_function("window.account?.driveOAuth === true && !document.querySelector('#message').disabled")
                drive=page.locator('#plugins-view .directory-entry[data-plugin-id="google-drive"]')
                def apps():
                    if touch: page.locator('#sidebar-toggle').click()
                    page.locator('#sidebar-plugins-btn').click()
                apps()
                expect(drive).to_contain_text("Connect with Google",timeout=15000)
                if touch: page.locator('#plugins-view-back').click()
                else: page.locator('#new-chat-btn').click()
                state_reads.clear()
                saw_settings.clear(); saw_state.clear()
                release_settings.clear(); release_state.clear()
                apps()
                assert saw_settings.wait(10), "waiting for catalog settings refresh"
                drive.click()
                detail=page.get_by_role('dialog',name='Google Drive',exact=True)
                expect(detail).to_contain_text("Checking this login")
                assert saw_state.wait(10), "verified detail read reached server"
                release_settings.set()
                expect(drive).to_contain_text("Checking connection")
                release_state.set()
                try:
                    expect(detail).to_contain_text("Not connected. Google handles authorization",timeout=6000)
                except AssertionError:
                    print(f"Failed joined status read; (actual HTTP status, valid document context) = {state_reads}",flush=True)
                    raise
                expect(detail).to_contain_text("20 MiB per file")
                assert state_reads==[(200,True)], f"one verified read should serve both surfaces: {state_reads}"
                detail.get_by_role('button',name='Close',exact=True).click()
                # Real server cohort withdrawal must not reuse a previous 200 or offer OAuth.
                manager.test_emails["drive"]=frozenset()
                drive.click()
                expect(detail).to_contain_text("Connection status could not be verified")
                expect(detail.get_by_role('button',name='Connect with Google')).to_have_count(0)
                assert state_reads[-1]==(404,True)
                manager.test_emails["drive"]=frozenset([email])
                detail.get_by_role('button',name='Retry status').click()
                expect(detail.get_by_role('button',name='Connect with Google')).to_be_visible()
                assert state_reads[-1]==(200,True)
                expect(detail.get_by_role('button',name='Retry status')).to_have_count(0)
                detail.get_by_role('button',name='Close',exact=True).click()
                # Locally seed a synthetic connection in the same ephemeral slot the
                # real provider handler reads. Opening the detail must check again;
                # it cannot reuse the completed "Not connected" receipt.
                manager.store.put((digest(cookie),"drive","credential"),owner,"fixture-only",60)
                drive.click()
                expect(detail.get_by_role('button',name='Choose a file')).to_be_visible()
                expect(detail.get_by_role('button',name='Connect with Google')).to_have_count(0)
                expect(detail.get_by_role('button',name='Disconnect')).to_be_visible()
                expect(drive).to_contain_text('Connected for this login')
                if target:=os.getenv("OXYGEN_DRIVE_STATUS_SCREENSHOTS"):
                    page.screenshot(path=str(Path(target)/f"drive-{width}.png"))
                manager.store.drop((digest(cookie),"drive","credential"))
                # Revoking the cookie in the real registry must still lock the UI immediately.
                detail.get_by_role('button',name='Close',exact=True).click()
                with closing(sqlite3.connect(ac.db)) as db, db:
                    db.execute("DELETE FROM sessions WHERE digest=?",(digest(cookie),))
                drive.click()
                expect(page.locator('#workspace-session-recovery')).to_be_visible()
                assert state_reads[-1]==(401,True)
                assert not outbound and not provider_actions
                provider.post.assert_not_called()
                print(f"PASS {width}x{height}: genuine HTTPS current-session state, overlapping catalog/detail single 200, real 404/Retry, fresh connected state, stale 401 lock, no provider actions",flush=True)
                ctx.close()
            browser.close()
        finally:
            release_settings.set();release_state.set()
            server.shutdown();server.server_close()


if __name__=="__main__":
    run()
