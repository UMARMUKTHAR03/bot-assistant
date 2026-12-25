"""Exercise the built mic controller AND worklet on synthetic PCM only, without device access."""
import mimetypes
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
STUB = """
(() => {
  let Worklet, name;
  const sampleRate=48000;
  class AudioWorkletProcessor {constructor(){this.port={postMessage:data=>sim.toUI.push(data)}}}
  function registerProcessor(n,p){name=n; Worklet=p;}
  /*BUILT_WORKLET*/
  const sim=window.sim={toUI:[],toWorklet:[],calls:[],stops:0,
    audio(n,value){this.proc.process([[new Float32Array(n).fill(value)]]);},
    ack(){while(this.toWorklet.length)this.proc.port.onmessage({data:this.toWorklet.shift()});},
    deliver(){while(this.toUI.length)this.node.port.onmessage?.({data:this.toUI.shift()});},
    flush(){this.ack();this.deliver();},
    reply(i,text){this.calls.at(i).resolve(new Response(JSON.stringify({text})));},
  };
  class Link {connect(next){return next;} disconnect(){}}
  window.AudioContext=class {
    constructor(){this.sampleRate=sampleRate;this.audioWorklet={addModule:async url=>{
      if(new URL(url).pathname!=='/scripts/public-mic-worklet.js')throw Error('unexpected worklet');
    }};this.state='running';}
    async resume(){} async close(){this.state='closed';}
    createGain(){return Object.assign(new Link(),{gain:{value:1}});}
    createMediaStreamSource(){return new Link();}
  };
  window.AudioWorkletNode=class extends Link {constructor(_ctx,id){
    super(); if(id!==name) throw Error('invalid processor version');
    sim.toUI=[];sim.toWorklet=[];sim.proc=new Worklet();sim.node=this;
    this.port={postMessage:data=>sim.toWorklet.push(data)};
  }};
  const track={stop:()=>sim.stops++,addEventListener(){}};
  Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>({
    getAudioTracks:()=>[track],getTracks:()=>[track],
  })}});
  sim.nativeFetch=window.fetch.bind(window);
  window.fetch=(url,o)=>{
    if(!['/v1/mic','/v1/mic-draft'].includes(url))throw Error('unexpected request');
    const samples=new Int16Array(o.body.slice().buffer);
    return new Promise(resolve=>sim.calls.push({url,samples,options:o,resolve}));
  };
})();
"""


