"""Real local HTTPS QR handoff with a synthetic, directly authenticated phone.
No external service calls, real credentials, or persistent user data.
"""
import base64
from contextlib import closing
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from urllib.parse import urlsplit
import json
import os
import random
import ssl
import subprocess
import time

import cv2
import numpy as np
from playwright.sync_api import expect, sync_playwright

from app import Chat, ThreadingHTTPServer
from backend import storage
from backend.accounts import Accounts, digest
from backend.guest_static import GuestStatic
from backend.model import MockAdapter
from backend.qr_signin import QRSignIn
from backend.signup_provisioning import SignupProvisioning
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.unified_entry import UnifiedEntry, auth_art_pages
from tests.browser_workspace_entry import Quiet

ROOT=Path(__file__).resolve().parents[1]
UI=ROOT/"guest/unified-auth-ui"

def decode_fixture_qr(png,expected):
    """Decode the exact displayed PNG; an empty detector result is not a mismatch.

    OpenCV 5.1.0's default detector occasionally returns empty for valid
    randomized ticket patterns. Use its independent ArUco detector only
    on that false-negative path. Never accept a nonempty different URL.
    """
    mat=cv2.imdecode(np.frombuffer(png,dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
    assert mat is not None and mat.ndim==2,"Displayed QR is not a valid grayscale PNG"
    scan,_,_=cv2.QRCodeDetector().detectAndDecode(mat)
    if scan:
        assert scan==expected,"Default detector decoded a different challenge"
        return scan
    # OpenCV QRCodeDetectorAruco is available in the pinned CI version.
    # On builds without it, keep failing closed rather than skip decoding.
    assert hasattr(cv2,"QRCodeDetectorAruco"),"QR decoder returned empty and no alternate detector is available"
    scan,_,_=cv2.QRCodeDetectorAruco().detectAndDecode(mat)
    assert scan==expected,"Alternate detector could not decode the exact current challenge"
    return scan


def verify_decoder_regression():
    # Fixed synthetic sample 112 from a seeded 400-URL encoder stress
    # test. It is a default-detector false negative with OpenCV 5.1.0.95;
    # newer detectors may decode it on the first attempt. Both paths must
    # recover exactly the known fixture URL, never a different one.
    rng=random.Random(53128)
    for _ in range(113):ticket=base64.urlsafe_b64encode(rng.randbytes(24)).decode().rstrip("=")
    expected="https://127.0.0.1:40012/auth/qr/approve#"+ticket
    mat=cv2.QRCodeEncoder_create().encode(expected)
    mat=cv2.copyMakeBorder(mat,4,4,4,4,cv2.BORDER_CONSTANT,value=255)
    mat=cv2.resize(mat,None,fx=6,fy=6,interpolation=cv2.INTER_NEAREST)
    ok,png=cv2.imencode(".png",mat)
    assert ok and decode_fixture_qr(png.tobytes(),expected)==expected
    try:
        decode_fixture_qr(png.tobytes(),expected+"x")
    except AssertionError:pass
    else:raise AssertionError("Decoder accepted a different expected challenge")
    print("PASS deterministic synthetic QR detector regression and strict wrong-payload rejection",flush=True)


def run(expiry_only=False):
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        tmp=Path(folder)
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost",
                        "-keyout",str(tmp/"tls.key"),"-out",str(tmp/"tls.crt")],
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(tmp/"tls.crt",tmp/"tls.key")
        server=ThreadingHTTPServer(("127.0.0.1",0),
            partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.socket=tls.wrap_socket(server.socket,server_side=True)
        server.accounts=Accounts(tmp/"data",lambda path:Chat(path,MockAdapter()))
        origin=server.accounts.origin=f"https://127.0.0.1:{server.server_port}"
        server.local_personal_keys=False
        project="chat-tpg-fixture";uid="qr-direct-fixture";email="qr-fixture@example.test";now=int(time.time())
        claims=dict(aud=project,iss="https://securetoken.google.com/"+project,sub=uid,uid=uid,
            email=email,email_verified=True,auth_time=now,exp=now+900,firebase={"sign_in_provider":"password"})
        # Exercise the real provisioning exchange with a synthetic validated provider boundary.
        signup=SignupProvisioning(db=server.accounts.db,project=project,
            verifier=lambda token:claims if token=="fixture-only" else None,
            get_user=lambda wanted:SimpleNamespace(uid=wanted,email=email,email_verified=True,disabled=False,provider_data=[]),
            limit=4,minimum_age=18,qr_enabled=True)
        qr=QRSignIn(server.accounts.db,project,origin,ttl=5 if expiry_only else 120)
        direct_cookie=signup.exchange(id_token="fixture-only",
            onboarding={"name":"QR Test Account","birthday":"2000-01-01","acknowledged":True})
        direct=direct_cookie.split("=",1)[1].split(";",1)[0]
        with closing(storage.connect(server.accounts.db)) as cn:
            owner=cn.execute("SELECT owner FROM sessions WHERE digest=?",(digest(direct),)).fetchone()[0]
        config={"enabled":True,"signupEnabled":True,"qrEnabled":True,"expectedOrigin":origin,
            "appleEnabled":False,"phoneEnabled":False,"googleEnabled":False}
        pages=auth_art_pages(UI)
        for path,name,kind in [
            ("/auth/firebase/login","login.html","text/html"),
            ("/auth/firebase/login.js","login.mjs","text/javascript"),
            ("/auth/firebase/flow.mjs","native-firebase-flow.mjs","text/javascript"),
            ("/auth/qr/approve","qr-approve.html","text/html"),
            ("/auth/qr/approve.js","qr-approve.mjs","text/javascript")]:
            pages[path]=(kind,(UI/name).read_bytes())
        pages["/auth/firebase/config"]=("application/json",json.dumps(config).encode())
        # QR uses the real application endpoints; the fixture never calls Firebase.
        pages["/auth/firebase/bridge.mjs"]=("text/javascript",b"""export function createOxygenFirebaseBridge(){
            return {login:()=>{throw Error('No credentials in QR fixture')},cancelVerification:async()=>{}};}""")
        server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),
            exchange=None,origin=origin,pages=pages,signup_exchange=signup,qr=qr)
        Thread(target=server.serve_forever,daemon=True).start()
        denied=[]; errors=[]
        try:
            browser=pw.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"))
            def ctx(width,height,touch=False):
                c=browser.new_context(viewport={"width":width,"height":height},ignore_https_errors=True,
                    is_mobile=touch,has_touch=touch,service_workers="block")
                def network(r):
                    if urlsplit(r.request.url).netloc==urlsplit(origin).netloc:return r.continue_()
                    denied.append(urlsplit(r.request.url).netloc);r.abort()
                c.route("**/*",network);return c
            desktop_ctx=ctx(1363,936);phone_ctx=ctx(390,844,True)
            desktop=desktop_ctx.new_page();phone=phone_ctx.new_page()
            for p in [desktop,phone]:
                p.set_default_timeout(18000);p.on("pageerror",lambda err:errors.append(str(err)))
            desktop.goto(origin+"/")
            expect(desktop).to_have_url(origin+"/oxygen-app/")
            desktop.locator("#demo-account-actions a:visible").first.click()
            def make(page=desktop):
                with page.expect_response(lambda r:r.url==origin+"/auth/qr/create") as resp:
                    page.locator('#info button[data-auth-method="qr"]').click()
                assert resp.value.ok
                challenge=resp.value.json()
                expect(page).to_have_url(origin+"/oxygen-app/")
                expect(page.locator("#info.guest-qr-mode")).to_be_visible()
                expect(page.locator("#dialog-description")).to_contain_text("ChatTPG is independent")
                image=page.locator("#guest-qr-picture")
                bounds=page.locator("#info").bounding_box()
                assert bounds["width"]<=page.viewport_size["width"] and bounds["height"]<=page.viewport_size["height"],bounds
                # Bind to the current create response, not a previous image
                # in an asynchronously reopened/expired dialog.
                page.wait_for_function("""expected=>{const e=document.querySelector('#guest-qr-picture');
                    return e&&e.getAttribute('src')===expected&&e.complete&&e.naturalWidth>0;
                }""",arg=challenge["image"])
                expect(image).to_be_visible()
                source=image.get_attribute("src")
                assert source==challenge["image"],"Visible QR does not match current create response"
                png=base64.b64decode(source.split(",",1)[1],validate=True)
                expected=origin+"/auth/qr/approve#"+challenge["ticket"]
                scan=decode_fixture_qr(png,expected)
                assert scan==expected
                assert challenge["secret"] not in scan
                return scan,challenge
            if expiry_only:
                _,original=make()
                expect(desktop.locator("#guest-qr-status")).to_contain_text("expired",timeout=15000)
                expect(desktop.locator("#guest-qr-picture")).to_be_hidden()
                expect(desktop.locator("#guest-qr-restart")).to_be_focused()
                with desktop.expect_response(lambda r:r.url==origin+"/auth/qr/create") as retry:
                    desktop.locator("#guest-qr-restart").click()
                assert retry.value.ok and retry.value.json()["ticket"]!=original["ticket"]
                expect(desktop.locator("#guest-qr-picture")).to_be_visible()
                desktop.locator("#guest-qr-back").click()
                expect(desktop.locator('#info button[data-auth-method="qr"]')).to_be_visible()
                # An already signed-in browser must not create a second QR handoff.
                desktop_ctx.add_cookies([{"name":"bot_session","value":direct,"url":origin,"secure":True,"httpOnly":True}])
                with desktop.expect_response(lambda r:r.url==origin+"/auth/qr/create") as blocked:
                    desktop.locator('#info button[data-auth-method="qr"]').click()
                assert blocked.value.status==403
                expect(desktop.locator("#guest-qr-status")).to_contain_text("separate signed-out browser")
                expect(desktop.locator("#guest-qr-picture")).to_be_hidden()
                assert any(c["name"]=="bot_session" and c["value"]==direct for c in desktop_ctx.cookies())
                assert desktop.url==origin+"/oxygen-app/" and not denied and not errors,(denied,errors)
                phone_ctx.close();desktop_ctx.close();browser.close()
                print("PASS real short QR expiry, explicit reissue, cancel, active signed-in browser left untouched",flush=True)
                return
            small=ctx(320,568,True);small_page=small.new_page()
            small_page.goto(origin+"/oxygen-app/")
            small_page.locator("#demo-account-actions a:visible").first.click()
            dropped,_=make(small_page)
            small_page.keyboard.press("Escape")
            expect(small_page.locator("#info")).to_be_hidden()
            expect(small_page.locator("#demo-account-actions a:visible").first).to_be_focused()
            small_page.locator("#demo-account-actions a:visible").first.click()
            dropped,_=make(small_page)
            small_page.locator("#info .dialog-close button").click()
            expect(small_page.locator("#info")).to_be_hidden()
            small.close()
            cancelled,_=make()
            desktop.locator("#guest-qr-back").click()
            expect(desktop.locator('#info button[data-auth-method="qr"]')).to_be_visible()
            assert desktop.url==origin+"/oxygen-app/"
            scan,challenge=make()
            phone.goto(scan)
            expect(phone.locator("#qr-signin-step")).to_be_visible()
            assert not any(c["name"]=="bot_session" for c in desktop_ctx.cookies())
            phone_ctx.add_cookies([{"name":"bot_session","value":direct,"url":origin,"secure":True,"httpOnly":True}])
            phone.locator("#qr-check").click()
            expect(phone.locator("#qr-account")).to_have_text("QR Test Account")
            assert not urlsplit(phone.url).fragment
            confirm=phone.locator("#qr-approve")
            expect(confirm).to_be_disabled()
            phone.locator("#qr-compare").fill(challenge["code"])
            expect(confirm).to_be_disabled()
            phone.locator("#qr-consent").check()
            expect(confirm).to_be_enabled()
            assert not any(c["name"]=="bot_session" for c in desktop_ctx.cookies())
            confirm.click()
            expect(phone.locator("#qr-status")).to_contain_text("Approved.")
            expect(desktop).to_have_url(origin+"/")
            expect(desktop.locator(".chat")).to_be_visible()
            cookie=next(c for c in desktop_ctx.cookies() if c["name"]=="bot_session")
            assert cookie["secure"] and cookie["httpOnly"] and cookie["value"]!=direct
            with closing(storage.connect(server.accounts.db)) as cn:
                assert cn.execute("SELECT owner FROM sessions WHERE digest=?",(digest(cookie["value"]),)).fetchone()==(owner,)
                assert cn.execute("SELECT digest FROM oxygen_qr_direct_session WHERE digest=?",(digest(cookie["value"]),)).fetchone() is None
            # A used request can no longer be used for another approval.
            fresh_scan=phone_ctx.new_page()
            fresh_scan.goto(scan)
            expect(fresh_scan.locator("#qr-status")).to_contain_text("ended or expired")
            expect(fresh_scan.locator("#qr-grant-panel")).to_be_hidden()
            assert not denied and not errors,(denied,errors)
            phone_ctx.close();desktop_ctx.close();browser.close()
            print("PASS real QR: guest route, PNG decode, separate signed-in phone, explicit consent, actual HTTPS workspace entry, correct scoped cookie and single-use completion",flush=True)
        finally:
            server.shutdown();server.server_close()

if __name__=="__main__":
    verify_decoder_regression()
    run()
    run(expiry_only=True)
