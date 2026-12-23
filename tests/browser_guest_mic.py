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
        expect(box).to_have_attribute("data-phase","recording")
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
    ev("sim.audio(650000*3,.25);sim.deliver();sim.flush()")
    expect(box).to_have_attribute("data-phase","capped")
    assert n()==9  # Recording limit alone cannot send the final clip.
    stop.click()
    assert n()==10 and ev("sim.calls.at(-1).samples.byteLength===1920000")
    cancel.click()
    expect(field).to_have_value("my edited text")
    assert ev("sim.stops===6 && sim.calls.every(c=>c.options.credentials==='omit' && c.options.redirect==='error')")


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        work=Path(tmp)
        for folder in ("public-preview","before-login","oxygen-private-preview/ui","scripts"):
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
            def route(r):
                u=urlsplit(r.request.url)
                f=(dist/u.path.lstrip("/")).resolve()
                if u.netloc=="oxygen.test" and f.is_relative_to(dist) and f.is_file():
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
            page.goto("https://oxygen.test/index.html")
            exercise(page)
            assert not errors,errors
            assert not denied,denied
            ctx.close()
            print(f"PASS {width}x{height}: mic boundary, short taps, draft limits, edit/cancel, duration cap")
        browser.close()


if __name__=="__main__":
    run()
