"""Offline acceptance: own synthetic session, local mock model and injected media; no hardware/provider."""
from functools import partial
import os
from pathlib import Path
import secrets
from time import monotonic
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright
from tests.browser_workspace_entry import Quiet
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs

MEDIA = """
window.fx={grants:[], streams:[], screenCalls:0, micStarts:0, micStops:0, actions:[]};
Object.defineProperty(navigator.mediaDevices,'getDisplayMedia',{configurable:true,value:opts=>{
  fx.screenCalls++; if(opts.audio!==false) throw Error('unexpected audio request');
  return new Promise(resolve=>fx.grants.push(()=>{const stream=new MediaStream(), track={stops:0,stop(){this.stops++;}};
    stream.getTracks=stream.getVideoTracks=()=>[track];fx.streams.push(track);resolve(stream);}));
}});
Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:()=>{throw Error('real media access disallowed')}});
const originalPlay=HTMLMediaElement.prototype.play;
HTMLMediaElement.prototype.play=function(){if(this.srcObject instanceof MediaStream)return Promise.resolve(); return originalPlay.call(this);};
"""
CONTROLS = """
openMicrophone=async session=>{fx.micStarts++;session.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};};
const realRequest=request;
const bstate=()=>({active:true,restricted:true,url:"https://example.invalid/fixture",title:"Fixture",control:"dot",width:800,height:600});
fx.state=bstate();
request=async(path,options)=>{
  if(path==='/api/browser'){
    if(!options){if(fx.failPoll){fx.failPoll=false;throw Error('fixture connection unavailable');}if(fx.deferPoll){fx.deferPoll=false;return new Promise(r=>fx.oldPoll=r);}return {...fx.state};}
    const op=JSON.parse(options.body);fx.actions.push(op.action);
    if(op.action==='read'){return new Promise(r=>fx.finishRead=r);}
    if(op.action==='control')fx.state.control=op.control;
    if(op.action==='close')fx.state={active:false,restricted:true};
    return {...fx.state};
  }
  if(path==='/api/mic'&&fx.deferMic){fx.deferMic=false;return new Promise(r=>fx.finishMic=r);}
  return realRequest(path,options);
};
"""

def ready(p, expr):
    deadline=monotonic()+9
    while monotonic()<deadline:
        if p.evaluate("() => Boolean("+expr+")"):return
        p.wait_for_timeout(50)
    raise AssertionError("Fixture did not reach: "+expr)

def call_options(page, act=None):
    """Toggle call controls through the actual More > Call options hierarchy."""
    act=act or (lambda control:control.click())
    more=page.locator("#assistant-menu")
    if not more.evaluate("(el)=>el.open"):
        act(more.locator("summary"))
    act(more.locator("#call-options-toggle"))


