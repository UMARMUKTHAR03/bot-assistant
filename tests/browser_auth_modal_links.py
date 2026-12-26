"""Auth modal legal-link focus/title, login<->signup switching, and reset handoff regression tests."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from backend.guest_static import GuestStatic
from tests.browser_auth_reset import FILES, ORIGIN, ROOT

APP = ORIGIN + "/oxygen-app/"
LOGIN = ORIGIN + "/auth/firebase/login"
BRIDGE = """export function createOxygenFirebaseBridge() {
  return {
    login: async () => { throw Error("fixture login not called"); },
    signup: async () => { throw Error("fixture signup not called"); },
    resetPassword: async () => { throw Error("automatic reset must not run"); },
    cancelVerification: async () => {}
  };
}"""


def run():
    guest = GuestStatic(ROOT / "public-preview-dist")
    guest.enable_signup()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width, height in ((1440, 900), (390, 844), (320, 568)):
            touch = width < 500
            ctx = browser.new_context(
                viewport={"width": width, "height": height},
                is_mobile=touch,
                has_touch=touch,
                service_workers="block",
            )
            denied = []
            posts = []
            errors = []

            def route(r):
                u = urlsplit(r.request.url)
                if u.netloc != "oxygen.example":
                    denied.append(u.netloc + u.path)
                    return r.abort()
                if r.request.method != "GET":
                    posts.append(u.path)
                    return r.abort()
                if u.path.startswith("/oxygen-app/"):
                    key = u.path[len("/oxygen-app/"):] or "index.html"
                    if key in guest.assets:
                        mime, data = guest.assets[key]
                        return r.fulfill(content_type=mime, body=data, headers={"referrer-policy": "no-referrer"})
                if u.path == "/auth/firebase/config":
                    return r.fulfill(json={
                        "enabled": True,
                        "expectedOrigin": ORIGIN,
                        "signupEnabled": True,
                        "googleEnabled": True,
                        "qrEnabled": True,
                    })
                if u.path.startswith("/auth/firebase/art/"):
                    art_file = (ROOT / "guest/unified-auth-ui/provider-art" / u.path.removeprefix("/auth/firebase/art/")).resolve()
                    if art_file.is_relative_to((ROOT / "guest/unified-auth-ui/provider-art").resolve()) and art_file.is_file():
                        return r.fulfill(path=str(art_file), content_type="image/png")
                if u.path == "/auth/firebase/bridge.mjs":
                    return r.fulfill(content_type="text/javascript", body=BRIDGE)
                if u.path in FILES:
                    mime, data = FILES[u.path]
                    return r.fulfill(content_type=mime, body=data)
                denied.append(u.path)
                return r.abort()

            ctx.route("**/*", route)
            page = ctx.new_page()
            page.set_default_timeout(18000)
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.goto(APP)
            login_btn = page.locator("#demo-account-actions a[href='/auth/firebase/login']")
            dialog = page.locator("#info.guest-auth-chooser")

            # 1) Normal Escape / Back / X close still restores focus to Log in.
            for action in ("escape", "back", "close"):
                login_btn.click()
                expect(dialog).to_be_visible()
                if action == "escape":
                    page.keyboard.press("Escape")
                elif action == "back":
                    dialog.get_by_role("button", name="Back", exact=True).click()
                else:
                    dialog.locator(".dialog-close button").click()
                expect(dialog).to_be_hidden()
                expect(login_btn).to_be_focused()

            # 2) Legal links (Terms, Privacy, Data use) must leave focus on #panel-title
            #    and keep the destination document.title even after delayed dialog close.
            for label, panel_key, expected_title in (
                ("Terms", "terms", "ChatTPG demo terms · ChatTPG"),
                ("Privacy", "privacy", "Guest privacy · ChatTPG"),
                ("Data use", "data-use", "How ChatTPG uses guest data · ChatTPG"),
            ):
                page.goto(APP)
                login_btn.click()
                expect(dialog.locator("#auth-modal-footer")).to_be_visible()
                dialog.locator(f"#auth-modal-footer a[href='#?panel={panel_key}']").click()
                expect(dialog).to_be_hidden()
                expect(page).to_have_url(APP + f"#?panel={panel_key}")
                # Wait past queued close event and animation frames.
                page.wait_for_timeout(120)
                expect(page.locator("#panel-title")).to_be_focused()
                expect(page).to_have_title(expected_title)
                assert page.evaluate("() => document.activeElement?.id") == "panel-title", (width, label)

            # 3) In-modal login <-> signup switching from both fresh / and #home.
            for start_url in (APP, APP + "#home"):
                page.goto(start_url)
                login_btn.click()
                expect(dialog.locator("#auth-modal-links button[data-auth-mode='signup']")).to_be_visible()
                dialog.locator("#guest-auth-email").fill("synthetic@example.test")
                dialog.locator("#auth-modal-links button[data-auth-mode='signup']").click()
                expect(dialog).to_be_visible()
                expect(page).to_have_url(start_url)
                expect(dialog.locator("#dialog-title")).to_have_text("Create your ChatTPG account")
                expect(page).to_have_title("Create your ChatTPG account")
                expect(dialog.locator("#guest-auth-email")).to_have_value("")
                expect(dialog.locator("#auth-modal-links button[data-auth-mode='login']")).to_be_visible()
                dialog.locator("#auth-modal-links button[data-auth-mode='login']").click()
                expect(dialog).to_be_visible()
                expect(page).to_have_url(start_url)
                expect(dialog.locator("#dialog-title")).to_have_text("Log in to ChatTPG")
                expect(page).to_have_title("Log in to ChatTPG")
                # Closing afterward must restore focus cleanly again (skip flag reset).
                page.keyboard.press("Escape")
                expect(dialog).to_be_hidden()
                expect(login_btn).to_be_focused()

            # 4) Forgot password? handoff clears stale email handoff, enters email-only
            #    step with reset guidance, and sends zero automatic reset emails/requests.
            page.goto(APP)
            login_btn.click()
            expect(dialog.locator("#auth-modal-links a[data-auth-reset='true']")).to_be_visible()
            dialog.locator("#guest-auth-email").fill("synthetic@example.test")
            page.evaluate("() => sessionStorage.setItem('oxygen.auth.email-handoff.v1', JSON.stringify({address:'stale@example.test',signup:false,issuedAt:Date.now()}))")
            dialog.locator("#auth-modal-links a[data-auth-reset='true']").click()
            expect(page).to_have_url(LOGIN)
            expect(page.locator("#auth-email")).to_be_visible()
            expect(page.locator("#auth-email")).to_have_value("")
            expect(page.locator("#auth-password")).to_be_hidden()
            expect(page.locator("#status")).to_contain_text("Forgot password?")
            assert page.evaluate("() => sessionStorage.getItem('oxygen.auth.email-handoff.v1')") is None
            assert page.evaluate("() => sessionStorage.getItem('oxygen.auth.method.v1')") is None
            # 5) Check signupEnabled=false hides in-modal Create account while keeping Forgot password?
            signup_cfg = {"enabled": True, "expectedOrigin": ORIGIN, "signupEnabled": False, "googleEnabled": True, "qrEnabled": True}
            page.route(ORIGIN + "/auth/firebase/config", lambda r: r.fulfill(json=signup_cfg))
            page.goto(APP)
            login_btn.click()
            expect(dialog.locator("#auth-modal-links a[data-auth-reset='true']")).to_be_visible()
            expect(dialog.locator("#auth-modal-links button[data-auth-mode='signup']")).to_have_count(0)
            page.keyboard.press("Escape")
            expect(dialog).to_be_hidden()
            assert not posts and not denied and not errors, (posts, denied, errors)
            ctx.close()
            print(f"PASS {width}x{height}: Escape/Back/X focus, legal-link focus/title, login<->signup switch, reset handoff; no POST/external requests", flush=True)
        browser.close()


if __name__ == "__main__":
    run()