def exercise(page):
    mic, wave, stop, cancel, field, box=(page.locator("#"+name) for name in (
        "dictate","public-mic-wave","public-mic-stop","public-mic-cancel","prompt","public-mic"))
    ev=page.evaluate
    def start():
        mic.click()
        if page.locator("#guest-mic-permission").is_visible():
            expect(page.locator("#guest-mic-permission")).to_contain_text("Groq")
            assert not ev("sim.calls.length")
            page.locator("#guest-mic-permission-cancel").click()
            expect(box).to_be_hidden()
            mic.click()
            page.locator("#guest-mic-permission-ok").click()
        expect(box).to_have_attribute("data-phase","recording")
        expect(page.locator("#public-mic-live-label")).to_have_text("Live draft")
        expect(wave).to_have_attribute("aria-pressed","false")
        for ctl in (wave,stop,cancel):
            rect=ctl.bounding_box()
            assert rect and rect["height"] >= 44 and rect["x"] >= 0
            assert rect["x"]+rect["width"] <= page.viewport_size["width"]+1
    def finish():
        stop.click()
        ev("sim.flush()")
    def n():
        return ev("sim.calls.length")

    # Last protocol packet is shorter than 320ms: do not pad a 299.98ms tap to 320ms.
    start()
    ev("sim.audio(4799*3+2,.25)")
    finish()
    expect(page.locator("#public-mic-status")).to_contain_text("too short")
    assert n()==0
    start()
    ev("sim.audio(51200*3,.5);sim.deliver()")
    assert ev("Array.from(document.querySelectorAll('#public-mic-wave i')).some(e=>Number(e.style.getPropertyValue('--level'))>0.2)")
    assert page.locator("#public-mic-wave i").count()==64
    assert n()==0  # Mic permission and speaking alone never authorize draft uploads.
    cancel.click()
    assert n()==0
    field.fill("Notes")
    start()
    ev("sim.audio(4800*3,.25)")
    finish()
    assert ev("sim.calls[0].samples.length")==4800
    ev("sim.reply(0,'editable')")
    expect(field).to_have_value("Notes editable")
    assert n()==1

    start()
    # A full buffer is queued to the UI and the encoder owns a partial buffer.
    ev("sim.audio(5200*3,-.75)")
    wave.click()
    expect(page.locator("#public-mic-live-label")).to_have_text("Live draft on")
    ev("sim.ack()")  # capture the first opt-in marker, but do not deliver it.
    wave.click()     # opt-out must invalidate that marker.
    ev("sim.audio(45000*3+1,-.75)")  # includes a fractional 48k -> 16k interval.
    wave.click()     # opt in again while stale frames + first ack still queued.
    ev("sim.deliver()")
    assert n()==1
    ev("sim.ack();sim.audio(51200*3,.5);sim.deliver()")
    assert n()==2 and ev("sim.calls[1].url==='/v1/mic-draft' && sim.calls[1].samples.length===40960")
    assert ev("sim.calls[1].samples.every(x=>x===16384)")  # no queued, buffered, or mixed old sample.
    ev("sim.reply(1,'preview')")
    expect(field).to_have_value("Notes editable preview")
    field.fill("my edited text")
    finish()
    assert ev("sim.calls[2].url==='/v1/mic' && sim.calls[2].samples[0]===-24576")
    assert ev("sim.calls[2].samples.length")==5200+45000+51200
    ev("sim.reply(2,'full transcript')")
    expect(page.locator("#public-mic-transcript")).to_have_value("full transcript")
    expect(field).to_have_value("my edited text")

    start()
    wave.click()
    ev("sim.ack();sim.audio(40960*3,.25);sim.deliver()")
    assert n()==4
    wave.click()
    assert ev("sim.calls[3].options.signal.aborted")
    ev("sim.reply(3,'stale draft')")
    expect(field).to_have_value("my edited text")
    finish()
    assert n()==5
    cancel.click()
    assert ev("sim.calls[4].options.signal.aborted")
    ev("sim.reply(4,'stale final')")
    expect(field).to_have_value("my edited text")

    start()
    wave.click()
    ev("sim.ack();sim.audio(40960*3,.25);sim.deliver()")
    for i in range(3):
        ev("sim.reply(-1,'part')")
        ev("sim.audio(100000*3,.25);sim.deliver()")
    assert n()==9
    ev("sim.reply(-1,'part')")
    expect(wave).to_be_disabled()
    expect(page.locator("#public-mic-live-label")).to_have_text("Limit reached")
    ev("sim.audio(650000*3,.25);sim.deliver();sim.flush()")
    expect(box).to_have_attribute("data-phase","capped")
    assert n()==9  # Recording limit alone cannot send the final clip.
    stop.click()
    assert n()==10 and ev("sim.calls.at(-1).samples.byteLength===1920000")
    cancel.click()
    expect(field).to_have_value("my edited text")
    assert ev("sim.stops===6 && sim.calls.every(c=>c.options.credentials==='omit' && c.options.redirect==='error')")


