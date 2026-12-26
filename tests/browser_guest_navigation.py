"""Offline navigation with the actual built GuestStatic bytes; auth is a sentinel page."""
from pathlib import Path
import mimetypes
import os
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.guest_static import GuestStatic

HOST = "https://oxygen.test"
APP = HOST + "/oxygen-app/"
LOGIN = HOST + "/auth/firebase/login"
FLAGS = {"OXYGEN_GUEST_SEARCH": "tavily-basic", "OXYGEN_GUEST_RESEARCH": "brief",
         "OXYGEN_GUEST_RESEARCH_SYNTHESIS": "groq-snippets", "OXYGEN_GUEST_IMAGES": "cloudflare-free",
         "OXYGEN_PUBLIC_GUEST_FILES": "bounded"}


def fixture(guest, browser, touch, enabled):
    context = browser.new_context(viewport={"width": 390 if touch else 1366, "height": 844 if touch else 850},
                                  is_mobile=touch, has_touch=touch, reduced_motion="reduce", service_workers="block")
    unexpected, auth, errors = [], [], []

    def respond(route):
        req = route.request
        url = urlsplit(req.url)
        if url.netloc == "oxygen.test" and req.method == "GET":
            if url.path == "/auth/firebase/config" and not url.query:
                return route.fulfill(json={"enabled":True,"expectedOrigin":HOST,"signupEnabled":True,"googleEnabled":True,"qrEnabled":True})
            if url.path == "/auth/firebase/art/google-g.png" and not url.query:
                return route.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art/google-g.png",content_type="image/png")
            if url.path == "/auth/firebase/login" and not url.query and req.is_navigation_request():
                auth.append(url.path)
                return route.fulfill(content_type="text/html", body="<h1>Local login route fixture</h1>")
            if url.path.startswith("/oxygen-app/") and not url.query:
                key = url.path.removeprefix("/oxygen-app/") or "index.html"
                if key in guest.assets:
                    mime, payload = guest.assets[key]
                    return route.fulfill(content_type=mime, body=payload)
        unexpected.append((req.method, req.url))
        route.abort()

    context.route("**/*", respond)
    p = context.new_page()
    p.set_default_timeout(15000)
    p.set_default_navigation_timeout(60000)
    p.on("pageerror", lambda exc: errors.append(str(exc)))

    def gate(link, signup=False):
        target = LOGIN + ("#signup" if signup else "")
        expect(link).to_have_js_property("href", target)
        count = len(auth)
        expect(link).to_be_visible()
        link.focus()
        link.press("Enter")
        expect(p).to_have_url(target)
        assert len(auth) == count + 1
        expect(p.get_by_role("heading", name="Local login route fixture")).to_be_visible()

    def nav(panel):
        anchor = p.locator(f'#sidebar a[data-panel="{panel}"].nav-item')
        if not anchor.is_visible() or p.locator("#sidebar").evaluate("el=>el.inert"):
            p.locator("#open-sidebar" if touch else "#rail-open").click()
        # Both login-ready and signup-ready production variants use the same
        # compact sidebar, not the standalone preview style.
        expect(anchor).to_have_css("font-size", "15px" if touch else "14px")
        assert anchor.bounding_box()["height"] >= (44 if touch else 36)
        expect(p.locator("#sidebar .sidebar-account h2")).to_have_text("Keep your conversations")
        expect(p.locator("#sidebar .sidebar-account h2")).to_be_visible()
        anchor.click()
        expect(p.locator("#panel-title")).to_be_focused()
        expect(anchor).to_have_attribute("aria-current", "page")
        if touch:
            expect(p.locator("#sidebar")).to_have_js_property("inert", True)

    p.goto(APP)
    expect(p.locator("#demo-auth,#demo-email-form,[data-demo-method]")).to_have_count(0)
    assert "scripts/demo-auth.js" not in guest.assets and "scripts/chooser-preview.js" not in guest.assets
    assert "scripts/unified-guest-router.js" in guest.assets
    nav("plans")
    expect(p.locator("#panel")).to_contain_text("does not sell subscriptions or take payments")
    expect(p.locator("#panel")).not_to_contain_text("sign-in and tools are off")
    expect(p.locator('#panel input, #panel form')).to_have_count(0)
    gate(p.locator("#panel").get_by_role("link", name="Log in", exact=True))
    p.go_back()
    nav("help")
    previous=p.url
    skip=p.locator("#skip-preview");skip.focus();skip.press("Enter")
    expect(p.locator("#panel-title")).to_be_focused();assert p.url==previous
    expect(p.locator("#guest-help-results").get_by_role("link",name="Privacy")).to_have_attribute("href","#?panel=privacy")
    expect(p.locator(".guest-help-filter").get_by_role("button",name="Clear search")).to_be_disabled()
    p.goto(APP+"#?panel=nonexistent");expect(p).to_have_url(APP+"#home")
    expect(p.locator("#prompt")).to_be_visible()
    nav("help")
    inp = p.locator("#guest-help-search")
    inp.fill("unmatched-query")
    expect(p.locator("#panel [role=status]")).to_contain_text("No matching")
    inp.press("Escape")
    expect(inp).to_be_focused()
    expect(inp).to_have_value("")
    inp.fill("Web search")
    expect(p.locator("#guest-help-results section:visible")).to_have_count(1)
    expect(p.locator("#guest-help-results section:visible")).to_contain_text("Tavily" if enabled else "is off")
    assert not auth[1:] and not unexpected
    nav("settings")
    expect(p.locator("#guest-theme")).to_be_visible()
    expect(p.locator(".guest-settings-header #panel-title")).to_have_text("Settings")
    expect(p.locator(".guest-settings-header").get_by_role("link",name="Back to chat")).to_be_visible()
    panel=p.locator("#panel").bounding_box();heading=p.locator("#panel-title").bounding_box()
    assert heading["y"]-panel["y"]<60,(panel,heading)
    expect(p.locator('section[aria-labelledby="guest-settings-general"] #guest-theme')).to_be_visible()
    expect(p.locator('section[aria-labelledby="guest-settings-general"] #guest-interface-language')).to_be_visible()
    assert p.locator("#guest-theme").bounding_box()["height"]>=44
    assert p.locator("#guest-interface-language").bounding_box()["height"]>=44
    expect(p.locator("#guest-settings-data")).to_be_visible()
    expect(p.locator("#guest-settings-more-toggle")).to_have_count(0)
    expect(p.locator("#guest-language")).to_have_count(0)
    p.locator(".guest-settings-header").get_by_role("link",name="Back to chat").press("Enter")
    expect(p.locator("#prompt")).to_be_focused()
    nav("settings")
    expect(p.locator("#guest-theme")).to_have_value("light")
    p.emulate_media(color_scheme="dark")
    expect(p.locator("html")).to_have_attribute("data-theme", "light")
    assert p.locator("html").evaluate("e=>getComputedStyle(e).getPropertyValue('--bg').trim()")=="#fff"
    p.locator("#guest-theme").select_option("system")
    expect(p.locator("html")).to_have_attribute("data-theme","system")
    assert p.locator("html").evaluate("e=>getComputedStyle(e).colorScheme")=="light"
    p.emulate_media(color_scheme="light")
    assert p.locator("html").evaluate("e=>getComputedStyle(e).colorScheme")=="light"
    p.emulate_media(color_scheme="dark")
    assert p.locator("html").evaluate("e=>getComputedStyle(e).colorScheme")=="light"
    p.reload()
    expect(p.locator("#guest-theme")).to_have_value("system")
    expect(p.locator("html")).to_have_attribute("data-theme","system")
    assert p.locator("html").evaluate("e=>getComputedStyle(e).getPropertyValue('--bg').trim()")=="#fff"
    p.locator("#guest-theme").select_option("black")
    expect(p.locator("html")).to_have_attribute("data-theme","black")
    p.locator("#guest-theme").select_option("dark")
    p.locator("#guest-interface-language").select_option("ta")
    expect(p.locator("html")).to_have_attribute("lang", "ta")
    expect(p.locator("#guest-interface-language")).to_be_focused()
    p.reload()
    expect(p.locator("html")).to_have_attribute("data-theme", "dark")
    expect(p.locator("html")).to_have_attribute("lang", "ta")
    expect(p.locator("#guest-interface-reset")).to_be_visible()
    p.locator("#guest-interface-reset").click()
    expect(p.locator("html")).to_have_attribute("lang", "en")
    p.locator("#guest-settings-privacy").press("Enter")
    expect(p.locator("#panel-title")).to_be_focused()
    expect(p.locator("#panel")).to_contain_text("not verified full pages" if enabled else "Research briefs are off")
    expect(p.locator("#panel")).to_contain_text("speech and a pause")
    privacy_text=p.locator("#panel").inner_text()
    p.locator("#panel").get_by_role("link",name="Data use").click()
    expect(p.locator("#panel-title")).to_have_text("How ChatTPG uses guest data")
    assert p.locator("#panel").inner_text()!=privacy_text
    expect(p.locator("#panel")).to_contain_text("speech and a pause")
    p.go_back();p.go_back()
    expect(p.locator("#guest-settings-privacy")).to_be_focused()
    gate(p.locator("#panel").get_by_role("link", name="Log in", exact=True))
    p.goto(APP)
    nav("plugins")
    expect(p.locator("#panel")).to_contain_text("supported tools")
    p.get_by_role("link", name="Reference directory archive", exact=True).click()
    expect(p.locator(".plugin-reference-overview")).to_be_visible()
    expect(p.locator("#reference-results .reference-entry-connect")).to_have_count(0)
    expect(p.locator("#reference-results a[href*='/auth/']")).to_have_count(0)
    auth_count = len(auth)
    drive_id="plugin_connector_1p_ab21a553bfbc81919ea8fd1858e3ffa7"
    p.locator(f'a.directory-card[data-tool="{drive_id}"][data-slot="featured:{drive_id}"]').click()
    expect(p.locator("#panel-title")).to_be_focused()
    expect(p.locator("#panel")).to_contain_text("Independent directory listing")
    expect(p.locator("#plugin-detail-login")).to_have_attribute("href","/auth/firebase/login")
    assert len(auth) == auth_count
    key="oxygen:connector-intent:v1"
    def intent(expected):
        value=p.evaluate("(k)=>JSON.parse(sessionStorage.getItem(k))",key)
        if expected is None:assert value is None
        else:
            assert set(value)=={"provider","expiresAt"} and value["provider"]==expected
            import time
            assert 0 < value["expiresAt"]-int(time.time()*1000) <= 600000
    intent(None) # Merely viewing the detail does not authorize anything.
    gate(p.locator("#plugin-detail-login"))
    intent("google-drive")
    p.goto(APP + "#?panel=plugins&category=connectors")
    intent(None) # Back to guest cancels the previous handoff.
    p.locator('button.directory-card[data-tool="gmail"]').click()
    expect(p.locator("#info")).to_be_visible()
    intent(None)
    new = p.locator("#dialog-actions a").last
    if enabled:
        gate(new, signup=True)
    else:
        expect(new).to_be_hidden()
        gate(p.locator("#dialog-actions a").first)
    intent("gmail")
    p.goto(APP + "#login?view=plugins&return=https%3A%2F%2Funtrusted.invalid")
    expect(p).to_have_url(LOGIN)
    intent(None) # arbitrary return URL did not create an intent
    p.goto(APP + "#signup")
    expect(p).to_have_url(LOGIN + ("#signup" if enabled else ""))
    p.goto(APP)
    choice = p.locator("#demo-account-actions a").last
    if enabled:
        expect(choice).to_have_js_property("href", LOGIN+"#signup")
    else:
        expect(choice).to_be_hidden()
    p.locator("#voice").click()
    voice=p.locator("#guest-voice")
    expect(voice).to_be_visible();expect(voice).to_contain_text("Tap to talk")
    expect(voice.locator('a[href*="login"]')).to_have_count(0)
    p.keyboard.press("Escape")
    expect(p.locator("#voice")).to_be_focused()
    p.goto(APP)
    if touch:
        p.locator("#open-sidebar").click()
        expect(p.locator("#iphone-sidebar-search")).to_be_hidden()
        p.locator("#close-sidebar").click()
    # Main account CTAs first show a compact credential-free same-page chooser.
    # Its explicit final links retain the original fixed auth destinations.
    for side in (False, True):
        for signup in ([False, True] if enabled else [False]):
            p.goto(APP)
            if side and (not p.locator("#demo-sidebar-account a.pill:visible").count() or p.locator("#sidebar").evaluate("el=>el.inert")):
                p.locator("#open-sidebar" if touch else "#rail-open").click()
            triggers = p.locator("#demo-sidebar-account a.pill:visible" if side else "#demo-account-actions a:visible")
            if signup:
                trigger=triggers.and_(p.locator("a[href$='#signup']"))
                if not trigger.count():
                    assert side or touch, "Desktop header must expose signup on a signup-enabled deployment"
                    continue # Narrow mobile (<=420px) moves signup into the drawer account card.
            else:trigger=triggers.first
            count = len(auth)
            expect(trigger).to_have_attribute("aria-haspopup", "dialog")
            trigger.focus(); trigger.press("Enter")
            dialog = p.locator("#info.guest-auth-chooser")
            expect(dialog).to_be_visible()
            expect(dialog).to_contain_text("ChatTPG is independent, not an OpenAI service.")
            expect(p).to_have_url(APP)
            expect(dialog.locator("input[type=email]")).to_be_visible()
            assert len(auth)==count and dialog.locator("input[type=email]").count()==1 and dialog.locator("input:not([type=email]),textarea").count()==0
            assert dialog.bounding_box()["width"]<=444 and dialog.bounding_box()["x"]>=0
            links=dialog.locator("#dialog-actions a:visible")
            expect(links).to_have_count(1) # Google route; QR and address-only email are on-page actions
            p.keyboard.press("Escape")
            expect(dialog).to_be_hidden(); expect(trigger).to_be_focused()
            trigger.click(); expect(dialog).to_be_visible()
            p.locator("#info .dialog-close button").click()
            expect(dialog).to_be_hidden(); expect(trigger).to_be_focused()
            trigger.click(); expect(dialog).to_be_visible()
            expect(dialog).to_be_visible(); expect(p).to_have_url(APP)
            expect(dialog.locator('[data-auth-method="google"]')).to_have_attribute("href", "/auth/firebase/login"+("#signup" if signup else ""))
            expect(dialog.locator('[data-auth-method="qr"]')).to_be_visible()
            dialog.locator('[data-auth-method="apple"]').click(force=True)
            expect(dialog.locator('[role="status"]')).to_contain_text("Service unavailable")
            dialog.locator('[data-auth-method="phone"]').click(force=True)
            expect(dialog.locator('[role="status"]')).to_contain_text("Service unavailable")
            expect(p).to_have_url(APP); assert len(auth)==count
            assert dialog.locator("input[type=email]").count()==1 and dialog.locator("input:not([type=email]),textarea").count()==0
            dialog.get_by_role("button", name="Back", exact=True).click()
            expect(dialog).to_be_hidden();expect(trigger).to_be_focused()
            trigger.click();expect(dialog).to_be_visible()
            method=dialog.locator('form[data-auth-method="email"]')
            method.locator("input").fill("test@example.test");method.get_by_role("button",name="Continue with email").click()
            expect(p).to_have_url(LOGIN+("#signup" if signup else ""))
            expect(p.get_by_role("heading",name="Local login route fixture")).to_be_visible()
            marker=p.evaluate("JSON.parse(sessionStorage.getItem('oxygen.auth.method.v1'))")
            assert marker["method"]=="email" and marker["signup"]==signup
            assert len(auth)==count+1
            intent(None)
    assert not unexpected, unexpected
    assert not errors, errors
    context.close()


