"""Task 11 settings: actual local UI, disposable accounts and mocked inference."""
import json
from secrets import token_urlsafe
from pathlib import Path
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry

def exercise(p,w,h,touch):
    p.set_default_timeout(16000)
    p.set_default_navigation_timeout(30000)
    expect.set_options(timeout=15000)
    # Test actual workspace policy; function predicates run without string eval.
    policy=p.request.get(p.url).headers["content-security-policy"]
    assert "default-src 'self'" in policy and "'unsafe-eval'" not in policy
    p.wait_for_function("() => (window.account && !document.querySelector('#message').disabled)")
    p.evaluate("window.prefsReady")
    if touch and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"): p.locator("#sidebar-toggle").click()
    p.locator(".sidebar-account-row .user-meta").click()
    menu=p.locator("#account-menu-panel")
    expect(menu).to_be_visible()
    primary=menu.locator(":scope > button")
    expect(primary).to_have_count(6)
    assert [b.inner_text().strip() for b in primary.all()]==["Upgrade plan","Personalization","Profile","Settings","Help","Log out"]
    expect(menu.locator(":scope > button > .ui-icon:first-child")).to_have_count(6)
    # Two additional chevrons indicate the actionable Help and Log out submenus.
    expect(menu.locator(":scope > button > .ui-icon")).to_have_count(8)
    for label in ("Help", "Log out"):
        expect(menu.get_by_role("button",name=label,exact=True)).to_have_attribute("aria-expanded","false")
    expect(primary.last).to_have_text("Log out")
    b=menu.bounding_box();assert b["x"]>=0 and b["y"]>=0 and b["x"]+b["width"]<=w+1
    p.keyboard.press("Escape");expect(menu).to_be_hidden()
    expect(p.locator("#account-menu-trigger")).to_be_focused()
    if touch and p.locator("#sidebar-backdrop").is_visible():
        p.locator("#sidebar-backdrop").click(position={"x":w-8,"y":h/2})
    expect(p.locator("#sidebar-backdrop")).to_be_hidden()
    out=Path("/tmp/oxygen-task11-settings");out.mkdir(exist_ok=True)
    content=p.locator("#full-settings-content")
    picker=p.locator("#settings-category-picker")
    def save(name):
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert content.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        p.screenshot(path=str(out/f"{w}-{name}.png"),animations="disabled",caret="hide")
    def settings():
        if touch and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"):p.locator("#sidebar-toggle").click()
        p.locator("#settings-open").click()
        expect(content.get_by_role("heading",name="General",exact=True)).to_be_visible()
    def category(id_,title,marker):
        if picker.is_visible() and picker.get_attribute("aria-expanded")!="true":picker.click()
        b=p.locator(f'[data-settings-cat="{id_}"]')
        b.click()
        expect(b).to_have_attribute("aria-current","page")
        expect(content.get_by_role("heading",name=title,exact=True)).to_be_visible()
        expect(content).to_contain_text(marker)
        if picker.is_visible():expect(picker).to_have_attribute("aria-expanded","false")
        content.evaluate("e=>{e.scrollTop=0}")
        save(id_)
    def prefs():
        return json.loads(p.context.request.get(origin+"/api/settings").json()["config"]["ui_prefs"])
    origin=p.url.split("/",3)[0]+"//"+p.url.split("/",3)[2]
    # Create real renderer message/code fixture through mock-only local model.
    p.locator("#message").fill("Fixture text\n\n```python\nprint(1)\n```")
    p.locator("#send").click()
    # Measure the persisted reply, not the streamed preview that may still be
    # re-created at the end of generation. Also wait for the actual default
    # root preferences and rendered fonts before taking the baseline.
    reply=p.locator("#messages .assistant[data-saved-message-id]").last
    expect(reply).to_contain_text("Fixture text")
    expect(p.locator("#send")).to_have_attribute("aria-label","Send message")
    saved_message_id=reply.get_attribute("data-saved-message-id")
    assert saved_message_id
    reply=p.locator("#messages .assistant[data-saved-message-id]").filter(has_text="Fixture text")
    expect(reply).to_have_count(1)
    expect(reply).to_have_attribute("data-saved-message-id",saved_message_id)
    code=reply.locator("pre code").first
    expect(code).to_be_visible()
    expect(p.locator("html")).to_have_attribute("data-message-size","default")
    expect(p.locator("html")).to_have_attribute("data-code-size","default")
    p.evaluate("document.fonts.ready.then(()=>true)")
    base_text=float(reply.evaluate("e=>parseFloat(getComputedStyle(e).fontSize)"))
    base_code=float(code.evaluate("e=>parseFloat(getComputedStyle(e).fontSize)"))
    assert base_text > 0 and base_code > 0
    print(f"BASE SIZE {w}x{h}: message {base_text:g}px; code {base_code:g}px",flush=True)
    settings()
    expect(content.get_by_role("heading",name="Language and input")).to_be_visible()
    expect(content.get_by_role("heading",name="Model and reasoning")).to_be_visible()
    save("general")
    category("profile","Profile","Your profile")
    category("notifications","Notifications","In ChatTPG")
    expect(content.get_by_text("Unavailable",exact=True)).to_have_count(2)
    assert content.locator("input[role=switch]").count()==0
    content.locator(".settings-row").filter(has_text="Email notifications").scroll_into_view_if_needed()
    save("notifications-delivery")
    content.get_by_role("button",name="Scheduled tasks").click()
    d=p.get_by_role("dialog",name="Scheduled");expect(d).to_be_visible()
    p.locator("#tasks-close-btn").click()
    category("appearance","Appearance","Visual style")
    content.get_by_text("Advanced",exact=True).click()
    msg=content.get_by_role("combobox",name="Message text size")
    code_choice=content.get_by_role("combobox",name="Code text size")
    msg.select_option("Large");expect(msg).to_be_enabled()
    code_choice.select_option("Small");expect(code_choice).to_be_enabled()
    assert prefs()["messageSize"]=="Large" and prefs()["codeSize"]=="Small"
    code_choice.scroll_into_view_if_needed()
    save("appearance-advanced")
    if not touch:
        # Real separate account cannot inherit the first account's settings.
        separate=p.context.browser.new_context()
        try:
            rr=separate.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Other fixture","email":"settings-other@example.test","password":token_urlsafe(20)})
            assert rr.ok
            second=json.loads(separate.request.get(origin+"/api/settings").json()["config"]["ui_prefs"])
            assert second.get("messageSize","Default")=="Default" and second.get("codeSize","Default")=="Default"
            assert prefs()["messageSize"]=="Large" and prefs()["codeSize"]=="Small"
        finally:separate.close()
    # Rejected save leaves last acknowledged value rather than a false UI selection.
    def reject(route):
        if route.request.method=="POST":
            return route.fulfill(status=400,content_type="application/json",body='{"error":"Fixture rejection"}')
        return route.continue_()
    p.route("**/api/settings",reject)
    code_choice.select_option("Large")
    failed=p.get_by_role("dialog",name="Could not save preferences")
    expect(failed).to_contain_text("Fixture rejection")
    failed.get_by_role("button",name="Close").click()
    expect(code_choice).to_have_value("Small")
    p.unroute("**/api/settings",reject)
    p.locator("#full-settings-back").click()
    expect(p.locator("#full-settings-view")).to_be_hidden()
    expect(reply).to_have_attribute("data-saved-message-id",saved_message_id)
    expect(reply).to_be_visible()
    expect(code).to_be_visible()
    expect(p.locator("html")).to_have_attribute("data-message-size","large")
    expect(p.locator("html")).to_have_attribute("data-code-size","small")
    # Returning from settings changes display/layout; wait for the same saved
    # message's rendered sizes, not merely the saved preference or a timer.
    # The strict inequalities remain the actual success condition, including
    # independent code sizing when conversation text is large.
    try:
        p.wait_for_function("""({id,baseText,baseCode})=>{
            const message=[...document.querySelectorAll("#messages .assistant[data-saved-message-id]")]
                .find(el=>el.dataset.savedMessageId===id);
            const code=message?.querySelector("pre code");
            return message?.getClientRects().length && code?.getClientRects().length &&
                parseFloat(getComputedStyle(message).fontSize)>baseText &&
                parseFloat(getComputedStyle(code).fontSize)<baseCode;
        }""",arg={"id":saved_message_id,"baseText":base_text,"baseCode":base_code})
    except Exception:
        # Synthetic fixture metrics diagnose any future cross-browser mismatch;
        # re-raise rather than allowing a timing retry to mask actual geometry.
        print("SIZE diagnostics",p.evaluate("""id=>{
            const r=document.documentElement, el=[...document.querySelectorAll("#messages .assistant[data-saved-message-id]")].find(e=>e.dataset.savedMessageId===id);
            const code=el?.querySelector("pre code");
            return {viewport:innerWidth,scroll:r.scrollWidth,messageSize:r.dataset.messageSize,codeSize:r.dataset.codeSize,
                rootFont:getComputedStyle(r).fontSize,text:el&&getComputedStyle(el).fontSize,code:code&&getComputedStyle(code).fontSize};
        }""",saved_message_id),flush=True)
        raise
    current_text=float(reply.evaluate("e=>parseFloat(getComputedStyle(e).fontSize)"))
    current_code=float(code.evaluate("e=>parseFloat(getComputedStyle(e).fontSize)"))
    assert current_text>base_text and current_code<base_code
    print(f"SIZE {w}x{h}: message {base_text:g}px -> {current_text:g}px; code {base_code:g}px -> {current_code:g}px",flush=True)
    p.reload();p.wait_for_function("() => (window.account && document.documentElement.dataset.messageSize==='large' && document.documentElement.dataset.codeSize==='small')")
    settings()
    category("appearance","Appearance","Visual style")
    content.get_by_text("Advanced",exact=True).click()
    expect(content.get_by_role("combobox",name="Message text size")).to_have_value("Large")
    expect(content.get_by_role("combobox",name="Code text size")).to_have_value("Small")
    content.get_by_role("button",name="Restore defaults").click()
    expect(p.locator("html")).to_have_attribute("data-message-size","default");expect(p.locator("html")).to_have_attribute("data-code-size","default")
    expect(p.locator("html")).to_have_attribute("data-theme","light")
    assert prefs()["messageSize"]=="Default" and prefs()["codeSize"]=="Default" and prefs()["theme"]=="light"
    for args in [
        ("voice","Voice","Voices and speech"),("personalization","Personalization","Reply style"),
        ("keyboard","Keyboard","Compose"),("account","Account","Account details"),("security","Security and login","Sign-in identity"),
        ("storage","Usage","Your messages · last 7 days (UTC)"),("archived","Archived chats","No archived chats."),
        ("files","File storage","Workspace storage"),("privacy","Data controls","Your information"),
        ("plugins","Plugins","Directory"),("browser","Browser","Assistant browser"),("coding","Environments","Supported workspace"),("help","Help","Help resources")
    ]:category(*args)
    category("security","Security and login","Sessions")
    content.get_by_role("button",name="Other devices").click()
    confirm=p.get_by_role("dialog",name="Log out other sessions?")
    expect(confirm).to_be_visible()
    save("security-confirm")
    confirm.get_by_role("button",name="Cancel").click()
    expect(confirm).to_have_count(0)
    # Search opens the narrow picker, preserves actual category filtering and back.
    if picker.is_visible():
        picker.click()
        save("category-picker")
    search=p.get_by_role("searchbox",name="Search settings")
    search.fill("Notifications")
    expect(p.locator("[data-settings-cat=notifications]")).to_be_visible()
    expect(p.locator("[data-settings-cat=appearance]")).to_be_hidden()
    search.fill("")
    p.locator("#full-settings-back").click()
    expect(p.locator("#full-settings-view")).to_be_hidden()
    print(f"PASS {w}x{h}: settings categories, honest notification delivery, preference size and rejection rollback, owner-safe session confirmation",flush=True)

if __name__=="__main__":
    entry.exercise=exercise
    entry.run(((1363,936,False),(500,744,True),(390,844,True),(320,568,True)))
