"""Full local ChatTPG email lifecycle with real auth UI and server exchange.
The Firebase SDK and email action delivery are synthetic; no real mail/account.
"""
from contextlib import closing
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from urllib.parse import urlsplit
import json,os,ssl,subprocess,sys,time

from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend import storage
from backend.accounts import Accounts,digest
from backend.guest_static import GuestStatic
from backend.model import MockAdapter
from backend.signup_provisioning import SignupProvisioning
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.unified_entry import UnifiedEntry,auth_art_pages
from tests.browser_workspace_entry import Quiet

ROOT=Path(__file__).resolve().parents[1];UI=ROOT/"guest/unified-auth-ui"
ADDRESS="email-journey@example.test"
PASS_A="fixture-password-A";PASS_B="fixture-password-B"
# This shim simulates exactly the provider boundary for the real nativeFirebaseFlow.
# It is installed only as a local test page. It stores no email or credential.
BRIDGE=r"""
import {nativeFirebaseFlow} from '/auth/firebase/flow.mjs';
export function createOxygenFirebaseBridge(cfg) {
 const auth={currentUser:null}, state=localStorage;
 const user={emailVerified:state.getItem("qa-verified")==="yes"};
 const verified=()=>state.getItem("qa-verified")==="yes";
 const reject=()=>{throw Object.assign(Error("synthetic invalid credential"),{code:"auth/invalid-credential"});};
 const mark=n=>state.setItem(n,String(Number(state.getItem(n)||0)+1));
 const sdk={
   createUserWithEmailAndPassword:async(a,e,p)=>{
     if(e!=="email-journey@example.test"||p!=="fixture-password-A"||state.getItem("qa-created"))reject();
     mark("qa-created");a.currentUser=user;return {user};
   },
   signInWithEmailAndPassword:async(a,e,p)=>{
     if(e!=="email-journey@example.test"||!state.getItem("qa-created")||p!==(state.getItem("qa-reset")==="yes"?"fixture-password-B":"fixture-password-A"))reject();
     a.currentUser=user;return {user};
   },
   reload:async(u)=>{u.emailVerified=verified();},
   getIdTokenResult:async()=>({signInProvider:"password",token:verified()?"qa-verified-id":"qa-unverified-id"}),
   signOut:async(a)=>{a.currentUser=null;},
   sendEmailVerification:async()=>{mark("qa-verification-mail");},
   sendPasswordResetEmail:async()=>{mark("qa-reset-mail");}
 };
 return nativeFirebaseFlow({...cfg,auth,sdk,location:window.location,request:window.fetch.bind(window)});
}
"""

class FixtureServer(ThreadingHTTPServer):
    def handle_error(self,request,address):
        if isinstance(sys.exc_info()[1],(BrokenPipeError,ConnectionResetError,ssl.SSLEOFError)):return
        super().handle_error(request,address)

