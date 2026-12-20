"""Reproducible loopback SMTP + real Chromium signup verification. Never delivers mail."""
import argparse, email, hashlib, json, queue, secrets, socketserver, sqlite3, subprocess, tempfile, threading
from email.policy import default
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from stage import create
class Sink(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(5)
        response=lambda x:self.wfile.write(x.encode()+b'\r\n')
        response('220 Oxygen test capture')
        while True:
            line=self.rfile.readline(2048)
            if not line:return
            v=line.upper().split(b' ',1)[0].strip()
            if v in (b'EHLO',b'HELO',b'MAIL',b'RCPT',b'RSET'):response('250 localhost')
            elif v==b'QUIT':response('221 Bye');return
            elif v==b'DATA':
                response('354 Enter message');lines=[]
                for _ in range(80):
                    line=self.rfile.readline(2048)
                    if line==b'.\r\n':break
                    if not line:return
                    lines.append(line)
                else:return
                self.server.received.put(email.message_from_bytes(b''.join(lines),policy=default));response('250 Captured')
            else:response('500 Not supported')
def run(repo,guest,binary):
    pin="65c1119127e6ffd5fb6df7837220f9b0ea87f6e2"
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],text=True).strip()
    if git("rev-parse","HEAD")!=pin or git("status","--porcelain","--","app.py","backend","web"):
        raise ValueError("Pass a separate clean workspace checkout at the documented commit")
    workspace=(repo/'web/index.html').read_bytes(); report={'profiles':[], 'transport':'localhost SMTP capture only; no Internet delivery', 'device':'Chromium viewports, not physical phones','signed_in_page_sha256':hashlib.sha256(workspace).hexdigest()}
    with socketserver.ThreadingTCPServer(('127.0.0.1',0),Sink) as sink, tempfile.TemporaryDirectory() as td,sync_playwright() as pw:
        sink.received=queue.Queue(); threading.Thread(target=sink.serve_forever,daemon=True).start()
        clock=[100000.0]; key=secrets.token_urlsafe(32); hdr={"X-Oxygen-Local-Test":key}
        with create(repo,guest,Path(td),sink.server_address[1],clock=lambda:clock[0],harness_key=key) as app:
            threading.Thread(target=app.serve_forever,daemon=True).start();origin=app.accounts.origin
            browser=pw.chromium.launch(headless=True,executable_path=str(binary) if binary else None)
            try:
                for ix,(width,height) in enumerate(((1366,900),(390,844),(360,800))):
                    findings=[];ctx=browser.new_context(viewport={'width':width,'height':height},service_workers='block',extra_http_headers=hdr);page=ctx.new_page();external=[]
                    def routes(r):
                        if r.request.url.startswith((origin+'/','data:','blob:')):r.continue_()
                        else:external.append(r.request.url);r.abort()
                    ctx.route('**/*',routes)
                    addr=f'stage{ix}@example.test';pwd=secrets.token_urlsafe(20);data={'email':addr,'name':'Oxygen Tester','password':pwd}
                    def post(path,d,header=None):return ctx.request.post(origin+path,data=d,headers=header or {'Origin':origin}).status
                    def request():
                        page.goto(origin+'/before-login/#login');page.locator('#oxygen-signup-link').click()
                        page.get_by_label('Email',exact=True).fill(addr)
                        page.get_by_role('button',name='Send verification link').click()
                        expect(page.get_by_role('status')).to_contain_text('local test mailbox')
                        mail=sink.received.get(timeout=3)
                        assert mail['To']==addr and mail['From']=='no-reply@oxygen.test'
                        link=mail.get_content().strip().splitlines()[-1]
                        assert link.startswith(origin+'/oxygen-account/finish#')
                        return link
                    no_key=pw.request.new_context()
                    try: assert no_key.get(origin+'/api/profile').status==403
                    finally: no_key.dispose()
                    findings.append('Requests without the disposable harness key rejected')
                    assert post('/auth/register',data)==400
                    findings.append('native registration requires a verification ticket')
                    link=request(); ticket=urlsplit(link).fragment
                    assert post('/auth/login',data)==401
                    assert not ctx.cookies()
                    findings.append('real SMTP message captured at localhost; no pre-verification account/session')
                    page.goto(link);assert page.url==origin+'/oxygen-account/finish'
                    assert not ctx.cookies();findings.append('opening link does not create an account; ticket removed from address bar')
                    assert post('/auth/register',dict(data,email='other@example.test',ticket=ticket))==400
                    assert post('/auth/register',dict(data,ticket=ticket),{'Origin':'http://other.test'})==403
                    findings.append('ticket bound to address and private origin')
                    if ix==0:
                        clock[0]+=601
                        assert post('/auth/register',dict(data,ticket=ticket))==400
                        link=request();ticket=urlsplit(link).fragment; page.goto(link)
                        findings.append('10-minute expiry enforced; fresh link works')
                    page.get_by_label('Email',exact=True).fill(addr);page.get_by_label('Name',exact=True).fill(data['name']);page.get_by_label('New password').fill(pwd)
                    page.get_by_role('button',name='Verify and create account').click();page.wait_for_url(origin+'/')
                    response=ctx.request.get(origin+'/')
                    assert response.body()==workspace and response.headers['cache-control'].split(',')[0]=='no-store'
                    current=next(c for c in ctx.cookies() if c['name']=='bot_session')
                    assert current['httpOnly'] and current['sameSite']=='Lax' and current['path']=='/'
                    session=current['value']
                    findings.append('explicit verification created the native account; unchanged after-login workspace, HttpOnly session')
                    assert post('/auth/logout',{})==200 and post('/auth/register',dict(data,ticket=ticket))==400
                    findings.append('reused link rejected after verification')
                    page.goto(origin+'/oxygen-account/login'); page.locator('[name=email]').fill(addr);page.locator('[name=password]').fill(pwd);page.locator('[type=submit]').click()
                    page.wait_for_url(origin+'/');assert not external
                    resumed=next(c['value'] for c in ctx.cookies() if c['name']=='bot_session')
                    assert resumed!=session
                    stale=pw.request.new_context(extra_http_headers=dict(hdr,Cookie='bot_session='+session))
                    try:
                        assert stale.get(origin+'/',max_redirects=0).status==303
                        assert stale.get(origin+'/api/profile').status==401
                    finally:stale.dispose()
                    assert post('/auth/login',data)==200
                    assert next(c['value'] for c in ctx.cookies() if c['name']=='bot_session')!=resumed
                    rotated=pw.request.new_context(extra_http_headers=dict(hdr,Cookie='bot_session='+resumed))
                    try:assert rotated.get(origin+'/api/profile').status==401
                    finally:rotated.dispose()
                    findings.append('Oxygen native login reopened the workspace with a rotated cookie; revoked sessions denied access; no external browser requests')
                    if ix==2:
                        for _ in range(3):
                            assert post('/auth/login',dict(data,password='incorrect-disposable-password'),{'Origin':'https://untrusted.test'})==403
                        blocked=False
                        for _ in range(24):
                            status=post('/auth/login',dict(data,password='incorrect-disposable-password'))
                            if status==429:
                                blocked=True;break
                            assert status==401
                        assert blocked
                        findings.append('Cross-origin login denied and repeated failed login rate limited')
                    report['profiles'].append({'viewport':[width,height],'passed':findings});ctx.close()
            finally:browser.close();app.shutdown();sink.shutdown()
    report['passed']=sum(len(x['passed']) for x in report['profiles'])
    return report
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--repo',type=Path,required=True);p.add_argument('--guest',type=Path,default=Path(__file__).resolve().parents[1]/'before-login');p.add_argument('--browser',type=Path);p.add_argument('--out',type=Path)
    a=p.parse_args();r=run(a.repo.resolve(),a.guest.resolve(),a.browser.resolve() if a.browser else None)
    if a.out: a.out.write_text(json.dumps(r,indent=2)+'\n')
    print(str(r['passed'])+' checks passed across '+str(len(r['profiles']))+' local Chromium profiles')
