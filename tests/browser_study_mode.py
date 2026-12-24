"""Synthetic signed-in Study acceptance, desktop and touch viewports, virtual model."""
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry


def exercise(p,w,h,touch):
    p.wait_for_function("() => window.account && window.studyForThisTurn && !document.querySelector('#message').disabled")
    ed=p.locator("#message"); chip=p.locator("#study-chip"); posts=[]
    p.on("request",lambda r: posts.append(r.post_data_json) if r.url.endswith("/api/chat") else None)
    def sidebar():
        if touch:p.locator("#sidebar-toggle").click()
    def select():
        p.locator("#attach").click()
        p.locator('#more-composer-tools').click()
        p.locator("#attachment-menu").get_by_role("button",name="Study and learn",exact=False).click()
    def send(text):
        ed.fill(text);p.locator("#send").click()
        expect(p.locator("#messages .message.assistant").last).to_contain_text("Mock reply")
        p.wait_for_function("() => !activeSendingTurn()")
    ed.fill("Fractions practice");select();expect(chip).to_be_visible()
    expect(ed).to_have_value("Fractions practice");assert not posts
    chip.click();expect(ed).to_have_value("Fractions practice")
    ed.fill("@study Fractions practice");p.get_by_role("button",name="Use Study mode").click()
    expect(ed).to_have_value("Fractions practice");expect(chip).to_be_visible()
    ed.focus();ed.press("Home");ed.press("Backspace");expect(chip).to_be_hidden()
    expect(ed).to_have_value("Fractions practice")
    ed.fill("@study");ed.press("Enter");expect(chip).to_be_visible();expect(ed).to_be_empty();assert not posts
    send("Fractions practice");expect(chip).to_be_visible()
    assert posts[-1]["message"]=="Fractions practice" and posts[-1]["studyMode"] is True
    cid=p.evaluate("activeThreadId")
    sidebar();p.locator("#new-chat-btn").click();expect(chip).to_be_hidden()
    p.locator("#temp-chat-btn").click();expect(chip).to_be_hidden()
    select();send("temporary learning sentinel");expect(chip).to_be_visible()
    assert posts[-1]["threadId"]=="__temp__" and posts[-1]["studyMode"] is True
    assert p.evaluate("!JSON.stringify(localStorage).includes('temporary learning sentinel')")
    sidebar();p.locator("#new-chat-btn").click();p.locator("#temp-chat-btn").click()
    expect(chip).to_be_hidden();expect(p.locator("#messages .message")).to_have_count(0)
    p.reload();p.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    sidebar();p.locator(".thread-select").filter(has_text="Fractions practice").click()
    expect(chip).to_be_visible();assert p.evaluate("activeThreadId")==cid
    ed.fill("draft remains");chip.click();expect(chip).to_be_hidden();expect(ed).to_have_value("draft remains")
    send("Regular follow-up");assert posts[-1]["studyMode"] is False
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    print(f"PASS {w}x{h}: Study tool, @study, draft/keyboard, actual send, reopen, temp isolation",flush=True)


if __name__=="__main__":
    entry.exercise=exercise;entry.run()
