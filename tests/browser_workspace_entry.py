"""First-workspace regression with disposable local accounts and mocked inference. No real providers.
Run: OXYGEN_TEST_CHROMIUM=/path/to/chromium python -m tests.browser_workspace_entry
"""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright
from app import Chat, Handler, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs


class Quiet(Handler):
    def log_message(self, *_):
        pass


def dim(page, selector):
    box = page.locator(selector).first.bounding_box()
    assert box and box["width"] and box["height"], selector
    return tuple(round(box[k], 1) for k in ("width", "height"))


CAPTURE_FIXTURE = r"""
window.cap={calls:0,stops:0};
Object.defineProperty(navigator.mediaDevices,'getDisplayMedia',{configurable:true,value:opts=>{
  cap.calls++;cap.opts=opts;
  return new Promise(resolve=>{cap.accept=()=>{const s=new MediaStream();s.getTracks=()=>[{stop:()=>{cap.stops++}}];cap.stream=s;resolve(s);};});
}});
const play=HTMLMediaElement.prototype.play, draw=CanvasRenderingContext2D.prototype.drawImage, encode=HTMLCanvasElement.prototype.toBlob, pending=new WeakSet();
HTMLMediaElement.prototype.play=function(){if(this.srcObject!==cap.stream)return play.call(this);Object.defineProperty(this,'videoWidth',{value:2});Object.defineProperty(this,'videoHeight',{value:2});return Promise.resolve();};
CanvasRenderingContext2D.prototype.drawImage=function(src,...args){if(src instanceof HTMLVideoElement&&src.srcObject===cap.stream){pending.add(this.canvas);return;}return draw.call(this,src,...args);};
HTMLCanvasElement.prototype.toBlob=function(fn,...args){if(!pending.has(this))return encode.call(this,fn,...args);cap.finish=fn;};
"""

def exercise_capture(page, attach, menu, temp):
    chips=page.locator("#selected-files > *")
    assert page.evaluate("cap.calls")==0
    attach.click();assert page.evaluate("cap.calls")==0
    menu.get_by_role("button",name="Capture a tab or window",exact=False).click()
    page.wait_for_function("() => cap.calls===1")
    assert page.evaluate("cap.opts.video===true&&cap.opts.audio===false")
    page.evaluate("cap.accept()")
    page.wait_for_function("() => typeof cap.finish==='function'")
    assert page.evaluate("cap.stops")==1
    temp.click();expect(temp).to_have_attribute("aria-pressed","true")
    page.evaluate("cap.finish(new Blob(['fixture'],{type:'image/png'}))")
    expect(chips).to_have_count(0)
    temp.click();expect(temp).to_have_attribute("aria-pressed","false")
    page.evaluate("cap.finish=null")
    attach.click();menu.get_by_role("button",name="Capture a tab or window",exact=False).click()
    page.wait_for_function("() => cap.calls===2");page.evaluate("cap.accept()")
    page.wait_for_function("() => typeof cap.finish==='function'")
    page.evaluate("cap.finish(null)")
    expect(chips).to_have_count(0)
    assert page.evaluate("cap.stops")==2
    page.evaluate("cap.finish=null")
    attach.click();menu.get_by_role("button",name="Capture a tab or window",exact=False).click()
    page.wait_for_function("() => cap.calls===3")
    temp.click();expect(temp).to_have_attribute("aria-pressed","true")
    page.evaluate("cap.accept()");page.wait_for_function("() => cap.stops===3")
    assert page.evaluate("cap.finish===null")
    expect(chips).to_have_count(0)
    temp.click();expect(temp).to_have_attribute("aria-pressed","false")
    attach.click();menu.get_by_role("button",name="Capture a tab or window",exact=False).click()
    page.wait_for_function("() => cap.calls===4");page.evaluate("cap.accept()")
    page.wait_for_function("() => typeof cap.finish==='function'")
    page.evaluate("cap.finish(new Blob([Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='), c=>c.charCodeAt(0))],{type:'image/png'}))")
    expect(chips).to_have_count(1)
    expect(page.locator("#selected-files")).to_contain_text("capture.png")
    assert page.evaluate("cap.stops")==4
    # Clear in the user's explicit temporary-chat transition to avoid leaving a draft attachment.
    temp.click();expect(temp).to_have_attribute("aria-pressed","true");expect(chips).to_have_count(0)
    temp.click();expect(temp).to_have_attribute("aria-pressed","false")
    print("  capture: explicit share, no audio, stop before encoding, stale/null/picker cancellation and valid attachment safe",flush=True)

