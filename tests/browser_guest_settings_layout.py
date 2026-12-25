"""Guest-only Settings hierarchy, narrow view and real control accessibility."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from backend.guest_static import GuestStatic
from tests.browser_auth_reset import ROOT,ORIGIN
APP=ORIGIN+"/oxygen-app/"

def run():
    guest=GuestStatic(ROOT/"public-preview-dist")
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for w,h in [(1363,936),(500,744),(390,844),(320,568)]:
            c=b.new_context(viewport={"width":w,"height":h},has_touch=w<600,is_mobile=w<600,service_workers="block")
            denied=[]
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc=="oxygen.example" and u.path.startswith("/oxygen-app/") and r.request.method=="GET":
                    key=u.path[len("/oxygen-app/"):] or "index.html"
                    if key in guest.assets:
                        mime,body=guest.assets[key];return r.fulfill(content_type=mime,body=body)
                denied.append(u.path);return r.abort()
            c.route("**/*",route);p=c.new_page();p.goto(APP+"#?panel=settings")
            header=p.locator(".guest-settings-header")
            expect(header.get_by_role("heading",name="Settings")).to_be_visible()
            box=p.locator("#panel").bounding_box();title=header.locator("#panel-title").bounding_box()
            assert title["y"]-box["y"]<60,(box,title)
            back=header.get_by_role("link",name="Back to chat")
            expect(back).to_be_visible();assert back.bounding_box()["height"]>=44
            general=p.locator('section[aria-labelledby="guest-settings-general"]')
            mode=general.locator("#guest-theme");language=general.locator("#guest-interface-language")
            for control in (mode,language):
                expect(control).to_be_visible();bounds=control.bounding_box()
                assert bounds["height"]>=44 and bounds["x"]>=0 and bounds["x"]+bounds["width"]<=w+1,bounds
            assert mode.locator("option").evaluate_all("options=>options.map(o=>o.value)")==["system","light","dark","black"]
            expect(language.locator('option[value="ta"]')).to_be_attached()
            mode.select_option("black");expect(p.locator("html")).to_have_attribute("data-theme","black")
            feedback=mode.locator("..").locator("#guest-theme-feedback")
            expect(feedback).to_have_text("Appearance saved in this browser.")
            expect(feedback).to_have_attribute("role","status")
            assert feedback.bounding_box()["y"] < language.bounding_box()["y"],(feedback.bounding_box(),language.bounding_box())
            language.select_option("ta");expect(p.locator("html")).to_have_attribute("lang","ta")
            expect(language).to_be_focused()
            assert "ஆக்சிஜன்" not in p.locator("#panel").inner_text()
            p.reload()
            expect(mode).to_have_value("black");expect(language).to_have_value("ta")
            expect(p.locator("#landing-disclosure")).to_contain_text("தனித்த சேவை; OpenAI சேவை அல்ல.")
            expect(p.locator('.legal-links a[data-panel="data-use"]')).to_have_text("தரவுப் பயன்பாடு")
            assert p.locator("#landing-disclosure a").get_attribute("href").startswith("https://github.com/")
            if w<=500:
                for link in p.locator(".legal-links a").all():
                    assert link.bounding_box()["height"]>=44
            p.locator("#guest-interface-reset").press("Enter");expect(p.locator("html")).to_have_attribute("lang","en")
            expect(mode).to_have_value("black")
            expect(p.locator("#guest-settings-more-toggle")).to_have_count(0)
            expect(general.locator(".guest-settings-group")).to_be_visible()
            expect(p.locator('section[aria-labelledby="guest-settings-data"] .guest-settings-group')).to_be_visible()
            expect(p.locator("#guest-settings-data")).to_be_visible()
            expect(p.locator(".guest-settings-account").get_by_role("link",name="Log in")).to_have_attribute("href","/auth/firebase/login")
            if os.getenv("OXYGEN_VISUAL_CAPTURE"):
                p.locator("#stage").evaluate("e=>e.scrollTop=0")
                p.screenshot(path=str(Path(os.environ["OXYGEN_VISUAL_CAPTURE"])/f"settings-{w}.png"))
            p.locator("#guest-settings-privacy").press("Enter");expect(p.locator("#panel-title")).to_be_focused()
            p.go_back();expect(p.locator("#guest-settings-privacy")).to_be_focused()
            expect(p.locator("html")).to_have_attribute("data-theme","black")
            back.press("Enter");expect(p.locator("#prompt")).to_be_focused()
            assert not p.locator("#panel").evaluate("e=>e.classList.contains('guest-settings-page')")
            assert not denied,denied
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            c.close();print(f"PASS {w}x{h}: centered high Settings heading, grouped real controls, all data controls reachable, contextual Back, theme and locale retention",flush=True)
        b.close()
if __name__=="__main__":run()
