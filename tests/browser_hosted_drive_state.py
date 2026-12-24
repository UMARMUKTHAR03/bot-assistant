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
DRIVE_ID = "plugin_connector_1p_ab21a553bfbc81919ea8fd1858e3ffa7"
GITHUB_ID = "plugin_connector_1p_1a69035c238881919c4190932b2df699"
OUTLOOK_ID = "plugin_connector_1p_6bcb5879c73c819196abc70016166099"

def reference_detail(page, name, identifier):
    view = page.locator('#plugins-view')
    view.get_by_label('Filter directory').select_option('reference')
    view.get_by_role('searchbox',name='Search plugins').fill(name)
    row = view.locator(f'.directory-reference-row[data-reference-id="{identifier}"]')
    row.get_by_role('button',name=f'About reference plugin {name}',exact=True).click()
    return row,page.locator('dialog[open]')

def hosted_drive_reference(page):
    row, detail = reference_detail(page,"Google Drive",DRIVE_ID)
    expect(detail).to_contain_text("separate hosted Google Drive connector")
    expect(detail).to_contain_text("This listing does not connect your account.")
    expect(detail).not_to_contain_text("local-only connector")
    expect(detail).not_to_contain_text("Service unavailable")
    expect(row).to_contain_text("Reference listing · Separate connector")
    expect(detail.get_by_role('button',name='Connect with Google')).to_have_count(0)
    expect(detail.locator('input')).to_have_count(0)
    return detail

def close_detail(detail):
    detail.get_by_role('button',name='Close',exact=True).click()