def continuous_preview(page):
    # Exercise short utterances, a second consent epoch, a slow response and separate final.
    mic, wave, stop, field, status=(page.locator("#"+name) for name in (
        "dictate","public-mic-wave","public-mic-stop","prompt","public-mic-status"))
    ev=page.evaluate
    ev("sim.calls.length=0")
    field.fill("Typed:")
    mic.click()
    ev("sim.audio(16000*3,-.75);sim.deliver()")  # Before Wave: full final only.
    assert ev("sim.calls.length")==0
    wave.click()
    ev("sim.ack();sim.audio(16000*3,.25);sim.audio(12000*3,0);sim.deliver()")
    assert ev("sim.calls.length")==1, "One short spoken phrase and a pause must produce a draft."
    assert ev("sim.calls[0].samples.every(x=>x===0||x===8192)")
    ev("sim.audio(16000*3,.375);sim.audio(20000*3,0);sim.deliver()")
    assert ev("sim.calls.length")==1, "Only one draft may be in flight."
    ev("sim.reply(0,'How are you?')")
    expect(field).to_have_value("Typed: How are you?")
    page.wait_for_function("() => (sim.calls.length===2)")
    assert ev("sim.calls[1].samples.every(x=>x===0||x===12288)")
    ev("sim.reply(1,'I am fine.')")
    expect(field).to_have_value("Typed: How are you? I am fine.")
    wave.click()
    ev("sim.audio(16000*3,-.5);sim.deliver()")  # Explicit OFF.
    wave.click()
    ev("sim.ack();sim.audio(46080*3,.5);sim.deliver()")
    assert ev("sim.calls.length")==3, "OFF→ON must restore first-clip latency, not wait six seconds."
    assert ev("sim.calls[2].samples.every(x=>x===16384)")
    ev("sim.reply(2,'Next level.')")
    expect(field).to_have_value("Typed: How are you? I am fine. Next level.")
    ev("sim.audio(14000*3,.625);sim.audio(20000*3,0);sim.deliver()")
    assert ev("sim.calls.length")==4
    ev("sim.calls[3].resolve(new Response(null,{status:429}))")
    expect(status).to_contain_text("limit reached")
    expect(wave).to_be_disabled()
    expect(wave).to_have_attribute("aria-pressed","false")
    ev("sim.audio(120000*3,.25);sim.deliver()")
    assert ev("sim.calls.length")==4
    stop.click()
    ev("sim.flush()")
    assert ev("sim.calls.length===5 && sim.calls[4].url==='/v1/mic' && sim.calls[4].samples.includes(-24576) && sim.calls[4].samples.includes(-16384)")
    ev("sim.reply(4,'Hello. How are you? I am fine. Next level. I am the best.')")
    expect(field).to_have_value("Typed: Hello. How are you? I am fine. Next level. I am the best.")
    assert ev("sim.calls.length")==5


def transport_preview(page, observed):
    # Real Chromium fetch with a simulated first-party network response. This page carries
    # a synthetic query: neither the page route nor its query may be referred to by a POST.
    page.evaluate("void (window.fetch=sim.nativeFetch)")
    page.locator("#dictate").click()
    page.locator("#public-mic-wave").click()
    page.evaluate("sim.ack();sim.audio(100000*3,0);sim.deliver()")
    assert not observed  # No draft request or quota consumption for digital silence alone.
    with page.expect_response(lambda r:r.url.endswith("/v1/mic-draft")):
        page.evaluate("sim.audio(50000*3,.375);sim.deliver()")
    expect(page.locator("#prompt")).to_have_value("Typed: Hello. How are you? I am fine. Next level. I am the best. Transport draft")
    with page.expect_response(lambda r:r.url.endswith("/v1/mic")):
        page.locator("#public-mic-stop").click()
        page.evaluate("sim.flush()")
    # Controller accepted both exact-origin requests; no credential or path-bearing referrer.
    assert observed==[(path,"https://oxygen.test","https://oxygen.test/",None)
                      for path in ("/v1/mic-draft","/v1/mic")], observed
    expect(page.locator("#prompt")).to_have_value("Typed: Hello. How are you? I am fine. Next level. I am the best. Transport final")


