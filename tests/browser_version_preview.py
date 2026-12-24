"""View earlier prompt+reply, close without mutation, explicitly restore from the signed-in UI."""
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry


def exercise(p,w,h,touch):
    p.wait_for_selector("#message:enabled",timeout=12000)
    assert p.evaluate("Boolean(window.account && window.oxygenReplyTools)")
    editor=p.locator("#message"); editor.fill("Original study prompt"); p.locator("#send").click()
    user=p.locator("#messages .message.user").first
    expect(p.locator("#messages .message.assistant")).to_contain_text("Mock reply")
    p.wait_for_function("() => (!activeSendingTurn())")
    if not touch:user.hover()
    user.get_by_role("button",name="Edit",exact=True).click()
    user.get_by_role("textbox",name="Edit message").fill("Edited study prompt")
    user.get_by_role("button",name="Resubmit").click()
    versions=user.get_by_role("button",name="See versions")
    expect(versions).to_contain_text("2 / 2")
    writes=[];p.on("request",lambda r:writes.append(True) if r.url.endswith("/api/messages/version") and r.method=="POST" else None)
    if not touch:user.hover()
    versions.click();d=p.get_by_role("dialog",name="Message versions")
    expect(d.get_by_role("status")).to_contain_text("2 of 2")
    prev=d.get_by_role("button",name="Previous version"); prev.click()
    expect(d.get_by_role("status")).to_contain_text("1 of 2")
    expect(d.get_by_text("Original study prompt",exact=True)).to_be_visible()
    expect(d.get_by_text("Mock reply: Original study prompt",exact=True)).to_be_visible()
    d.get_by_role("button",name="Next version").click()
    expect(d.get_by_role("button",name="Restore this version")).to_be_disabled()
    d.press("Escape");expect(versions).to_be_focused()
    expect(user.locator(":scope > p")).to_have_text("Edited study prompt");assert not writes
    editor.fill("keep my draft")
    if not touch:user.hover()
    versions.click();prev.click();restore=d.get_by_role("button",name="Restore this version");restore.click()
    expect(d).to_have_count(0);expect(user.locator(":scope > p")).to_have_text("Original study prompt")
    expect(versions).to_contain_text("1 / 2");expect(editor).to_have_value("keep my draft")
    assert len(writes)==1
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    print(f"PASS {w}x{h}: edit, read-only preview both directions, cancel/focus, one explicit restore, intact draft",flush=True)


if __name__=="__main__":
    entry.exercise=exercise;entry.run()
