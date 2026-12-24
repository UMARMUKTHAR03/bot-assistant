"""Signed-in dictation and composer regression on actual local app routes.

A disposable account, synthetic PCM and the test transcriber are used. No
physical media, account credentials or external transcription provider.
"""
import os
import secrets
from functools import partial
from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from tests.browser_workspace_entry import Quiet
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs, TEST_TRANSCRIPT


MEDIA = """
window.fx={streams:[],rate:48000};
class AudioLink {connect(x){return x;}disconnect(){}}
window.AudioContext=class {
    constructor(){this.sampleRate=fx.rate;this.state='running';this.destination={};
    this.audioWorklet={addModule:async()=>{}};}
    createMediaStreamSource(){return new AudioLink();}
    async resume(){} async close(){this.state='closed';}
};
window.AudioWorkletNode=class extends AudioLink {
    constructor(){super();this.port={onmessage:null,close(){}};fx.node=this;}
};
Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{
    const track={stopped:false,stop(){this.stopped=true;},addEventListener(){}};
    fx.streams.push(track);return {getTracks:()=>[track],getAudioTracks:()=>[track]};
}});
fx.samples=(count,val)=>fx.node.port.onmessage({data:new Float32Array(count).fill(val)});
fx.phrase=()=>{fx.samples(fx.rate,.12);fx.samples(Math.ceil(fx.rate*.7),0);};
"""


