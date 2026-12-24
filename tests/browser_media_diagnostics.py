"""No hardware access: every capture request is intercepted by a synthetic browser media API."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import os
import secrets
from playwright.sync_api import expect, sync_playwright
from tests.browser_assistant_controls import Quiet, ready
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs

FAKE = """
window.deviceFixture={calls:[],resolvers:[],stops:[]};
const f=window.deviceFixture;
const openCapture=(name,opts)=>{
  f.calls.push({name,opts});
  return new Promise((ok,bad)=>f.resolvers.push((mode,kind)=>{
    if(mode==='deny'){bad(new DOMException('not allowed','NotAllowedError'));return;}
    const id=f.calls.length;
    const track={kind,readyState:mode==='ended'?'ended':'live',stop(){f.stops.push(id);this.readyState='ended';}};
    ok({getTracks(){return [track];}});
  }));
};
Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:opts=>openCapture('user',opts)});
Object.defineProperty(navigator.mediaDevices,'getDisplayMedia',{configurable:true,value:opts=>openCapture('display',opts)});
"""

def exercise(browser, origin, phone):
    ctx=browser.new_context(viewport={"width":390 if phone else 1363,"height":844 if phone else 936},
                            is_mobile=phone,has_touch=phone,service_workers="block",reduced_motion="reduce")
    ctx.add_init_script(FAKE)
    outside=[]; writes=[]; errors=[]; observing=False
    def guard(r):
        if not r.request.url.startswith(origin+'/'):
            outside.append(r.request.url.split(':',1)[0]);return r.abort()
        if observing and r.request.method!="GET":
            writes.append(r.request.url.split('/api/')[-1]);return r.abort()
        return r.continue_()
    ctx.route('**/*',guard)
    assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={
        'name':'Device QA','email':('phone' if phone else 'desktop')+'@example.test',
        'password':secrets.token_urlsafe(20)}).ok
    page=ctx.new_page();page.set_default_timeout(6500);page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(origin,wait_until='domcontentloaded')
    ready(page,"window.account&&!document.querySelector('#message').disabled")
    act=lambda el: el.tap() if phone else el.click()
    if phone:
        act(page.locator('.phone-tabs').get_by_role('button',name='More',exact=True))
        act(page.locator('.phone-grid').get_by_role('button',name='Diagnostics',exact=True))
    else:
        act(page.locator('#account-menu-trigger'))
        page.locator('#account-menu-panel').get_by_role('button',name='Help',exact=True).hover()
        act(page.locator('#account-submenu-panel').get_by_role('button',name='Report a bug',exact=True))
        act(page.get_by_role('dialog',name='Report a bug').get_by_role('button',name='Open diagnostics'))
    main=page.get_by_role('dialog',name='Diagnostics',exact=True)
    check=lambda:act(main.get_by_role('button',name='Check devices',exact=True))
    observing=True
    check()
    d=page.get_by_role('dialog',name='Check devices',exact=True)
    mic=d.get_by_role('region',name='Microphone',exact=True)
    camera=d.get_by_role('region',name='Camera',exact=True)
    screen=d.get_by_role('region',name='Screen sharing',exact=True)
    assert page.evaluate("deviceFixture.calls.length")==0
    expect(mic).to_contain_text('access not tested')
    act(mic.get_by_role('button'));expect(d.get_by_role('button',name='Cancel device check')).to_be_visible()
    assert page.evaluate('deviceFixture.calls[0]')=={'name':'user','opts':{'audio':True,'video':False}}
    expect(camera.get_by_role('button')).to_be_disabled()
    page.evaluate("deviceFixture.resolvers.shift()('grant','audio')")
    expect(mic).to_contain_text('Access granted; tracks released');assert page.evaluate('deviceFixture.stops.length')==1
    act(camera.get_by_role('button'))
    page.evaluate("deviceFixture.resolvers.shift()('deny','video')")
    expect(camera).to_contain_text('No permission');expect(mic.get_by_role('button')).to_be_enabled()
    act(camera.get_by_role('button'));page.evaluate("deviceFixture.resolvers.shift()('ended','video')")
    expect(camera).to_contain_text('no live matching track');assert page.evaluate('deviceFixture.stops.length')==2
    assert page.evaluate('deviceFixture.calls[1]')=={'name':'user','opts':{'video':True,'audio':False}}
    act(screen.get_by_role('button'))
    assert page.evaluate('deviceFixture.calls[3]')=={'name':'display','opts':{'video':True,'audio':False}}
    act(d.get_by_role('button',name='Cancel device check'));expect(screen).to_contain_text('Cancelled')
    expect(mic.get_by_role('button')).to_be_disabled()
    act(d.get_by_role('button',name='Close',exact=True));check()
    expect(d).to_contain_text('previous browser prompt')
    page.evaluate("deviceFixture.resolvers.shift()('grant','video')")
    expect(mic.get_by_role('button')).to_be_enabled();assert page.evaluate('deviceFixture.stops.length')==3
    expect(screen).not_to_contain_text('Access granted')
    # An unrelated active Oxygen recording is never touched.
    page.evaluate('capture={phase:"synthetic-busy"}')
    act(mic.get_by_role('button'));expect(mic).to_contain_text('End the call, stop dictation')
    page.evaluate('capture=null')
    assert page.evaluate('deviceFixture.calls.length')==4
    act(camera.get_by_role('button'));act(d.get_by_role('button',name='Close',exact=True))
    page.evaluate("deviceFixture.resolvers.shift()('grant','video')")
    ready(page,"deviceFixture.stops.length===4")
    page.evaluate("Object.defineProperty(navigator.mediaDevices,'getDisplayMedia',{configurable:true,value:undefined})")
    check();expect(screen).to_contain_text('API unavailable');expect(screen.get_by_role('button')).to_be_disabled()
    assert page.evaluate('deviceFixture.calls.length')==5
    if phone: assert mic.get_by_role('button').bounding_box()['height']>=44
    assert not outside and not writes and not errors,(outside,writes,errors)
    ctx.close()
    print('PASS '+('390×844 touch' if phone else '1363×936 desktop')+
          ': no capture on entry, permission vs capability, audio/video isolation, denial, ended tracks, unsupported, busy, Cancel/close and late release; zero uploads or external calls.',flush=True)

def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start();origin=f'http://127.0.0.1:{server.server_port}'
        try:
            browser=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
            try:
                for phone in (False,True):exercise(browser,origin,phone)
            finally:browser.close()
        finally:server.shutdown();server.server_close()

if __name__=='__main__':run()
