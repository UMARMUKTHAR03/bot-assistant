"""Real local workspace, synthetic PCM and shared test adapter only."""
import os
import secrets
import sys
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from playwright.sync_api import expect, sync_playwright
from tests.browser_workspace_entry import Quiet
from tests.browser_dictation_live import MEDIA
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs, TEST_TRANSCRIPT
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"guest/public-text-backend"))
from guest_api import GuestAPI
from public_mic import SpeechQuotaError

def exercise(page, calls, mode, touch, width, height):
    loc=page.locator;act=(lambda e:e.tap()) if touch else (lambda e:e.click())
    page.wait_for_function("() => (window.account && micConfig?.sharedFreeDictation && !input.disabled)")
    field=loc("#message");mic=loc("#mic");wave=loc("#dictation-wave")
    stop=loc("#dictation-confirm");cancel=loc("#dictation-cancel")
    # If CPU is not ready, declining consent cannot start microphone.
    page.evaluate("micConfig={...micConfig,ready:false};syncDictationUI()")
    expect(mic).to_be_enabled()
    page.once("dialog",lambda d:d.dismiss());act(mic)
    expect(loc("#mic-status")).to_contain_text("without consent")
    assert page.evaluate("capture===null && !fx.streams.length") and not calls
    page.evaluate("micConfig={...micConfig,ready:true};syncDictationUI()")
    # Declining external audio keeps server-local route, no Groq request.
    page.once("dialog",lambda d:d.dismiss())
    act(mic);page.wait_for_function("() => (capture?.phase==='recording' && !capture.sharedFree)")
    page.evaluate("fx.phrase()");expect(field).to_have_value(TEST_TRANSCRIPT)
    act(cancel);expect(field).to_have_value("");assert not calls
    # Opt in for exactly this recording, multilingual actual endpoint, one final.
    page.evaluate("window.prefs.speechLanguage='ta-IN';void 0")
    page.once("dialog",lambda d:d.accept())
    field.fill("Typed")
    act(mic);page.wait_for_function("() => (capture?.phase==='recording' && capture.sharedFree)")
    expect(loc("#dictation-preview-state")).to_have_text("Live draft on")
    page.evaluate("capture.lastPreviewAt=performance.now()-3000;fx.samples(fx.rate,.12)")
    expect(field).to_have_value("Typed தமிழ் உரை")
    assert calls[-1][1:]==(True,"ta")
    expect(loc("#send")).to_be_disabled()
    act(stop);expect(loc("#dictation-bar")).to_be_hidden();expect(field).to_have_value("Typed தமிழ் உரை")
    assert [c[1] for c in calls]==[True,False]
    assert not page.evaluate("visibleMessages.length")
    # An actual quota response is visible; no fallback or duplicate finals.
    field.fill("Keep")
    mode[0]="quota";page.evaluate("window.prefs.speechLanguage='en-US';void 0")
    page.once("dialog",lambda d:d.accept());act(mic)
    page.wait_for_function("() => (capture?.phase==='recording')")
    page.evaluate("capture.lastPreviewAt=performance.now()-3000;fx.samples(fx.rate,.12)")
    expect(loc("#mic-status")).to_contain_text("quota")
    expect(field).to_have_value("Keep")
    assert calls[-1][1:]==(True,"en")
    before=len(calls)
    page.evaluate("capture.lastPreviewAt=performance.now()-3000;fx.samples(fx.rate,.12)")
    assert len(calls)==before
    # Explicit stop performs final request; error stays visible, no fallback.
    act(stop);expect(loc("#dictation-bar")).to_be_hidden()
    expect(loc("#mic-status")).to_contain_text("limit")
    expect(field).to_have_value("Keep")
    assert len(calls)==before+1 and calls[-1][1:]==(False,"en")
    mode[0]="success"
    # No autosend; edits and hidden workspace cancel preserve typed text.
    page.once("dialog",lambda d:d.accept());act(mic)
    page.wait_for_function("() => (capture?.phase==='recording')")
    page.evaluate("capture.lastPreviewAt=performance.now()-3000;fx.samples(fx.rate,.12)")
    expect(field).to_have_value("Keep English transcript")
    field.fill("My edits")
    # Real view navigation with an active recording.
    if touch:act(loc("#sidebar-toggle"))
    act(loc("#sidebar-plugins-btn"));expect(loc("#plugins-view")).to_be_visible()
    page.wait_for_function("() => (capture===null && fx.streams.at(-1).stopped)")
    expect(field).to_have_value("My edits")
    if touch:act(loc("#plugins-view-back"))
    else:page.evaluate("closeSpaceView()")
    expect(loc(".chat")).to_be_visible()
    # Pending getUserMedia grant after hidden navigation is stopped.
    page.evaluate("""() => {
      fx.realGetUserMedia=navigator.mediaDevices.getUserMedia;
      Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:()=>new Promise(r=>fx.grant=r)});
      }""")
    page.once("dialog",lambda d:d.accept());act(mic)
    page.wait_for_function("() => (capture?.phase==='starting' && typeof fx.grant==='function')")
    if touch:act(loc("#sidebar-toggle"))
    act(loc("#sidebar-plugins-btn"));expect(loc("#plugins-view")).to_be_visible()
    page.wait_for_function("() => (capture===null)")
    page.evaluate("""()=>{const t={stopped:false,stop(){this.stopped=true},addEventListener(){}};fx.late=t;fx.grant({getTracks:()=>[t],getAudioTracks:()=>[t]});}""")
    page.wait_for_function("() => (fx.late.stopped)")
    if touch:act(loc("#plugins-view-back"))
    else:page.evaluate("closeSpaceView()")
    expect(loc(".chat")).to_be_visible()
    page.evaluate("Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:fx.realGetUserMedia});void 0")
    # Verified exact registry marks; no fake connection and no Gmail logo hoax.
    field.fill("Draft kept")
    act(loc("#attach"));menu=loc("#attachment-menu");expect(menu).to_be_visible()
    for key,path,reference in (
        ("google-drive","/plugin-reference/assets/google-drive.png","plugin_connector_1p_ab21a553bfbc81919ea8fd1858e3ffa7"),
        ("github","/plugin-reference/assets/github-mark.svg","plugin_connector_1p_1a69035c238881919c4190932b2df699")
    ):
        row=menu.locator(f"[data-composer-connector='{key}']")
        expect(row).to_contain_text("Service unavailable here")
        mark=row.locator(".composer-provider-mark")
        expect(mark).to_have_attribute("data-reference-id",reference)
        expect(mark).to_have_attribute("data-mark","publisher")
        expect(mark.locator("img")).to_have_attribute("src",path)
        page.wait_for_function("(p)=>[...document.images].some(i=>i.getAttribute('src')===p&&i.complete&&i.naturalWidth>0)",arg=path)
    expect(menu.locator("[data-composer-connector='gmail']")).to_be_hidden()
    b=menu.bounding_box();assert b['x']>=0 and b['x']+b['width']<=width+1 and b['y']>=0 and b['y']+b['height']<=height+1
    menu.locator("[data-composer-connector='github']").scroll_into_view_if_needed()
    if os.getenv("OXYGEN_TASK12_SCREENSHOTS"):
        page.screenshot(path=str(Path(os.environ["OXYGEN_TASK12_SCREENSHOTS"])/f"composer-{width}.png"))
    git=menu.locator("[data-composer-connector='github']");git.scroll_into_view_if_needed();act(git)
    dialog=loc("dialog[open]");expect(dialog).to_contain_text("Service unavailable")
    expect(dialog.locator("input[type=password]")).to_have_count(0)
    dialog.get_by_role("button",name="Close",exact=True).click()
    expect(field).to_have_value("Draft kept")
    assert not page.evaluate("visibleMessages.length")
    # TOD dictation cannot use shared cloud route and no connector shortcuts.
    if touch:act(loc("#sidebar-toggle"))
    act(loc("#dot-mode-btn"));page.wait_for_function("() => (activeThreadId==='dot')")
    assert not page.evaluate("sharedDictationAvailable()")
    act(loc("#attach"));expect(menu.locator("[data-composer-connector='github']")).to_be_hidden()
    print(f"PASS {width}x{height}: real signed-in shared speech, language, consent, quota/no fallback, edits and hidden/pending capture cleanup, verified provider marks/status, TOD scope",flush=True)

