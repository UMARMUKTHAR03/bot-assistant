"""Protected guest gate stays a distinct, own, address-first page; connector context retained."""
import os,json
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from backend.guest_static import GuestStatic
from tests.browser_auth_reset import FILES,ORIGIN,ROOT
APP=ORIGIN+"/oxygen-app/";LOGIN=ORIGIN+"/auth/firebase/login";CAT=APP+"#?panel=plugins&category=connectors"
BRIDGE=r"""export function createOxygenFirebaseBridge(cfg){
 return {login:async()=>{throw Error("fixture only; no auth requested")},signup:async()=>{throw Error("fixture only")},
 googleLogin:async()=>{throw Error("fixture only")},cancelVerification:async()=>{},
 hasGoogleRedirect:()=>sessionStorage.getItem("qa:pending")!==null,
 startGoogleRedirect:async()=>{sessionStorage.setItem("qa:pending","1");location.assign("/fixture-provider-return");return new Promise(()=>{});},
 finishGoogleRedirect:async()=>{sessionStorage.removeItem("qa:pending");throw Object.assign(Error("fixture cancelled"),{code:"oxygen/redirect"});}
 };
}"""
KEY="oxygen:connector-intent:v1"
def run():
    guest=GuestStatic(ROOT/"public-preview-dist");guest.enable_signup()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for w,h,signup in [(1363,936,False),(390,844,True)]:
            c=b.new_context(viewport={"width":w,"height":h},is_mobile=w<500,has_touch=w<500,service_workers="block")
            bad=[];errors=[];posts=[]
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc!="oxygen.example":bad.append(u.netloc);return r.abort()
                if r.request.method!="GET":posts.append(u.path);return r.abort()
                if u.path.startswith("/oxygen-app/"):
                    k=u.path[len("/oxygen-app/"):] or "index.html"
                    if k in guest.assets:
                        m,d=guest.assets[k];return r.fulfill(content_type=m,body=d)
                if u.path=="/auth/firebase/config":
                    return r.fulfill(json={"enabled":True,"expectedOrigin":ORIGIN,"signupEnabled":True,"googleEnabled":True,"googleRedirectEnabled":True,"qrEnabled":True})
                if u.path=="/auth/firebase/bridge.mjs":return r.fulfill(content_type="text/javascript",body=BRIDGE)
                if u.path=="/fixture-provider-return":return r.fulfill(content_type="text/html",body="<h1>Local provider fixture</h1>")
                if u.path=="/auth/firebase/art/google-g.png":return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art/google-g.png",content_type="image/png")
                if u.path in FILES:
                    m,d=FILES[u.path];return r.fulfill(content_type=m,body=d)
                return r.abort()
            c.route("**/*",route);p=c.new_page();p.set_default_timeout(18000);p.on("pageerror",lambda err:errors.append(str(err)))
            p.goto(CAT);p.locator('button.directory-card[data-tool="gmail"]').click()
            d=p.locator("#info");expect(d).to_be_visible()
            assert p.evaluate("(k)=>sessionStorage.getItem(k)",KEY) is None
            d.locator('#dialog-actions a[href$="#signup"]' if signup else '#dialog-actions a[href="/auth/firebase/login"]').click()
            expected=LOGIN+("#signup" if signup else "")
            expect(p).to_have_url(expected)
            def verify_context():
                data=p.evaluate("(k)=>JSON.parse(sessionStorage.getItem(k))",KEY)
                assert data and data["provider"]=="gmail" and set(data)=={"provider","expiresAt"}
            def first():
                expect(p.locator("#auth-project")).to_contain_text("not an OpenAI service")
                expect(p.locator("#google-login")).to_be_visible();expect(p.locator("#qr-login")).to_be_visible()
                expect(p.locator("#apple-login")).to_be_hidden();expect(p.locator("#phone-login")).to_be_hidden()
                expect(p.locator("#apple-unavailable")).to_be_visible();expect(p.locator("#phone-unavailable")).to_be_visible()
                expect(p.locator("#auth-email")).to_be_visible();expect(p.locator("#auth-password")).to_be_hidden()
                expect(p.get_by_role("button",name="Continue with email",exact=True)).to_be_visible()
                expect(p.locator(".auth-footer")).to_contain_text("Terms")
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                verify_context()
            first()
            p.locator("#auth-email").fill("fixture@example.test");p.get_by_role("button",name="Continue with email",exact=True).click()
            expect(p.locator("#auth-password")).to_be_focused()
            expect(p.locator("#auth-password-help")).to_be_visible()
            expect(p.locator("#google-login")).to_be_hidden();expect(p.locator("#qr-login")).to_be_hidden()
            verify_context();assert not posts
            p.get_by_role("button",name="Other sign-in methods").click()
            expect(p).to_have_url(expected);first();expect(p.locator("#auth-email")).to_have_value("")
            p.locator("#google-login").click()
            expect(p).to_have_url(ORIGIN+"/fixture-provider-return")
            p.go_back(wait_until="domcontentloaded")
            expect(p).to_have_url(expected)
            expect(p.locator("#google-login")).to_have_text("Continue with Google in a popup")
            expect(p.locator("#auth-email")).to_be_hidden();expect(p.locator("#auth-password")).to_be_hidden()
            verify_context()
            p.get_by_role("button",name="Other sign-in methods").click()
            expect(p).to_have_url(expected);first()
            assert not bad and not errors and not posts,(bad,errors,posts)
            c.close();print(f"PASS protected plugin {w}x{h} {'signup' if signup else 'login'}: real owned address-first gate, exact connector hint retained, provider Back stays within protected gate, no actual connection",flush=True)
        b.close()
if __name__=="__main__":run()
