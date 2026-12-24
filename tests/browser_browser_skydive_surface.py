"""Scoped desktop/touch Dot browser and Skydive fixture. No outside browsing or hardware."""
from functools import partial
from io import BytesIO
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from PIL import Image, ImageDraw
from playwright.sync_api import expect, sync_playwright
from tests.browser_assistant_controls import Quiet, MEDIA, CONTROLS, ready
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs, TEST_TRANSCRIPT

def fixture_image(kind):
    f=BytesIO()
    img=Image.new("RGB",(800,600),"#e4ebf7")
    d=ImageDraw.Draw(img)
    d.rectangle((20,20,780,70),fill="#bfd1eb")
    d.rectangle((45,110,340,240),fill="#d1def4")
    d.rectangle((390,110,755,240),fill="#c2dcbf")
    d.text((45,38),"Synthetic browser preview (local fixture)",fill="#152942")
    d.text((70,150),"Fixture control A",fill="#152942")
    d.text((410,150),"Fixture control B",fill="#152942")
    img.save(f,format=kind)
    return f.getvalue()

def exercise(browser,origin,width,height):
    phone=width<=672
    ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=phone,is_mobile=phone,
                            service_workers="block",reduced_motion="reduce")
    outside=[]; errors=[]; frame_headers=[]; requests=[]; fail=[True]
    def route(r):
        if r.request.url==origin+"/api/browser/frame.jpg":
            frame_headers.append(r.request.headers.get("x-oxygen-workspace-context"))
            if fail[0]:return r.fulfill(status=404,body="fixture browser image unavailable")
            return r.fulfill(status=200,content_type="image/jpeg",body=fixture_image("JPEG"))
        if r.request.url==origin+"/api/skydive":
            requests.append(r.request.post_data_json)
            return r.fulfill(json={"answer":"Fixture guidance.","points":[{"label":"Fixture A","x":25,"y":25}]})
        if r.request.url.startswith(origin+"/"):return r.continue_()
        if r.request.url.startswith("blob:"):return r.continue_()
        outside.append(r.request.url);return r.abort()
    ctx.route("**/*",route);ctx.add_init_script(MEDIA.replace("const originalPlay=HTMLMediaElement.prototype.play;", "const originalPlay=window.fixtureOriginalPlay=HTMLMediaElement.prototype.play;"))
    assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
        data={"name":"Skydive QA","email":secrets.token_hex(6)+"@example.test","password":secrets.token_urlsafe(18)}).ok
    page=ctx.new_page();page.set_default_timeout(9000);page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(origin,wait_until="domcontentloaded");ready(page,"window.account&&!document.querySelector('#message').disabled&&typeof window.openSkydive==='function'&&micConfig?.ready")
    page.evaluate("() => {"+CONTROLS+"}")
    page.evaluate("""() => {openMicrophone=async(session, valid, samples)=>{if(!valid())return;fx.micStarts++;fx.samples=samples;session.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};};}""")
    loc=page.locator;go=lambda element:element.tap() if phone else element.click()
    def proof(name):
        dest=os.getenv("OXYGEN_TASK9_SCREENSHOTS")
        if dest:
            path=Path(dest);path.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=path/f"{width}-{name}.png",animations="disabled")
    def inside(element):
        b=element.bounding_box()
        assert b and b["x"]>=-.5 and b["y"]>=-.5 and b["x"]+b["width"]<=width+.5 and b["y"]+b["height"]<=height+.5,b
    if phone:go(loc(".phone-tabs").get_by_role("button",name="TOD",exact=True))
    else:go(loc("#dot-mode-btn"))
    go(loc("#assistant-menu summary"));go(loc("#assistant-computer"))
    expect(loc("#browser-control-bar")).to_be_visible()
    expect(loc("#browser-frame-note")).to_contain_text("image unavailable")
    expect(loc("#browser-live-img")).to_be_hidden();proof("browser-missing")
    assert frame_headers and all(frame_headers),frame_headers
    fail[0]=False
    expect(loc("#browser-live-img")).to_be_visible()
    ready(page,"document.querySelector('#browser-live-img').naturalWidth===800")
    assert page.evaluate("document.querySelector('#browser-live-img').src.startsWith('blob:')")
    expect(loc("#browser-frame-note")).to_be_hidden()
    proof("browser-active");inside(loc("#browser-close"))
    if not phone:
        go(loc("#browser-expand"));expect(loc("#browser-expand")).to_have_attribute("aria-pressed","true")
        proof("browser-expanded")
        go(loc("#browser-expand"))
    go(loc("#browser-takeover"));expect(loc("#browser-control-label")).to_have_text("You have control")
    expect(loc("#browser-mode-note")).to_be_visible();expect(loc("#browser-type-form")).to_be_hidden()
    proof("browser-hosted-control")
    go(loc("#browser-takeover"));expect(loc("#browser-control-label")).to_have_text("Assistant mode")
    # A capable local fixture may expose text entry only while the owner has
    # control. Hosted reading restrictions above remain unchanged.
    page.evaluate("fx.state.restricted=false")
    expect(loc("#browser-mode-note")).to_be_hidden()
    go(loc("#browser-takeover"));expect(loc("#browser-type-form")).to_be_visible()
    loc("#browser-type-input").fill("Fixture text")
    go(loc("#browser-type-form button"));ready(page,"fx.actions.includes('type')")
    go(loc("#browser-takeover"));expect(loc("#browser-type-form")).to_be_hidden()
    page.evaluate("fx.state.restricted=true");expect(loc("#browser-mode-note")).to_be_visible()
    go(loc("#browser-options summary"));expect(loc("#browser-save-frame")).to_be_enabled()
    assert not loc("#browser-save-frame").get_attribute("href")
    go(loc("#browser-close"))
    expect(loc("#browser-pane")).to_be_hidden()
    assert loc("#browser-live-img").get_attribute("src") is None
    go(loc("#assistant-menu summary"));go(loc("#assistant-computer"))
    expect(loc("#browser-live-img")).to_be_visible()
    go(loc("#browser-options summary"));go(loc("#browser-reset"));expect(loc("#browser-control-bar")).to_be_hidden()
    assert loc("#browser-live-img").get_attribute("src") is None
    go(loc("#browser-close"))
    # Real Skydive entry; chooser, local preview, then explicit send.
    if phone:
        go(loc(".phone-tabs").get_by_role("button",name="More",exact=True))
        go(loc(".phone-grid").get_by_role("button",name="Skydive",exact=True))
    else:
        go(loc("#attach"));go(loc("#attachment-menu").get_by_role("button",name="Skydive"))
    sky=loc("#skydive");expect(sky).to_be_visible();inside(sky)
    expect(sky.locator(".sky-ready")).to_have_text("Ready")
    expect(sky.get_by_role("button",name="Stop",exact=True)).to_be_visible()
    expect(sky.get_by_role("button",name="Screen",exact=True)).to_be_hidden()
    assert page.evaluate("fx.screenCalls===0 && fx.micStarts===0")
    proof("sky-ready")
    go(sky.get_by_role("button",name="Expand Skydive"));inside(sky)
    proof("sky-entry")
    screen=sky.get_by_role("button",name="Screen",exact=True)
    go(screen);expect(sky.locator(".sky-result")).to_contain_text("Waiting for your browser")
    proof("sky-consent")
    go(sky.get_by_role("button",name="Minimize Skydive"))
    page.evaluate("fx.grants[0]()");ready(page,"fx.streams.length===1 && fx.streams[0].stops===1")
    go(sky.get_by_role("button",name="Expand Skydive"))
    expect(sky.locator(".sky-result")).to_contain_text("microphone are off")
    expect(sky.get_by_role("button",name="Guide me")).to_be_visible()
    expect(sky.get_by_role("button",name="ChatTPG actions")).to_be_visible()
    field=sky.get_by_label("Ask Skydive")
    go(sky.get_by_role("button",name="Speak to Skydive"))
    ready(page,"fx.micStarts===1")
    page.evaluate("fx.samples(new Float32Array(16000).fill(.12))")
    go(sky.get_by_role("button",name="Speak to Skydive"))
    expect(field).to_have_value(TEST_TRANSCRIPT,timeout=15000)
    expect(sky.locator(".sky-result")).to_contain_text("Check the words and press send")
    assert not requests and page.evaluate("fx.micStops===1")
    proof("sky-reviewed-dictation");field.fill("")
    # Real Chromium MediaStream from synthetic local canvas; no screen/camera
    # device is opened. The user must review the exact frame before transport.
    page.evaluate("""() => {
        HTMLMediaElement.prototype.play=window.fixtureOriginalPlay;
        const synthetic=()=> {
            const canvas=document.createElement('canvas');canvas.width=640;canvas.height=360;
            const g=canvas.getContext('2d');g.fillStyle='#e4ecf1';g.fillRect(0,0,640,360);
            g.fillStyle='#123456';g.fillRect(20,20,100,50);
            const stream=canvas.captureStream(5);
            fx.synthetic={canvas,track:stream.getVideoTracks()[0]};
            return Promise.resolve(stream);
        };
        Object.defineProperty(navigator.mediaDevices,'getDisplayMedia',{configurable:true,value:opts=>{
          if(opts.audio!==false)throw Error('audio not allowed');return synthetic();
        }});
        Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:opts=>{
          if(opts.audio!==false)throw Error('audio not allowed');return synthetic();
        }});
    }""")
    for source_name in ("Screen","Camera"):
        go(sky.get_by_role("button",name=source_name,exact=True))
        expect(sky.locator(".sky-frame video")).to_be_visible()
        ready(page,"document.querySelector('#skydive .sky-frame video')?.videoWidth===640")
        field.fill("Review this selected "+source_name.lower()+" frame")
        go(sky.get_by_role("button",name="Review frame",exact=True))
        expect(sky.locator(".sky-frame canvas")).to_be_visible()
        expect(sky.locator(".sky-result")).to_contain_text("Nothing is sent")
        selected=page.evaluate("document.querySelector('#skydive .sky-frame canvas').toDataURL('image/jpeg',.82).split(',')[1]")
        before=len(requests)
        page.evaluate("fx.synthetic.canvas.getContext('2d').fillRect(0,0,640,360)")
        assert len(requests)==before
        proof("sky-"+source_name.lower()+"-review")
        go(sky.get_by_role("button",name="Send selected frame",exact=True))
        expect(sky.get_by_role("group",name="Frame markers")).to_be_visible()
        assert len(requests)==before+1 and requests[-1]["frame"]==selected
        go(sky.get_by_role("button",name="Stop",exact=True))
        expect(sky.locator("canvas")).to_have_count(0)
        assert page.evaluate("fx.synthetic.track.readyState==='ended'")
    frame_posts=len(requests)
    with page.expect_file_chooser() as chooser:go(sky.get_by_role("button",name="Image or video",exact=True))
    chooser.value.set_files({"name":"fixture.png","mimeType":"image/png","buffer":fixture_image("PNG")})
    expect(sky.get_by_alt_text("Selected screenshot")).to_be_visible();expect(sky.locator(".sky-result")).to_contain_text("Local preview only")
    assert len(requests)==frame_posts;proof("sky-local-preview")
    field.fill("Find the fixture control");go(sky.get_by_role("button",name="Send to Skydive"))
    expect(sky.get_by_role("group",name="Frame markers")).to_be_visible()
    assert len(requests)==frame_posts+1 and requests[-1]["question"]=="Find the fixture control"
    proof("sky-marker");go(sky.get_by_role("button",name="Stop",exact=True))
    expect(sky.locator(".sky-result")).to_contain_text("Stopped.");expect(sky.locator("canvas")).to_have_count(0)
    proof("sky-stopped")
    # Even the explicit ChatTPG actions tab proposes, never executes until
    # a user approves the visible review button.
    previous_theme=page.evaluate("window.prefs.theme")
    go(sky.get_by_role("button",name="ChatTPG actions",exact=True))
    field.fill("Turn on dark mode");go(sky.get_by_role("button",name="Send to Skydive"))
    review=sky.get_by_role("button",name="Do it",exact=True);expect(review).to_be_visible()
    assert page.evaluate("window.prefs.theme")==previous_theme
    proof("sky-action-review")
    go(sky.get_by_role("button",name="Cancel action",exact=True))
    assert page.evaluate("window.prefs.theme")==previous_theme
    expect(sky.locator(".sky-result")).to_contain_text("Nothing changed")
    field.fill("Turn on dark mode");go(sky.get_by_role("button",name="Send to Skydive"))
    assert page.evaluate("window.prefs.theme")==previous_theme
    go(review);ready(page,"window.prefs.theme==='dark'")
    expect(sky).to_have_class("mini")
    go(sky.get_by_role("button",name="Expand Skydive"))
    go(sky.get_by_role("button",name="Close Skydive"));expect(sky).to_be_hidden()
    assert not errors and not outside,(errors,outside)
    ctx.close();print(f"PASS {width}x{height}: authenticated frame, unavailable/retry, hosted controls, pane/end, sharing/minimize, reviewed dictation, actual synthetic MediaStream frame review, explicit still frame/marker/stop, confirmed local actions; no external traffic",flush=True)

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda p:Chat(p,MockAdapter()));server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start();origin=f"http://127.0.0.1:{server.server_port}"
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for width,height in ((1363,936),(500,744),(390,844),(320,640)):
                exercise(browser,origin,width,height)
            browser.close()
        finally:server.shutdown();server.server_close()

if __name__=="__main__":run()
