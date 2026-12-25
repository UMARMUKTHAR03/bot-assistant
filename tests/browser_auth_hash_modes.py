"""Owned login mode navigation resets secrets and never launches a provider."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from tests.browser_auth_reset import FILES,ORIGIN
LOGIN=ORIGIN+"/auth/firebase/login"
BRIDGE=r"""export function createOxygenFirebaseBridge(){
return {login:async()=>{throw Error('unexpected login')},signup:async()=>{throw Error('unexpected signup')},
 googleLogin:async()=>{throw Error('unexpected provider')},hasGoogleRedirect:()=>sessionStorage.getItem("oxygen.google.redirect.v1.fixture-project")!==null,
 finishGoogleRedirect:async()=>{window.unexpected++;throw Error("unexpected provider return")},
 startGoogleRedirect:async()=>{window.unexpected++;throw Error('unexpected redirect')},
 resetPassword:async()=>{window.unexpected++;},cancelVerification:async()=>{}};
}"""
def run():
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"))
        for w,h in [(1363,936),(390,844)]:
            c=b.new_context(viewport={"width":w,"height":h},service_workers="block")
            writes=[];errors=[]
            def route(r):
                u=urlsplit(r.request.url)
                if r.request.method!="GET":writes.append(u.path);return r.abort()
                if u.netloc!="oxygen.example":writes.append("off-origin");return r.abort()
                if u.path=="/auth/firebase/bridge.mjs":return r.fulfill(content_type="text/javascript",body=BRIDGE)
                if u.path in FILES:
                    mime,body=FILES[u.path];return r.fulfill(content_type=mime,body=body)
                return r.abort()
            c.route("**/*",route)
            c.add_init_script("window.unexpected=0")
            p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
            p.goto(LOGIN)
            email=p.locator("#auth-email");password=p.locator("#auth-password");title=p.locator("#auth-title")
            def check(signup):
                expect(title).to_have_text("Create your ChatTPG account" if signup else "Log in to ChatTPG")
                expect(email).to_be_visible();expect(email).to_have_value("")
                expect(password).to_have_value("");expect(password).to_be_hidden()
                expect(password).to_have_attribute("autocomplete","new-password" if signup else "current-password")
                assert p.evaluate("window.unexpected")==0
            def dirty():
                email.fill("test@example.test");email.press("Enter");password.fill("fixture-only")
                p.locator("#auth-password-toggle").click()
            def seed_pending():
                p.evaluate("""()=>{sessionStorage.setItem('oxygen.google.redirect.v1.fixture-project','pending');sessionStorage.setItem('oxygen.auth.redirect-view.v1','pending');sessionStorage.setItem('unrelated-test-key','keep')}""")
            def assert_clean():
                assert p.evaluate("""()=>sessionStorage.getItem('oxygen.google.redirect.v1.fixture-project')===null&&sessionStorage.getItem('oxygen.auth.redirect-view.v1')===null&&sessionStorage.getItem('unrelated-test-key')==='keep'""")
            check(False);dirty();seed_pending()
            p.evaluate("location.hash='#signup'");check(True);assert_clean()
            dirty();p.go_back();check(False)
            p.go_forward();check(True)
            dirty();p.locator("#return-login").click();check(False)
            # Unknown or reset-looking fragments don't bypass address-first,
            # request an email, or launch an OAuth provider.
            dirty();p.evaluate("location.hash='#forgot'");check(False)
            expect(p).to_have_url(LOGIN)
            # New document with invalid initial fragment and stale provider marker.
            seed_pending()
            p.goto(LOGIN+"#unrecognized");check(False);assert_clean()
            assert p.url==LOGIN
            assert not writes and not errors,(writes,errors)
            c.close();print(f"PASS {w}x{h}: login/signup hash, browser Back/Forward, fresh secrets, unsupported hash safe",flush=True)
        b.close()
if __name__=="__main__":run()
