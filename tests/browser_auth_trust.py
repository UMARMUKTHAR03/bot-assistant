"""Check actual guest and auth screens with synthetic local browser routes. No live provider calls."""
import json
import os
import subprocess
import tempfile
from pathlib import Path
from shutil import copytree
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from tests.browser_auth_reset import FILES, ORIGIN, ROOT, UI

VERIFICATION = "iFFlpB0a1oGagKmPK-S5Nhvbxm_atff78yzqtI_WcKU"
REPO = "https://github.com/UMARMUKTHAR03/bot-assistant"


def assert_readable(locator, min_px=13):
    """Focused DOM-level regression: solid color contrast, text geometry and size."""
    expect(locator).to_be_visible()
    locator.scroll_into_view_if_needed()
    metrics = locator.evaluate("""e=>{
      const canvas=document.createElement('canvas');canvas.width=canvas.height=1;
      const ctx=canvas.getContext('2d');
      const rgba=color=>{ctx.clearRect(0,0,1,1);ctx.fillStyle=color;ctx.fillRect(0,0,1,1);return Array.from(ctx.getImageData(0,0,1,1).data)};
      const lum=c=>c.slice(0,3).map(v=>{const n=v/255;return n<=.04045?n/12.92:((n+.055)/1.055)**2.4})
        .reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);
      let bg=[255,255,255,255],layer=e;
      while(layer){const color=rgba(getComputedStyle(layer).backgroundColor);
        if(color[3]===255){bg=color;break;}layer=layer.parentElement;}
      const style=getComputedStyle(e),fg=rgba(style.color),a=lum(fg),b=lum(bg),r=e.getBoundingClientRect();
      return {font:parseFloat(style.fontSize),contrast:(Math.max(a,b)+.05)/(Math.min(a,b)+.05),
              x:r.x,right:r.right,y:r.y,bottom:r.bottom,w:r.width,h:r.height,viewport:innerWidth,height:innerHeight};
    }""")
    assert metrics["font"]>=min_px, metrics
    assert metrics["contrast"]>=4.5, metrics
    assert metrics["x"]>=-1 and metrics["right"]<=metrics["viewport"]+1, metrics
    assert metrics["w"]>0 and metrics["h"]>0 and metrics["y"]<metrics["height"] and metrics["bottom"]>0, metrics
    return metrics


