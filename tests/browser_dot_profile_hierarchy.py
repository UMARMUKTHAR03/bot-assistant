"""Dot profile hierarchy on real local app, synthetic accounts only; no provider calls."""
from pathlib import Path
import os
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry

OUTPUT = Path(os.getenv("OXYGEN_DOT_PROFILE_SCREENSHOTS", "/tmp/oxygen-task7-screenshots"))
OUTPUT.mkdir(parents=True,exist_ok=True)

def exercise(page,w,h,touch):
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled && typeof profile==='object' && profile?.name")
    errors=[]
    page.on("pageerror",lambda exc: errors.append(str(exc)))
    loc=page.locator
    snap=lambda name: page.screenshot(path=OUTPUT/f"{w}-{name}.png")
    if touch:loc(".phone-tabs").get_by_role("button",name="TOD",exact=True).tap()
    else:loc("#dot-mode-btn").click()
    expect(loc("#dot-intro")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    snap("dot")
    menu=loc("#assistant-menu")
    summary=menu.locator("summary")
    summary.click()
    expect(menu.locator("#assistant-computer")).to_be_visible()
    expect(menu.locator("#pause-action")).to_be_visible()
    advanced=menu.get_by_role("button",name="Advanced",exact=True)
    expect(menu.get_by_role("button",name="Customize",exact=True)).to_have_count(0)
    expect(menu.locator(".theme-options > button:visible")).to_have_count(3)
    menu_box=menu.locator(".theme-options").bounding_box()
    assert menu_box and 220<=menu_box["width"]<=242,menu_box
    expect(advanced).to_have_attribute("aria-expanded","false")
    expect(menu.get_by_role("button",name="Delete assistant data")).not_to_be_visible()
    snap("menu")
    if touch:
        advanced.tap()
    else:
        # No click required on fine-pointer desktop; moving into the
        # separate side panel must keep its actions available.
        advanced.hover()
        expect(advanced).to_have_attribute("aria-expanded","true")
        menu.get_by_role("button",name="Reboot assistant").hover()
        expect(advanced).to_have_attribute("aria-expanded","true")
    sub=menu.locator("#assistant-menu-advanced").bounding_box()
    assert sub and sub["x"]>=0 and sub["x"]+sub["width"]<=w+.5,sub
    if touch: assert sub["y"]>menu_box["y"]
    else: assert sub["x"]+sub["width"]<=menu_box["x"]+.5 or sub["x"]>=menu_box["x"]+menu_box["width"]-.5,(sub,menu_box)
    expect(menu.get_by_role("button",name="Reboot assistant")).to_be_visible()
    expect(menu.get_by_role("button",name="Delete assistant data")).to_be_visible()
    snap("advanced")
    page.keyboard.press("Escape")
    expect(advanced).to_be_focused()
    expect(menu.get_by_role("button",name="Delete assistant data")).not_to_be_visible()
    page.keyboard.press("Escape")
    expect(summary).to_be_focused()
    expect(menu.locator(".theme-options")).not_to_be_visible()
    summary.click()
    advanced.click()
    menu.get_by_role("button",name="Delete assistant data").click()
    dlg=page.get_by_role("dialog",name="Delete saved assistant data")
    expect(dlg).to_be_visible()
    expect(dlg.locator("#assistant-edit")).to_be_focused()
    expect(dlg.locator("#assistant-edit")).to_have_value("")
    snap("delete-confirm")
    dlg.locator("#assistant-dialog-close").click()
    expect(dlg).not_to_be_visible()
    summary.click();advanced.click();menu.get_by_role("button",name="Reboot assistant").click()
    dlg=page.get_by_role("dialog",name="Reboot assistant session")
    expect(dlg).to_be_visible()
    expect(dlg).to_contain_text("Saved chat, your typed draft, and preferences stay.")
    dlg.locator("#assistant-dialog-close").click()
    expect(dlg).not_to_be_visible()
    loc("#profile-identity").click()
    tabs=loc(".profile-tabs")
    expect(tabs).to_be_visible()
    activity=tabs.get_by_role("tab",name="Activity")
    files=tabs.get_by_role("tab",name="Files")
    custom=tabs.get_by_role("tab",name="Customize")
    expect(loc("#profile-tab-activity")).to_be_visible()
    snap("activity")
    activity.focus();page.keyboard.press("ArrowRight")
    expect(files).to_be_focused()
    expect(loc("#profile-tab-files")).to_be_visible()
    expect(loc("#profile-files-empty")).to_have_text("No files yet")
    snap("files")
    page.keyboard.press("End")
    expect(custom).to_be_focused()
    expect(custom).to_have_attribute("aria-selected","true")
    # Heading is visible and groups are true sections, not fake connectors.
    options=loc("#profile-tab-customize .profile-option-group")
    expect(options).to_have_count(2)
    expect(options.first.locator("h3")).to_have_text("Tools & connections")
    expect(options.last.locator("h3")).to_have_text("Personalize")
    expect(options.last.get_by_role("button",name="Character",exact=True)).to_be_visible()
    expect(options.last.get_by_role("button",name="Instructions",exact=True)).to_be_visible()
    expect(options.last.get_by_role("button",name="Voice",exact=True)).to_have_count(0)
    expect(options.last.get_by_role("button",name="Appearance",exact=True)).to_have_count(0)
    expect(options.first.get_by_role("button",name="Plugins",exact=True)).to_be_visible()
    expect(options.locator("button.profile-option-row svg")).to_have_count(4)
    expect(options.locator("button.profile-option-row small")).to_have_count(4)
    options.last.get_by_role("button",name="Devices",exact=True).click()
    devices=page.get_by_role("dialog",name="Devices",exact=True)
    expect(devices).to_be_visible()
    expect(devices).to_contain_text("This web browser")
    expect(devices).to_contain_text("No linked native device is registered")
    expect(devices).to_contain_text("Microphone")
    expect(devices).to_contain_text("Voice and microphone settings")
    devices.get_by_role("button",name="Close",exact=True).click()
    expect(devices).not_to_be_visible()
    if touch and not loc("#mobile-profile").is_visible():
        loc("#profile-identity").click()
        custom.click()
    snap("customize")
    options.last.scroll_into_view_if_needed()
    snap("customize-tools")
    if touch:
        toolbar=loc("#mobile-profile .mobile-profile-toolbar").bounding_box()
        panel=loc("#mobile-profile").bounding_box()
        assert toolbar and panel and toolbar["y"]>=panel["y"] and toolbar["y"]+toolbar["height"]<=panel["y"]+panel["height"]
    # Summary no longer repeats the header More menu, call, browser or
    # destructive buttons. Its character and instruction editors still work.
    expect(loc("#mobile-profile-actions")).to_have_count(0)
    expect(loc(".profile-tools").get_by_role("button",name="Assistant actions")).to_have_count(0)
    expect(loc("#profile-tab-customize").get_by_role("button",name="Character")).to_be_visible()
    options.last.get_by_role("button",name="Character",exact=True).click()
    dlg=loc("#assistant-dialog")
    expect(dlg).to_be_visible()
    expect(dlg.locator("#avatar-name-input")).to_have_value("TOD")
    dlg.locator("#assistant-dialog-close").click()
    expect(dlg).not_to_be_visible()
    # No action besides opening/cancelling dialogs; assistant remains intact.
    assert page.evaluate("!assistantPaused && profile.name && !document.querySelector('#assistant-dialog').open")
    assert not errors,errors
    print(f"PASS {w}x{h}: compact Dot actions, protected advanced confirmation cancellation, accessible tabs and grouped profile",flush=True)

if __name__=="__main__":
    entry.exercise=exercise
    entry.run(((1363,936,False),(500,744,True),(390,844,True),(320,568,True)))
