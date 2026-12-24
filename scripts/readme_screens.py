"""Capture the actual Oxygen web interface with disposable local data, no live providers.

Run from the repo root: OXYGEN_TEST_CHROMIUM=/path/to/chromium python -m scripts.readme_screens
The screenshots demonstrate rendering and UI transitions, not physical hardware or live AI.
"""
from functools import partial
from io import BytesIO
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import CONTROLS, MEDIA, ready
from tests.browser_workspace_entry import Quiet

OUT = Path(os.getenv("OXYGEN_SCREENSHOTS_OUT","docs/screens"))
CURATED = {"native-desktop-home","native-desktop-tools","native-desktop-output","native-phone-home","native-phone-call"}
ANSWER = """Here is a compact release checklist:

1. **Workspace:** open a new chat and check the available tools.
2. **Conversation:** send one message, save it, and reopen the thread.
3. **Mobile:** check the keyboard, navigation and voice controls on a small screen.

Keep provider and hardware verification separate from browser fixture tests."""


class SampleAdapter(MockAdapter):
    def reply(self, messages, *, progress=None, **kwargs):
        if progress:
            progress({"modelFirstMs": 5, "fragment": ANSWER})
            progress({"modelCompleteMs": 10})
        return ANSWER


def capture(browser, origin, mobile):
    width, height = (390, 844) if mobile else (1363, 936)
    prefix = "native-phone" if mobile else "native-desktop"
    ctx = browser.new_context(
        viewport={"width": width, "height": height}, is_mobile=mobile,
        has_touch=mobile, device_scale_factor=1, reduced_motion="reduce",
        service_workers="block", locale="en-US", color_scheme="dark",
    )
    blocked = []

    def restrict(route):
        if route.request.url.startswith(origin + "/"):
            return route.continue_()
        blocked.append(route.request.resource_type)
        return route.abort()

    ctx.route("**/*", restrict)
    ctx.add_init_script(MEDIA)
    account = ctx.request.post(
        origin + "/auth/register", headers={"Origin": origin},
        data={"name": "Oxygen Demo", "email": f"demo-{width}@example.test",
              "password": secrets.token_urlsafe(24)},
    )
    assert account.ok, account.status
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page.set_default_navigation_timeout(30000)
    page.goto(origin, wait_until="domcontentloaded")
    ready(page, "window.account && !document.querySelector('#message').disabled")
    page.evaluate("window.prefsReady")
    page.evaluate("() => {" + CONTROLS + "}")
    page.evaluate("document.fonts.ready")

    def shot(name, selector):
        expect(page.locator(selector)).to_be_visible()
        page.evaluate("new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
        path = OUT / f"{prefix}-{name}.webp"
        if f"{prefix}-{name}" not in CURATED: return
        image = page.screenshot(animations="disabled", caret="hide")
        with Image.open(BytesIO(image)) as rendered:
            rendered.convert("RGB").save(path, quality=86, method=6)
        print(f"{path} {width}x{height} {path.stat().st_size} bytes", flush=True)

    def tab(name):
        page.locator("#message").blur()
        page.locator(".phone-tabs").get_by_role("button", name=name, exact=True).tap()

    if mobile:
        tab("Home")
    shot("home", "#message")
    page.locator("#attach").click()
    shot("tools", "#attachment-menu")
    page.keyboard.press("Escape")

    # Start standard Voice using the actual composer button, simulate media
    # through the established regression harness, and terminate immediately.
    voice = page.locator("#voice-shortcut")
    if voice.is_visible():
        voice.click()
        ready(page, "activeCall?.phase==='Listening'")
        shot("voice", "#call-panel:visible")
        page.locator("#call-end").click()
        ready(page, "activeCall===null")

    page.locator("#message").fill("Give me a short checklist for testing a chat workspace.")
    page.locator("#send").click()
    expect(page.locator("#messages .message.assistant").last).to_contain_text("compact release checklist")
    ready(page, "!activeSendingTurn()")
    shot("output", "#messages .message.assistant")

    if mobile:
        # Older builds hide the bottom navigation while reading a chat.
        # Return through the real sidebar New chat action when necessary.
        if not page.locator(".phone-tabs").is_visible():
            page.locator("#sidebar-toggle").click()
            page.locator("#new-chat-btn").click()
            expect(page.locator(".phone-tabs")).to_be_visible()
        tab("More")
        shot("more", ".phone-grid")
        page.locator(".phone-more").get_by_role("button", name="Settings", exact=True).click()
        shot("settings", "#full-settings-content")
        page.locator("#full-settings-back").click()
        tab("DOD")
    else:
        page.locator("#dot-mode-btn").click()
    shot("dot", "#dot-intro")
    if mobile:
        page.locator("#profile-identity").click()
        shot("profile", "#mobile-profile")
        page.keyboard.press("Escape")

    # All call media is simulated; there is no physical mic grant.
    page.locator("#call-open").click()
    ready(page, "activeCall?.phase==='Listening'")
    shot("call", "#call-panel")
    if mobile:
        page.locator("#call-minimize").click()
        shot("call-minimized", "#call-bar")
        page.locator("#bar-end").click()
    else:
        page.locator("#call-end").click()
    ready(page, "activeCall===null")
    assert not blocked, blocked
    ctx.close()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="oxygen-readme-") as tmp, sync_playwright() as pw:
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(
            Quiet, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())
        ))
        server.accounts = Accounts(Path(tmp), lambda path: Chat(path, SampleAdapter()))
        server.local_personal_keys = False
        Thread(target=server.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}"
        try:
            browser = pw.chromium.launch(
                executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),
                args=["--disable-background-networking"],
            )
            try:
                capture(browser, origin, False)
                capture(browser, origin, True)
            finally:
                browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
