"""Per-call opt-in, actual local web UI and HTTP, fake mic/playback. No hardware or external services."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Event, Thread
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs, TEST_TRANSCRIPT
from tests.browser_assistant_controls import call_options, MEDIA, Quiet, ready

class DelayedReply(MockAdapter):
    def __init__(self):
        self.entered, self.release = Event(), Event()

    def reply(self, messages, **kwargs):
        if kwargs.get("voice_call"):
            self.entered.set()
            if not self.release.wait(18): raise RuntimeError("local test gate timed out")
        return super().reply(messages, **kwargs)

CAPTURE = """() => {
    fx.plays=0;
    openMicrophone=async (device,current,samples)=>{
        if(!current()) return;
        fx.micStarts++;
        fx.samples=samples;
        device.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};
    };
    fx.turn=()=>{
        fx.samples(new Float32Array(16000).fill(.10));
        fx.samples(new Float32Array(16000));
    };
    // Exercise the production player pipeline without generating or playing audio.
    // Only its transport and audio device are substituted.
    fetchServerTtsBlob=async()=>new Blob(["fixture"],{type:"audio/wav"});
    HTMLMediaElement.prototype.play=function(){
        if(this===activeCall?.player) {
            fx.plays++; this.onplaying?.();
            if(fx.holdPlayback) fx.releasePlayback=()=>this.onended?.();
            else queueMicrotask(()=>this.onended?.());
        }
        return Promise.resolve();
    };
}"""

def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        model=DelayedReply()
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,model))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for width,height in [(1363,936),(390,844),(320,568)]:
                mobile=width<=672
                ctx=browser.new_context(viewport=dict(width=width,height=height),is_mobile=mobile,has_touch=mobile,service_workers="block")
                payloads,errors,external=[],[],[]
                def route(r):
                    if not r.request.url.startswith(origin+"/"):
                        external.append(r.request.url);return r.abort()
                    if r.request.url==origin+"/api/chat" and r.request.method=="POST":payloads.append(r.request.post_data_json)
                    return r.continue_()
                ctx.route("**/*",route);ctx.add_init_script(MEDIA)
                reg=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Call fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(17)})
                assert reg.ok
                p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
                dialogs=[]
                def dialog(d):
                    dialogs.append(d.message)
                    if d.type=="confirm" and d.message.startswith("Keep this TOD call"): d.accept()
                    else: d.dismiss()
                p.on("dialog",dialog)
                p.goto(origin,wait_until="domcontentloaded")
                ready(p,"window.account && !input.disabled && micConfig?.ready && profile?.name")
                p.evaluate(CAPTURE); l=p.locator
                act=(lambda el:el.tap()) if mobile else (lambda el:el.click())
                def sidebar():
                    if mobile:act(l("#sidebar-toggle"))
                def tod():
                    sidebar();act(l("#dot-mode-btn"))
                    ready(p,"activeThreadId==='dot' && !input.disabled && !document.querySelector('.chat').hidden")
                tod();act(l("#call-open"))
                ready(p,"activeCall?.connected && activeCall.background && activeCall.phase==='Listening'")
                assert len(dialogs)==1 and "mute or end" in dialogs[0]
                session=p.evaluate("activeCall.id")
                def hidden_panels():
                    for selector in ("#call-panel","#call-bar","#transcript-pane","#call-docked-profile",".dot-call-secondary","#side-rail"):
                        expect(l(selector)).to_be_hidden()
                    assert p.evaluate("!document.body.classList.contains('call-active') && !handleCallText && !activeCall.suspended")
                    assert p.evaluate("activeCall.id")==session
                    expect(l("#dot-mode-btn #sidebar-call-dot")).not_to_have_attribute("hidden","")
                    assert l(".sidebar-call-dot").count()==1
                    assert "TOD call active" in p.title()
                for opener,target,back in [
                    ("#sidebar-plugins-btn","#plugins-view","#plugins-view-back"),
                    ("#sidebar-space-btn","#space-view",'#space-view button[aria-label="Back to chat"]'),
                    ("#settings-open","#full-settings-view","#full-settings-back"),
                ]:
                    starts=p.evaluate("fx.micStarts")
                    sidebar();act(l(opener));expect(l(target)).to_be_visible();hidden_panels()
                    ready(p,"activeCall.device && activeCall.phase==='Listening'")
                    if l(back).is_visible():act(l(back))
                    else:act(l("#dot-mode-btn"))
                    ready(p,"!!handleCallText && activeCall.phase==='Listening' && callViewVisible(activeCall)")
                    expect(l("#call-panel")).to_be_visible()
                    assert starts==p.evaluate("fx.micStarts"),"navigation silently restarted the microphone"
                # Start speaking in a different chat; the actual local HTTP
                # transcription and reply must still be addressed to TOD.
                sidebar();act(l("#new-chat-btn"));ready(p,"activeThreadId==='__draft__' && !input.disabled");hidden_panels()
                expect(l("#mic")).to_be_disabled()  # one stream at a time; no cross-mic recording.
                model.release.clear();model.entered.clear();p.evaluate("fx.turn()")
                ready(p,"activeCall?.phase==='Thinking'")
                ready(p,"!!pendingReply")
                assert all(x.get_attribute("hidden") is not None for x in l(".assistant-thinking").all())
                # Browser-visibility event fixture; OS background suspension and
                # physical microphone availability are outside this test.
                p.evaluate("""()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});
                    document.dispatchEvent(new Event('visibilitychange'));}""")
                hidden_panels();model.release.set()
                ready(p,"fx.plays>0 && activeCall?.phase==='Listening' && !activeCall.work")
                assert p.evaluate("activeCall.lines.map(x=>x.content)")==[TEST_TRANSCRIPT,"Mock reply: "+TEST_TRANSCRIPT]
                assert not p.evaluate("visibleMessages.some(x=>x.content.includes('simulated transcription'))")
                assert payloads[-1]["threadId"]=="dot" and payloads[-1]["voice"]["session"]==session and "frame" not in payloads[-1]
                p.evaluate("""()=>{delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));}""")
                l("#message").fill("Ordinary separate draft");act(l("#send"))
                ready(p,"visibleMessages.some(x=>x.content==='Mock reply: Ordinary separate draft')")
                assert payloads[-1]["threadId"]=="__draft__" and "voice" not in payloads[-1]
                hidden_panels();tod()
                call_options(p,act);act(l("#live-transcript"))
                expect(l("#transcript-pane")).to_contain_text(TEST_TRANSCRIPT)
                act(l("#transcript-close"))
                if mobile:act(l("#call-restore"))
                # Mute/reopen works from the owning control; an already active
                # playback must be cancelled immediately through the keyboard
                # escape hatch from an unrelated page, even after a delayed callback.
                act(l("#call-mute"));ready(p,"activeCall.muted && !activeCall.device")
                assert "TOD call muted" in p.title()
                act(l("#call-mute"));ready(p,"!activeCall.muted && activeCall.phase==='Listening'")
                sidebar();act(l("#new-chat-btn"));ready(p,"activeThreadId==='__draft__'");hidden_panels()
                p.keyboard.press("Alt+Shift+m");ready(p,"activeCall.muted && !activeCall.device")
                p.keyboard.press("Alt+Shift+m");assert p.evaluate("activeCall.muted")
                tod();act(l("#call-mute"));ready(p,"!activeCall.muted && activeCall.phase==='Listening'")
                p.evaluate("fx.holdPlayback=true; fx.turn()");ready(p,"typeof fx.releasePlayback==='function'")
                sidebar();act(l("#new-chat-btn"));ready(p,"activeThreadId==='__draft__'");hidden_panels()
                plays=p.evaluate("fx.plays");p.keyboard.press("Alt+Shift+e");ready(p,"activeCall===null && fx.micStarts===fx.micStops")
                p.evaluate("fx.releasePlayback()")
                assert p.evaluate("fx.plays")==plays
                expect(l("#dot-mode-btn #sidebar-call-dot")).to_have_attribute("hidden","")
                assert "TOD call active" not in p.title()
                detail=ctx.request.get(origin+"/api/calls/"+session).json()
                assert any(m["content"]==TEST_TRANSCRIPT for m in detail["messages"]),detail
                if not mobile:
                    # Even with background enabled the *first* permission grant
                    # must complete inside the initiating, visible TOD page.
                    tod()
                    p.evaluate("""()=>{fx.normalOpen=openMicrophone;fx.lateStopped=0;
                        openMicrophone=async(device,current)=>new Promise(resolve=>{
                            fx.grant=()=>{if(current())throw Error('stale microphone grant accepted');
                                fx.lateStopped++;resolve();};
                        });}""")
                    act(l("#call-open"));ready(p,"!!fx.grant && !activeCall.connected && activeCall.background")
                    p.evaluate("""()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'));}""")
                    ready(p,"activeCall===null");p.evaluate("fx.grant()");ready(p,"fx.lateStopped===1")
                    p.evaluate("""()=>{delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));openMicrophone=fx.normalOpen;}""")
                    act(l("#call-open"));ready(p,"activeCall?.connected")
                    p.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide'))")
                    ready(p,"!activeCall && fx.micStarts===fx.micStops")
                    # Retiring an owner must discard, never restore a previous
                    # owner's unsent private draft or write a recap for it.
                    act(l("#call-open"));ready(p,"activeCall?.connected")
                    p.evaluate("""()=>{activeCall.queuedText={id:'owner-test',text:'Previous private draft'};
                        activeCall.context='retired-fixture';syncCallContext();}""")
                    ready(p,"!activeCall && fx.micStarts===fx.micStops && !displacedCallDrafts.size")
                    assert p.locator("#message").input_value()==""
                # A second tab logging out invalidates this document and stops
                # its active mic; no private transcript may enter another account.
                tod();act(l("#call-open"));ready(p,"activeCall?.connected")
                alt=ctx.new_page();alt.goto(origin,wait_until="domcontentloaded");ready(alt,"!!window.account && !input.disabled")
                p.evaluate("""()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'));}""")
                assert alt.evaluate("""async()=>{const r=await workspaceFetch('/auth/logout',{method:'POST'});return r.ok}""")
                ready(p,"workspaceSessionBlocked && !activeCall && fx.micStarts===fx.micStops")
                assert not external and not errors,(external,errors)
                print(f"PASS {width}x{height}: per-call consent, same microphone across Plugins/Space/Settings/New Chat, synthetic tab visibility, real local voice request and private persistence, delayed mocked output, accessible mute/end, no reply spill, cross-tab logout",flush=True)
                ctx.close()
            browser.close()
        finally:
            model.release.set();server.shutdown();server.server_close()

if __name__=="__main__":run()