def exercise(p,origin,ctx):
    ready(p,"window.account && !document.querySelector('#message').disabled && typeof window.openSkydive==='function'")
    p.evaluate("() => {"+CONTROLS+"}")
    loc=p.locator
    # Public UI entry; picker can resolve after navigation but may not begin sharing again.
    loc('#attach').click();loc('#attachment-menu').get_by_role('button',name='Skydive',exact=False).click()
    expect(loc('#skydive')).to_be_visible();loc('#skydive').get_by_role('button',name='Expand Skydive').click();expect(loc('#skydive')).to_contain_text('Actions work only inside ChatTPG.')
    loc('#skydive').get_by_role('button',name='Screen',exact=True).click()
    assert p.evaluate('fx.screenCalls')==1
    loc('#dot-mode-btn').click();expect(loc('#skydive')).to_be_hidden()
    p.evaluate('fx.grants.shift()()');ready(p,"fx.streams[0].stops===1")
    # Dot reminder proposals require explicit confirmation; the scheduled reminder isn't cancelled on call end.
    editor=loc('#message'); editor.fill('Remind me in 60 minutes to read the fixture')
    loc('#send').click()
    d=p.get_by_role('dialog',name='Review task');expect(d).to_be_visible()
    assert ctx.request.get(origin+'/api/tasks').json()['tasks']==[]
    d.get_by_role('button',name='Schedule').click();expect(d).to_be_hidden()
    original_ids=[t['id'] for t in ctx.request.get(origin+'/api/tasks').json()['tasks']]
    assert len(original_ids)==1
    task=lambda:ctx.request.get(origin+'/api/tasks').json()['tasks'][0]
    before=task()
    loc('#sidebar-more-btn').click();loc('#more-tasks-btn').click()
    tasks=loc('#tasks-dialog')
    tasks.get_by_role('button',name='Edit',exact=True).click()
    edit=p.get_by_role('dialog',name='Edit task')
    edit.get_by_label('Instructions').fill('Do not save this')
    edit.get_by_role('button',name='Close',exact=True).click()
    assert task()['revision']==before['revision']
    tasks.get_by_role('button',name='Pause',exact=True).click()
    expect(tasks.get_by_role('button',name='Resume',exact=True)).to_be_visible()
    paused=task()
    tasks.get_by_role('button',name='Edit',exact=True).click()
    edit.get_by_label('Title',exact=True).fill('Updated fixture')
    edit.get_by_label('Instructions').fill('Use the revised reminder')
    edit.get_by_label('Repeat',exact=True).select_option('60')
    edit.get_by_role('button',name='Save changes').click()
    expect(edit).to_be_hidden();expect(tasks).to_contain_text('Updated fixture')
    changed=task()
    assert (changed['id'],changed['enabled'],changed['intervalMinutes'],changed['nextRunAt'])==(paused['id'],False,60,paused['nextRunAt'])
    def body(row,**kw):
        return dict(dict(action='edit',id=row['id'],revision=row['revision'],title='Revised',prompt='Fixture',kind='reminder',nextRunAt=row['nextRunAt'],intervalMinutes=0),**kw)
    def update(context,data):
        return context.request.post(origin+'/api/tasks',headers={'Origin':origin},data=data)
    assert update(ctx,body(paused)).status==400
    assert update(ctx,body(changed,kind='research')).status==400
    other=ctx.browser.new_context(service_workers='block')
    try:
        result=other.request.post(origin+'/auth/register',headers={'Origin':origin},data={'email':'other@example.test','name':'Second fixture','password':secrets.token_urlsafe(18)})
        assert result.ok and update(other,body(changed)).status==400
        assert other.request.get(origin+'/api/tasks').json()['tasks']==[]
    finally:other.close()
    assert task()['revision']==changed['revision']
    tasks.get_by_role('button',name='Resume',exact=True).click()
    expect(tasks.get_by_role('button',name='Pause',exact=True)).to_be_visible()
    assert task()['enabled'] and task()['id']==before['id']
    loc('#tasks-close-btn').click()
    # Starting a call before readiness cannot consent to a call after navigation.
    p.evaluate("micConfig=null;fx.deferMic=true")
    loc('#call-open').click();ready(p,"typeof fx.finishMic==='function'")
    loc('#new-chat-btn').click()
    p.evaluate("fx.finishMic({ready:true,test:true,message:'Synthetic mic'})")
    ready(p,'micConfig?.ready')
    assert p.evaluate('activeCall===null && fx.micStarts===0')
    loc('#dot-mode-btn').click()
    p.evaluate("micConfig=null;fx.deferMic=true;delete fx.finishMic")
    loc('#call-open').click();ready(p,"typeof fx.finishMic==='function'")
    expect(loc('#call-open')).to_have_attribute('aria-label','Cancel call setup')
    loc('#call-open').click()
    expect(loc('#call-open')).to_have_attribute('aria-label','Start a call')
    p.evaluate("fx.finishMic({ready:true,test:true,message:'Synthetic mic'})")
    ready(p,'micConfig?.ready')
    assert p.evaluate('activeCall===null && fx.micStarts===0')
    # Even without changing activeThreadId, a full-page view invalidates
    # pending setup. Returning before readiness must not secretly start a call.
    p.evaluate("micConfig=null;fx.deferMic=true;delete fx.finishMic")
    loc('#call-open').click();ready(p,"typeof fx.finishMic==='function'")
    loc('#sidebar-plugins-btn').click()
    expect(loc('#plugins-view')).to_be_visible()
    ready(p,"pendingCallSetup===null")
    loc('#dot-mode-btn').click()
    ready(p,"activeThreadId==='dot' && !document.querySelector('.chat').hidden")
    p.evaluate("fx.finishMic({ready:true,test:true,message:'Synthetic mic'})")
    ready(p,'micConfig?.ready')
    assert p.evaluate('activeCall===null && fx.micStarts===0')
    loc('#call-open').click()
    ready(p,"activeCall?.phase==='Listening'")
    loc('#profile-open').click()
    dock=loc('#call-docked-profile')
    expect(dock).to_be_visible()
    expect(dock.locator('#profile-details')).to_be_visible()
    expect(loc('#call-panel')).to_be_visible()
    expect(loc('#mobile-profile')).not_to_be_visible()
    expect(loc('#profile-open')).to_have_attribute('aria-expanded','true')
    expect(loc('#profile-open')).to_have_attribute('aria-controls','call-docked-profile')
    grip=loc('#call-panel .call-identity-text').bounding_box()
    p.mouse.move(grip['x']+12,grip['y']+10)
    p.mouse.down()
    p.mouse.move(230,220,steps=8)
    p.mouse.up()
    expect(dock).to_be_visible()
    assert p.evaluate("document.querySelector('#call-panel').style.left !== '' && activeCall.phase==='Listening'")
    dock.get_by_role('tab',name='Customize').click()
    expect(dock.locator('#profile-tab-customize')).to_be_visible()
    dock.get_by_role('tab',name='Customize').press('Escape')
    expect(dock).to_be_hidden()
    expect(loc('#profile-open')).to_be_focused()
    expect(loc('#call-panel')).to_be_visible()
    loc('#call-mute').click();expect(loc('#call-mute')).to_have_attribute('aria-pressed','true')
    assert p.evaluate('fx.micStarts===1 && fx.micStops===1')
    loc('#call-mute').click();ready(p,'fx.micStarts===2')
    # First chooser is cancelled. Its late grant may not close new chooser or stop new share.
    expect(loc('#call-video')).to_be_hidden();call_options(p)
    loc('#call-video').click();dialog=loc('#visual-choice')
    dialog.get_by_role('button',name='Share screen').click();expect(dialog).to_be_visible()
    dialog.get_by_role('button',name='Close',exact=True).click();expect(dialog).to_have_count(0)
    call_options(p);loc('#call-video').click();loc('#visual-choice').get_by_role('button',name='Share screen').click()
    p.evaluate('fx.grants[1]()');expect(loc('#call-video')).to_have_attribute('aria-pressed','true')
    p.evaluate('fx.grants[0]()');ready(p,'fx.streams.length===3 && fx.streams[2].stops===1')
    expect(loc('#call-video')).to_have_attribute('aria-pressed','true')
    assert p.evaluate('fx.streams[1].stops===0')
    # Queue an unsent private file/message behind an in-progress synthetic turn.
    p.evaluate("""activeCall.work={}; activeCall.queuedText={id:'fixture-q',message:'only in the original chat',files:[new File(['test'],'local-only.txt',{type:'text/plain'})]};""")
    session=p.evaluate("activeCall.id")
    loc('#new-chat-btn').click();ready(p,'activeCall?.suspended && !handleCallText')
    assert p.evaluate("activeCall.id")==session
    assert p.evaluate('fx.micStops===2 && fx.streams[1].stops===1')
    expect(loc('#call-bar')).to_be_hidden();expect(loc('#sidebar-call-dot')).to_be_hidden()
    expect(editor).to_have_value('');expect(loc('#selected-files > *')).to_have_count(0)
    loc('#dot-mode-btn').click();expect(editor).to_have_value('only in the original chat')
    expect(loc('#selected-files')).to_contain_text('local-only.txt')
    assert p.evaluate("activeCall.id")==session
    loc('#call-end').click();ready(p,'activeCall===null')
    assert p.evaluate('fx.micStops===2')
    assert [t['id'] for t in ctx.request.get(origin+'/api/tasks').json()['tasks']]==original_ids
    # Browser via Dot profile; no network, real end/control actions hit our isolated fake.
    loc('#assistant-menu summary').click();loc('#assistant-computer').click()
    expect(loc('#browser-control-bar')).to_be_visible()
    loc('#browser-options summary').click();loc('#browser-summarize').click()
    expect(editor).to_have_value('only in the original chat')
    expect(loc('#browser-status')).to_contain_text('draft was kept')
    loc('#browser-takeover').click();expect(loc('#browser-control-label')).to_have_text('You have control')
    expect(loc('#browser-mode-note')).to_be_visible();expect(loc('#browser-type-form')).to_be_hidden()
    loc('#browser-takeover').click();expect(loc('#browser-control-label')).to_have_text('Assistant mode')
    p.evaluate("fx.deferPoll=true")
    ready(p,"typeof fx.oldPoll==='function'")
    loc('#browser-options summary').click();loc('#browser-save-text').click()
    ready(p,"typeof fx.finishRead==='function'")
    loc('#browser-options summary').click();loc('#browser-reset').click()
    ready(p,"fx.actions.includes('close')")
    p.evaluate("fx.oldPoll({active:true,url:'https://example.invalid/old',control:'user'});fx.finishRead({text:'fixture-only'})")
    expect(loc('#browser-control-bar')).to_be_hidden();expect(loc('#browser-welcome')).to_contain_text('does not control your computer')
    expect(loc('#browser-external')).not_to_have_attribute('href', 'https://example.invalid/old')
    assert p.evaluate("fx.actions.filter(x=>x==='close').length===1")
    loc('#browser-close').click()
    p.evaluate("fx.failPoll=true")
    loc('#assistant-menu summary').click()
    loc('#assistant-computer').click()
    expect(loc('#browser-status')).to_contain_text('Could not connect')
    expect(loc('#browser-retry')).to_be_visible()
    expect(loc('#browser-form')).to_be_hidden()
    loc('#browser-retry').click()
    expect(loc('#browser-retry')).to_be_hidden()
    expect(loc('#browser-form')).to_be_visible()
    expect(loc('#browser-control-bar')).to_be_hidden()

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        origin=f'http://127.0.0.1:{server.server_port}'
        try:
            b=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
            ctx=b.new_context(viewport={'width':1363,'height':936},service_workers='block',reduced_motion='reduce')
            unexpected=[];downloads=[];errors=[]
            def guard(r):
                if r.request.url==origin+'/api/browser/frame.jpg':return r.fulfill(status=204,body='')
                if r.request.url.startswith(origin+'/'):return r.continue_()
                unexpected.append('outside local origin');return r.abort()
            ctx.route('**/*',guard);ctx.add_init_script(MEDIA)
            reg=ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'email':'scope@example.test','name':'Fixture','password':secrets.token_urlsafe(18)})
            assert reg.ok
            p=ctx.new_page();p.set_default_timeout(12000);p.set_default_navigation_timeout(30000)
            p.on('download',lambda _:downloads.append(True));p.on('pageerror',lambda e:errors.append(str(e)))
            p.goto(origin,wait_until='domcontentloaded')
            try:exercise(p,origin,ctx)
            except Exception:
                print('Fixture diagnostics:', errors, p.evaluate("({path:location.pathname,account:!!window.account,ready:window.document.querySelector('#message')?.disabled,sky:typeof window.openSkydive,dialogs:[...document.querySelectorAll('dialog[open]')].map(d=>d.getAttribute('aria-label'))})"),flush=True);raise
            assert not unexpected and not downloads and not errors,(unexpected,downloads,errors)
            ctx.close();b.close();print('PASS desktop: Dot confirmed reminder, cancel/edit/pause/resume, stale edit, owner/consent boundary, call scope/mute/release/drafts, screen consent, browser takeover/end; zero external requests or downloads')
        finally:server.shutdown();server.server_close()
if __name__=='__main__':run()
