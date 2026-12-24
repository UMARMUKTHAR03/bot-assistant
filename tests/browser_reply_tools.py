"""Reviewed excerpt -> private Space, and current-thread outline; no providers or live accounts."""
import base64
from functools import partial
import os
from pathlib import Path
import secrets
import tempfile
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet


def exercise(page,context,other,origin,width):
    def cmd(c,action,**args):
        r=c.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":action,**args})
        assert r.ok, r.status
        return r.json()
    page.wait_for_function("() => (window.oxygenReplyTools && window.account && !document.querySelector('#message').disabled)")
    ui=lambda role,name:page.get_by_role(role,name=name,exact=True)
    editor=page.locator("#message")
    rows=page.locator("#messages li.assistant .message-body")
    contents=ui("button","Conversation contents")
    select="""(body, phrase) => {
        body.scrollIntoView({block:'center',behavior:'instant'});
        const nodes = document.createTreeWalker(body,NodeFilter.SHOW_TEXT);
        while(nodes.nextNode()) {
            const t=nodes.currentNode,i=t.data.indexOf(phrase);if(i<0)continue;
            const r=document.createRange();r.setStart(t,i);r.setEnd(t,i+phrase.length);
            const s=window.getSelection();s.removeAllRanges();s.addRange(r);
            return;
        }
        throw Error('Fixture phrase not rendered');
    }"""
    expect(contents).to_be_hidden()
    for i in range(1,7):
        editor.fill(f"Passage {i}: before — selected தமிழ் {i} — after")
        ui("button","Send message").click()
        expect(rows).to_have_count(i)
        expect(rows.last).to_contain_text(f"Mock reply: Passage {i}:")
        if i==5:expect(contents).to_be_hidden()
    expect(contents).to_be_visible()
    assert not cmd(context,"list")["files"]
    rows.last.evaluate(select,"selected தமிழ் 6")
    quote=ui("button","Quote selection");save=ui("button","Save selection to Space")
    expect(save).to_be_visible()
    editor_dom=page.locator("#reply-preview-text")
    quote.click();expect(editor_dom).to_have_text("selected தமிழ் 6")
    expect(editor).to_be_focused()
    expect(rows).to_have_count(6)
    page.locator("#reply-preview-close").click()
    rows.last.evaluate(select,"selected தமிழ் 6")
    save.click();d=ui("dialog","Save a note to Space")
    expect(d.get_by_role("textbox",name="Note text")).to_have_value("selected தமிழ் 6")
    d.get_by_role("button",name="Cancel",exact=True).click()
    assert not cmd(context,"list")["files"]
    rows.last.evaluate(select,"selected தமிழ் 6")
    save.click();d.get_by_label("Note title").fill("Lesson")
    edited="  கற்றல்\nselected clip, not the whole reply.\n"
    d.get_by_label("Note text").fill(edited)
    d.get_by_role("button",name="Save note",exact=True).click();expect(d).to_have_count(0)
    files=cmd(context,"list")["files"];assert len(files)==1 and files[0]["name"]=="Lesson.txt"
    f=files[0]
    raw=cmd(context,"download",id=f["id"],source=f["source"])
    assert base64.b64decode(raw["data"]).decode()==edited
    assert not cmd(other,"list")["files"]
    expect(rows).to_have_count(6)
    # Unselected complete reply is an explicitly reviewed keyboard path, not autosave.
    ui("button","More response actions").last.click()
    entire=ui("button","Save reply to Space").last
    entire.focus();entire.press("Enter");expect(d.get_by_label("Note text")).to_have_value(
        "Mock reply: Passage 6: before — selected தமிழ் 6 — after")
    d.press("Escape");expect(entire).to_be_focused()
    # Both ends must be in one assistant response; selections in user text get no tools.
    page.locator("#messages li.user p").last.evaluate(select,"selected தமிழ் 6")
    expect(quote).to_be_hidden()
    page.evaluate("getSelection().removeAllRanges()")
    if width<600:contents.tap()
    else:contents.focus();contents.press("Enter")
    outline=ui("dialog","Conversation contents")
    opts=outline.locator("ol button");expect(opts).to_have_count(6)
    expect(opts.first).to_be_focused();opts.first.press("End");expect(opts.last).to_be_focused()
    opts.last.press("Home");opts.first.press("ArrowDown");expect(opts.nth(1)).to_be_focused()
    if width<600:opts.nth(1).tap()
    else:opts.nth(1).press("Enter")
    expect(outline).to_have_count(0)
    expect(page.locator("#messages li.assistant").nth(1)).to_be_focused()
    contents.click();outline.press("Escape");expect(contents).to_be_focused()
    # Delete the selected thread and ensure no prior text leaks into next chat tools.
    page.locator("#thread-header-title").click()
    page.locator("#thread-context-menu [data-ctx=delete]").click()
    page.locator("dialog[open]").get_by_role("button",name="Delete chat",exact=True).click()
    expect(contents).to_be_hidden();expect(page.locator("#messages li.assistant")).to_have_count(0)
    expect(save).to_be_hidden();expect(outline).to_have_count(0)
    assert len(cmd(context,"list")["files"])==1  # explicit saved note is independent.
    print(width,"signed-in: excerpt/UTF-8 note isolated; 5→6 outline; keyboard/touch jumps and deletion passed",flush=True)


def main():
    with tempfile.TemporaryDirectory() as temp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(temp),lambda path: Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            def account(c,tag):
                r=c.request.post(origin+"/auth/register",headers={"Origin":origin},
                      data={"name":"Fixture","email":tag+"@example.test","password":secrets.token_urlsafe(20)})
                assert r.status==200
            other=browser.new_context();account(other,"other")
            for width,height in ((1363,936),(390,844)):
                ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=width<600,is_mobile=width<600,
                    reduced_motion="reduce",service_workers="block")
                blocked=[]
                def guard(r):
                    if r.request.url.startswith(origin+"/"):return r.continue_()
                    blocked.append("external");return r.abort()
                ctx.route("**/*",guard)
                account(ctx,"user"+str(width));page=ctx.new_page();page.set_default_timeout(6500)
                page.goto(origin,wait_until="domcontentloaded");exercise(page,ctx,other,origin,width);assert not blocked
                ctx.close()
            other.close();browser.close()
        finally:
            server.shutdown();server.server_close()

if __name__=="__main__":main()
