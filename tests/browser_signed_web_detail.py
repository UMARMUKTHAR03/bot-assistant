"""Primary mobile-web and desktop interaction fixtures; no real provider or private account."""
from pathlib import Path
from functools import partial
from tempfile import TemporaryDirectory
from threading import Thread
import os, json
from playwright.sync_api import sync_playwright, expect
from app import Chat, Handler, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TranscriptionJobs, TestTranscriptionAdapter

def run():
    out=Path(os.environ.get("OXYGEN_SIGNED_EVIDENCE","/tmp"))
    with TemporaryDirectory() as tmp, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"),args=["--no-sandbox"])
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f"http://127.0.0.1:{server.server_port}"
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            for touch,w,h in [(False,1363,936),(True,500,856)]:
                ctx=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,permissions=["clipboard-read","clipboard-write"],service_workers="block")
                ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                headers={"Origin":origin}
                assert ctx.request.post(origin+"/auth/register",headers=headers,data={"name":"Oxygen fixture","email":f"settings{w}@example.test","password":"fixture-test-only"}).status==200
                assert ctx.request.post(origin+"/api/settings",headers=headers,data={"ui_prefs_patch":{"compactMobileTabs":False}}).status==200
                page=ctx.new_page();page.goto(origin)
                page.wait_for_function("() => (window.account && !document.querySelector('#message').disabled)")
                page.wait_for_function("()=>window.prefs.compactMobileTabs===false")
                def rail():
                    if touch and not page.locator("body").evaluate("e=>e.classList.contains('mobile-sidebar-open')"):page.locator("#sidebar-toggle").click()
                if not touch:
                    project=page.locator("#new-project-btn")
                    page.mouse.move(w-20,20)
                    expect(project).to_have_css("opacity","0")
                    page.locator(".projects-section").hover()
                    expect(project).to_have_css("opacity","1")
                    page.locator("#sidebar-close-btn").click()
                expect(page.locator(".phone-tabs")).to_be_hidden()
                controls={}
                for name,sel in [("composer",".composer-stack"),("attach","#attach"),("message","#message"),("model","#composer-model-pill"),("dictate","#mic"),("voice","#voice-shortcut"),("temporary","#temp-chat-btn")]:
                    node=page.locator(sel);expect(node).to_be_visible()
                    controls[name]=node.bounding_box()
                    assert controls[name]["x"]>=0 and controls[name]["x"]+controls[name]["width"]<=w+1,controls[name]
                assert controls["dictate"]["width"]>=36
                page.screenshot(path=str(out/f"signed-web-{w}-home.png"),animations="disabled")
                attach=page.locator("#attach");attach.click()
                menu=page.locator("#attachment-menu")
                expect(menu).to_be_visible()
                controls["attachmentMenu"]=menu.bounding_box()
                assert controls["attachmentMenu"]["x"]>=0 and controls["attachmentMenu"]["x"]+controls["attachmentMenu"]["width"]<=w+1
                page.screenshot(path=str(out/f"signed-web-{w}-tools.png"),animations="disabled")
                page.keyboard.press("Escape")
                expect(menu).to_be_hidden()
                msg=page.locator("#message");msg.fill("Oxygen synthetic response")
                expect(page.locator("#send")).to_be_enabled()
                expect(page.locator("#voice-shortcut")).to_be_hidden()
                page.locator("#send").click()
                reply=page.locator("#messages .message.assistant").last
                expect(reply).to_contain_text("Mock reply: Oxygen synthetic response")
                page.wait_for_function("()=>!activeSendingTurn()")
                actions=reply.locator(".message-actions")
                assert actions.locator(":scope > button, :scope > div > .response-more-trigger").evaluate_all("els=>els.map(e=>e.getAttribute('aria-label'))")==["Copy","Feedback","Read aloud","Share","More response actions"]
                feedback=reply.get_by_role("button",name="Feedback",exact=True);feedback.click()
                expect(reply.get_by_role("button",name="Good response",exact=True)).to_be_visible()
                expect(reply.get_by_role("button",name="Bad response",exact=True)).to_be_visible()
                feedback.press("Escape")
                expect(reply.get_by_role("button",name="Good response",exact=True)).to_be_hidden()
                more=reply.get_by_role("button",name="More response actions");more.click()
                expect(reply.get_by_role("button",name="Branch from here")).to_be_visible()
                panel=reply.get_by_role("group",name="More response actions")
                assert panel.bounding_box()["width"]>=180,panel.bounding_box()
                page.screenshot(path=str(out/f"signed-web-{w}-response.png"),animations="disabled")
                more.press("Escape")
                user=page.locator("#messages .message.user").last
                if not touch:user.hover()
                expect(user.get_by_role("button",name="Copy message",exact=True)).to_be_visible()
                expect(user.get_by_role("button",name="Share prompt",exact=True)).to_be_visible()
                expect(user.get_by_role("button",name="Edit",exact=True)).to_be_visible()
                if touch:rail()
                else:page.locator("#sidebar-toggle").click()
                row=page.locator(".thread-row").filter(has_text="Oxygen synthetic response")
                expect(row).to_have_count(1)
                if not touch:row.hover()
                row.locator(".thread-more-btn").click()
                recent=page.locator("#thread-context-menu")
                expect(recent).to_be_visible()
                order=recent.locator(":scope > *").evaluate_all("els=>els.filter(e=>!e.hidden).map(e=>e.tagName==='HR'?'divider':e.dataset.ctx)")
                assert order[:6]==["pin","rename","link","divider","lock","divider"],order
                page.screenshot(path=str(out/f"signed-web-{w}-recent.png"),animations="disabled")
                recent.locator("[data-ctx=link]").click()
                expect(page.locator("#turn-status")).to_contain_text("Private link copied")
                assert (origin+"/?thread=") in page.evaluate("navigator.clipboard.readText()")
                # All categories are reachable without changing settings or external service state.
                page.locator("#settings-open").click()
                view=page.locator("#full-settings-view");expect(view).to_be_visible()
                cat=page.locator("#settings-category-list [data-settings-cat]")
                categories=cat.evaluate_all("els=>els.map(e=>[e.dataset.settingsCat,e.innerText.trim()])")
                checked=[]
                for key,label in categories:
                    if touch:page.locator("#settings-category-picker").click()
                    item=page.locator(f'[data-settings-cat="{key}"]');item.click()
                    expect(item).to_have_attribute("aria-current","page")
                    content=page.locator("#full-settings-content")
                    expect(content.get_by_role("heading",name=label,exact=True)).to_be_visible()
                    if key=="archived":expect(content).to_contain_text("No archived chats")
                    else:expect(content.locator(".settings-row").first).to_be_visible()
                    assert content.evaluate("e=>e.scrollWidth<=e.clientWidth+1"),key
                    checked.append(key)
                assert len(checked)==17,checked
                page.screenshot(path=str(out/f"signed-web-{w}-settings.png"),animations="disabled")
                print(json.dumps({"viewport":[w,h],"controls":controls,"settings":checked,"recentOrder":order}),flush=True)
                ctx.close()
        finally:
            server.shutdown();server.server_close();browser.close()

if __name__=="__main__":run()
