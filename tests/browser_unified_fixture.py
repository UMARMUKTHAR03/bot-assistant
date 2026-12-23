"""Hermetic browser integration: Firebase and tokens are simulated; no external requests."""
import base64
from functools import partial
import json
import os
from pathlib import Path
import sqlite3
import ssl
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import time

from playwright.sync_api import expect, sync_playwright

from app import Chat, Handler, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.firebase_native import NativeFirebaseExchange
from backend.guest_static import GuestStatic
from backend.qr_signin import QRSignIn
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from backend.unified_runtime import auth_art_pages


def encoded(value):
    return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")


def run():
    with TemporaryDirectory() as directory:
        temp = Path(directory)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=localhost", "-keyout", str(temp / "tls.key"), "-out", str(temp / "tls.crt")],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(temp / "tls.crt", temp / "tls.key")
        # Observe only harmless metadata on this temporary synthetic origin.
        observed = []
        class ProbeHandler(Handler):
            def do_POST(self):
                if self.path in {"/auth/firebase/session","/auth/qr/create","/auth/qr/status"}:
                    observed.append((self.path,self.headers.get("Origin"),self.headers.get("Referer")))
                super().do_POST()
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(ProbeHandler, chat=None,
            transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.socket = context.wrap_socket(server.socket, server_side=True)
        server.accounts = Accounts(temp / "data", lambda path: Chat(path,MockAdapter()))
        origin = server.accounts.origin = "https://127.0.0.1:" + str(server.server_port)
        now = int(time.time())
        profile = {"email":"qa@example.org", "owner":"a"*32, "name":"Existing fixture workspace"}
        with sqlite3.connect(server.accounts.db) as db:
            db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)",
                       (profile["owner"], profile["email"], profile["name"], b"fixture", b"fixture", now))
        project, uid = "oxygen-fixture", "fake-user-for-local-test"
        claims = {"aud":project,"iss":"https://securetoken.google.com/"+project,"sub":uid,"email":profile["email"],
                  "email_verified":True,"firebase":{"sign_in_provider":"password"},"auth_time":now,"iat":now,"exp":now+900}
        token = ".".join((encoded({"alg":"none"}),encoded(claims),"fixture"))
        exchange = NativeFirebaseExchange(db=server.accounts.db,project=project,verifier=lambda x:claims if x==token else None,
            email=profile["email"],firebase_uid=uid,owner=profile["owner"])
        exchange.initialize(server.accounts.db)
        exchange.prelink()
        root = Path(__file__).resolve().parents[1]
        dist, ui = root / "public-preview-dist", root / "guest/unified-auth-ui"
        QRSignIn.initialize(server.accounts.db)
        qr = QRSignIn(server.accounts.db, project, origin)
        pages = {"/auth/qr/approve":("text/html",(ui/"qr-approve.html").read_bytes()),
                 "/auth/qr/approve.js":("text/javascript",(ui/"qr-approve.mjs").read_bytes()),
                 "/auth/firebase/login":("text/html",(ui/"login.html").read_bytes()),
                 "/auth/firebase/login.js":("text/javascript",(ui/"login.mjs").read_bytes()),
                 "/auth/firebase/bridge.mjs":("text/javascript",(dist/"native-firebase.bundle.mjs").read_bytes()),
                 "/auth/firebase/flow.mjs":("text/javascript",(ui/"native-firebase-flow.mjs").read_bytes()),
                 "/auth/firebase/config":("application/json",json.dumps({"enabled":True,"qrEnabled":True,"expectedOrigin":origin,
                     "publicConfig":{"projectId":project,"authDomain":project+".firebaseapp.com",
                         "apiKey":"AIza"+"x"*35,"appId":"1:1234567890:web:abcdef123456"}}).encode())}
        pages.update(auth_art_pages(ui))
        server.oxygen_unified = UnifiedEntry(guest=GuestStatic(dist),exchange=exchange,origin=origin,pages=pages,qr=qr)
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"),args=["--no-sandbox"])
                for size in ({"width":1280,"height":800},{"width":390,"height":844}):
                    ctx=browser.new_context(viewport=size,ignore_https_errors=True,service_workers="block")
                    def network(route):
                        url=route.request.url
                        if url.startswith(origin+"/"):
                            return route.continue_()
                        cors={"access-control-allow-origin":origin,
                              "access-control-allow-headers":route.request.headers.get("access-control-request-headers","*"),
                              "access-control-allow-methods":"POST, OPTIONS"}
                        if route.request.method == "OPTIONS" and url.startswith(("https://identitytoolkit.googleapis.com/","https://securetoken.googleapis.com/")):
                            return route.fulfill(status=204,headers=cors)
                        data={"idToken":token,"refreshToken":"fixture","expiresIn":"900",
                              "email":profile["email"],"localId":uid,"registered":True}
                        if "accounts:signInWithPassword" in url:
                            return route.fulfill(json=data,headers=cors)
                        if "accounts:lookup" in url:
                            return route.fulfill(headers=cors,json={"users":[{"localId":uid,"email":profile["email"],
                                "emailVerified":True,"providerUserInfo":[{"providerId":"password","email":profile["email"]}]}]})
                        if url.startswith("https://securetoken.googleapis.com/"):
                            return route.fulfill(headers=cors,json={"access_token":token,"id_token":token,"refresh_token":"fixture",
                                "expires_in":"900","token_type":"Bearer","user_id":uid,"project_id":project})
                        return route.abort()
                    ctx.route("**/*",network)
                    # Chromium doesn't implement this particular origin-serialization rule
                    # consistently. Exercise ordinary UI actions under both its native behavior
                    # and a deterministic model of WHATWG Fetch §3.2, for the scoped POST only.
                    if size["width"] < 600:
                        ctx.add_init_script(r"""
                        { const send=window.fetch.bind(window);
                          window.fetch=(url,init={})=>{
                            const target=new URL(url,location.href);
                            if(target.origin===location.origin && /^\/auth\/(?:qr\/|firebase\/session$)/.test(target.pathname)
                               && init.method==="POST" && init.mode==="same-origin"
                               && (init.referrerPolicy || "no-referrer")==="no-referrer")
                              return Promise.resolve(new Response("{}",{status:403}));
                            return send(url,init);
                          };
                        }
                        """)
                    observed.clear()
                    page=ctx.new_page()
                    page.goto(origin)
                    page.wait_for_url(origin+"/oxygen-app/")
                    page.locator('a[href="/auth/firebase/login"]:visible').first.click()
                    with page.expect_response(lambda r:r.url==origin+"/auth/qr/create") as create:
                        page.locator("#qr-login").click()
                    assert create.value.status==200, "QR creation must pass exact same-origin checks"
                    challenge=create.value.json()
                    phone=ctx.new_page()
                    with phone.expect_response(lambda r:r.url==origin+"/auth/qr/status") as status:
                        phone.goto(origin+"/auth/qr/approve#"+challenge["ticket"])
                    assert status.value.status==401, "Signed-out phone should be prompted to sign in, not get a generic error"
                    expect(phone.locator("#qr-signin-step")).to_be_visible()
                    phone.close()
                    page.locator("#qr-cancel").click()
                    page.get_by_label("Email address").fill(profile["email"])
                    page.get_by_label("Oxygen password", exact=True).fill("test-only-fixture-password")
                    with page.expect_response(lambda r:r.url==origin+"/auth/firebase/session",timeout=8000) as info:
                        page.get_by_role("button",name="Continue",exact=True).click()
                    assert info.value.status==200, "Legitimate account exchange must pass strict origin check"
                    # The request referrer is ONLY the app root, never a page, ticket, or action URL.
                    assert {(path,origin,origin+"/") for path in ("/auth/qr/create","/auth/qr/status","/auth/firebase/session")} <= set(observed), "First-party POST header policy regression"
                    page.wait_for_url(origin+"/")
                    assert profile["name"] in page.request.get(origin+"/account.js").text()
                    expect(page.locator(".sidebar-account-row .user-meta strong")).to_have_text(profile["name"],timeout=6000)
                    if size["width"] < 600 and not page.locator("body").evaluate("e=>e.classList.contains('mobile-sidebar-open')"):
                        page.locator("#sidebar-toggle").click()
                    expect(page.locator(".sidebar-account-row .user-meta strong")).to_be_visible()
                    page.locator("#sidebar-plugins-btn").click()
                    ref=page.locator("#plugins-view .reference-catalog-link")
                    expect(ref).to_have_attribute("href","/oxygen-app/#?panel=plugins&category=ref%3Aall")
                    expect(ref).to_have_attribute("rel","noopener noreferrer")
                    with page.expect_popup() as pop:
                        ref.click()
                    catalog=pop.value
                    expect(catalog.locator("#reference-plugins-search")).to_be_visible(timeout=12000)
                    expect(catalog.locator("#reference-results .reference-entry-connect")).to_have_count(0)
                    assert catalog.url.startswith(origin+"/oxygen-app/#?panel=plugins")
                    assert catalog.evaluate("window.opener===null")
                    catalog.close()
                    expect(page.locator("#plugins-view")).to_be_visible()
                    assert page.url==origin+"/"
                    assert page.evaluate("fetch('/auth/logout',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(r=>r.status)") == 200
                    page.goto(origin)
                    page.wait_for_url(origin+"/oxygen-app/")
                    ctx.close()
                browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    run()
    print("PASS desktop and 390px signed-out -> Firebase fixture -> existing workspace -> logout.")
