"""Desktop/mobile call surfaces with disposable accounts and synthetic microphone.
All transcriptions use local fixture adapter; no outside providers or hardware.
"""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright

from tests.browser_assistant_controls import call_options, Quiet, MEDIA, CONTROLS, ready
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs, TEST_TRANSCRIPT


def run():
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(temp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        origin=f"http://127.0.0.1:{server.server_port}"
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for width,height in ((1363,936),(500,744),(390,844),(320,640)):
                mobile=width<=672
                ctx=browser.new_context(viewport=dict(width=width,height=height),is_mobile=mobile,has_touch=mobile,service_workers="block")
                blocked=[];errors=[]
                def route(req):
                    if req.request.url.startswith(origin+"/"):return req.continue_()
                    blocked.append(req.request.url);return req.abort()
                ctx.route("**/*",route);ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Call fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(17)}).ok
                page=ctx.new_page();page.set_default_timeout(9000);page.on("pageerror",lambda e:errors.append(str(e)));page.goto(origin,wait_until="domcontentloaded")
                ready(page,"window.account && !input.disabled && micConfig?.ready")
                page.evaluate("() => {"+CONTROLS+"}")
                page.evaluate("""() => {openMicrophone=async (session,valid,onSamples)=>{
                    if (fx.rejectMic) {fx.rejectMic=false;throw new DOMException('Fixture permission denied','NotAllowedError');}
                    if (!valid()) return;
                    fx.micStarts++;
                    fx.samples=onSamples;
                    session.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};
                };}""")
                loc=page.locator
                act=(lambda el:el.tap()) if mobile else (lambda el:el.click())
                def proof(label):
                    directory=os.getenv("OXYGEN_CALL_SURFACE_PROOF")
                    if directory:
                        path=Path(directory);path.mkdir(parents=True,exist_ok=True)
                        page.screenshot(path=str(path/f"{width}-{label}.png"),animations="disabled")
                def inside(box):
                    assert box and box['x']>=-.5 and box['y']>=-.5 and box['x']+box['width']<=width+.5 and box['y']+box['height']<=height+.5,box
                if mobile:
                    act(loc("#sidebar-toggle"));act(loc("#dot-mode-btn"))
                else:act(loc("#dot-mode-btn"))
                ready(page,"activeThreadId==='dot' && !input.disabled")
                # Denied permission shows an actionable status without starting real media.
                loc("#message").fill("Keep this draft")
                page.evaluate("fx.rejectMic=true")
                act(loc("#mic"));expect(loc("#mic-status")).to_contain_text("Microphone permission denied")
                expect(loc("#message")).to_have_value("Keep this draft")
                assert page.evaluate("!capture && fx.micStarts===0")
                # Preview toggle and cancel restore the draft and never send a message.
                loc("#message").blur()
                act(loc("#mic"));ready(page,"capture?.phase==='recording'")
                assert page.evaluate("fx.micStarts===1")
                expect(loc("#dictation-wave")).to_have_attribute("aria-pressed","true")
                expect(loc("#dictation-confirm")).to_have_attribute("aria-label","Stop recording and transcribe")
                act(loc("#dictation-wave"));expect(loc("#dictation-wave")).to_have_attribute("aria-pressed","false")
                act(loc("#dictation-wave"));expect(loc("#dictation-wave")).to_have_attribute("aria-pressed","true")
                page.evaluate("fx.samples(new Float32Array(16000).fill(.12))")
                proof("dictation")
                inside(loc("#dictation-cancel").bounding_box());inside(loc("#dictation-confirm").bounding_box())
                act(loc("#dictation-cancel"));expect(loc("#message")).to_have_value("Keep this draft")
                assert page.evaluate("!capture && fx.micStops===1 && visibleMessages.length===0")
                act(loc("#mic"));ready(page,"capture?.phase==='recording'")
                page.evaluate("fx.samples(new Float32Array(16000).fill(.12))")
                act(loc("#dictation-confirm"))
                expect(loc("#message")).to_have_value("Keep this draft "+TEST_TRANSCRIPT,timeout=14000)
                assert page.evaluate("!capture && fx.micStops===2 && visibleMessages.length===0")
                proof("editable-draft")
                loc("#message").fill("");loc("#message").blur()
                # Call is distinct from dictation, and starting does not submit a draft.
                act(loc("#call-open"));ready(page,"activeCall?.phase==='Listening'")
                expect(loc("#call-video")).to_be_hidden()
                expect(loc("#call-cc")).to_be_hidden()
                expect(loc("#call-status")).to_have_text("Mic on")
                expect(loc("#call-cc")).to_have_attribute("aria-pressed","false")
                assert loc("#call-panel .call-controls button:visible").count()==2
                assert loc("#call-panel #call-options-toggle").count()==0
                expect(loc("#call-caption")).to_have_text("")
                call_options(page);expect(loc("#call-video")).to_be_visible()
                call_options(page);expect(loc("#call-video")).to_be_hidden();act(loc("#assistant-menu summary"))
                panel=loc("#call-panel")
                expect(panel).to_be_visible();expect(panel).to_have_attribute("data-mode","dot");inside(panel.bounding_box())
                expect(loc("#call-mute")).to_have_attribute("aria-pressed","false")
                proof("active-dot")
                if not mobile:
                    before=panel.bounding_box()
                    act(loc("#profile-open"));expect(loc("#call-docked-profile")).to_be_visible()
                    dock=loc("#call-docked-profile").bounding_box();card=panel.bounding_box()
                    assert abs(card["x"]-before["x"])<1 and abs(card["y"]-before["y"])<1,(before,card,dock)
                    expect(loc("#profile-identity")).to_be_hidden()
                    expect(loc("#call-docked-profile .summary-dock-identity")).to_be_visible()
                    proof("docked-profile")
                    title=loc("#call-title");title.focus();before=panel.bounding_box()
                    page.keyboard.press("ArrowLeft");after=panel.bounding_box();assert after["x"]<before["x"],(after,before)
                    page.keyboard.press("Home")
                    grip=loc("#call-panel .call-identity-text").bounding_box()
                    page.mouse.move(grip["x"]+8,grip["y"]+8);page.mouse.down();page.mouse.move(width-1,height-1,steps=8);page.mouse.up()
                    inside(panel.bounding_box())
                    proof("drag-bounds")
                call_options(page,act);act(loc("#call-minimize"));expect(panel).to_be_hidden();expect(loc("#call-bar")).to_be_visible()
                inside(loc("#call-bar").bounding_box())
                expect(loc("#call-video")).to_be_disabled()
                expect(loc("#call-cc")).to_be_disabled()
                if not mobile:
                    dock=loc("#call-docked-profile").bounding_box();bar=loc("#call-bar").bounding_box()
                    assert bar["x"]+bar["width"]<=dock["x"]+.5,(bar,dock)
                expect(loc("#bar-mute")).to_have_attribute("aria-pressed","false")
                act(loc("#bar-mute"));expect(loc("#bar-mute")).to_have_attribute("aria-pressed","true")
                ready(page,"activeCall.muted && !activeCall.device")
                ready(page,r"/^\d{2,}:\d{2}$/.test(document.querySelector('#bar-timer').textContent) && document.querySelector('#bar-timer').textContent!=='00:00' && document.querySelector('#bar-timer').textContent===document.querySelector('#call-timer').textContent")
                proof("minimized-muted")
                # Restore keeps exact same session and mute state; an explicit
                # tap on the bar can immediately end the real session.
                session=page.evaluate("activeCall.id")
                act(loc("#call-restore"));expect(panel).to_be_visible()
                expect(loc("#call-video")).to_be_enabled()
                expect(loc("#call-cc")).to_be_enabled()
                expect(loc("#call-mute")).to_have_attribute("aria-pressed","true")
                assert page.evaluate("activeCall.id")==session
                call_options(page,act);act(loc("#call-minimize"))
                act(loc("#bar-end"));ready(page,"activeCall===null")
                expect(loc("#call-bar")).to_be_hidden()
                expect(loc(".call-ended").last).to_be_visible(timeout=10000)
                proof("call-ended")
                assert page.evaluate("fx.micStarts===3 && fx.micStops===3 && !input.disabled")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                assert not blocked and not errors,(blocked,errors)
                print(f"PASS {width}×{height}: permission denied, waveform preview, cancel, stop/transcribe editable draft, active Dot, minimize/mute/restore/end/recap, local synthetic media; no off-origin requests",flush=True)
                ctx.close()
            browser.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
