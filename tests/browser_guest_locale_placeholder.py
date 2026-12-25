"""Live-reproduced locale switch: remeasure the home draft after revealing it."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from tests.browser_auth_reset import ROOT,ORIGIN
from backend.guest_static import GuestStatic
APP=ORIGIN+"/oxygen-app/"

def measure(p):
    return p.locator("#prompt").evaluate("""e=>{const r=document.querySelector('#composer').getBoundingClientRect();
      return {height:e.clientHeight,scrollHeight:e.scrollHeight,composerHeight:r.height,placeholder:e.placeholder,value:e.value};
    }""")

def run():
    guest=GuestStatic(ROOT/"public-preview-dist");guest.enable_signup()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width,height in [(320,568),(390,844)]:
            c=browser.new_context(viewport={"width":width,"height":height},is_mobile=True,has_touch=True,device_scale_factor=1,service_workers="block")
            unexpected=[];errors=[]
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc=="oxygen.example" and u.path.startswith("/oxygen-app/") and r.request.method=="GET":
                    key=u.path.removeprefix("/oxygen-app/") or "index.html"
                    if key in guest.assets:
                        mime,body=guest.assets[key];return r.fulfill(content_type=mime,body=body)
                unexpected.append((r.request.method,u.path));return r.abort()
            c.route("**/*",route)
            p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.goto(APP)
            expect(p.locator("#voice")).to_have_attribute("title","Start Voice")
            baseline=measure(p);assert baseline["composerHeight"]==52,baseline
            def set_locale(lang):
                p.goto(APP+"#?panel=settings")
                select=p.locator("#guest-interface-language");expect(select).to_be_visible()
                select.select_option(lang)
                expect(p.locator("html")).to_have_attribute("lang",lang)
                p.locator(".guest-settings-back").click();expect(p.locator("#prompt")).to_be_focused()
            def readable():
                m=measure(p)
                assert m["scrollHeight"]<=m["height"]+1,(width,m)
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                return m
            set_locale("ta")
            local=readable();assert local["value"]=="" and "ChatTPG" in local["placeholder"],local
            p.reload();expect(p.locator("html")).to_have_attribute("lang","ta");expect(p.locator("#voice")).to_have_attribute("title","Start Voice")
            reload=readable();assert reload["value"]=="" and reload["placeholder"]==local["placeholder"]
            set_locale("en")
            english=readable();assert english["composerHeight"]==baseline["composerHeight"] and english["placeholder"]==baseline["placeholder"]
            # Resize the visible composer; do not discard an unsent draft or
            # trigger any network work when switching a local preference.
            field=p.locator("#prompt");field.fill("Local unsent fixture")
            set_locale("ta");draft=readable();assert draft["value"]=="Local unsent fixture"
            field.fill("");readable()
            assert not errors and not unexpected,(errors,unexpected)
            c.close();print(f"PASS {width}x{height} in-place Tamil {local['height']}/{local['scrollHeight']}, refresh {reload['height']}/{reload['scrollHeight']}, English52, unsent draft intact; no sends",flush=True)
        browser.close()
if __name__=="__main__":run()
