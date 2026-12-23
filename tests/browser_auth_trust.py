"""Check actual guest and auth screens with synthetic local browser routes. No live provider calls."""
import json
import os
import subprocess
import tempfile
from pathlib import Path
from shutil import copytree
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from browser_auth_reset import FILES, ORIGIN, ROOT, UI

VERIFICATION = "iFFlpB0a1oGagKmPK-S5Nhvbxm_atff78yzqtI_WcKU"
REPO = "https://github.com/UMARMUKTHAR03/bot-assistant"


def run():
    with tempfile.TemporaryDirectory() as temp:
        clone = Path(temp)
        for name in ("before-login", "oxygen-private-preview/ui", "public-preview", "scripts"):
            copytree(ROOT/name, clone/name)
        # Fixed fixture config, not application secrets or production deployment settings.
        subprocess.run(["node", clone/"scripts/build_unified_guest.mjs", clone], check=True,
                       env={"PATH": os.environ["PATH"]}, capture_output=True)
        assets = clone/"public-preview-dist/oxygen-app"
        for doc in (assets.parent/"index.html", assets/"index.html"):
            markup = doc.read_text()
            assert markup.count('name="google-site-verification"') == 1
            assert markup.index('name="google-site-verification"') < markup.index("<body")
        with sync_playwright() as driver:
            browser = driver.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"),
                                             args=["--no-sandbox"])
            for width in (390, 1280):
                context = browser.new_context(viewport={"width":width, "height":850}, service_workers="block")
                context.set_default_timeout(4000)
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
                expect(page.locator("#landing-disclosure")).to_contain_text("Independent Oxygen demo by Umar Mukthar")
                expect(page.locator("#landing-disclosure a")).to_be_visible()
                expect(page.locator("#landing-disclosure a")).to_have_attribute("href", REPO)
                expect(page.locator('input[type="password"]')).to_have_count(0)
                page.locator('a[href="/auth/firebase/login"]:visible').first.click()
                for signup in (False, True):
                    if signup:
                        page.goto(ORIGIN+"/auth/firebase/login#signup")
                        page.reload()  # hash-only same-page navigation doesn't start a new auth screen
                    expect(page.locator('meta[name="google-site-verification"]')).to_have_count(0)
                    expect(page.locator("#auth-project")).to_be_visible()
                    expect(page.locator("#auth-project")).to_contain_text("not an OpenAI service")
                    expect(page.locator("#auth-project a")).to_have_attribute("href", REPO)
                    expect(page.locator("#auth-password")).to_have_accessible_name("Oxygen password")
                    expect(page.locator("#auth-password")).to_have_attribute("aria-describedby", "auth-password-help")
                    expect(page.locator("#auth-password-help")).to_be_visible()
                    expect(page.locator("#auth-password-help")).to_contain_text("Never enter your Google, Apple or ChatGPT password")
                    for btn in ("google", "qr"):
                        expect(page.locator("#"+btn+"-login")).to_be_visible()
                    for btn in ("apple", "phone"):
                        expect(page.locator("#"+btn+"-login")).to_be_hidden()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                # Disabled options remain available in configurations that explicitly enable them.
                cfg.update(appleEnabled=True, phoneEnabled=True)
                page.goto(ORIGIN+"/auth/firebase/login")
                page.reload()
                expect(page.locator("#apple-login")).to_be_visible()
                expect(page.locator("#phone-login")).to_be_visible()
                page.goto(ORIGIN+"/auth/firebase/login#qr-phone")
                page.reload()
                for btn in ("apple", "phone", "qr"):
                    expect(page.locator("#"+btn+"-login")).to_be_hidden()
                page.goto(ORIGIN+"/auth/qr/approve")
                expect(page.locator('meta[name="google-site-verification"]')).to_have_count(0)
                expect(page.locator("#auth-project")).to_be_visible()
                expect(page.locator("#auth-project a")).to_have_attribute("href", REPO)
                assert external_requests == [], "No external request should be made in this offline identity fixture"
                context.close()
            browser.close()


if __name__ == "__main__":
    run()
    print("PASS: built guest, login, signup and QR identity + provider-gate fixtures at 390px/1280px; no external requests")
