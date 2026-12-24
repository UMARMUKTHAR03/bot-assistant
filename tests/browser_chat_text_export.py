"""Actual file download and network-off HTML reading from a disposable signed-in workspace."""
import json
import tempfile
from pathlib import Path
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry


def exercise(p,w,h,touch):
    p.set_default_timeout(7000)
    p.wait_for_function("() => (window.account && !document.querySelector('#message').disabled)")
    ed=p.locator("#message")
    ed.fill("தமிழ் line one\n<b>ordinary literal text</b>")
    p.locator("#send").click()
    expect(p.locator("#messages .message.assistant")).to_contain_text("Mock reply")
    p.wait_for_function("() => (!activeSendingTurn())")
    if touch:p.locator("#sidebar-toggle").click()
    p.locator(".sidebar-account-row").press("Enter")
    p.locator("#account-menu-panel").get_by_role("button",name="Settings",exact=True).click()
    if p.locator("#settings-category-picker").is_visible(): p.locator("#settings-category-picker").click()
    p.locator("[data-settings-cat=privacy]").click()
    open_btn=p.get_by_role("button",name="Export conversations")
    exports=[];downloads=[]
    p.on("request",lambda r: exports.append(r.post_data_json) if r.url.endswith("/api/conversations") and r.method=="POST" and r.post_data_json.get("action")=="export-text" else None)
    p.on("download",lambda dl: downloads.append(dl.suggested_filename))
    open_btn.click()
    dlg=p.get_by_role("dialog",name="Export chat text")
    expect(dlg.get_by_label("Include archived chats")).not_to_be_checked()
    expect(dlg.get_by_text("Keep this file private.",exact=False)).to_be_visible()
    dlg.get_by_role("button",name="Cancel").click()
    assert not exports and not downloads
    for fmt in ("html","json"):
        open_btn.click()
        if fmt=="json": dlg.get_by_label("Conversations",exact=True).select_option("*")
        dlg.get_by_label("File format").select_option(fmt)
        dlg.get_by_role("button",name="Confirm and prepare file").click()
        dlbtn=dlg.get_by_role("link",name="Download offline reader" if fmt=="html" else "Download JSON")
        expect(dlbtn).to_be_visible()
        assert not downloads if fmt=="html" else len(downloads)==1
        assert exports[-1]["confirmed"] is True and exports[-1]["includeArchived"] is False
        assert exports[-1]["scope"] == ("one" if fmt=="html" else "all")
        with p.expect_download() as event:dlbtn.click()
        dl=event.value;assert dl.suggested_filename=="oxygen-chat-text."+fmt
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)/dl.suggested_filename;dl.save_as(out)
            if fmt=="json":
                data=json.loads(out.read_text());assert data["messageCount"]==2
                assert data["conversations"][0]["messages"][0]["text"]=="தமிழ் line one\n<b>ordinary literal text</b>"
            else:
                ctx=p.context.browser.new_context(offline=True,java_script_enabled=False)
                try:
                    reader=ctx.new_page();requests=[]
                    reader.on("request",lambda r:requests.append(r.url))
                    reader.goto(out.as_uri());expect(reader.get_by_role("heading",name="ChatTPG chat text")).to_be_visible()
                    expect(reader.locator("article")).to_have_count(2)
                    expect(reader.locator("article p").first).to_have_text("தமிழ் line one\n<b>ordinary literal text</b>")
                    expect(reader.locator("article b,script,iframe,img")).to_have_count(0)
                    reader.get_by_role("navigation").get_by_role("link").click()
                    assert reader.url.endswith("#chat-0")
                    assert all(url.startswith("file:") for url in requests)
                finally:ctx.close()
        dlg.get_by_role("button",name="Close",exact=True).click()
    expect(dlg).to_have_count(0)
    assert len(exports)==2 and len(downloads)==2
    print(f"PASS {w}x{h}: data controls, cancel/no fetch, confirmed scopes, HTML offline+JSON actual downloads",flush=True)


if __name__=="__main__":
    entry.exercise=exercise;entry.run()
