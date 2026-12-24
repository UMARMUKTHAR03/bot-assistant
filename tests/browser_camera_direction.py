"""Oxygen’s real chooser with synthetic video streams; never requests hardware or external APIs."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import os,secrets
from playwright.sync_api import expect,sync_playwright
from tests.browser_assistant_controls import MEDIA,CONTROLS,Quiet,ready
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs

FAKE = """
fx.cameraTracks=[];fx.facing='environment';
Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async opts=>{
  if(opts.audio!==false||!opts.video)throw Error('test refuses audio');
  const facing=fx.facing,stream=new MediaStream();
  const track={kind:'video',readyState:'live',stops:0,getSettings:()=>({facingMode:facing}),stop(){this.stops++;this.readyState='ended';}};
  stream.getTracks=stream.getVideoTracks=()=>[track];fx.cameraTracks.push(track);return stream;}});
"""
def exercise(browser,origin,phone):
    ctx=browser.new_context(viewport={'width':390 if phone else 1363,'height':844 if phone else 936},is_mobile=phone,has_touch=phone,service_workers='block',reduced_motion='reduce')
    ctx.add_init_script(MEDIA+FAKE);errors=[];blocked=[]
    def guard(r):
        if r.request.url.startswith(origin+'/') and not r.request.url.endswith(('/api/skydive','/api/transcribe')):return r.continue_()
        blocked.append(True);return r.abort()
    ctx.route('**/*',guard)
    assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Camera QA','email':str(phone).lower()+'@example.test','password':secrets.token_urlsafe(18)}).ok
    p=ctx.new_page();p.set_default_timeout(6000);p.on('pageerror',lambda e:errors.append(str(e)));p.goto(origin,wait_until='domcontentloaded')
    ready(p,"window.account&&!document.querySelector('#message').disabled&&typeof window.openSkydive==='function'")
    p.evaluate("() => {"+CONTROLS+"}")
    act=lambda el:el.tap() if phone else el.click()
    btn=lambda loc,name:loc.get_by_role('button',name=name,exact=True)
    if phone:
        nav=p.locator('.phone-tabs');act(btn(nav,'More'));act(btn(p.locator('.phone-grid'),'Skydive'))
    else:
        act(p.locator('#attach'));act(p.locator('#attachment-menu').get_by_role('button',name='Skydive'))
    sky=p.locator('#skydive');act(btn(sky,'Expand Skydive'));act(btn(sky,'Camera'))
    expect(sky.locator('.sky-stage small')).to_have_text('Rear camera · local preview')
    p.evaluate('fx.cameraTracks.at(-1).onended()');expect(sky.locator('.sky-stage')).to_be_hidden()
    act(btn(sky,'Close Skydive'))
    if phone:act(btn(nav,'Dot'))
    else:act(p.locator('#dot-mode-btn'))
    act(p.locator('#phone-voice') if phone and p.locator('#phone-voice').is_visible() else p.locator('#call-open'))
    ready(p,"activeCall?.phase==='Listening'")
    video=p.locator('#call-video');d=p.locator('#visual-choice');expect(video).to_be_hidden();act(p.locator('#call-options-toggle'));act(video)
    if phone:
        for facing in ('environment',''):
            p.evaluate('(v)=>{fx.facing=v}',facing);act(btn(d,'Front camera'))
            expect(d).to_contain_text('front camera could not be confirmed')
            expect(video).to_have_attribute('aria-pressed','false')
            assert p.evaluate('fx.cameraTracks.at(-1).stops===1')
        p.evaluate("fx.facing='user'");act(btn(d,'Front camera'))
        expect(p.locator('.call-source-label')).to_have_text('Front camera')
        act(p.locator('#call-options-toggle'));act(video);act(btn(d,'Stop sharing'));expect(d).to_be_hidden();act(p.locator('#call-options-toggle'));act(video)
    else:expect(btn(d,'Front camera')).to_have_count(0)
    p.evaluate('fx.facing=undefined');act(btn(d,'Camera'))
    expect(p.locator('.call-source-label')).to_have_text('Camera · direction not reported')
    p.evaluate('fx.cameraTracks.at(-1).onended()')
    expect(video).to_have_attribute('aria-pressed','false');expect(p.locator('.call-preview')).to_be_hidden()
    act(p.locator('#call-end'));ready(p,'activeCall===null')
    assert p.evaluate('fx.cameraTracks.every(t=>t.stops===1)')
    assert not errors and not blocked,(errors,blocked)
    ctx.close();print('PASS '+('390×844 touch (including refused substituted/unknown front lens)' if phone else '1363×936 desktop')+': camera chooser, truthful direction/unknown, OS-ended cleanup, no transmitted frames.',flush=True)
def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start();origin=f'http://127.0.0.1:{server.server_port}'
        try:
            b=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
            try:
                for phone in [False,True]:exercise(b,origin,phone)
            finally:b.close()
        finally:server.shutdown();server.server_close()
if __name__=='__main__':run()