def run():
    with tempfile.TemporaryDirectory() as temp:
        clone = Path(temp)
        for name in ("guest/before-login", "guest/oxygen-private-preview/ui", "guest/public-preview", "scripts"):
            copytree(ROOT/name, clone/name)
        # Fixed fixture config, not application secrets or production deployment settings.
        node_env = {"PATH": os.environ["PATH"]}
        for key in ("SYSTEMROOT", "WINDIR"):
            if key in os.environ:
                node_env[key] = os.environ[key]
        subprocess.run(["node", clone/"scripts/build_unified_guest.mjs", clone], check=True,
                       env=node_env, capture_output=True)
        assets = clone/"public-preview-dist/oxygen-app"
        for doc in (assets.parent/"index.html", assets/"index.html"):
            markup = doc.read_text()
            assert markup.count('name="google-site-verification"') == 1
            assert markup.index('name="google-site-verification"') < markup.index("<body")
        with sync_playwright() as driver:
            browser = driver.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"),
                                             args=["--no-sandbox"])
            for width, height, theme in ((320,568,"light"),(390,844,"light"),(1280,850,"light"),(320,568,"dark"),(390,844,"dark"),(1280,850,"dark")):
                context = browser.new_context(viewport={"width":width, "height":height}, color_scheme=theme, service_workers="block")
                context.set_default_timeout(4000)
                context.set_default_navigation_timeout(30000)
                cfg = dict(enabled=True, expectedOrigin=ORIGIN, signupEnabled=True, googleEnabled=True,
                           qrEnabled=True, appleEnabled=False, phoneEnabled=False)
                external_requests = []
                def route(request):
                    url = urlsplit(request.request.url)
                    if url.netloc != "oxygen.example":
                        external_requests.append(url.netloc)
                        return request.abort()
                    if url.path == "/auth/firebase/config":
                        return request.fulfill(content_type="application/json", body=json.dumps(cfg))
                    if url.path == "/auth/qr/approve":
                        return request.fulfill(content_type="text/html", body=(UI/"qr-approve.html").read_bytes())
                    if url.path == "/auth/qr/approve.js":
                        return request.fulfill(content_type="text/javascript",body=(UI/"qr-approve.mjs").read_bytes())
                    if url.path == "/auth/qr/status":
                        return request.fulfill(content_type="application/json",body=json.dumps({"approval":"fixture-only","expiresIn":120,"name":"Synthetic Oxygen Account","accountHint":"s…@example.test"}))

                    if url.path.startswith("/oxygen-app/"):
                        name = url.path.removeprefix("/oxygen-app/") or "index.html"
                        static = (assets/name).resolve()
                        if static.is_relative_to(assets) and static.is_file():
                            return request.fulfill(path=static)
                    if url.path in FILES:
                        mime, data = FILES[url.path]
                        return request.fulfill(content_type=mime, body=data)
                    return request.abort()
                context.route("**/*", route)
                page = context.new_page()
                page.goto(ORIGIN+"/oxygen-app/")
                expect(page.locator('head meta[name="google-site-verification"]')).to_have_attribute("content", VERIFICATION)
                expect(page.locator("#landing-disclosure")).to_have_text("ChatTPG · Independent, not an OpenAI service.")
                expect(page.locator(".topbar .preview-badge")).to_have_count(0)
                expect(page).to_have_title("ChatTPG · Guest chat")
                expect(page.locator("#landing-disclosure a")).to_be_visible()
                expect(page.locator("#landing-disclosure a")).to_have_attribute("href", REPO)
                if theme=="dark": page.evaluate("document.documentElement.dataset.theme='dark'")
                assert_readable(page.locator("#landing-disclosure"))
                assert_readable(page.locator("#landing-disclosure a"))

                expect(page.locator('input[type="password"]')).to_have_count(0)
                page.goto(ORIGIN+"/auth/firebase/login")
                for signup in (False, True):
                    if signup:
                        page.goto(ORIGIN+"/auth/firebase/login#signup")
                        expect(page.locator("#auth-title")).to_have_text("Create your ChatTPG account")
                    expect(page.locator('meta[name="google-site-verification"]')).to_have_count(0)
                    expect(page.locator("#auth-project")).to_be_visible()
                    expect(page.locator("#auth-project")).to_contain_text("not an OpenAI service")
                    expect(page.locator("#auth-project a")).to_have_attribute("href", REPO)
                    expect(page.locator("#auth-password")).to_be_hidden()
                    for btn in ("google","qr"):expect(page.locator("#"+btn+"-login")).to_be_visible()
                    page.locator("#auth-email").fill("fixture@example.test")
                    page.get_by_role("button",name="Continue with email",exact=True).click()
                    expect(page.locator("#auth-password")).to_have_accessible_name("ChatTPG password")
                    expect(page.locator("#auth-password")).to_have_attribute("aria-describedby", "auth-password-help")
                    expect(page.locator("#auth-password-help")).to_be_visible()
                    expect(page.locator("#auth-password-help")).to_contain_text("Never enter your Google, Apple or ChatGPT password")
                    assert_readable(page.locator("#auth-project"))
                    assert_readable(page.locator("#auth-project a"))
                    assert_readable(page.locator("#auth-email-mode"))
                    assert_readable(page.locator('label[for="auth-password"]'))
                    assert_readable(page.locator("#auth-password-help"),14)
                    assert page.locator("#auth-password-help").evaluate("(e)=>Boolean(e.compareDocumentPosition(document.querySelector('#auth-password'))&Node.DOCUMENT_POSITION_FOLLOWING)")
                    assert page.locator("#auth-password-toggle").bounding_box()["height"]>=44

                    page.get_by_role("button",name="Other sign-in methods").click()
                    for btn in ("google", "qr"):
                        expect(page.locator("#"+btn+"-login")).to_be_visible()
                    for btn in ("apple", "phone"):
                        expect(page.locator("#"+btn+"-login")).to_be_hidden()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                # Disabled options remain available in configurations that explicitly enable them.
                cfg.update(appleEnabled=True, phoneEnabled=True)
                page.goto(ORIGIN+"/oxygen-app/")
                page.goto(ORIGIN+"/auth/firebase/login")
                expect(page.locator("#apple-login")).to_be_visible()
                expect(page.locator("#phone-login")).to_be_visible()
                expect(page.locator("#auth-provider-availability")).to_be_hidden()
                page.goto(ORIGIN+"/oxygen-app/")  # QR phone approval uses a distinct document
                page.goto(ORIGIN+"/auth/firebase/login#qr-phone")
                expect(page.locator("#qr-phone-instructions")).to_be_visible()
                for btn in ("apple", "phone", "qr"):
                    expect(page.locator("#"+btn+"-login")).to_be_hidden()
                page.goto(ORIGIN+"/oxygen-app/")
                page.goto(ORIGIN+"/auth/firebase/login")
                expect(page.locator("#reset-password")).to_be_visible()
                assert_readable(page.locator("#reset-password"))
                page.get_by_label("Email address").fill("synthetic@example.test")
                page.locator("#reset-password").click()
                expect(page.locator("#status")).to_contain_text("If an eligible account exists")
                assert_readable(page.locator("#status"))
                assert page.evaluate("window.providerCalls")==1
                page.goto(ORIGIN+"/auth/qr/approve#"+"a"*32)
                expect(page.locator('meta[name="google-site-verification"]')).to_have_count(0)
                expect(page.locator("#auth-project")).to_be_visible()
                expect(page.locator("#auth-project a")).to_have_attribute("href", REPO)
                expect(page.locator("#qr-account")).to_have_text("Synthetic Oxygen Account")
                assert_readable(page.locator("#auth-project"))
                assert_readable(page.locator("#qr-account"))
                assert_readable(page.locator("#qr-consent-label"))
                expect(page.locator("#qr-approve")).to_be_disabled()
                print(f"PASS {width}x{height} {theme}: identity, credential/QR/reset readability and consent",flush=True)
                assert external_requests == [], "No external request should be made in this offline identity fixture"
                context.close()
            browser.close()


if __name__ == "__main__":
    run()
    print("PASS: built guest, login, signup and QR identity + provider-gate fixtures at 320px/390px/1280px light/dark; no external requests")
