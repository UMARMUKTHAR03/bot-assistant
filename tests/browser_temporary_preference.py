"""Temporary preference is account-scoped, explicit, and persisted; no real user data."""
from functools import partial
import os,secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from tests.browser_workspace_entry import Quiet
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f'http://127.0.0.1:{server.server_port}'
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
            for w,h,touch in ((1363,936,False),(390,844,True)):
                creds={'name':'Fixture','email':f'temp-pref-{w}@example.test','password':secrets.token_urlsafe(20)}
                def setup(register,who):
                    ctx=browser.new_context(viewport={'width':w,'height':h},has_touch=touch,is_mobile=touch,service_workers='block')
                    blocked=[]
                    def guard(r):
                        if r.request.url.startswith(origin+'/'):return r.continue_()
                        blocked.append(r.request.url);return r.abort()
                    ctx.route('**/*',guard)
                    assert ctx.request.post(origin+('/auth/register' if register else '/auth/login'),headers={'Origin':origin},data=who).ok
                    p=ctx.new_page();p.goto(origin)
                    p.wait_for_function("() => (window.account && window.prefsReady && !document.querySelector('#message').disabled)")
                    p.evaluate('window.prefsReady')
                    return ctx,p,blocked
                def enter(p):
                    p.locator('#temp-chat-btn').click()
                    expect(p.locator('#temp-chat-btn')).to_have_attribute('aria-pressed','true')
                def choose(p,label):
                    p.locator('.temp-options').filter(has_text='personalized').first.click()
                    d=p.get_by_role('dialog',name='Temporary chat settings');expect(d).to_be_visible()
                    d.get_by_role('button',name=label,exact=False).filter(has_text=label).first.click()
                    expect(d).to_have_count(0)
                c,p,b1=setup(True,creds);enter(p)
                expect(p.locator('.temp-options').filter(has_text='Unpersonalized')).to_be_visible()
                choose(p,'Personalized');expect(p.locator('.temp-options').filter(has_text='Personalized')).to_be_visible()
                p.locator('#temp-chat-btn').click();enter(p)
                assert p.evaluate('window.tempPersonalized') is True
                c2,p2,b2=setup(False,creds);enter(p2)
                assert p2.evaluate('window.tempPersonalized') is True
                choose(p2,'Unpersonalized');assert p2.evaluate('window.tempPersonalized') is False
                # Existing tab originally had personalized=true; another setting change must not revert it.
                p.evaluate("savePreferences({warmth:'More'})")
                p.locator('#temp-chat-btn').click();enter(p)
                assert p.evaluate('window.tempPersonalized') is False
                p2.locator('#temp-chat-btn').click();enter(p2)
                assert p2.evaluate('window.tempPersonalized') is False
                p2.reload();p2.wait_for_function("() => (window.account && !document.querySelector('#message').disabled)");enter(p2)
                assert p2.evaluate('window.tempPersonalized') is False
                c3,p3,b3=setup(True,{'name':'Other','email':f'temp-other-{w}@example.test','password':secrets.token_urlsafe(20)});enter(p3)
                assert p3.evaluate('window.tempPersonalized') is False
                # Settings uses a real persistent preference without deleting the instructions text.
                p2.locator('#temp-chat-btn').click()
                if touch:p2.locator('#sidebar-toggle').click()
                p2.locator('#settings-open').click()
                if p2.locator('#settings-category-picker').is_visible(): p2.locator('#settings-category-picker').click()
                p2.locator('[data-settings-cat=personalization]').click()
                toggle=p2.get_by_role('switch',name='Use custom instructions')
                expect(toggle).to_be_checked()
                toggle.uncheck()
                p2.wait_for_function('() => window.prefs.customInstructionsEnabled===false')
                toggle.check()
                p2.wait_for_function('() => window.prefs.customInstructionsEnabled===true')
                p2.get_by_label('Warmth',exact=True).select_option('More')
                p2.wait_for_function('() => window.prefs.warmth==="More"')
                p2.get_by_label('Emojis',exact=True).select_option('Less')
                p2.wait_for_function('() => window.prefs.emojis==="Less"')
                assert not (b1+b2+b3)
                print(f'PASS {w}x{h}: default private, explicit save, same account across sessions, reset, separate account',flush=True)
                for c in (c,c2,c3):c.close()
            browser.close()
        finally:server.shutdown();server.server_close()
if __name__=='__main__':run()