def exercise(page, width, height, touch):
    loc=page.locator
    act=(lambda e:e.tap()) if touch else (lambda e:e.click())
    page.wait_for_function("window.account && !input.disabled && micConfig?.ready")
    field=loc("#message")
    wave=loc("#dictation-wave")
    stop=loc("#dictation-confirm")
    mic=loc("#mic")
    cancel=loc("#dictation-cancel")
    # The original signed-in app's backend receives actual WAV from synthetic PCM.
    # Real sample rate is 48 or 44.1k, not the requested 16k.
    observed=[]
    page.on("request",lambda r:observed.append(r.post_data_buffer) if r.url.endswith("/api/transcribe") else None)
    field.fill("Keep this")
    act(mic)
    page.wait_for_function("capture?.phase==='recording'")
    expect(wave).to_have_attribute("aria-pressed","true")
    page.evaluate("fx.phrase()")
    expect(field).to_have_value("Keep this "+TEST_TRANSCRIPT,timeout=25000)
    assert page.evaluate("capture?.phase==='recording' && !fx.streams.at(-1).stopped")
    assert len(observed)==1
    assert int.from_bytes(observed[0][24:28],"little")==16000
    # All 48k samples were resampled into 1.7 seconds of true 16k WAV.
    assert int.from_bytes(observed[0][40:44],"little")==int(16000*1.7)*2
    expect(loc("#send")).to_be_disabled()
    act(stop)
    expect(loc("#dictation-bar")).to_be_hidden()
    expect(field).to_have_value("Keep this "+TEST_TRANSCRIPT)
    assert len(observed)==1, "Stop duplicated an already committed utterance"
    assert page.evaluate("fx.streams.at(-1).stopped && !visibleMessages.length")

    # A late preview response following opt-out/opt-in has no effect.
    field.fill("Original")
    page.evaluate("""window.fx.realReq=request;request=async(path,o)=>{
      if(path==='/api/transcribe/preview')return new Promise(resolve=>{fx.resolve=resolve;fx.signal=o.signal;});
      return fx.realReq(path,o);
    };void 0""")
    act(mic);page.wait_for_function("capture?.phase==='recording'")
    page.evaluate("capture.lastPreviewAt=performance.now()-2000;fx.samples(fx.rate,.2)")
    page.wait_for_function("typeof fx.resolve==='function'")
    page.evaluate("fx.staleResolve=fx.resolve;fx.staleSignal=fx.signal;void 0")
    act(wave);expect(wave).to_have_attribute("aria-pressed","false")
    assert page.evaluate("fx.staleSignal.aborted")
    act(wave);expect(wave).to_have_attribute("aria-pressed","true")
    page.evaluate("fx.staleResolve({outcome:'transcript',text:'stale data'})")
    expect(field).to_have_value("Original")
    page.evaluate("void(request=fx.realReq)")
    act(cancel)
    expect(field).to_have_value("Original")

    # User edits during active dictation must remain. Separate final text
    # review is editable, and nothing is submitted by stopping.
    field.fill("Base")
    page.evaluate("fx.rate=44100")
    act(mic);page.wait_for_function("capture?.phase==='recording'")
    # Fractional resampling remainder survives split packets.
    page.evaluate("fx.samples(20001,.1);fx.samples(24099,.1);fx.samples(30870,0)")
    expect(field).to_have_value("Base "+TEST_TRANSCRIPT,timeout=25000)
    field.fill("My corrected draft")
    act(stop)
    review=page.get_by_role("dialog",name="Review dictation")
    expect(review).to_be_visible()
    expect(review.get_by_role("textbox",name="Transcribed text")).to_have_value(TEST_TRANSCRIPT)
    expect(field).to_have_value("My corrected draft")
    review.get_by_role("button",name="Keep current draft").click()
    expect(review).to_have_count(0)
    assert page.evaluate("!visibleMessages.length")
    field.fill("Typed before cancel")
    act(mic);page.wait_for_function("capture?.phase==='recording'")
    page.evaluate("fx.phrase()")
    expect(field).to_have_value("Typed before cancel "+TEST_TRANSCRIPT,timeout=25000)
    field.fill("Typed during dictation")
    act(cancel)
    expect(field).to_have_value("Typed during dictation")

    # Cloud-provider previews are unsupported, not deceptively marked live.
    field.fill("")
    page.evaluate("micConfig={...micConfig,cloud:true};cloudApproved=true;syncDictationUI()")
    act(mic);page.wait_for_function("capture?.phase==='recording'")
    expect(wave).to_have_attribute("aria-disabled","true")
    expect(wave).to_have_attribute("aria-pressed","false")
    page.evaluate("document.querySelector('#dictation-wave').click()")
    expect(wave).to_have_attribute("aria-pressed","false")
    act(cancel)
    page.evaluate("micConfig={...micConfig,cloud:false};syncDictationUI()")
    # TOD/call ownership must lock the regular dictation button on other chats.
    page.evaluate("window.oldCall=activeCall;activeCall={};syncDictationUI()")
    expect(mic).to_be_disabled()
    page.evaluate("activeCall=window.oldCall;syncDictationUI()")
    expect(mic).to_be_enabled()

    # Compact menu visibility, keyboard and desktop pointer traversal.
    plus=loc("#attach");more=loc("#more-composer-tools");submenu=loc("#secondary-composer-tools")
    act(plus);expect(submenu).to_be_hidden()
    if touch:
        act(more);expect(submenu).to_be_visible()
        act(more);expect(submenu).to_be_hidden()
    else:
        more.hover();expect(submenu).to_be_visible()
        if width>=960:
            assert submenu.evaluate("e=>e.matches(':popover-open')")
            rect=submenu.bounding_box()
            assert rect['x']>=0 and rect['x']+rect['width']<=width and rect['y']>=0 and rect['y']+rect['height']<=height
        submenu.get_by_role("button",name="Study and learn",exact=False).hover()
        expect(submenu).to_be_visible()
        loc("#attach-files").hover()
        expect(submenu).to_be_hidden(timeout=2500)
        more.focus();page.keyboard.press("ArrowRight")
        expect(submenu.get_by_role("button",name="Study and learn",exact=False)).to_be_focused()
        page.keyboard.press("ArrowLeft");expect(more).to_be_focused();expect(submenu).to_be_hidden()
    page.keyboard.press("Escape")
    expect(loc("#attachment-menu")).to_be_hidden()
    assert not page.evaluate("visibleMessages.length")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    print(f"PASS {width}x{height}: live utterance commit, genuine local WAV API, no duplicate Stop, fractional resampling, stale preview abort, edit/cancel protection, cloud unavailable, microphone exclusivity, nested desktop/touch tools",flush=True)


def run(viewports=((1363,936,False),(390,844,True),(320,640,True))):
    with TemporaryDirectory() as temp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(temp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        origin=f"http://127.0.0.1:{server.server_port}"
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h,touch in viewports:
                ctx=browser.new_context(viewport=dict(width=w,height=h),has_touch=touch,is_mobile=touch,service_workers="block",reduced_motion="reduce")
                blocked=[];errors=[]
                def guard(route):
                    if route.request.url.startswith(origin+"/"):return route.continue_()
                    blocked.append(route.request.url);return route.abort()
                ctx.route("**/*",guard);ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"email":f"live-{w}@example.test","name":"Fixture","password":secrets.token_urlsafe(20)}).ok
                page=ctx.new_page();page.set_default_timeout(45000)
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(origin,wait_until="domcontentloaded")
                exercise(page,w,h,touch)
                assert not blocked and not errors,(blocked,errors)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()


if __name__=="__main__":
    run()
