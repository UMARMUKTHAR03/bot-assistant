"""Settings search, keyboard navigation, and acknowledged preferences.
Disposable account and locally served app; no real provider operations.
"""
import json
from pathlib import Path

from playwright.sync_api import expect
from tests import browser_workspace_entry as entry


def exercise(p, width, height, touch):
    p.set_default_timeout(15000)
    expect.set_options(timeout=15000)
    p.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    p.evaluate("window.prefsReady")
    if touch and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
        p.locator("#sidebar-toggle").click()
    p.locator("#settings-open").click()
    content = p.locator("#full-settings-content")
    picker = p.locator("#settings-category-picker")
    search = p.get_by_role("searchbox", name="Search settings")
    expect(content.get_by_role("heading", name="General", exact=True)).to_be_visible()
    out=Path("/tmp/settings-phase5-visual")
    out.mkdir(exist_ok=True)
    def capture(name):
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert content.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        p.screenshot(path=str(out/f"{width}-{name}.png"),animations="disabled",caret="hide")
    capture("general")
    expect(search).to_be_visible()
    # Category search is discoverable using actual control text, including
    # multiple terms. No fictitious platform settings or private account data.
    search.fill("live transcription")
    expect(p.locator('[data-settings-cat="voice"]')).to_be_visible()
    expect(p.locator('[data-settings-cat="appearance"]')).to_be_hidden()
    expect(p.locator(".settings-search-status")).to_have_text("1 matching category")
    capture("search")
    search.press("ArrowDown")
    expect(p.locator('[data-settings-cat="voice"]')).to_be_focused()
    p.keyboard.press("Enter")
    expect(content.get_by_role("heading", name="Voice", exact=True)).to_be_visible()
    live = content.get_by_role("switch", name="Live transcription")
    expect(live).to_be_visible()
    desired = not live.is_checked()
    live.click()
    expect(live).to_be_enabled()
    if desired: expect(live).to_be_checked()
    else: expect(live).not_to_be_checked()
    parsed = json.loads(p.request.get(p.url.rstrip("/") + "/api/settings").json()["config"]["ui_prefs"])
    assert parsed["liveTranscript"] is desired

    search.fill("parental controls")
    expect(p.get_by_text("No matching settings.")).to_be_visible()
    assert p.locator("[data-settings-cat]:visible").count() == 0
    search.press("Escape")
    expect(search).to_have_value("")
    expect(p.locator('[data-settings-cat="notifications"]')).to_be_visible()

    search.fill("accent")
    search.press("Enter")
    expect(content.get_by_role("heading", name="Appearance", exact=True)).to_be_visible()
    accent = content.get_by_role("combobox", name="Accent")
    accent.select_option("Purple")
    expect(accent).to_be_enabled()
    assert json.loads(p.request.get(p.url.rstrip("/") + "/api/settings").json()["config"]["ui_prefs"])["accent"] == "Purple"
    # Failed color change restores last server-acknowledged color.
    background = content.get_by_label("Background", exact=True)
    old = background.input_value()
    def reject(route):
        if route.request.method == "POST":
            return route.fulfill(status=400, content_type="application/json", body='{"error":"Fixture rejection"}')
        return route.continue_()
    p.route("**/api/settings", reject)
    background.fill("#e5d5c5")
    failed = p.get_by_role("dialog", name="Could not save preferences")
    expect(failed).to_be_visible()
    failed.get_by_role("button", name="Close").click()
    expect(background).to_have_value(old)
    p.unroute("**/api/settings", reject)

    search.fill("connector catalog")
    search.press("Enter")
    expect(content.get_by_role("heading", name="Plugins", exact=True)).to_be_visible()
    expect(content).to_contain_text("not a connected external account")
    expect(content.locator(".settings-row").filter(has_text="TOD browser")).to_be_visible()
    expect(content.locator(".settings-tool-status")).to_have_count(5)
    capture("plugins")
    assert content.locator(".settings-tool-status[data-available=false]").count() > 0
    if not touch:
        # Searching does not disappear when the long category list scrolls.
        search.fill("")
        nav = p.locator("#settings-category-list")
        before = search.bounding_box()
        nav.evaluate("e=>e.scrollTop=e.scrollHeight")
        assert search.bounding_box() == before
    p.locator("#full-settings-back").click()
    expect(p.locator("#full-settings-view")).to_be_hidden()
    p.reload(wait_until="domcontentloaded")
    p.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    p.evaluate("window.prefsReady")
    assert p.evaluate("window.prefs.liveTranscript") is desired
    assert p.evaluate("window.prefs.accent") == "Purple"
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    print(f"PASS {width}x{height}: control-level search, keyboard focus, persisted voice/accent, color failure rollback, truthful plugin statuses", flush=True)


if __name__ == "__main__":
    entry.exercise = exercise
    entry.run(((1363,936,False),(500,744,True),(390,844,True),(320,568,True)))