def run():
    with TemporaryDirectory() as folder,sync_playwright() as pw:
        tmp=Path(folder)
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost","-keyout",str(tmp/"tls.key"),"-out",str(tmp/"tls.crt")],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(tmp/"tls.crt",tmp/"tls.key")
        server=FixtureServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.socket=tls.wrap_socket(server.socket,server_side=True)
        server.accounts=Accounts(tmp/"data",lambda path:Chat(path,MockAdapter()))
        origin=server.accounts.origin=f"https://127.0.0.1:{server.server_port}"
        server.local_personal_keys=False
        project="chat-email-fixture";uid="email-test-only";state={"verified":False}
        def verifier(token):
            if token not in ("qa-verified-id","qa-unverified-id"):return None
            now=int(time.time())
            return dict(aud=project,iss="https://securetoken.google.com/"+project,sub=uid,uid=uid,
                email=ADDRESS,email_verified=(token=="qa-verified-id" and state["verified"]),auth_time=now,
                exp=now+900,firebase={"sign_in_provider":"password"})
        signup=SignupProvisioning(db=server.accounts.db,project=project,verifier=verifier,
            get_user=lambda asked:SimpleNamespace(uid=asked,email=ADDRESS,email_verified=state["verified"],disabled=False,provider_data=[]),
            limit=4,minimum_age=18)
        config={"enabled":True,"signupEnabled":True,"expectedOrigin":origin,"qrEnabled":False,
                "googleEnabled":False,"appleEnabled":False,"phoneEnabled":False,
                "verificationMail":False,"emailActionReturnEnabled":False}
        pages=auth_art_pages(UI)
        for path,name,kind in [("/auth/firebase/login","login.html","text/html"),
             ("/auth/firebase/login.js","login.mjs","text/javascript"),("/auth/firebase/flow.mjs","native-firebase-flow.mjs","text/javascript")]:
            pages[path]=(kind,(UI/name).read_bytes())
        pages["/auth/firebase/bridge.mjs"]=("text/javascript",BRIDGE.encode())
        pages["/auth/firebase/config"]=("application/json",json.dumps(config).encode())
        server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),
            exchange=None,origin=origin,pages=pages,signup_exchange=signup)
        Thread(target=server.serve_forever,daemon=True).start()
        denied=[];errors=[]
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
            def ctx(width,height,registered=False,reset=False):
                c=browser.new_context(viewport={"width":width,"height":height},ignore_https_errors=True,
                    is_mobile=width<600,has_touch=width<600,service_workers="block")
                def network(r):
                    if urlsplit(r.request.url).netloc==urlsplit(origin).netloc:return r.continue_()
                    denied.append(urlsplit(r.request.url).netloc);r.abort()
                c.route("**/*",network)
                if registered:c.add_init_script("localStorage.setItem('qa-created','1');localStorage.setItem('qa-verified','yes');")
                if reset:c.add_init_script("localStorage.setItem('qa-reset','yes')")
                return c
            def enter(c,signup_choice=False):
                p=c.new_page();p.set_default_timeout(18000)
                p.on("pageerror",lambda err:errors.append(str(err)))
                p.goto(origin+"/")
                expect(p).to_have_url(origin+"/oxygen-app/")
                if signup_choice and not p.locator("#demo-account-actions a[href$='#signup']").is_visible():
                    p.locator("#open-sidebar").click()
                    p.locator("#mobile-home-signup").click()
                else:
                    p.locator("#demo-account-actions a[href$='#signup']" if signup_choice else "#demo-account-actions a:visible").first.click()
                p.locator("#guest-auth-email").fill(ADDRESS)
                p.locator('#info form[data-auth-method="email"]').get_by_role("button",name="Continue with email").click()
                expect(p).to_have_url(origin+"/auth/firebase/login"+("#signup" if signup_choice else ""))
                email=p.get_by_label("Email address")
                expect(email).to_have_value(ADDRESS);expect(email).not_to_be_editable()
                expect(p.get_by_label("ChatTPG password",exact=True)).to_be_focused()
                return p,email
            def owner(c):
                token=next(x["value"] for x in c.cookies() if x["name"]=="bot_session")
                with closing(storage.connect(server.accounts.db)) as cn:
                    row=cn.execute("SELECT owner FROM sessions WHERE digest=?",(digest(token),)).fetchone()
                    assert row
                    return row[0]
            def assert_no_session(c):
                assert not any(x["name"]=="bot_session" for x in c.cookies())
            desktop=ctx(1363,936)
            before=desktop.new_page()
            before.goto(origin+"/oxygen-app/#?panel=settings")
            before.locator("#guest-theme").select_option("black")
            expect(before.locator("html")).to_have_attribute("data-theme","black");before.close()
            p,email=enter(desktop,True)
            expect(p.locator("html")).to_have_attribute("data-auth-theme","black")
            pwd=p.get_by_label("ChatTPG password",exact=True)
            pwd.fill(PASS_A);p.locator("#auth-form button[type=submit]").click()
            expect(p.locator("#verification-return")).to_be_visible()
            expect(p.locator("#status")).to_contain_text("verification email requested")
            assert p.evaluate("localStorage.getItem('qa-verification-mail')")=="1"
            assert_no_session(desktop)
            p.locator("#check-verification").click()
            expect(p.locator("#status")).to_contain_text("not verified")
            with closing(storage.connect(server.accounts.db)) as cn:
                assert cn.execute("SELECT count(*) FROM accounts").fetchone()==(0,)
            # Simulate completed Firebase verification, without creating any real action link.
            state["verified"]=True
            p.evaluate("localStorage.setItem('qa-verified','yes')")
            p.locator("#check-verification").click()
            expect(p.locator("#first-profile")).to_be_visible()
            assert_no_session(desktop)
            p.locator("#profile-form input[name=name]").fill("Email Journey Fixture")
            p.locator("#profile-form input[name=birthday]").fill("2000-01-01")
            p.locator("#profile-form input[name=acknowledged]").check()
            p.locator("#profile-form button[type=submit]").click()
            expect(p).to_have_url(origin+"/");expect(p.locator(".chat")).to_be_visible()
            first=owner(desktop);p.wait_for_function("() => typeof chatReady !== 'undefined' && chatReady")
            expect(p.locator("html")).to_have_attribute("data-theme","black")
            assert p.evaluate("getComputedStyle(document.documentElement).backgroundColor")=="rgb(0, 0, 0)"
            # Guest appearance is a browser override, not a silent server preference patch.
            assert p.evaluate("async()=>JSON.parse((await request('/api/settings')).config.ui_prefs||'{}').theme||'light'")=="light"
            p.evaluate("showPreferences('appearance')")
            with p.expect_response(lambda r:r.url==origin+"/api/settings" and r.request.method=="POST"):
                p.locator(".theme-samples button[data-mode='dark']").click()
            p.wait_for_function("()=>window.chatTPGAppearance.get()==='dark' && window.prefs.theme==='dark'")
            expect(p.locator("html")).to_have_attribute("data-theme","dark")
            p.evaluate("void logoutAccount()")
            expect(p).to_have_url(origin+"/oxygen-app/")
            expect(p.locator("html")).to_have_attribute("data-theme","dark")
            assert_no_session(desktop)
            p.goto(origin+"/oxygen-app/#?panel=settings")
            expect(p.locator("#guest-theme")).to_have_value("dark")
            p.locator("#guest-theme").select_option("system")
            expect(p.locator("html")).to_have_attribute("data-theme","system")
            p,email=enter(desktop)
            expect(p.locator("html")).to_have_attribute("data-auth-theme","system")
            p.get_by_label("ChatTPG password",exact=True).fill(PASS_A)
            p.locator("#auth-form button[type=submit]").click()
            expect(p).to_have_url(origin+"/");p.wait_for_function("() => typeof chatReady !== 'undefined' && chatReady")
            assert owner(desktop)==first
            expect(p.locator("html")).to_have_attribute("data-theme","system")
            assert p.evaluate("getComputedStyle(document.documentElement).colorScheme")=="light"
            expect(p.locator(".chat")).to_have_css("background-color","rgb(255, 255, 255)")
            assert p.evaluate("async()=>JSON.parse((await request('/api/settings')).config.ui_prefs||'{}').theme")=="dark"
            mobile=ctx(390,844,registered=True)
            p,email=enter(mobile);p.get_by_label("ChatTPG password",exact=True).fill(PASS_A)
            p.locator("#auth-form button[type=submit]").click()
            expect(p).to_have_url(origin+"/");assert owner(mobile)==first;p.wait_for_function("() => typeof chatReady !== 'undefined' && chatReady")
            recovery=ctx(390,844,registered=True)
            p,email=enter(recovery)
            p.locator("#reset-password").click()
            expect(p.locator("#status")).to_contain_text("If an eligible account exists")
            expect(p.locator("#reset-password")).to_be_disabled()
            assert p.evaluate("localStorage.getItem('qa-reset-mail')")=="1"
            assert_no_session(recovery)
            # Simulated provider-hosted password change; the app never handles the link/code.
            p.evaluate("localStorage.setItem('qa-reset','yes')")
            pwd=p.get_by_label("ChatTPG password",exact=True);pwd.fill(PASS_A)
            p.locator("#auth-form button[type=submit]").click()
            expect(p.locator("#status")).to_contain_text("Could not sign in")
            assert_no_session(recovery)
            pwd.fill(PASS_B);p.locator("#auth-form button[type=submit]").click()
            expect(p).to_have_url(origin+"/");assert owner(recovery)==first;p.wait_for_function("() => typeof chatReady !== 'undefined' && chatReady")
            with closing(storage.connect(server.accounts.db)) as cn:
                assert cn.execute("SELECT count(*) FROM accounts").fetchone()==(1,)
            assert not denied and not errors,(denied,errors)
            for c in [desktop,mobile,recovery]: c.close()
            browser.close()
            print("PASS email journey: signup, one verification request, unverified approval denied, verified onboarding and real local session, fresh email login, reset request/cooldown, prior password rejected and post-reset password opens same owner; guest Black → actual local auth/workspace, workspace Dark → actual logout/guest, guest System → actual login with saved owner Dark preserved",flush=True)
        finally:server.shutdown();server.server_close()

if __name__=="__main__":run()