def run(viewports=((1363,936,False),(500,744,True),(390,844,True),(320,568,True))):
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
                blocked=[];errors=[];calls=[];mode=["success"]
                def speech(raw,preview,language="auto"):
                    calls.append((len(raw),preview,language))
                    if mode[0]=="quota":raise SpeechQuotaError()
                    return {"text":"தமிழ் உரை" if language=="ta" else "English transcript"}
                def guard(route):
                    if route.request.url.startswith(origin+"/"):return route.continue_()
                    blocked.append(route.request.url);return route.abort()
                ctx.route("**/*",guard);ctx.add_init_script(MEDIA)
                server.oxygen_unified=None
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"email":f"shared-{w}@example.test","name":"Fixture","password":secrets.token_urlsafe(20)}).ok
                guest=GuestAPI(origin,mic=(9600,1920000,192000,speech),draft_enabled=True,
                    workspace_dictation=True,local_test=True)
                server.oxygen_unified=SimpleNamespace(handle=guest.handle,guest_api=guest,guest=SimpleNamespace(assets={}))
                page=ctx.new_page();page.set_default_timeout(20000);page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(origin,wait_until="domcontentloaded")
                exercise(page,calls,mode,touch,w,h)
                assert not blocked and not errors,(blocked,errors)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()

if __name__=="__main__":
    run()
