"""Built guest address-only entry and exact own-route one-time handoff."""
from pathlib import Path
from urllib.parse import urlsplit
import os
from playwright.sync_api import sync_playwright,expect
from backend.guest_static import GuestStatic
from tests.browser_auth_reset import FILES,ORIGIN,ROOT
APP=ORIGIN+"/oxygen-app/";LOGIN=ORIGIN+"/auth/firebase/login"
ADDRESS="local-fixture@example.test"
BRIDGE="""export function createOxygenFirebaseBridge(){return {login:async()=>{throw Error('fixture credentials not submitted')},signup:async()=>{throw Error('fixture credentials not submitted')},resetPassword:async()=>{},cancelVerification:async()=>{}}}"""
def run():
    guest=GuestStatic(ROOT/"public-preview-dist");guest.enable_signup()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width,height,signup in [(1363,936,False),(500,850,True),(390,844,False),(320,568,True)]:
            c=b.new_context(viewport={"width":width,"height":height},is_mobile=width<500,has_touch=width<500,service_workers="block")
            unexpected=[];posts=[];errors=[]
            def route(r):
                u=urlsplit(r.request.url)
                assert ADDRESS not in r.request.url and ADDRESS not in (r.request.post_data or "")
                if r.request.method!="GET":posts.append(u.path);return r.abort()
                if u.netloc!="oxygen.example":unexpected.append(u.netloc);return r.abort()
                if u.path.startswith("/oxygen-app/"):
                    key=u.path[len("/oxygen-app/"):] or "index.html"
                    if key in guest.assets:
                        mime,body=guest.assets[key];return r.fulfill(content_type=mime,body=body,headers={"referrer-policy":"no-referrer"})
                if u.path=="/auth/firebase/config":
                    return r.fulfill(json={"enabled":True,"expectedOrigin":ORIGIN,"signupEnabled":True,"googleEnabled":True,"qrEnabled":True})
                if u.path=="/auth/firebase/art/google-g.png":
                    return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art/google-g.png",content_type="image/png")
                if u.path=="/auth/firebase/bridge.mjs":return r.fulfill(content_type="text/javascript",body=BRIDGE)
                if u.path in FILES:
                    mime,data=FILES[u.path];return r.fulfill(content_type=mime,body=data)
                return r.abort()
            c.route("**/*",route);p=c.new_page();p.set_default_timeout(18000);p.on("pageerror",lambda err:errors.append(str(err)))
            p.goto(APP)
            if signup and width <= 420:
                p.locator("#open-sidebar").click()
                trigger=p.locator("#mobile-home-signup")
            else:
                trigger=p.locator("#demo-account-actions a[href$='#signup']" if signup else "#demo-account-actions a:visible").first
            trigger.click();d=p.locator("#info.guest-auth-chooser");field=d.locator("#guest-auth-email");send=d.get_by_role("button",name="Continue with email")
            expect(field).to_be_visible();expect(send).to_be_visible()
            assert d.locator("input").count()==1 and d.locator("input[type=password],input[name],textarea").count()==0
            for invalid in ("","bad","a@b"):
                field.fill(invalid);send.click()
                expect(field).to_have_attribute("aria-invalid","true")
                expect(d.locator("[role=status]")).to_contain_text("valid email")
                expect(p).to_have_url(APP)
                assert not posts
            for close_action in ("escape","x","back"):
                field.fill(ADDRESS);expect(field).not_to_have_attribute("aria-invalid","true")
                if close_action=="escape":p.keyboard.press("Escape")
                elif close_action=="x":d.locator(".dialog-close button").click()
                else:d.get_by_role("button",name="Back",exact=True).click()
                expect(d).to_be_hidden()
                # The existing hidden DOM must already be blank BEFORE reopening.
                expect(p.locator("#guest-auth-email")).to_have_value("")
                trigger.click();expect(field).to_have_value("")
            field.fill(ADDRESS);send.click()
            expect(p).to_have_url(LOGIN+("#signup" if signup else ""))
            email=p.locator("#auth-email");pwd=p.get_by_label("ChatTPG password",exact=True)
            expect(email).to_have_value(ADDRESS);expect(email).not_to_be_editable();expect(pwd).to_be_focused()
            expect(p.locator("#auth-password-help")).to_be_visible();assert p.evaluate("document.referrer")==ORIGIN+"/"
            expect(p.locator("#auth-form")).to_have_attribute("data-owned-password","")
            expect(p.locator(".auth-field:has(#auth-email) .auth-edit-address")).to_be_visible()
            expect(p.locator("#status")).to_have_text("")
            assert p.evaluate("sessionStorage.getItem('oxygen.auth.email-handoff.v1')") is None and not posts
            p.get_by_role("button",name="Change email").click()
            expect(email).to_be_editable();expect(pwd).to_be_hidden();expect(email).to_be_focused()
            expect(p.locator("#auth-form")).not_to_have_attribute("data-owned-password","")
            expect(p.locator(".auth-edit-address")).to_be_hidden()
            email.fill("changed@example.test");email.press("Enter");expect(pwd).to_be_focused()
            assert not posts
            p.reload();expect(email).to_be_visible();expect(email).to_have_value("");expect(pwd).to_be_hidden()
            expect(p.locator("#google-login")).to_be_hidden()
            p.get_by_role("button",name="Other sign-in methods").click()
            expect(p).to_have_url(APP)
            expect(p.locator("#info.guest-auth-chooser")).to_be_visible()
            expect(p.locator("#dialog-title")).to_have_text("Create your ChatTPG account" if signup else "Log in to ChatTPG")
            expect(p.locator("#guest-auth-email")).to_have_value("")
            p.keyboard.press("Escape")
            assert not posts
            # Stale/future/wrong intent/wrong origin invalidates the address rather than silently prefilling.
            if width==390:
                for offset,flag,ref,address in [(-31000,False,ORIGIN+"/",ADDRESS),(10000,False,ORIGIN+"/",ADDRESS),(0,True,ORIGIN+"/",ADDRESS),(0,False,"https://unrelated.test/",ADDRESS),(0,False,ORIGIN+"/","bad address")]:
                    p.goto(APP)
                    p.evaluate("""([offset,flag,address])=>{
                      sessionStorage.setItem('oxygen.auth.method.v1',JSON.stringify({method:'email',signup:false,expiresAt:Date.now()+60000}));
                      sessionStorage.setItem('oxygen.auth.email-handoff.v1',JSON.stringify({address,signup:flag,issuedAt:Date.now()+offset}));
                    }""",[offset,flag,address])
                    p.goto(LOGIN,referer=ref);expect(email).to_have_value("");expect(pwd).to_be_hidden()
                    assert p.evaluate("sessionStorage.getItem('oxygen.auth.email-handoff.v1')") is None
            assert not posts and not unexpected and not errors,(posts,unexpected,errors)
            c.close();print(f"PASS inline guest address {width}x{height} {'signup' if signup else 'login'} validation, cancel, handoff, edit, reload and no address network transfer",flush=True)
        b.close()
if __name__=="__main__":run()
