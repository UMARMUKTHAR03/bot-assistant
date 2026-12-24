"""Real Chromium controls, synthetic account, injected microphone; no hardware or providers."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from tests.browser_assistant_controls import Quiet, MEDIA, CONTROLS, ready
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TranscriptionJobs, TestTranscriptionAdapter

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010804000000"
    "b51c0c020000000b4944415478da6364f80f00010501012718e3660000000049454e44ae426082"
)


def exercise(page, mobile):
    loc = page.locator
    def proof(suffix):
        directory=os.getenv("OXYGEN_NATIVE_VOICE_PROOF")
        if directory:
            path=Path(directory)
            path.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(path/(("phone" if mobile else "desktop")+"-"+suffix+".png")),animations="disabled")
    act = lambda el: el.tap() if mobile else el.click()
    ready(page, "window.account && !document.querySelector('#message').disabled && typeof window.openSkydive==='function'")
    page.evaluate("() => {" + CONTROLS + "}")
    page.evaluate("""() => {
      window.prefs.voice='Fixture chat';window.prefs.dotVoice='Fixture dot';
      Object.defineProperty(window.speechSynthesis,'getVoices',{configurable:true,value:()=>[
         {voiceURI:'Fixture chat',lang:'en-US',localService:true},
         {voiceURI:'Fixture dot',lang:'en-US',localService:true}
      ]});
    }""")
    def playback(expected):
        actual = page.evaluate("""async () => {
            const Original=window.SpeechSynthesisUtterance, originalSpeak=speech.speak;
            const originalServer=speakViaServerTts;
            let selected='';
            try {
                window.SpeechSynthesisUtterance=class { constructor(text){this.text=text;} };
                speech.speak=u=>{selected=u.voice.voiceURI;u.onstart();u.onend()};
                speakViaServerTts=async ()=>{selected='server fallback';return '';};
                const text='Hello';
                await speakCallSentence(text,callVoice(text),new AbortController().signal,()=>{});
                return selected;
            } finally {
                window.SpeechSynthesisUtterance=Original;
                speech.speak=originalSpeak;
                speakViaServerTts=originalServer;
            }
        }""")
        assert actual==expected,(actual,expected)

    panel = loc("#call-panel")
    act(loc("#voice-shortcut"))
    ready(page, "activeCall?.phase==='Listening'")
    assert page.evaluate("activeCall.mode==='voice' && activeThreadId!=='dot' && callVoice('Hello').voiceURI==='Fixture chat'")
    playback("Fixture chat")
    expect(panel).to_have_attribute("data-mode", "voice")
    expect(loc("#call-title")).to_have_text("Voice", use_inner_text=True)
    expect(loc("#call-panel .voice-orb")).to_be_visible()
    expect(loc("#profile-avatar .cloud-avatar")).to_be_hidden()
    assert page.evaluate("fx.micStarts===1")
    proof("standard-voice")
    act(loc("#call-mute"))
    ready(page, "activeCall.muted && !activeCall.device")
    expect(loc("#call-mute")).to_have_attribute("aria-pressed", "true")
    if mobile:
        assert panel.bounding_box()["width"] == 390
        assert panel.evaluate("e=>getComputedStyle(e).backgroundColor") == "rgb(10, 11, 12)"
        # Open existing chat rather than duplicating drafts inside the voice surface.
        act(loc("#voice-open-chat"))
        expect(loc("#call-bar")).to_be_visible()
        assert page.evaluate("activeCall.mode==='voice' && activeCall.minimized")
        loc("#message").fill("preserve this draft")
        act(loc("#call-restore"))
        expect(loc("#call-panel .voice-orb")).to_be_visible()
        act(loc("#call-minimize"))
        expect(loc("#message")).to_have_value("preserve this draft")
        act(loc("#call-restore"))
    else:
        expect(loc("#voice-open-chat")).to_be_hidden()
    act(loc("#call-end"))
    ready(page, "activeCall===null")
    expect(panel).to_be_hidden()
    assert page.evaluate("fx.micStops===1")
    if mobile:
        expect(loc("#message")).to_have_value("preserve this draft")
        loc("#message").fill("")
        loc("#message").blur()
        act(loc("#sidebar-toggle"))
        act(loc("#dot-mode-btn"))
    else:
        act(loc("#dot-mode-btn"))
    ready(page, "activeThreadId==='dot' && !input.disabled")
    if mobile:
        # Camera and photo picker are explicit, and choosing files only attaches
        # draft bytes. Do not use an actual camera or transfer any external media.
        act(loc("#attach"))
        expect(loc("#dot-attach-camera")).to_be_visible()
        expect(loc("#dot-attach-photos")).to_be_visible()
        expect(loc("#attach-files")).to_contain_text("Files")
        proof("dot-attachments")
        with page.expect_file_chooser() as chosen:
            act(loc("#dot-attach-camera"))
        camera = chosen.value
        assert camera.element.get_attribute("capture") == "environment"
        assert "image/jpeg" in camera.element.get_attribute("accept")
        camera.set_files({"name":"camera.png","mimeType":"image/png","buffer":PNG})
        expect(loc("#selected-files")).to_contain_text("camera.png")
        assert page.evaluate("selectedFiles.length===1")
        act(loc("#selected-files button[aria-label='Remove camera.png']"))
        act(loc("#attach"))
        with page.expect_file_chooser() as chosen:
            act(loc("#dot-attach-photos"))
        photos = chosen.value
        assert photos.is_multiple()
        photos.set_files({"name":"chosen.png","mimeType":"image/png","buffer":PNG})
        expect(loc("#selected-files")).to_contain_text("chosen.png")
        act(loc("#selected-files button[aria-label='Remove chosen.png']"))
        # Late native results after navigation cannot attach to the new thread.
        act(loc("#attach"))
        with page.expect_file_chooser() as chosen:
            act(loc("#dot-attach-photos"))
        late = chosen.value
        act(loc("#dot-new-chat"))
        ready(page, "activeThreadId!=='dot' && !input.disabled")
        try:
            late.set_files({"name":"late.png","mimeType":"image/png","buffer":PNG})
        except Exception:
            pass  # Detached picker is rejected by some engines.
        assert page.evaluate("selectedFiles.length===0")
        # Dot tab / switch is a public action and the camera was not accessed.
        act(loc(".phone-tabs").get_by_role("button",name="TOD",exact=True))
        ready(page, "activeThreadId==='dot' && !input.disabled")
    # Reboot, deletion and pause reset the session generation without navigating away.
    # A pending file chooser must be invalidated even if the same thread is
    # still visible. A resumed session is not the session that opened it.
    for selector, action in ([("#attach-files", "reboot"), ("#dot-attach-photos", "pause"), ("#attach-files", "delete"), ("#dot-attach-photos", "delete")] if mobile else [("#attach-files", "reboot")]):
        generation,epoch = page.evaluate("[assistantGeneration,threadEpoch]")
        act(loc("#attach"))
        with page.expect_file_chooser() as chosen:
            act(loc(selector))
        stale = chosen.value
        act(loc("#assistant-menu summary"))
        if action in ("reboot", "delete"):
            act(loc("#assistant-menu [aria-controls=assistant-menu-advanced]"))
        act(loc("#assistant-menu [data-assistant-action="+action+"]"))
        if action == "reboot":
            act(loc("#assistant-dialog-submit"))
        elif action == "delete":
            # Only the disposable synthetic account is deleted.
            loc("#assistant-edit").fill("DELETE")
            act(loc("#assistant-dialog-submit"))
        else:
            ready(page,"assistantPaused")
            act(loc("#resume-composer"))
        ready(page,f"assistantGeneration>{generation} && !assistantPaused && !input.disabled")
        assert page.evaluate("activeThreadId")=="dot"
        assert page.evaluate("threadEpoch")==epoch, "Fixture must exercise same-thread reset"
        stale.set_files({"name":"old-session.png","mimeType":"image/png","buffer":PNG})
        assert page.evaluate("selectedFiles.length===0")
        expect(loc("#selected-files")).not_to_contain_text("old-session.png")
    act(loc("#call-open"))
    ready(page, "activeCall?.phase==='Listening'")
    assert page.evaluate("activeCall.mode==='dot' && callVoice('Hello').voiceURI==='Fixture dot'")
    playback("Fixture dot")
    # Legacy preferences inherit the old chosen voice until an explicit Dot
    # selection, while an explicit empty choice means default local/server.
    page.evaluate("window.prefs.dotVoice=null")
    playback("Fixture chat")
    page.evaluate("window.prefs.dotVoice=''")
    playback("server fallback")
    page.evaluate("window.prefs.dotVoice='Fixture dot'")
    expect(panel).to_have_attribute("data-mode","dot")
    expect(loc("#call-title")).to_have_text("TOD", use_inner_text=True)
    expect(loc("#call-panel .voice-orb")).to_be_hidden()
    expect(loc("#profile-avatar .cloud-avatar")).to_be_visible()
    proof("dot-call")
    if mobile:
        assert panel.evaluate("e=>getComputedStyle(e).backgroundImage")=="none"
        assert loc("#call-panel .call-controls button:visible").count()==2
        expect(loc("#call-panel [data-audio]")).to_have_count(0)
        expect(loc("#call-cc")).to_be_hidden()
        expect(loc("#call-cc")).to_have_attribute("aria-pressed","false")
        end = loc("#call-end").bounding_box()
        mute = loc("#call-mute").bounding_box()
        assert mute["x"] < end["x"],(end,mute)
    act(loc("#call-mute"))
    ready(page, "activeCall.muted && !activeCall.device")
    act(loc("#call-end"))
    ready(page, "activeCall===null")
    assert page.evaluate("fx.micStarts===2 && fx.micStops===2 && !input.disabled")
    print("PASS", "phone" if mobile else "desktop", "distinct Voice/Dot + separate real voice choice + cleanup")


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        origin=f"http://127.0.0.1:{server.server_port}"
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"), args=["--disable-background-networking"])
            for mobile,size in [(True,{"width":390,"height":844}),(False,{"width":1366,"height":768})]:
                ctx=browser.new_context(viewport=size,is_mobile=mobile,has_touch=mobile,service_workers="block",reduced_motion="reduce")
                blocked=[];errors=[]
                def route(r):
                    if r.request.url.startswith(origin+"/"):
                        return r.continue_()
                    blocked.append(r.request.url)
                    return r.abort()
                ctx.route("**/*",route)
                ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(17)}).ok
                page=ctx.new_page();page.set_default_timeout(12000);page.set_default_navigation_timeout(30000);page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(origin,wait_until="domcontentloaded")
                exercise(page,mobile)
                assert not blocked and not errors,(blocked,errors)
                ctx.close()
            browser.close()
        finally:
            server.shutdown(); server.server_close()


if __name__=="__main__":
    run()
