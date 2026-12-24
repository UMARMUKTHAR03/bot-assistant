"""TOD call navigation, privacy and brand regression against a real local server.
Uses disposable accounts and injected microphone; never uses physical media or an external provider.
"""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright

from tests.browser_assistant_controls import call_options, Quiet, MEDIA, ready
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs


def run():
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(Path(temp), lambda path: Chat(path, MockAdapter()))
        server.local_personal_keys = False
        Thread(target=server.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}"
        try:
            browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"), args=["--disable-background-networking"])
            for width, height in ((1363, 936), (390, 844), (320, 568)):
                mobile = width <= 672
                ctx = browser.new_context(viewport=dict(width=width,height=height), is_mobile=mobile, has_touch=mobile, service_workers="block")
                errors, blocked, payloads = [], [], []
                def route(req):
                    if req.request.url.startswith(origin+"/"):
                        if req.request.url == origin+"/api/chat" and req.request.method == "POST":
                            payloads.append(req.request.post_data_json)
                        return req.continue_()
                    blocked.append(req.request.url)
                    return req.abort()
                ctx.route("**/*", route)
                ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin+"/auth/register", headers={"Origin": origin}, data={
                    "name": "TOD fixture", "email": secrets.token_hex(8)+"@example.test", "password": secrets.token_urlsafe(17)}).ok
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(origin, wait_until="domcontentloaded")
                ready(page, "window.account && !input.disabled && micConfig?.ready && profile?.name")
                page.evaluate("""() => {fx.actualOpenMicrophone=openMicrophone;openMicrophone=async (session,valid,onSamples)=>{
                    if (!valid()) return;
                    if (fx.rejectCall) {fx.rejectCall=false;throw new DOMException("Fixture denied","NotAllowedError");}
                    fx.micStarts++;
                    fx.samples=onSamples;
                    session.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};
                };fx.syntheticOpenMicrophone=openMicrophone;}""")
                loc=page.locator
                act=(lambda el:el.tap()) if mobile else (lambda el:el.click())
                # Brand remains transparent and independent; profile artwork is separate.
                expect(loc(".sidebar-brand")).to_have_text("ChatTPG")
                expect(loc(".sidebar-brand-independence")).to_have_count(0)
                expect(loc("#dot-mode-btn .sidebar-dot-icon use")).to_have_attribute("href", "#icon-dod-launcher")
                expect(loc("#profile-identity [data-assistant-avatar]")).to_have_attribute("href", "#icon-cloud")
                if mobile: act(loc("#sidebar-toggle"))
                act(loc("#dot-mode-btn"))
                ready(page, "activeThreadId==='dot' && !input.disabled")
                expect(loc("#profile-identity [data-assistant-name]")).to_have_text("TOD")
                expect(loc("#sidebar-call-dot")).to_have_attribute("hidden","")
                # A pending browser permission belongs to the original view.
                # Use the real openMicrophone path, with a delayed fake media
                # grant; a late stream must be stopped before any capture worklet
                # can attach after leaving and returning to TOD.
                page.evaluate("""() => {
                    openMicrophone=fx.actualOpenMicrophone;
                    fx.latePermissionStops=0;
                    Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:()=>new Promise(resolve=>{
                        fx.grantLateMic=()=>resolve({getTracks:()=>[{stop:()=>fx.latePermissionStops++}]});
                    })});
                }""")
                act(loc("#call-open"))
                ready(page,"typeof fx.grantLateMic==='function' && activeCall && !activeCall.connected")
                if mobile: act(loc("#sidebar-toggle"))
                act(loc("#sidebar-plugins-btn"))
                expect(loc("#plugins-view")).to_be_visible()
                ready(page,"activeCall===null")
                expect(loc("#call-panel")).to_be_hidden();expect(loc("#sidebar-call-dot")).to_be_hidden()
                if mobile: act(loc("#plugins-view-back"))
                else: act(loc("#dot-mode-btn"))
                ready(page,"activeThreadId==='dot' && !document.querySelector('.chat').hidden")
                page.evaluate("fx.grantLateMic()")
                ready(page,"fx.latePermissionStops===1 && activeCall===null")
                page.evaluate("() => {openMicrophone=fx.syntheticOpenMicrophone;}")
                page.evaluate("fx.rejectCall=true")
                act(loc("#call-open"))
                ready(page, "activeCall?.phase==='Microphone unavailable'")
                expect(loc("#sidebar-call-dot")).to_have_attribute("hidden","")
                expect(loc("#call-detail")).to_contain_text("Allow microphone access")
                act(loc("#call-end"))
                ready(page,"activeCall===null")
                assert page.evaluate("fx.micStarts===0")
                act(loc("#call-open"))
                ready(page, "activeCall?.phase==='Listening' && activeCall.connected")
                session = page.evaluate("activeCall.id")
                expect(loc("#sidebar-call-dot")).not_to_have_attribute("hidden","")
                if not mobile:
                    act(loc("#sidebar-close-btn"))
                    expect(loc("#sidebar-call-dot")).to_be_visible()
                    assert loc("#sidebar-call-dot .sidebar-call-label").evaluate("(el)=>el.getBoundingClientRect().width<=1 && el.getBoundingClientRect().height<=1")
                    act(loc("#sidebar-close-btn"))
                # Same session but no invisible recording/playback, call HUD, badge,
                # callbacks or draft leakage when another workspace view is opened.
                def no_tod_surface():
                    for selector in ("#call-panel","#call-bar","#sidebar-call-dot","#transcript-pane",
                                     "#call-docked-profile",".dot-call-secondary","#side-rail"):
                        expect(loc(selector)).to_be_hidden()
                    expect(loc("#dot-mode-btn")).not_to_have_attribute("data-active-call","")
                    assert page.evaluate("!document.body.classList.contains('call-active') && !document.body.classList.contains('dot-call-active')")
                    assert page.evaluate("activeCall?.suspended && !activeCall.device && !handleCallText")
                    assert page.evaluate("activeCall.id") == session
                def sidebar():
                    if mobile: act(loc("#sidebar-toggle"))
                def return_from(view, back):
                    if loc(back).is_visible(): act(loc(back))
                    else: act(loc("#dot-mode-btn"))
                    ready(page, "activeThreadId==='dot' && !activeCall.suspended && activeCall.phase==='Listening'")
                    expect(loc("#call-panel")).to_be_visible()
                    expect(loc("#sidebar-call-dot")).not_to_have_attribute("hidden","")
                    assert page.evaluate("activeCall.id") == session
                # Leave with a transcript already visible; return must restore call,
                # never expose the old transcript in a different workspace surface.
                page.evaluate("recordSpeech(activeCall,'assistant','private TOD fixture transcript')")
                call_options(page,act);act(loc("#live-transcript"))
                expect(loc("#transcript-pane")).to_be_visible()
                expect(loc("#transcript-pane")).to_contain_text("private TOD fixture transcript")
                if mobile:
                    # The narrow full-screen transcript is a modal-like pane:
                    # its real control first closes it, then restore the call
                    # and navigate through the visible sidebar.
                    act(loc("#transcript-close"));act(loc("#call-restore"))
                    expect(loc("#call-panel")).to_be_visible()
                for opener, view, back in [
                    ("#sidebar-plugins-btn","#plugins-view","#plugins-view-back"),
                    ("#sidebar-space-btn","#space-view",'#space-view button[aria-label="Back to chat"]'),
                    ("#settings-open","#full-settings-view","#full-settings-back"),
                ]:
                    sidebar();act(loc(opener))
                    expect(loc(view)).to_be_visible()
                    no_tod_surface()
                    assert not loc(view).get_by_text("private TOD fixture transcript").count()
                    # A late synthetic callback cannot restore the indicator or HUD
                    # even if it arrives while the same dot thread remains selected.
                    page.evaluate("showCall(activeCall,'Listening','private TOD delayed status');renderLiveTranscript(activeCall)")
                    no_tod_surface()
                    return_from(view,back)
                # Explicit response action is scoped to its call thread. Simulate a
                # delayed provider stream and callback after leaving; no playback,
                # late transcript or badge is permitted in normal chat.
                page.evaluate("""() => {
                    window.fixtureVoiceResult=null; window.fixturePlayback=0;
                    sendVoiceReply=(text,voice,signal,current,onEvent)=>new Promise(resolve=>{
                        window.fixtureVoiceResult=()=>{onEvent({fragment:'Private delayed voice response.'});resolve('Private delayed voice response.');};
                    });
                    speakCallSentence=async()=>{window.fixturePlayback++;return '';};
                    transcribeRecording=async()=>({outcome:'transcript',text:'Private call-only prompt'});
                    fx.samples(new Float32Array(16000).fill(.15));
                    fx.samples(new Float32Array(16000));
                }""")
                ready(page,"typeof fixtureVoiceResult==='function'")
                sidebar();act(loc("#new-chat-btn"))
                ready(page, "activeThreadId==='__draft__' && !input.disabled && !handleCallText")
                no_tod_surface()
                page.evaluate("fixtureVoiceResult()")
                ready(page,"!activeCall.work && !activeCall.pendingSpeech")
                assert page.evaluate("fixturePlayback===0")
                assert not page.evaluate("activeCall.lines.some(m=>m.content.includes('Private delayed voice response'))")
                assert not page.evaluate("visibleMessages.some(m=>m.content.includes('Private call-only prompt'))")
                expect(loc("#mic")).to_be_enabled()
                loc("#message").fill("This belongs only to the new chat")
                act(loc("#send"))
                ready(page, "visibleMessages.some(m=>m.content==='Mock reply: This belongs only to the new chat')")
                assert payloads and payloads[-1]["threadId"] == "__draft__" and "voice" not in payloads[-1], payloads
                no_tod_surface()
                sidebar();act(loc("#dot-mode-btn"))
                ready(page, "activeThreadId==='dot' && !!handleCallText && activeCall.phase==='Listening'")
                assert page.evaluate("activeCall.id") == session
                assert not page.evaluate("visibleMessages.some(m=>m.content==='This belongs only to the new chat')")
                expect(loc("#sidebar-call-dot")).not_to_have_attribute("hidden","")
                # Persist a real fixture voice turn under this exact session so
                # the subsequent owner-isolation assertion isn't only checking
                # a nonexistent record.
                completed=str(uuid4())
                result=ctx.request.post(origin+"/api/chat",headers={"Origin":origin},data={
                    "message":"Private persisted TOD turn", "voice":{"session":session,"turn":completed},"threadId":"dot"})
                assert result.ok,result.text()
                page.evaluate("id=>activeCall.completedVoiceTurns.push(id)",completed)
                act(loc("#call-end"))
                ready(page, "activeCall===null && fx.micStarts===fx.micStops")
                expect(loc("#sidebar-call-dot")).to_have_attribute("hidden","")
                expect(loc("#call-panel")).to_be_hidden()
                expect(loc("#call-bar")).to_be_hidden()
                # A distinct disposable account cannot access the completed call.
                other=browser.new_context(service_workers="block")
                assert other.request.post(origin+"/auth/register",headers={"Origin":origin},data={
                    "name":"Second fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(17)}).ok
                owner_detail=ctx.request.get(origin+"/api/calls/"+session).json()
                assert any(m["content"]=="Private persisted TOD turn" for m in owner_detail["messages"])
                other_detail=other.request.get(origin+"/api/calls/"+session)
                # Unknown sessions are intentionally non-enumerating, with an
                # empty transcript (not necessarily an HTTP error).
                assert other_detail.status in (400,403,404) or other_detail.json()["messages"]==[]
                other.close()
                assert not blocked and not errors,(blocked, errors)
                print(f"PASS {width}x{height}: independent branding, TOD-only call UI across workspace views, suspended media, delayed response isolation, restore/end and owner checks", flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    run()
