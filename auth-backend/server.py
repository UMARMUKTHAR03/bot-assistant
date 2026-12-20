"""Private, loopback-only auth overlay. Original workspace & authentication code remain unmodified."""
import hmac, io, json, mimetypes, sys
from pathlib import Path
from urllib.parse import urlsplit
from functools import partial
HERE=Path(__file__).resolve().parent
def create(repo, guest, data_dir, *, harness_key):
    if not isinstance(harness_key,str) or len(harness_key)<32 or not harness_key.isascii():
        raise ValueError("Private loopback test key required")
    repo,guest=Path(repo).resolve(),Path(guest).resolve()
    sys.path.insert(0,str(repo))
    from app import Handler, ThreadingHTTPServer, Chat, STATIC_ROUTES
    from backend.accounts import Accounts
    from backend.transcribe import TranscriptionJobs, WhisperAdapter
    class UnavailableAdapter:
        def status(self):
            return {'ready':False,'model':'unconfigured','label':'Authentication preview only'}
    paths={'/before-login/':guest/'index.html'}
    types={'.html','.js','.css','.svg','.png','.json','.webp','.woff2'}
    for part in ('assets','styles','scripts','data'):
        for f in (guest/part).rglob('*'):
            if f.is_file() and f.suffix in types and f.resolve().is_relative_to(guest):
                paths['/before-login/'+f.relative_to(guest).as_posix()]=f
    class PrivateAuth(Handler):
        timeout=10
        def log_message(self,fmt,*args): pass
        def end_headers(self):
            p=urlsplit(self.path).path
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('X-Content-Type-Options','nosniff')
            if p=='/' or p.startswith(('/auth/','/oxygen-account/','/api/')) or p=='/account.js':
                self.send_header('Cache-Control','no-store')
            if p in ('/oxygen-account/login','/oxygen-account/signup','/oxygen-account/finish'):
                self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
            super().end_headers()
        def _local_host(self):
            harness=(self.headers.get_all('X-Oxygen-Local-Test') or [])
            forwarded=any(k.lower() in {'forwarded','via'} or k.lower().startswith('x-forwarded-') for k in self.headers.keys())
            if (self.client_address[0]!='127.0.0.1' or forwarded or
                self.headers.get_all('Host')!=[f'127.0.0.1:{self.server.server_port}'] or
                len(harness)!=1 or not hmac.compare_digest(harness[0].encode('utf-8'),harness_key.encode('ascii'))):
                self._json(403,{'error':'Open the local Oxygen preview URL.'}); return False
            return True
        def _send(self,status,body,ctype):
            if self.command in ('GET','HEAD') and urlsplit(self.path).path=='/' and status==200 and not hasattr(self,'owner'):
                self.send_response(303);self.send_header('Location','/before-login/');self.send_header('Cache-Control','no-store');self.end_headers();return
            super()._send(status,body,ctype)
        def do_GET(self):
            if not self._local_host():return
            p=urlsplit(self.path).path
            if p=='/oxygen-account/availability':
                return self._json(200,{'service':'oxygen-private-email-v1','scope':'disposable-loopback-only','providers':[],'email_verified':False})
            if p in ('/oxygen-account/login','/oxygen-account/signup'):
                html=(repo/'web/login.html').read_text().replace('src="/login.js"','src="/oxygen-account/entry.js"').replace('<form>','<form method="post" action="/oxygen-account/disabled">').replace('alt="Dot"','alt="Oxygen"')
                return self._send(200,html.encode(),'text/html; charset=utf-8')
            if p in ('/oxygen-account/entry.js','/oxygen-account/bridge.js'):
                return self._send(200,(HERE/('auth-entry.js' if p.endswith('/entry.js') else 'auth-bridge.js')).read_bytes(),'text/javascript; charset=utf-8')
            if p in paths:
                f=paths[p];content=f.read_bytes()
                if p=='/before-login/':
                    addition=b'<script src="/oxygen-account/bridge.js" data-oxygen-local-auth="v1"></script>'
                    content=content.replace(b'</body>',addition+b'</body>',1)
                return self._send(200,content,mimetypes.guess_type(f.name)[0] or 'application/octet-stream')
            if p=='/sw.js':
                return self._json(404,{'error':'Service workers are disabled in this temporary preview.'})
            # Real original gated workspace and bundled static code. No model, voice or provider calls.
            if p in STATIC_ROUTES or p in {'/account.js','/manifest.webmanifest','/api/health','/api/profile','/api/history','/api/conversations','/api/status'}:
                return super().do_GET()
            return self._json(503,{'error':'This isolated build enables Oxygen authentication only.'})
        def do_POST(self):
            if not self._local_host():return
            p=urlsplit(self.path).path
            if p not in {'/auth/register','/auth/login','/auth/logout'}:
                return self._json(503,{'error':'This isolated build enables Oxygen authentication only.'})
            expected='http://127.0.0.1:'+str(self.server.server_port)
            if self.headers.get_all('Origin')!=[expected] or self.headers.get('Sec-Fetch-Site')=='cross-site':
                return self._json(403,{'error':'Use the private Oxygen preview.'})
            if p!='/auth/logout':
                try:
                    lengths=self.headers.get_all('Content-Length') or []
                    if len(lengths)!=1 or self.headers.get('Transfer-Encoding'):raise ValueError()
                    length=int(lengths[0])
                    if not 0<length<=4096 or self.headers.get_content_type()!='application/json':raise ValueError()
                    body=self.rfile.read(length);email=json.loads(body)['email']
                    if not isinstance(email,str) or not email.strip().lower().endswith('.test'):raise ValueError()
                except (ValueError,KeyError,TypeError,UnicodeError,RecursionError):
                    return self._json(400,{'error':'Use a disposable .test email and a test password.'})
                if p=="/auth/register" and getattr(self,"_verified_email",None)!=email.strip().casefold():
                    return self._json(403,{"error":"Verified test email required."})
                original=self.rfile;self.rfile=io.BytesIO(body)
                try:return super().do_POST()
                finally:self.rfile=original
            return super().do_POST()
    # Only valid disposable identities can use these endpoints; never reuse a production DB or account.
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(PrivateAuth,chat=None,transcriber=TranscriptionJobs(WhisperAdapter(HERE/'unconfigured-exe',HERE/'unconfigured-model'))))
    server.accounts=Accounts(data_dir,lambda p:Chat(p,UnavailableAdapter()))
    server.accounts.origin='http://127.0.0.1:'+str(server.server_port)
    return server
