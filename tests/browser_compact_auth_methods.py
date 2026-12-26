"""Actual built guest chooser, no external service/credentials."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from backend.guest_static import GuestStatic
ROOT=Path(__file__).resolve().parents[1]
HOST="https://oxygen.test"
APP=HOST+"/oxygen-app/"
def run():
    guest=GuestStatic(ROOT/"public-preview-dist")
    guest.enable_signup()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width,height in [(1363,936),(500,850),(390,844),(320,568)]:
            ctx=b.new_context(viewport={"width":width,"height":height},is_mobile=width<500,has_touch=width<500,service_workers="block")
            nav=[]; errors=[]; unexpected=[]
            cfg={"enabled":True,"expectedOrigin":HOST,"signupEnabled":True,"googleEnabled":True,"qrEnabled":True}
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc=="oxygen.test" and r.request.method=="GET":
                    if u.path=="/auth/firebase/config": return r.fulfill(json=cfg)
                    if u.path=="/auth/firebase/art/google-g.png":
                        return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art/google-g.png",content_type="image/png")
                    if u.path=="/auth/firebase/login" and r.request.is_navigation_request():
                        nav.append(u.path);return r.fulfill(content_type="text/html",body="<h1>Secure route fixture</h1>")
                    key=u.path.removeprefix("/oxygen-app/") or "index.html"
                    if u.path.startswith("/oxygen-app/") and key in guest.assets:
                        mime,body=guest.assets[key];return r.fulfill(content_type=mime,body=body)
                unexpected.append(r.request.url);r.abort()
            ctx.route("**/*",route)
            p=ctx.new_page();p.set_default_timeout(30000);p.set_default_navigation_timeout(60000)
            p.on("pageerror",lambda e: errors.append(str(e)))
            p.goto(APP,wait_until="domcontentloaded")
            def no_personalization():
                visible=p.locator("body").inner_text().lower()
                assert "response style" not in visible and "tailored to you" not in visible
            no_personalization()
            opener=p.locator("#rail-open" if width>1024 else "#open-sidebar")
            if opener.is_visible() and not p.locator("#close-sidebar").is_visible():
                opener.click();expect(p.locator("#sidebar .brand")).to_be_visible()
                no_personalization()
                p.locator("#close-sidebar").click()
            trigger=p.locator("#demo-account-actions a:visible").first
            expect(p).to_have_title("ChatTPG · Guest chat")
            trigger.click();expect(p).to_have_title("Log in to ChatTPG");d=p.locator("#info.guest-auth-chooser");expect(d).to_be_visible()
            no_personalization()
            expect(d.locator("#dialog-description")).to_have_count(1)
            expect(d.locator("#dialog-description")).to_have_css("border-radius","10px")
            expect(d.locator('[data-auth-method="google"]')).to_have_css("border-radius","12px")
            expect(d.locator('form[data-auth-method="email"] button')).to_have_css("border-radius","12px")
            expect(d).to_contain_text("ChatTPG is independent")
            expect(d.locator('a[data-auth-method="google"]')).to_be_visible()
            expect(d.locator('button[data-auth-method="qr"]')).to_be_enabled()
            expect(d.locator('form[data-auth-method="email"]')).to_be_visible()
            assert d.locator("[data-auth-method]").evaluate_all("xs=>xs.map(x=>x.dataset.authMethod)")==["google","apple","phone","qr","email"]
            assert not nav and p.url==APP and d.locator("input[type=email]").count()==1 and d.locator("input:not([type=email]),textarea").count()==0
            assert d.bounding_box()["width"]<=width and d.bounding_box()["height"]<=height
            expect(d.locator('a[data-auth-method="google"] img')).to_have_attribute("src","/auth/firebase/art/google-g.png")
            expect(d.locator('a[data-auth-method="google"]')).to_have_accessible_name("Continue with Google")
            expect(d.locator('form[data-auth-method="email"] input[type=email]')).to_be_visible()
            expect(d.locator('button[data-auth-method="qr"] svg')).to_be_visible()
            expect(d.locator('[role="status"]')).to_be_empty()
            expect(d.locator(".dialog-close button")).to_be_focused()
            if os.getenv("OXYGEN_VISUAL_CAPTURE"):
                p.screenshot(path=str(Path(os.environ["OXYGEN_VISUAL_CAPTURE"])/f"account-modal-{width}.png"))
            p.keyboard.press("Tab")
            expect(d.locator('a[data-auth-method="google"]')).to_be_focused()
            p.keyboard.press("Shift+Tab")
            expect(d.locator(".dialog-close button")).to_be_focused()

            for row in d.locator('[data-auth-method]').all():
                box=row.bounding_box()
                assert box["height"]>=44 and box["x"]>=0 and box["x"]+box["width"]<=width,box
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            for method in ("apple","phone"):
                item=d.locator('button[data-auth-method="'+method+'"]')
                expect(item).to_be_enabled()
                item.focus();item.press("Enter")
                expect(d.locator('[role="status"]')).to_contain_text("Apple sign-in" if method=="apple" else "Phone verification code sign-in")
                expect(d.locator('[role="status"]')).to_contain_text("Service unavailable")
                assert not nav
            d.get_by_role("button",name="Back",exact=True).click()
            expect(d).to_be_hidden();expect(p).to_have_title("ChatTPG · Guest chat")
            if width<=420:
                p.locator("#open-sidebar").click()
                expect(p.locator("#mobile-home-signup")).to_be_visible()
                p.locator("#mobile-home-signup").click()
            else:
                p.locator("#demo-account-actions a[href$='#signup']").click()
            expect(p).to_have_title("Create your ChatTPG account")
            expect(d.locator('form[data-auth-method="email"] input')).to_be_visible()
            p.keyboard.press("Escape")
            expect(d).to_be_hidden()
            expect(p.locator("#mobile-home-signup" if width<=420 else "#demo-account-actions a[href$='#signup']")).to_be_focused()
            if width<=420:
                p.locator("#close-sidebar").click()
            trigger.click()
            method=d.locator('form[data-auth-method="email"]');expect(method).to_be_visible()
            method.locator("input").fill("test@example.test");method.get_by_role("button",name="Continue with email").click();expect(p.get_by_role("heading",name="Secure route fixture")).to_be_visible()
            assert len(nav)==1
            marker=p.evaluate("JSON.parse(sessionStorage.getItem('oxygen.auth.method.v1'))")
            assert marker["method"]=="email" and not marker["signup"]
            assert "test@example.test" not in p.url
            if width==390:
                # Config is not an authority for a different host. Fail closed
                # before navigation and never show an active provider logo.
                cfg["expectedOrigin"]="https://incorrect.invalid"
                p.goto(APP);trigger.click()
                expect(d.locator('[role="status"]')).to_have_text("Sign-in is currently unavailable.")
                expect(d.locator('a[data-auth-method]')).to_have_count(0)
                expect(d.locator('[data-auth-method="google"] img')).to_have_count(0)
                expect(d.locator('[data-auth-method="email"]')).to_have_attribute("aria-disabled","true")
                assert len(nav)==1
                # Optional providers only become real-route choices when the
                # real server configuration advertises them.
                cfg.update(expectedOrigin=HOST,appleEnabled=True,phoneEnabled=True)
                p.goto(APP);trigger.click()
                expect(d.locator('a[data-auth-method="apple"]')).to_have_attribute("href","/auth/firebase/login")
                expect(d.locator('a[data-auth-method="phone"]')).to_have_attribute("href","/auth/firebase/login")
                assert len(nav)==1
            assert not errors,errors
            assert not unexpected,unexpected
            ctx.close()
            print(f"PASS compact method chooser {width}x{height}",flush=True)
        b.close()
if __name__=="__main__":run()
