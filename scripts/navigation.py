"""Browser regression tests for a disposable, local account server."""
import os
import shutil
import uuid
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

url = os.environ.get("QA_URL", "http://127.0.0.1:3012/")
if urlparse(url).hostname not in ("localhost", "127.0.0.1", "::1"):
    raise SystemExit("Use an isolated local QA server.")
shots = Path("artifacts/implementation-screenshots")
shots.mkdir(parents=True, exist_ok=True)


def check(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page.set_default_timeout(7500)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def shot(name):
        page.wait_for_timeout(280)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=shots / (name + ".png"))
        print(name)

    page.goto(url)
    page.fill("[name=name]", "Alex")
    page.fill("[name=email]", uuid.uuid4().hex + "@example.org")
    page.fill("[name=password]", uuid.uuid4().hex)
    page.tap("button[type=submit]")
    page.wait_for_selector("#message:enabled")
    page.wait_for_selector(".phone-tips button")
    shot("mobile")
    page.tap(".phone-tabs [aria-label=DOD]")
    page.tap("#profile-identity")
    page.tap("#mobile-profile [data-profile-tab=customize]")
    page.wait_for_selector("#mobile-profile #prof-edit-avatar")
    shot("mobile-profile")
    page.keyboard.press("Escape")
    page.tap(".phone-tabs [aria-label=Home]")
    page.tap(".phone-tabs [aria-label=More]")
    shot("more")
    page.fill(".phone-finder input", "proj")
    expect(page.locator(".phone-grid button")).to_have_count(1)
    page.locator(".phone-grid button").click(delay=650)
    page.get_by_role("button", name="Pin to tab bar", exact=True).click()
    page.reload()
    page.wait_for_selector("#message:enabled")
    page.tap(".phone-tabs [aria-label=Projects]")
    page.wait_for_selector("dialog[open]")
    page.keyboard.press("Escape")
    page.tap("#message")
    page.tap("#composer-model-pill")
    slider = page.get_by_role("slider", name="Response effort")
    slider.wait_for()
    shot("effort")
    slider.press("ArrowRight")
    expect(page.locator("#composer-model-label")).to_have_text("Medium")
    page.tap("#message")
    page.tap("#temp-chat-btn")
    page.locator(".temp-options:visible").click()
    page.locator(".temp-option").first.click()
    # The preference is persisted asynchronously; wait for the dialog to
    # close and the selected mode to be committed before entering a message.
    expect(page.get_by_role("dialog", name="Temporary chat settings")).to_have_count(0)
    expect(page.locator(".temp-options:visible")).to_contain_text("Personalized")
    page.wait_for_function("() => (window.tempPersonalized === true)")
    page.fill("#message", "275 + 36")
    page.tap("#send")
    page.locator("#messages .assistant").filter(has_text="311").wait_for()
    shot("temp-save")
    page.get_by_role("button", name="Save chat", exact=True).click()
    page.locator("dialog[open] .confirm").click()
    page.wait_for_url("**/?thread=*")
    reply = page.locator("#messages .assistant").last
    feedback = reply.get_by_role("button", name="Feedback", exact=True)
    good = reply.get_by_role("button", name="Good response", exact=True)
    bad = reply.get_by_role("button", name="Bad response", exact=True)
    expect(good).to_be_hidden()
    feedback.click()
    expect(good).to_be_visible()
    good.click()
    expect(good).to_have_attribute("aria-pressed", "true")
    expect(bad).to_have_attribute("aria-pressed", "false")
    if not bad.is_visible():
        feedback.click()
    bad.click()
    expect(bad).to_have_attribute("aria-pressed", "true")
    expect(good).to_have_attribute("aria-pressed", "false")
    page.reload()
    expect(feedback).to_be_visible()
    feedback.click()
    expect(bad).to_have_attribute("aria-pressed", "true")
    feedback.press("Escape")
    expect(bad).to_be_hidden()
    shot("mobile-message")
    page.set_viewport_size({"width": 1366, "height": 768})
    page.keyboard.press("Control+k")
    page.fill("dialog[open] input[type=search]", "311")
    page.wait_for_selector(".search-results button small")
    shot("search")
    page.keyboard.press("Escape")
    page.keyboard.press("Control+Shift+s")
    page.wait_for_selector("body.sidebar-collapsed")
    shot("rail")
    page.keyboard.press("Control+Shift+s")
    page.keyboard.press("Control+Shift+o")
    page.wait_for_selector("#home-hero")
    # The observed signed-in reference starts with Images unpinned. Verify pin
    # and unpin both persist, then open Images using its genuine More menu.
    shortcut = page.locator(".sidebar-shortcut").filter(has_text="Images")
    expect(shortcut).to_have_count(0)
    page.click("#sidebar-more-btn")
    page.click(".customize-sidebar")
    images = page.get_by_role("button", name="Images", exact=True).and_(page.locator(".pin-option"))
    expect(images).to_have_attribute("aria-pressed", "false")
    images.click()
    expect(images).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Done", exact=True).click()
    page.reload()
    page.wait_for_selector("#message:enabled")
    expect(shortcut).to_be_visible()
    page.click("#sidebar-more-btn")
    page.click(".customize-sidebar")
    expect(images).to_have_attribute("aria-pressed", "true")
    images.click()
    expect(images).to_have_attribute("aria-pressed", "false")
    page.get_by_role("button", name="Done", exact=True).click()
    page.reload()
    page.wait_for_selector("#message:enabled")
    expect(shortcut).to_have_count(0)
    page.click("#sidebar-more-btn")
    page.locator("#sidebar-more-menu").get_by_role("button",name="Images",exact=True).click()
    page.wait_for_selector("#space-view:not([hidden])")
    page.click("#space-view [title='Back to chat']")
    page.click("#account-menu-trigger")
    page.locator("#account-menu-panel").get_by_role("button", name="Settings", exact=True).click()
    page.click("[data-settings-cat=storage]")
    page.wait_for_selector(".usage-chart")
    shot("usage")
    assert not errors, errors


if __name__ == "__main__":
    with sync_playwright() as playwright:
        executable = None if Path(playwright.chromium.executable_path).is_file() else shutil.which("chromium")
        chromium = playwright.chromium.launch(executable_path=executable)
        try:
            check(chromium)
        finally:
            chromium.close()