def exercise(page, width, height, touch):
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled && document.body.classList.contains('is-empty-home')")
    temp, voice = page.locator("#temp-chat-btn"), page.locator("#voice-shortcut")
    editor, attach, menu = (page.locator(s) for s in ("#message", "#attach", "#attachment-menu"))
    expect(temp).to_be_visible()
    expect(voice).to_be_visible()
    expect(voice).to_have_accessible_name("Start a voice call")
    expect(page.locator("#mic")).to_have_accessible_name("Dictate")
    for ctl in ("#attach", "#mic", "#voice-shortcut", "#temp-chat-btn"):
        assert min(dim(page, ctl)) >= (44 if touch else 36), (ctl,dim(page,ctl))
    suggestion = ".phone-tips .suggestion-choice" if touch else "#home-suggestions .suggestion-choice"
    if height >= 568:
        assert dim(page,suggestion)[1] >= 52
    if width >= 1040:
        assert dim(page,"#composer")[0] >= 760 and dim(page,"#message")[0] >= 527
    elif touch:
        assert dim(page,"#message")[0] >= width-64
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    print(f"{width}x{height}: composer {dim(page,'#composer')}, editor {dim(page,'#message')}, "
          f"plus {dim(page,'#attach')}, temp {dim(page,'#temp-chat-btn')}, "
          f"suggestion {dim(page,suggestion) if height >= 568 else 'short view'}",flush=True)
    # Real click/tap first, not a programmatic .click().
    if touch: attach.tap()
    else: attach.click()
    expect(menu).to_be_visible()
    expect(attach).to_have_attribute("aria-expanded","true")
    expect(page.locator("#attach-files")).to_be_focused()
    capture=menu.get_by_role("button",name="Capture a tab or window",exact=False)
    assert capture.is_enabled() == page.evaluate("typeof navigator.mediaDevices?.getDisplayMedia==='function'")
    expect(menu.get_by_role("button",name="Plugins and integrations",exact=False)).to_have_count(1)
    page.keyboard.press("End")
    expect(menu.get_by_role("button",name="Plugins and integrations",exact=False)).to_be_focused()
    page.keyboard.press("Home")
    expect(page.locator("#attach-files")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(menu.get_by_role("button",name="Add Space files",exact=False)).to_be_focused()
    expect(menu.get_by_role("button",name="Skydive",exact=False)).to_have_count(1)
    page.keyboard.press("Escape")
    expect(attach).to_be_focused()
    expect(menu).to_be_hidden()
    attach.press("ArrowDown")
    expect(menu).to_be_visible()
    row_w,row_h=dim(page,"#attach-files")
    assert row_h >= (44 if touch else 36)
    print(f"  tools first row {row_w}x{row_h}",flush=True)
    page.keyboard.press("Escape")
    temp.focus(); temp.press("Enter")
    expect(temp).to_have_attribute("aria-pressed","true")
    expect(temp).to_have_accessible_name("Exit temporary chat")
    expect(voice).to_be_hidden()
    temp.press("Enter")
    expect(temp).to_have_attribute("aria-pressed","false")
    expect(voice).to_be_visible()
    editor.fill("Draft, not sent")
    expect(voice).to_be_hidden();expect(page.locator("#send")).to_be_visible()
    attach.press("ArrowDown");page.keyboard.press("Escape")
    expect(editor).to_have_value("Draft, not sent")
    editor.fill("")
    if not touch:
        exercise_capture(page,attach,menu,temp)
    # The redesign applies to a fresh chat, not the separate Dot interaction.
    if touch: page.locator("#sidebar-toggle").click()
    page.locator("#dot-mode-btn").click()
    expect(page.locator("#dot-intro")).to_be_visible()
    expect(temp).to_be_hidden()
    expect(voice).to_be_hidden()


def run(viewports=((1363,936,False),(500,744,True),(320,568,True))):
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path: Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for width,height,touch in viewports:
                ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch,
                                        reduced_motion="reduce",locale="en-US",service_workers="block",color_scheme="dark")
                blocked=[]
                def guard(r):
                    if r.request.url.startswith(origin+"/"): return r.continue_()
                    blocked.append("non-fixture request");return r.abort()
                ctx.route("**/*",guard)
                result=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
                   data={"name":"Fixture","email":f"entry-{width}@example.test","password":secrets.token_urlsafe(20)})
                assert result.status==200
                if not touch: ctx.add_init_script(CAPTURE_FIXTURE)
                page=ctx.new_page();page.goto(origin,wait_until="domcontentloaded")
                exercise(page,width,height,touch)
                assert not blocked
                ctx.close()
            browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    run()