def standalone(browser, dist):
    # Keep the intentionally static, no-account preview usable independently
    # of the unified service. All URLs below are intercepted locally.
    ctx = browser.new_context(service_workers="block")
    bad = []
    def respond(route):
        u = urlsplit(route.request.url)
        leaf = u.path.removeprefix("/oxygen-app/") or "index.html"
        file = (dist/leaf).resolve()
        if u.netloc == "oxygen.test" and u.path.startswith("/oxygen-app/") and file.is_relative_to(dist) and file.is_file():
            return route.fulfill(path=str(file), content_type=mimetypes.guess_type(file)[0] or "application/octet-stream")
        bad.append(route.request.url)
        route.abort()
    ctx.route("**/*", respond)
    p = ctx.new_page()
    p.goto(APP)
    expect(p.locator("#voice")).to_be_disabled()
    expect(p.locator("#guest-voice-note")).to_contain_text("Voice calls are unavailable here")
    p.goto(APP+"#?panel=settings")
    link = p.locator("#panel").get_by_role("link", name="Log in", exact=True)
    expect(link).to_have_attribute("href", "#login")
    link.click()
    expect(p.locator("#demo-auth")).to_be_visible()
    expect(p).to_have_url(APP+"#login")
    assert not bad, bad
    ctx.close()
    print("PASS standalone design preview: local demo login, no unified auth navigation")


def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for enabled in (False, True):
            with TemporaryDirectory() as tmp:
                work = Path(tmp)
                for folder in ("guest/public-preview", "guest/before-login", "guest/oxygen-private-preview/ui", "scripts"):
                    shutil.copytree(ROOT/folder, work/folder)
                env = {k: v for k, v in os.environ.items() if k not in FLAGS}
                if not enabled:
                    subprocess.run(["node", str(work/"guest/public-preview/build.mjs")], check=True,
                                   env={k: v for k,v in env.items() if not k.startswith("OXYGEN_PUBLIC_")})
                    separate = work/"standalone-dist"
                    (work/"public-preview-dist").rename(separate)
                    standalone(browser, separate/"oxygen-app")
                subprocess.run(["node", str(work/"scripts/build_unified_guest.mjs"), str(work)],
                               check=True, env={**env, **(FLAGS if enabled else {})})
                guest = GuestStatic(work/"public-preview-dist")
                if enabled:
                    guest.enable_signup()
                for touch in (False, True):
                    fixture(guest, browser, touch, enabled)
                    print(f"PASS navigation: {'phone' if touch else 'desktop'}; optional features/signup {'on' if enabled else 'off'}")
        browser.close()


if __name__ == "__main__":
    run()
