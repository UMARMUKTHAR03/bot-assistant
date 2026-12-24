"""Actual workspace entry/session-expiry recovery in Chromium with disposable users.
No external account or identity provider. The fixture expires the real DB session
and delays an otherwise valid response to verify stale in-flight work is rejected.
"""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import os
import sqlite3

from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts, digest
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet


DELAY_FIXTURE = """
const normalFetch = window.fetch.bind(window);
window.fetch = (url, options) => {
    const hit = window.holdWorkspaceSettings && new URL(url, location.href).pathname === '/api/settings';
    if (hit) window.holdWorkspaceSettings = false;
    const result = normalFetch(url, options);
    return hit ? result.then(response => new Promise(resolve => {
        window.lateResponseReady = true;
        window.releaseLateResponse = () => resolve(response);
    })) : result;
};
"""


def run():
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        observed = []
        class Probe(Quiet):
            def do_GET(self):
                observed.append((self.path, self.headers.get('X-Oxygen-Workspace-Context')))
                return super().do_GET()
            def do_POST(self):
                observed.append((self.path, self.headers.get('X-Oxygen-Workspace-Context')))
                return super().do_POST()
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Probe, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(Path(folder), lambda path: Chat(path, MockAdapter()))
        origin = f'http://127.0.0.1:{server.server_port}'
        server.accounts.origin = origin
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = pw.chromium.launch(executable_path=os.environ.get('OXYGEN_TEST_CHROMIUM'), args=['--no-sandbox','--disable-background-networking'])
            for width, height in [(1363, 936), (390, 844)]:
                ctx = browser.new_context(viewport={'width':width,'height':height},service_workers='block',is_mobile=width<600,has_touch=width<600)
                ctx.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
                ctx.add_init_script(DELAY_FIXTURE)
                page = ctx.new_page()
                page.set_default_timeout(12000)
                page.goto(origin)
                page.locator('input[name=name]').fill(f'Fixture {width}')
                page.locator('input[name=email]').fill(f'old-{width}@example.test')
                page.locator('input[name=password]').fill('synthetic-fixture-only')
                page.get_by_role('button',name='Create account',exact=True).click()
                page.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
                old_token = next(c['value'] for c in ctx.cookies() if c['name']=='bot_session')
                page.evaluate("""() => {window.holdWorkspaceSettings=true; void workspaceFetch('/api/settings').then(r=>r.json()).then(()=>window.lateResult='accepted',()=>window.lateResult='rejected')}""")
                page.wait_for_function('() => window.lateResponseReady === true')
                with sqlite3.connect(server.accounts.db) as db:
                    db.execute('UPDATE sessions SET expires=0 WHERE digest=?', (digest(old_token),))
                with page.expect_response(lambda r: r.url==origin+'/api/tasks') as denied:
                    page.evaluate("() => {void request('/api/tasks').catch(()=>{});}")
                assert denied.value.status==401
                recovery = page.locator('#workspace-session-recovery')
                expect(recovery).to_be_visible()
                expect(recovery.get_by_role('heading')).to_have_text('Sign in to ChatTPG again')
                expect(page.locator('#message')).to_be_hidden()
                expect(page.locator('#sidebar')).to_be_hidden()
                if width == 1363 and os.environ.get('OXYGEN_SESSION_SCREENSHOT'):
                    page.screenshot(path=os.environ['OXYGEN_SESSION_SCREENSHOT'])
                page.evaluate('() => window.releaseLateResponse()')
                page.wait_for_function("() => window.lateResult === 'rejected'")
                count = len([row for row in observed if row[0]=='/api/workspace'])
                assert page.evaluate("""async()=>{try{await request('/api/workspace',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"action":"list"}'});return false;}catch{return true;}}""")
                assert len([row for row in observed if row[0]=='/api/workspace'])==count
                recovery.get_by_role('link',name='Sign in again').click()
                expect(page.locator('input[name=email]')).to_be_visible()
                # Return to the account through the normal login form first.
                # Local login page uses a registration form by default; authenticate through same-origin
                # context request with fixture credentials to obtain the replacement browser cookie.
                login=ctx.request.post(origin+'/auth/login',headers={'Origin':origin},data={'email':f'old-{width}@example.test','password':'synthetic-fixture-only'})
                assert login.status==200
                page.goto(origin)
                page.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
                # Simulate another tab signing into a different account in the same browser context.
                switched=ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':f'New {width}','email':f'new-{width}@example.test','password':'synthetic-fixture-only'})
                assert switched.status==200
                with page.expect_response(lambda r: r.url==origin+'/api/workspace') as stale_write:
                    page.evaluate("""() => {void request('/api/workspace',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'create',name:'stale.pdf',text:'must not be written'})}).catch(()=>{});}""")
                assert stale_write.value.status==401
                expect(recovery).to_be_visible()
                expect(page.locator('#sidebar')).to_be_hidden()
                # Reload explicitly: cookie's current owner is the only displayed workspace.
                recovery.get_by_role('link',name='Reload workspace').click()
                page.wait_for_function(f"() => window.account && window.account.name === 'New {width}' && !document.querySelector('#message').disabled")
                assert page.evaluate("async()=> (await request('/api/workspace',{method:'POST',headers:{'Content-Type':'application/json'},body:'{\"action\":\"list\"}'})).files.length") == 0
                print(f'PASS {width}x{height}: real expired session, private shell hidden, late response rejected, request lockout, same-origin reentry, replacement-cookie stale mutation denied',flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()

if __name__=='__main__':run()
