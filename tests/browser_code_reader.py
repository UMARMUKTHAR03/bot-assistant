"""Real signed-in fenced reply, three viewports; virtual clipboard + downloaded UTF-8 file only."""
from pathlib import Path
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry


def exercise(p,w,h,touch):
    p.set_default_timeout(7000)
    p.wait_for_function("() => (window.account && window.oxygenReplyTools?.openCodeReader && !document.querySelector('#message').disabled)")
    p.context.grant_permissions(["clipboard-read","clipboard-write"],origin=p.url.rstrip("/"))
    ed=p.locator("#message")
    a="const intro = 1;"
    b="\n".join(["தொடக்கம் <strong>text</strong>",*(f"row {i}" for i in range(1,80)),"Needle = 1","long = "+"x"*160,"Needle = 2"])
    prompt="Here are two text examples.\n```js\n"+a+"\n```\nsecond\n```text\n"+b+"\n```"
    ed.fill(prompt);p.locator("#send").click()
    reply=p.locator("#messages .message.assistant").last
    expand=reply.get_by_role("button",name="Expand code")
    expect(expand).to_have_count(2);p.wait_for_function("() => (!activeSendingTurn())")
    ed.fill("preserve this draft")
    # User keystroke; never read an actual computer clipboard.
    ed.press("Control+Shift+Semicolon");p.wait_for_function("t=>navigator.clipboard.readText().then(v=>v===t)",arg=b)
    expect(ed).to_have_value("preserve this draft")
    writes=[]
    p.on("request",lambda r:writes.append(r.url) if r.method=="POST" else None)
    expand.first.click();dlg=p.get_by_role("dialog",name="Expanded code")
    area=dlg.get_by_role("textbox",name="Code text")
    expect(area).to_have_value(a);expect(area).to_have_attribute("readonly","")
    dlg.get_by_role("button",name="Copy code",exact=True).click()
    p.wait_for_function("x=>navigator.clipboard.readText().then(v=>v===x)",arg=a)
    # Global last-code shortcut is ignored while a modal is open.
    area.press("Control+Shift+Semicolon")
    assert p.evaluate("navigator.clipboard.readText()")==a
    dlg.press("Escape");expect(expand.first).to_be_focused()
    expand.last.click();expect(area).to_have_value(b)
    wrap=dlg.get_by_role("button",name="Wrap lines");wrap.click()
    expect(wrap).to_have_attribute("aria-pressed","true")
    find=dlg.get_by_role("searchbox",name="Find in code (case-sensitive)")
    find.fill("Needle");find.press("Enter")
    expect(dlg.get_by_role("status")).to_have_text("Match on line 81 of 83.")
    assert area.evaluate("e=>e.value.slice(e.selectionStart,e.selectionEnd)")== "Needle"
    assert area.evaluate("e=>e.scrollTop>0")
    dlg.get_by_role("button",name="Next match").click();expect(dlg.get_by_role("status")).to_contain_text("line 83")
    dlg.get_by_role("button",name="Previous match").click();expect(dlg.get_by_role("status")).to_contain_text("line 81")
    find.fill("needle");find.press("Enter");expect(dlg.get_by_role("status")).to_have_text("No matching text.")
    assert dlg.locator("strong,iframe,img,script").count()==0
    with p.expect_download() as received:dlg.get_by_role("button",name="Download .txt").click()
    out=received.value;assert out.suggested_filename=="oxygen-code.txt"
    assert Path(out.path()).read_bytes()==b.encode("utf-8")
    assert dlg.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    dlg.get_by_role("button",name="Close").click();expect(expand.last).to_be_focused()
    expand.last.press("Shift+Escape");expect(ed).to_be_focused();expect(ed).to_have_value("preserve this draft")
    ed.press("Control+/")
    expect(p.locator("#full-settings-content")).to_contain_text("Copy last code block")
    p.locator("#full-settings-back").click()
    if touch:p.locator("#sidebar-toggle").click()
    p.locator("#new-chat-btn").click();expect(expand).to_have_count(0)
    ed.press("Control+Shift+Semicolon");assert p.evaluate("navigator.clipboard.readText()")==a
    assert not writes,writes
    print(f"PASS {w}x{h}: code reader, UTF-8 clipboard/download, search/scroll, wrap, keyboard scope and draft",flush=True)


if __name__=="__main__":
    entry.exercise=exercise;entry.run()