def capture(page,name):
    if target:=os.getenv("OXYGEN_DRIVE_STATUS_SCREENSHOTS"):
        page.screenshot(path=str(Path(target)/name))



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
                # The exact external listing must not say "local-only" on
                # an eligible hosted account, nor act as a connector itself.
                reads=len(state_reads)
                ref = hosted_drive_reference(page)
                capture(page,f"drive-reference-{width}.png")
                assert len(state_reads)==reads, "reference listing itself must never fetch connector state"
                ref.get_by_role('button',name='View ChatTPG connector').click()
                expect(detail.get_by_role('button',name='Connect with Google')).to_be_enabled()
                expect(detail).to_contain_text("Not connected. Google handles authorization")
                assert state_reads[reads:]==[(200,True)]
                close_detail(detail)
                # Hosted GitHub/Outlook are local-only. The informational
                # rows must not acquire a hosted link from their publisher IDs.
                for name,identifier in (("GitHub",GITHUB_ID),("Outlook Email",OUTLOOK_ID)):
                    row,other=reference_detail(page,name,identifier)
                    expect(other).to_contain_text("local installation")
                    expect(other).to_contain_text("Service unavailable")
                    expect(other.get_by_role('button',name='View ChatTPG connector')).to_have_count(0)
                    expect(row).to_contain_text("Service unavailable · Reference listing")
                    expect(other.locator('input')).to_have_count(0)
                    close_detail(other)
                # A similarly named reference record must not inherit the
                # separate Google Drive connector by title or substring.
                row,other=reference_detail(page,"Drive Commander for Mac","plugin_asdk_app_6ab4f3af01ac819195b4db7409c732b2")
                expect(other.get_by_role('button',name='View ChatTPG connector')).to_have_count(0)
                expect(row).to_contain_text("Service unavailable · Reference listing")
                close_detail(other)
                # An old account capability flag may remain after revocation.
                # The reference link must still make a genuinely guarded read.
                manager.test_emails["drive"]=frozenset()
                ref=hosted_drive_reference(page)
                ref.get_by_role('button',name='View ChatTPG connector').click()
                expect(detail).to_contain_text("Connection status could not be verified")
                expect(detail.get_by_role('button',name='Connect with Google')).to_have_count(0)
                assert state_reads[-1]==(404,True)
                manager.test_emails["drive"]=frozenset([email])
                detail.get_by_role('button',name='Retry status').click()
                expect(detail.get_by_role('button',name='Connect with Google')).to_be_visible()
                assert state_reads[-1]==(200,True)
                expect(detail.get_by_role('button',name='Retry status')).to_have_count(0)
                close_detail(detail)
                # A genuine synthetic credential changes only the explicit
                # connector, not the informational reference listing.
                manager.store.put((digest(cookie),"drive","credential"),owner,"fixture-only",60)
                ref=hosted_drive_reference(page)
                expect(ref.get_by_role('button',name='Choose a file')).to_have_count(0)
                ref.get_by_role('button',name='View ChatTPG connector').click()
                expect(detail.get_by_role('button',name='Choose a file')).to_be_visible()
                expect(detail.get_by_role('button',name='Connect with Google')).to_have_count(0)
                expect(detail.get_by_role('button',name='Disconnect')).to_be_visible()
                capture(page,f"drive-connected-{width}.png")
                manager.store.drop((digest(cookie),"drive","credential"))
                # Revoking the cookie in the real registry must still lock the UI immediately.
                detail.get_by_role('button',name='Close',exact=True).click()
                with closing(sqlite3.connect(ac.db)) as db, db:
                    db.execute("DELETE FROM sessions WHERE digest=?",(digest(cookie),))
                ref=hosted_drive_reference(page)
                ref.get_by_role('button',name='View ChatTPG connector').click()
                expect(page.locator('#workspace-session-recovery')).to_be_visible()
                assert state_reads[-1]==(401,True)
                # Reopen a new document with a genuinely ineligible account
                # flag, not a monkey-patched browser capability value.
                page.close()
                manager.test_emails["drive"]=frozenset()
                cookie=secrets.token_urlsafe(32)
                tag=workspace_context(cookie)
                with closing(sqlite3.connect(ac.db)) as db, db:
                    db.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(cookie),owner,int(time.time())+900))
                ctx.add_cookies([{"name":"bot_session","value":cookie,"url":origin,"httpOnly":True,"secure":True,"sameSite":"Lax"}])
                page=ctx.new_page()
                page.goto(origin)
                page.wait_for_function("window.account?.driveOAuth === false && !document.querySelector('#message').disabled")
                reads=len(state_reads)
                apps()
                row,unavailable=reference_detail(page,"Google Drive",DRIVE_ID)
                expect(unavailable).to_contain_text("hosted Google Drive connector is not enabled for this login")
                expect(row).to_contain_text("Service unavailable · Reference listing")
                expect(unavailable.get_by_role('button',name='View ChatTPG connector')).to_have_count(0)
                close_detail(unavailable)
                assert len(state_reads)==reads
                # Test the separate local mode's actual server-rendered gate.
                # No token is entered and no local connector fetch is invoked.
                server.local_personal_keys=True
                page.reload()
                page.wait_for_function("document.querySelector('#settings-form[data-local-personal-keys=true]') && !document.querySelector('#message').disabled")
                apps()
                for name,identifier in (("Google Drive",DRIVE_ID),("GitHub",GITHUB_ID),("Outlook Email",OUTLOOK_ID)):
                    row,local=reference_detail(page,name,identifier)
                    expect(local).to_contain_text("separate local-only connector")
                    expect(local).to_contain_text("This listing does not grant access")
                    expect(local).not_to_contain_text("Service unavailable")
                    expect(row).to_contain_text("Reference listing · Separate connector")
                    expect(local.locator('input')).to_have_count(0)
                    local.get_by_role('button',name='View ChatTPG connector').click()
                    expect(local.get_by_label("Access token",exact=True)).to_be_visible()
                    close_detail(local)
                assert len(state_reads)==reads
                server.local_personal_keys=False
                manager.test_emails["drive"]=frozenset([email])
                assert not outbound and not provider_actions
                provider.post.assert_not_called()
                print(f"PASS {width}x{height}: genuine HTTPS current-session state, overlapping single 200; exact independent Drive reference, local-only unsupported GitHub/Outlook, separate guarded status, 404/Retry, fresh connected state, stale 401 lock, ineligible flag, local-only mode, unrelated ID isolated",flush=True)
                ctx.close()
            browser.close()
        finally:
            release_settings.set();release_state.set()
            server.shutdown();server.server_close()


if __name__=="__main__":
    run()