def voice_turns(page, observed):
    # Synthetic local PCM and provider results, and a local-only speech fixture.
    # No real microphone device, output voice, or paid model is used.
    page.locator("#prompt").fill("Unsent typed draft")
    page.evaluate("""window.voiceCalls=[];window.voiceMicFetch=window.fetch;
      window.fetch=(url,o)=>url==='/v1/text'?new Promise(resolve=>voiceCalls.push({o,resolve})):voiceMicFetch(url,o);
      window.voicePlayback={current:null,speaks:0,cancels:0};
      Object.defineProperty(window,'speechSynthesis',{configurable:true,value:{
        getVoices:()=>[{localService:false,default:true},{localService:true,default:false}],
        speak(u){if(!u.voice.localService)throw Error('remote voice');window.voicePlayback.current=u;window.voicePlayback.speaks++},
        cancel(){window.voicePlayback.current=null;window.voicePlayback.cancels++},
        addEventListener(){}
      }});
      window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
      void 0""")
    start=page.locator("#guest-voice-talk"); leave=page.locator("#guest-voice-end"); mute=page.locator("#guest-voice-mute")
    dialog=page.locator("#guest-voice")
    # Trigger may hide with typed draft; test an empty composer but restore its
    # contents before Voice end to check it leaves guest chat untouched.
    page.locator("#prompt").fill("")
    page.locator("#voice").click()
    expect(start).to_have_text("Tap to talk")
    expect(page.locator("#guest-voice-read")).to_be_checked()
    page.locator("#guest-voice-read").uncheck()
    before=len(observed)
    assert not page.evaluate("voiceCalls.length")
    expect(mute).to_be_hidden()
    expect(dialog).to_contain_text("speech and a pause")
    expect(dialog).to_contain_text("Finish & reply")
    expect(dialog).to_contain_text("Listening can resume")
    page.locator("#guest-voice-close").click()
    expect(dialog).to_be_hidden();assert len(observed)==before and not page.evaluate("voiceCalls.length")
    page.locator("#voice").click();page.locator("#guest-voice-read").uncheck()
    expect(dialog).to_contain_text("Groq")
    start.click();expect(start).to_have_text("Finish & reply")
    page.evaluate("sim.audio(24000*3,0);sim.deliver()")
    assert len(observed)==before and not page.evaluate("voiceCalls.length")
    page.clock.fast_forward(15100)
    expect(dialog).to_have_attribute("data-phase","paused")
    expect(dialog).to_contain_text("No audio was sent")
    assert len(observed)==before and not page.evaluate("voiceCalls.length")

    def auto_turn():
        page.evaluate("sim.audio(16000*3,.25);sim.deliver()")
        page.evaluate("sim.audio(24500*3,0);sim.deliver();sim.flush()")
        expect(start).to_have_text("Waiting for reply…")
    start.click();expect(start).to_have_text("Finish & reply")
    auto_turn()
    assert page.evaluate("voiceCalls.length")==1 and len(observed)==before+1
    assert page.evaluate("""JSON.parse(voiceCalls[0].o.body).context.length===0 &&
      voiceCalls[0].o.credentials==='omit' && voiceCalls[0].o.redirect==='error'""")
    page.evaluate("voiceCalls[0].resolve(new Response(JSON.stringify({reply:'Fixture answer',truncated:true})))")
    expect(page.locator("#guest-voice-reply")).to_have_text("Fixture answer")
    expect(page.locator("#guest-voice-reply-limit")).to_have_text("Reply reached the guest response limit. Ask to continue.")
    page.clock.run_for(500)
    expect(start).to_have_text("Finish & reply")  # auto-rearmed after reply
    auto_turn()
    assert page.evaluate("voiceCalls.length")==2 and len(observed)==before+2
    assert page.evaluate("JSON.parse(voiceCalls[1].o.body).context.length===2")
    mute.click();assert page.evaluate("voiceCalls[1].o.signal.aborted")
    page.evaluate("voiceCalls[1].resolve(new Response(JSON.stringify({reply:'STALE'})))")
    page.clock.run_for(500)
    expect(dialog).to_have_attribute("data-phase","paused")
    expect(page.locator("#guest-voice-reply")).to_have_text("Fixture answer")
    assert len(observed)==before+2
    leave.click()
    expect(dialog).to_be_hidden()
    page.locator("#voice").click()
    expect(page.locator("#guest-voice-reply")).to_have_text("")
    expect(page.locator("#guest-voice-reply-limit")).to_have_text("")
    # A fresh guest conversation has no previous turns.
    start.click();expect(start).to_have_text("Finish & reply")
    page.evaluate("sim.audio(48000,.25);sim.deliver()")
    start.click();page.evaluate("sim.flush()")
    expect(start).to_have_text("Waiting for reply…")
    assert page.evaluate("JSON.parse(voiceCalls[2].o.body).context.length===0")
    page.evaluate("voiceCalls[2].resolve(new Response(null,{status:429}))")
    expect(dialog).to_have_attribute("data-phase","paused")
    expect(dialog).to_contain_text("temporarily limited")
    page.clock.run_for(500)
    assert len(observed)==before+3
    # Stop/cancel during the next session must never transmit its local audio.
    start.click();expect(start).to_have_text("Finish & reply")
    page.evaluate("sim.audio(48000,.25);sim.deliver()")
    leave.click()
    expect(dialog).to_be_hidden()
    assert len(observed)==before+3
    assert not page.locator("#messages .assistant").count()
    expect(page.locator("#prompt")).to_have_value("")
    # Device-only read-aloud is genuinely optional. If a playback is in
    # progress it must not restart capture until ended or explicitly interrupted.
    page.locator("#voice").click()
    page.locator("#guest-voice-read").check()
    start.click();expect(start).to_have_text("Finish & reply")
    auto_turn()
    page.evaluate("voiceCalls[3].resolve(new Response(JSON.stringify({reply:'Spoken fixture'})))")
    expect(dialog).to_have_attribute("data-phase","playing")
    expect(page.locator("#guest-voice-reply-limit")).to_have_text("")
    expect(start).to_have_text("Speak now")
    stop_count=page.evaluate("sim.stops")
    page.clock.run_for(1000)
    assert page.evaluate("voicePlayback.speaks===1 && voicePlayback.current.voice.localService")
    assert page.evaluate("sim.stops")==stop_count and len(observed)==before+4
    if os.getenv("OXYGEN_GUEST_VOICE_CAPTURE"):
        page.screenshot(path=str(Path(os.environ["OXYGEN_GUEST_VOICE_CAPTURE"])/f"guest-voice-{page.viewport_size['width']}.png"))
    start.click() # explicit barge-in, not a microphone simultaneously listening to playback
    expect(start).to_have_text("Finish & reply")
    assert page.evaluate("voicePlayback.cancels===1")
    leave.click()
    assert len(observed)==before+4
    assert all(x[0]=="/v1/mic" for x in observed[before:])

