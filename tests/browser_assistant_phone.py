"""Touch-emulated mobile-web acceptance; no native or physical hardware claims."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from tests.browser_assistant_controls import call_options, Quiet,MEDIA,CONTROLS,ready
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        origin=f'http://127.0.0.1:{server.server_port}'
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            ctx=browser.new_context(viewport={'width':390,'height':844},has_touch=True,is_mobile=True,service_workers='block',reduced_motion='reduce')
            blocked=[];errors=[]
            def route(r):
                if r.request.url.startswith(origin+'/'):return r.continue_()
                blocked.append(True);return r.abort()
            ctx.route('**/*',route);ctx.add_init_script(MEDIA)
            assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Touch fixture','email':'phone@example.test','password':secrets.token_urlsafe(17)}).ok
            p=ctx.new_page();p.set_default_timeout(6500);p.on('pageerror',lambda e:errors.append(str(e)))
            p.goto(origin,wait_until='domcontentloaded')
            ready(p,"window.account&&!document.querySelector('#message').disabled&&typeof window.openSkydive==='function'")
            p.evaluate("() => {"+CONTROLS+"}");nav=p.locator('.phone-tabs')
            nav.get_by_role('button',name='More',exact=True).tap()
            p.locator('.phone-grid').get_by_role('button',name='Skydive',exact=True).tap()
            sky=p.locator('#skydive');expect(sky).to_be_visible();sky.get_by_role('button',name='Expand Skydive').tap()
            sky.get_by_role('button',name='Screen',exact=True).tap()
            sky.get_by_role('button',name='Minimize Skydive').tap()
            p.evaluate('fx.grants[0]()');ready(p,"fx.streams.length===1 && fx.streams[0].stops===1")
            sky.get_by_role('button',name='Close Skydive').tap();expect(sky).to_be_hidden()
            nav.get_by_role('button',name='TOD',exact=True).tap()
            expect(p.locator('#dot-new-chat')).to_be_visible()
            expect(p.locator('#profile-open')).to_be_visible()
            p.locator('#profile-open').tap()
            expect(p.locator('#mobile-profile')).to_be_visible()
            expect(p.locator('#profile-open')).to_have_attribute('aria-expanded','true')
            p.locator('#mobile-profile').get_by_role('button',name='Close',exact=True).tap()
            expect(p.locator('#mobile-profile')).to_be_hidden()
            expect(p.locator('#profile-open')).to_have_attribute('aria-expanded','false')
            editor=p.locator('#message');editor.fill('Remind me in 45 minutes to review the mobile fixture')
            p.locator('#send').tap()
            d=p.get_by_role('dialog',name='Review task');d.get_by_role('button',name='Schedule').tap();expect(d).to_be_hidden()
            editor.blur()
            nav.get_by_role('button',name='More',exact=True).tap()
            p.locator('.phone-grid').get_by_role('button',name='Scheduled',exact=True).tap()
            tasks=p.locator('#tasks-dialog');tasks.get_by_role('button',name='Edit',exact=True).tap()
            edit=p.get_by_role('dialog',name='Edit task')
            edit.get_by_label('Instructions',exact=True).fill('Edited on touch')
            edit.get_by_role('button',name='Save changes').tap();expect(edit).to_be_hidden();expect(tasks).to_contain_text('Edited on touch')
            p.locator('#tasks-close-btn').tap()
            # Use the visible mobile call entry and emulate a microphone, never access real audio.
            start=p.locator('#phone-voice') if p.locator('#phone-voice').is_visible() else p.locator('#call-open')
            start.tap();ready(p,"activeCall?.phase==='Listening'")
            p.locator('#call-mute').tap();expect(p.locator('#call-mute')).to_have_attribute('aria-pressed','true')
            call_options(p,lambda el:el.tap());p.locator('#call-minimize').tap();expect(p.locator('#call-bar')).to_be_visible()
            p.locator('#profile-open').tap()
            expect(p.locator('#mobile-profile')).to_be_visible()
            expect(p.locator('#call-docked-profile')).to_be_hidden()
            assert p.evaluate('activeCall !== null')
            p.locator('#mobile-profile').get_by_role('button',name='Close',exact=True).tap()
            expect(p.locator('#mobile-profile')).to_be_hidden()
            expect(p.locator('#call-bar')).to_be_visible()
            p.locator('#bar-end').tap();ready(p,"activeCall===null")
            assert p.evaluate('fx.micStarts===1&&fx.micStops===1&&document.documentElement.scrollWidth<=innerWidth')
            assert not errors and not blocked,(errors,blocked)
            print('PASS 390×844 Chromium touch: More → Skydive/cancel pending capture, Dot reminder, Scheduled → Edit, call/mute/minimize/end; zero external requests')
            ctx.close();browser.close()
        finally:server.shutdown();server.server_close()
if __name__=='__main__':run()
