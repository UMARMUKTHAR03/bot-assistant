"""Owned auth history: simulate provider navigation and Back without real identity."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from backend.guest_static import GuestStatic
from tests.browser_auth_reset import FILES,ORIGIN,ROOT
APP=ORIGIN+"/oxygen-app/";LOGIN=ORIGIN+"/auth/firebase/login";PROVIDER=ORIGIN+"/fixture-provider-return"
BRIDGE=r"""export function createOxygenFirebaseBridge(cfg){
 return {googleLogin:async()=>{throw Error("fixture popup")},signup:async()=>{},
 cancelVerification:async()=>{},hasGoogleRedirect:()=>sessionStorage.getItem("qa:pending")!==null,
 startGoogleRedirect:async()=>{window.launches++;sessionStorage.setItem("qa:pending","1");location.assign("/fixture-provider-return");return new Promise(()=>{});},
 finishGoogleRedirect:async()=>{sessionStorage.removeItem("qa:pending");throw Object.assign(Error("fixture cancelled"),{code:"oxygen/redirect"});}
 };
}"""
def run():
    guest=GuestStatic(ROOT/"public-preview-dist");guest.enable_signup()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),ignore_default_args=["--disable-back-forward-cache"])
        for w,h,signup in [(1363,936,False),(390,844,True)]:
            c=b.new_context(viewport={"width":w,"height":h},has_touch=w<500,is_mobile=w<500,service_workers="block")
            errors=[];denied=[]
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc!="oxygen.example" or r.request.method!="GET":denied.append(u.path);return r.abort()
                if u.path.startswith("/oxygen-app/"):
                    key=u.path[len("/oxygen-app/"):] or "index.html"
                    if key in guest.assets:
                        mime,body=guest.assets[key];return r.fulfill(content_type=mime,body=body,headers={"referrer-policy":"no-referrer"})
                if u.path=="/fixture-provider-return":return r.fulfill(content_type="text/html",body="<h1>Local provider navigation fixture</h1>")
                if u.path=="/auth/firebase/config":
                    return r.fulfill(json={"enabled":True,"expectedOrigin":ORIGIN,"signupEnabled":True,"googleEnabled":True,"googleRedirectEnabled":True,"qrEnabled":True})
                if u.path=="/auth/firebase/art/google-g.png":
                    return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art/google-g.png",content_type="image/png")
                if u.path=="/auth/firebase/bridge.mjs":return r.fulfill(content_type="text/javascript",body=BRIDGE)
                if u.path in FILES:
                    mime,data=FILES[u.path];return r.fulfill(content_type=mime,body=data)
                return r.abort()
            c.route("**/*",route);c.add_init_script("window.launches=0")
            p=c.new_page();p.set_default_timeout(18000);p.on("pageerror",lambda err:errors.append(str(err)))
            p.goto(APP)
            if signup and w <= 420:
                p.locator("#open-sidebar").click()
                trigger=p.locator("#mobile-home-signup")
            else:
                trigger=p.locator("#demo-account-actions a[href$='#signup']" if signup else "#demo-account-actions a:visible").first
            trigger.click();d=p.locator("#info.guest-auth-chooser")
            expect(d.locator("#guest-auth-email")).to_be_visible()
            def layout():
                return d.evaluate("""e=>{let r=e.getBoundingClientRect(),s=getComputedStyle(e);
                  return {w:r.width,h:r.height,x:r.x,y:r.y,radius:s.borderRadius,padding:s.padding,theme:document.documentElement.dataset.theme,
                    title:e.querySelector('#dialog-title').textContent,rows:Array.from(e.querySelectorAll('[data-auth-method]')).map(x=>x.dataset.authMethod)};
                }""")
            initial=layout();d.locator('a[data-auth-method="google"]').click()
            expect(p).to_have_url(PROVIDER);expect(p.get_by_role("heading",name="Local provider navigation fixture")).to_be_visible()
            p.go_back(wait_until="domcontentloaded");expect(p).to_have_url(LOGIN+("#signup" if signup else ""))
            expect(p.locator("#google-login")).to_have_text("Continue with Google in a popup")
            expect(p.locator("#status")).to_contain_text("Same-tab Google sign-in did not finish")
            expect(p.locator("#auth-email")).to_be_hidden();expect(p.locator("#auth-password")).to_be_hidden()
            expect(p.locator("#qr-login")).to_be_hidden()
            assert p.evaluate("window.launches")==0  # Back never launches provider again.
            # Explicit other methods returns to the same guest picker and intent.
            p.get_by_role("button",name="Other sign-in methods").click()
            expect(p).to_have_url(APP);expect(d.locator("#guest-auth-email")).to_be_visible()
            assert layout()==initial,(layout(),initial)
            expect(d.locator("#guest-auth-email")).to_have_value("")
            for action in ["escape","back","close"]:
                if action=="escape":p.keyboard.press("Escape")
                elif action=="back":d.get_by_role("button",name="Back",exact=True).click()
                else:d.locator(".dialog-close button").click()
                expect(d).to_be_hidden()
                if signup and w <= 420 and action == "escape":
                    expect(p.locator("#open-sidebar")).to_be_focused()
                    p.locator("#open-sidebar").click()
                else:
                    expect(trigger).to_be_focused()
                trigger.click();expect(d.locator("#guest-auth-email")).to_be_visible()
                assert layout()==initial,(action,layout(),initial)
            assert not errors and not denied,(errors,denied)
            c.close();print(f"PASS {w}x{h}: provider Back stays dedicated, other methods returns same {'signup' if signup else 'login'} picker, escape/back/X reopen same geometry",flush=True)
        b.close()
if __name__=="__main__":run()