def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        work=Path(tmp)
        for folder in ("guest/public-preview","guest/before-login","guest/oxygen-private-preview/ui","scripts"):
            shutil.copytree(ROOT/folder,work/folder)
        subprocess.run(["node",str(work/"scripts/build_unified_guest.mjs"),str(work)],check=True,
                       env={**os.environ,"OXYGEN_PUBLIC_GUEST_FILES":"bounded"})
        dist=work/"public-preview-dist/oxygen-app"
        browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),
                                   args=["--disable-dev-shm-usage"])
        for width,height,touch in ((1366,850,False),(390,844,True)):
            ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,
                                    is_mobile=touch,reduced_motion="reduce",service_workers="block")
            denied=[]
            observed=[]
            def route(r):
                u=urlsplit(r.request.url)
                f=(dist/u.path.lstrip("/")).resolve()
                if u.netloc=="oxygen.test" and u.path in ("/v1/mic","/v1/mic-draft") and r.request.method=="POST":
                    h=r.request.all_headers()
                    observed.append((u.path,h.get("origin"),h.get("referer"),h.get("cookie")))
                    r.fulfill(status=200 if h.get("origin")=="https://oxygen.test" else 403,
                              json={"text":"Transport final" if u.path=="/v1/mic" else "Transport draft"})
                elif u.netloc=="oxygen.test" and f.is_relative_to(dist) and f.is_file():
                    r.fulfill(path=str(f),content_type=mimetypes.guess_type(f)[0] or "application/octet-stream")
                else:
                    denied.append(r.request.url)
                    r.abort()
            ctx.route("**/*",route)
            ctx.add_init_script(STUB.replace("/*BUILT_WORKLET*/", (dist/"scripts/public-mic-worklet.js").read_text()))
            page=ctx.new_page()
            errors=[]
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.clock.install()
            page.goto("https://oxygen.test/index.html?fixture-query=not-for-referrer")
            voice=page.locator("#voice");mic=page.locator("#dictate");starter=page.locator("#starter")
            expect(voice).to_have_accessible_name("Start Voice")
            expect(mic).to_have_accessible_name("Start dictation")
            for target in (voice,mic):
                bounds=target.bounding_box();assert min(bounds["width"],bounds["height"])>=44,bounds
            assert voice.evaluate("e=>getComputedStyle(e,'::before').width")=="32px"
            expect(starter).to_have_css("font-weight","600");expect(starter.locator("i")).to_be_hidden()

            exercise(page)
            continuous_preview(page)
            transport_preview(page,observed)
            voice_turns(page,observed)
            assert not errors,errors
            assert not denied,denied
            ctx.close()
            print(f"PASS {width}x{height}: consent boundary, short phrases, continuous preview/refill, OFF→ON, edits/cancel, quotas, full final, native same-origin draft/final transport, silent auto Voice turns/rearm/mute/limit/isolation")
        browser.close()


if __name__=="__main__":
    run()
