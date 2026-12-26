"""Real built guest click race with intentionally delayed router and synthetic provider."""
import asyncio, os
from urllib.parse import urlsplit
from playwright.async_api import async_playwright,expect
from backend.guest_static import GuestStatic
from tests.browser_auth_reset import FILES,ORIGIN,ROOT
from tests.browser_protected_auth import BRIDGE
APP=ORIGIN+"/oxygen-app/";LOGIN=ORIGIN+"/auth/firebase/login"

async def run():
    guest=GuestStatic(ROOT/"public-preview-dist");guest.enable_signup()
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for w,h in ((1363,936),(390,844)):
            c=await browser.new_context(viewport={"width":w,"height":h},is_mobile=w<500,has_touch=w<500,service_workers="block")
            held=asyncio.Event();release=asyncio.Event();hold=True;paths=[];denied=[];posts=[]
            async def route(r):
                u=urlsplit(r.request.url)
                if u.netloc!="oxygen.example":denied.append(u.netloc);return await r.abort()
                paths.append(u.path)
                if r.request.method!="GET":posts.append(u.path);return await r.abort()
                if u.path=="/oxygen-app/scripts/unified-guest-router.js" and hold:
                    held.set();await release.wait()
                if u.path.startswith("/oxygen-app/"):
                    k=u.path[len("/oxygen-app/"):] or "index.html"
                    if k in guest.assets:
                        m,d=guest.assets[k];return await r.fulfill(content_type=m,body=d)
                if u.path=="/auth/firebase/config":
                    return await r.fulfill(json={"enabled":True,"expectedOrigin":ORIGIN,"signupEnabled":True,"googleEnabled":True,"googleRedirectEnabled":True})
                if u.path=="/auth/firebase/bridge.mjs":return await r.fulfill(content_type="text/javascript",body=BRIDGE)
                if u.path=="/fixture-provider-return":return await r.fulfill(content_type="text/html",body="<h1>Local synthetic provider</h1>")
                if u.path=="/auth/firebase/art/google-g.png":return await r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art/google-g.png",content_type="image/png")
                if u.path in FILES:
                    m,d=FILES[u.path];return await r.fulfill(content_type=m,body=d)
                return await r.abort()
            await c.route("**/*",route);p=await c.new_page();p.set_default_timeout(20000)
            d=p.locator("#info.guest-auth-chooser")
            login=p.locator('#demo-account-actions a[href="/auth/firebase/login"]')
            signup=p.locator('#mobile-home-signup' if w<=420 else '#demo-account-actions a[href$="#signup"]')
            async def queued(link):
                await asyncio.wait_for(held.wait(),30)
                if w<=420 and link==signup and not await link.is_visible():
                    await p.locator("#open-sidebar").click()
                await expect(link).to_be_visible(timeout=10000)
                await link.click();await expect(p).to_have_url(APP)
                await expect(link).to_have_attribute("aria-busy","true")
                if w<=420 and link==signup:
                    await p.locator("#close-sidebar").click()
                assert not await d.is_visible()
            async def visible(title):
                await expect(d).to_be_visible(timeout=20000)
                await expect(d.locator("#dialog-title")).to_have_text(title)
                await expect(d.locator("#guest-auth-email")).to_be_visible()
                assert await d.locator('a[data-auth-method="google"]').count()==1
                assert await d.locator("input[type=password]").count()==0
            # First guest boot: latest deliberate choice wins, no native auth navigation.
            await p.goto(APP,wait_until="commit")
            await queued(signup);await queued(login)
            assert paths.count("/auth/firebase/login")==0
            hold=False;release.set();await visible("Log in to ChatTPG")
            assert paths.count("/fixture-provider-return")==0
            # Real browser navigation pattern on cancel, local provider only.
            await d.locator('a[data-auth-method="google"]').click()
            await expect(p).to_have_url(ORIGIN+"/fixture-provider-return",timeout=20000)
            await p.go_back(wait_until="domcontentloaded")
            await expect(p.get_by_role("button",name="Other sign-in methods")).to_be_visible(timeout=20000)
            # Returning from the genuine owned route (simulated SDK cancellation).
            # Queue a manual signup while the guest router is held, replacing
            # the existing programmatic login-return hint only after ready.
            hold=True;held=asyncio.Event();release=asyncio.Event()
            count=paths.count("/auth/firebase/login")
            await p.get_by_role("button",name="Other sign-in methods").click()
            await queued(signup)
            assert paths.count("/auth/firebase/login")==count
            hold=False;release.set();await visible("Create your ChatTPG account")
            assert paths.count("/fixture-provider-return")==1
            # Repeated login after cancellation via actual browser Back.
            await d.locator('a[data-auth-method="google"]').click()
            await expect(p).to_have_url(ORIGIN+"/fixture-provider-return",timeout=20000)
            await p.go_back(wait_until="domcontentloaded")
            await expect(p.get_by_role("button",name="Other sign-in methods")).to_be_visible(timeout=20000)
            hold=True;held=asyncio.Event();release=asyncio.Event()
            count=paths.count("/auth/firebase/login")
            await p.go_back(wait_until="commit")
            await queued(login)
            assert paths.count("/auth/firebase/login")==count
            hold=False;release.set();await visible("Log in to ChatTPG")
            assert paths.count("/fixture-provider-return")==2
            await p.keyboard.press("Escape");await expect(d).to_be_hidden();await expect(login).to_be_focused()
            # Explicit Escape while the controller is held must cancel the
            # current CTA AND a prior valid automatic-return UI hint.
            hold=True;held=asyncio.Event();release=asyncio.Event()
            canceled=await c.new_page()
            await canceled.add_init_script("sessionStorage.setItem('oxygen.auth.return-picker.v1',JSON.stringify({signup:true,issuedAt:Date.now()}))")
            await canceled.goto(APP,wait_until="commit");await asyncio.wait_for(held.wait(),30)
            early=canceled.locator('#demo-account-actions a[href="/auth/firebase/login"]')
            count=paths.count("/auth/firebase/login")
            await early.click();await expect(early).to_have_attribute("aria-busy","true")
            await canceled.keyboard.press("Escape")
            await expect(canceled.locator("#guest-auth-start-feedback")).to_have_text("Sign-in canceled.")
            await expect(early).not_to_have_attribute("aria-busy","true")
            release.set();hold=False
            await canceled.wait_for_load_state("domcontentloaded")
            await expect(canceled.locator("#info.guest-auth-chooser")).to_be_hidden()
            assert await canceled.evaluate("()=>sessionStorage.getItem('oxygen.auth.return-picker.v1')") is None
            assert paths.count("/auth/firebase/login")==count
            await early.click();await expect(canceled.locator("#info.guest-auth-chooser #guest-auth-email")).to_be_visible()
            await canceled.keyboard.press("Escape");await canceled.close()
            # Deliberately stalled controller: no automatic navigation; only
            # the separately announced second deliberate click uses native fallback.
            hold=True;held=asyncio.Event();release=asyncio.Event()
            stalled=await c.new_page();await stalled.clock.install()
            await stalled.goto(APP,wait_until="commit");await asyncio.wait_for(held.wait(),30)
            native=stalled.locator('#demo-account-actions a[href="/auth/firebase/login"]')
            count=paths.count("/auth/firebase/login")
            await native.click()
            await expect(native).to_have_attribute("aria-busy","true")
            await stalled.clock.fast_forward(12000)
            await expect(stalled.locator("#guest-auth-start-feedback[data-timeout]")).to_contain_text("secure sign-in page")
            assert paths.count("/auth/firebase/login")==count
            await expect(stalled).to_have_url(APP)
            await native.click();release.set();hold=False
            await expect(stalled).to_have_url(LOGIN,timeout=20000)
            await expect(stalled.locator("#auth-email")).to_be_visible()
            assert paths.count("/fixture-provider-return")==2
            await stalled.close()
            assert not denied and not posts,(denied,posts)
            await c.close()
            print(f"PASS {w}x{h}: delayed initial guest, provider Back and Other methods, latest early header choice, exact single modal, no provider auto launch",flush=True)
        await browser.close()

if __name__=="__main__":asyncio.run(run())
