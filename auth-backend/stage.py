"""Loopback-only email-before-registration candidate. No real deliveries; use a test SMTP sink."""
import hashlib, io, json, re, secrets, smtplib, threading, time
from email.message import EmailMessage
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit
from server import create as original
HERE=Path(__file__).parent
ADDR=re.compile(r"[a-z0-9][a-z0-9._+-]{0,63}@[a-z0-9][a-z0-9.-]{0,110}\.test",re.ASCII)
class Tickets:
    def __init__(self,clock=time.monotonic):
        self.clock=clock; self.rows={}; self.lock=threading.Lock()
    def issue(self,email):
        with self.lock:
            now=self.clock()
            self.rows={k:v for k,v in self.rows.items() if v[1]>now}
            if len(self.rows)>=256 or sum(e==email for e,_ in self.rows.values())>=5:return None
            t=secrets.token_urlsafe(32); self.rows[hashlib.sha256(t.encode()).digest()]=(email,now+600)
            return t
    def accept(self,email,t):
        if not isinstance(t,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',t):return False
        with self.lock:
            key=hashlib.sha256(t.encode()).digest(); row=self.rows.get(key)
            if not row or row[0]!=email or self.clock()>=row[1]:return False
            self.rows={k:v for k,v in self.rows.items() if v[0]!=email}
            return True
def create(repo,guest,data_dir,smtp_port,clock=time.monotonic,*,harness_key):
    srv=original(repo,guest,data_dir,harness_key=harness_key)
    tickets=Tickets(clock); origin=srv.accounts.origin
    constructor=srv.RequestHandlerClass; Parent=constructor.func
    class Stage(Parent):
        def do_GET(self):
            path=urlsplit(self.path).path
            if path not in ('/oxygen-account/signup','/oxygen-account/finish','/oxygen-account/verify.js'):return super().do_GET()
            if not self._local_host():return
            js=path.endswith('.js'); file='verify.js' if js else 'form.html'
            return self._send(200,(HERE/file).read_bytes(),'application/javascript' if js else 'text/html; charset=utf-8')
        def do_POST(self):
            path=urlsplit(self.path).path
            if path not in ('/auth/register','/oxygen-account/request'):return super().do_POST()
            if not self._local_host():return
            if self.headers.get_all('Origin')!=[origin] or self.headers.get('Sec-Fetch-Site')=='cross-site':
                return self._json(403,{'error':'Open the local Oxygen preview.'})
            try:
                lengths=self.headers.get_all('Content-Length') or []
                if len(lengths)!=1 or self.headers.get('Transfer-Encoding'):raise ValueError
                n=int(lengths[0])
                if not 0<n<=4096 or self.headers.get_content_type()!='application/json':raise ValueError
                data=json.loads(self.rfile.read(n)); email=data['email'].strip().casefold()
                if not ADDR.fullmatch(email):raise ValueError
                if path=='/auth/register':
                    name,password=data['name'],data['password']
                    if not isinstance(name,str) or not 1<=len(' '.join(name.split()))<=50 or re.search(r'[<>]',name):raise ValueError
                    if not isinstance(password,str) or not 10<=len(password)<=256:raise ValueError
                    (name+password).encode('utf-8')
            except (ValueError,TypeError,KeyError,AttributeError,UnicodeError,RecursionError):
                return self._json(400,{'error':'Use a disposable .test address and valid test details.'})
            if path=='/oxygen-account/request':
                if not srv.accounts.allow('email-stage:'+self.client_address[0],12):
                    return self._json(429,{'error':'Try again in one minute.'})
                token=tickets.issue(email)
                if token:
                    msg=EmailMessage();msg['To']=email;msg['From']='no-reply@oxygen.test';msg['Subject']='Verify your Oxygen test email'
                    msg.set_content('Open the Oxygen test link within 10 minutes. If you did not ask for it, ignore it.\n'+origin+'/oxygen-account/finish#'+token)
                    try:
                        with smtplib.SMTP('127.0.0.1',smtp_port,timeout=3) as smtp:smtp.send_message(msg)
                    except (OSError,smtplib.SMTPException):
                        return self._json(503,{'error':'Test mailbox unavailable. Please retry.'})
                return self._json(202,{'ok':True})
            if not srv.accounts.allow('verify:'+self.client_address[0],24):
                return self._json(429,{'error':'Try again in one minute.'})
            if not tickets.accept(email,data.pop('ticket',None)):return self._json(400,{'error':'Invalid or expired link. Request a new one.'})
            body=json.dumps(data).encode(); old_r=self.rfile;self.rfile=io.BytesIO(body)
            self.headers.replace_header('Content-Length',str(len(body)))
            self._verified_email=email
            try:return super().do_POST()
            finally:
                self.rfile=old_r
                self._verified_email=None
    srv.RequestHandlerClass=partial(Stage,**constructor.keywords)
    return srv
