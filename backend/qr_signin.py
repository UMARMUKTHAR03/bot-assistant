"""Opt-in QR session handoff. Process-local, short-lived grants; durable account identity."""
from contextlib import closing
from dataclasses import dataclass
from http.cookies import SimpleCookie,CookieError
import base64,math,hashlib,hmac,json,re,secrets,sqlite3,threading,time
from backend import storage
from backend.accounts import digest

class Denied(Exception):pass
class DirectRequired(Denied):pass
class Ended(Denied):pass

@dataclass
class Grant:
    secret:str
    browser:str
    code:str
    expires:float
    approver:str=""
    owner:str=""
    state:str="pending"
    failures:int=0

class QRSignIn:
    def __init__(self,db,project,origin,clock=time.time,ttl=120):
        if not origin.startswith("https://") or not 1<=ttl<=120:raise ValueError()
        self.db,self.project,self.origin,self.clock,self.ttl=db,project,origin,clock,ttl
        self.items={};self.lock=threading.Lock();self.approval_key=secrets.token_bytes(32)
    @staticmethod
    def initialize(db):
        with closing(storage.connect(db)) as cn,cn:
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_qr_direct_session(
                digest TEXT PRIMARY KEY REFERENCES sessions(digest) ON DELETE CASCADE,
                project TEXT NOT NULL, uid TEXT NOT NULL, provider TEXT NOT NULL)""")
    def _prune(self):
        self.items={k:v for k,v in self.items.items() if self.clock()<v.expires}
    def _grant(self,ticket):
        self._prune()
        if not isinstance(ticket,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",ticket) or ticket not in self.items:raise Denied()
        return self.items[ticket]
    def _direct(self,cn,session_digest):
        row=cn.execute("""SELECT s.owner,s.expires FROM sessions s JOIN oxygen_qr_direct_session d ON d.digest=s.digest
                 JOIN oxygen_firebase_native_identity i ON i.project=d.project AND i.uid=d.uid AND i.owner=s.owner
                 WHERE s.digest=? AND s.expires>? AND d.project=? AND d.provider IN ('password','google.com','apple.com','phone')""",
                 (session_digest,self.clock(),self.project)).fetchone()
        if not row:raise Denied()
        return row
    def _active(self,cn,token):
        return cn.execute("SELECT 1 FROM sessions WHERE digest=? AND expires>?",(digest(token),self.clock())).fetchone()
    def create(self,prior):
        with self.lock,closing(storage.connect(self.db)) as cn:
            if self._active(cn,prior):raise Denied()
            self._prune()
            if len(self.items)>=40:raise Denied()
            ticket,secret,browser=secrets.token_urlsafe(24),secrets.token_urlsafe(32),secrets.token_urlsafe(32)
            code=f"{secrets.randbelow(100000000):08d}"
            expires=self.clock()+self.ttl
            import cv2
            mat=cv2.QRCodeEncoder_create().encode(self.origin+"/auth/qr/approve#"+ticket)
            mat=cv2.copyMakeBorder(mat,4,4,4,4,cv2.BORDER_CONSTANT,value=255)
            mat=cv2.resize(mat,None,fx=6,fy=6,interpolation=cv2.INTER_NEAREST)
            ok,png=cv2.imencode(".png",mat)
            if not ok:raise Denied()
            self.items[ticket]=Grant(digest(secret),digest(browser),code,expires)
            return {"ticket":ticket,"secret":secret,"code":code,"expiresIn":self.ttl,
                    "image":"data:image/png;base64,"+base64.b64encode(png).decode("ascii")},browser
    def _approval(self,ticket,session):
        return hmac.new(self.approval_key,(ticket+":"+digest(session)).encode(),hashlib.sha256).hexdigest()
    def status(self,ticket,session):
        with self.lock,closing(storage.connect(self.db)) as cn:
            # For signed-out callers do not distinguish a valid ticket from a missing one.
            try:owner,_=self._direct(cn,digest(session))
            except Denied:raise DirectRequired() from None
            try:g=self._grant(ticket)
            except Denied:raise Ended() from None
            if g.state!="pending":raise Ended()
            name,email=cn.execute("SELECT name,email FROM accounts WHERE id=?",(owner,)).fetchone()
            hint=""
            if isinstance(email,str) and "@" in email:
                local,domain=email.rsplit("@",1)
                hint=local[:1]+"•••"+(local[-2:] if len(local)>3 else "")+"@"+domain
            return {"name":name,"accountHint":hint,"expiresIn":max(0,math.ceil(g.expires-self.clock())),
                    "approval":self._approval(ticket,session)}
    def decline(self,ticket,session,approval):
        with self.lock,closing(storage.connect(self.db)) as cn:
            g=self._grant(ticket)
            self._direct(cn,digest(session))
            if g.state!="pending" or not isinstance(approval,str) or not hmac.compare_digest(approval,self._approval(ticket,session)):raise Denied()
            g.state="cancelled"
    def approve(self,ticket,code,session,confirmed,approval):
        if confirmed is not True:raise Denied()
        with self.lock,closing(storage.connect(self.db)) as cn:
            g=self._grant(ticket)
            owner,_=self._direct(cn,digest(session))
            if g.state!="pending" or not isinstance(approval,str) or not hmac.compare_digest(approval,self._approval(ticket,session)):raise Denied()
            if not isinstance(code,str) or not hmac.compare_digest(code,g.code):
                g.failures+=1
                if g.failures>=3:g.state="cancelled"
                raise Denied()
            g.state="approved";g.owner=owner;g.approver=digest(session)
    def _bound(self,g,secret,browser):
        if not all(isinstance(x,str) and re.fullmatch(r"[A-Za-z0-9_-]{43}",x) for x in (secret,browser)):raise Denied()
        if not hmac.compare_digest(digest(secret),g.secret) or not hmac.compare_digest(digest(browser),g.browser):raise Denied()
    def cancel(self,ticket,secret,browser):
        with self.lock:
            g=self._grant(ticket);self._bound(g,secret,browser)
            if g.state not in ("pending","approved"):raise Denied()
            g.state="cancelled"
    def redeem(self,ticket,secret,browser,prior):
        with self.lock,closing(storage.connect(self.db)) as cn,cn:
            g=self._grant(ticket);self._bound(g,secret,browser)
            if g.state=="pending":return None
            if g.state!="approved":raise Denied()
            g.state="redeemed" # consume even if session invalid, DB failure, or prior desktop signed in
            cn.execute("PRAGMA foreign_keys=ON");cn.execute("BEGIN IMMEDIATE")
            if self._active(cn,prior):raise Denied()
            owner,expires=self._direct(cn,g.approver)
            if owner!=g.owner:raise Denied()
            age=min(900,int(expires-self.clock()))
            if age<1:raise Denied()
            new=secrets.token_urlsafe(32)
            cn.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(new),owner,int(self.clock())+age))
            return f"bot_session={new}; Max-Age={age}; HttpOnly; SameSite=Lax; Path=/; Secure"
    def handle(self,h,path):
        # All challenge operations use bounded same-origin JSON POST. Ticket never in an HTTP URL.
        if (h.command!="POST" or h.path!=path or h.headers.get_all("Host")!=[self.origin.removeprefix("https://")]
            or h.headers.get_all("Origin")!=[self.origin] or h.headers.get_all("X-Oxygen-Auth")!=["1"]
            or h.headers.get_all("Sec-Fetch-Site") not in (None,["same-origin"])):
            return h._json(403,{"error":"Open ChatTPG at its own address."})
        operation=path.rsplit("/",1)[-1]
        limits={"create":4,"status":8,"grant":6,"decline":6,"redeem":60,"cancel":8}
        if operation not in limits:return h._json(404,{"error":"QR unavailable."})
        if not h.server.accounts.allow("qr-"+operation+":"+h.client_address[0],limits[operation]):
            return h._json(429,{"error":"Wait before trying again."})
        try:
            lens=h.headers.get_all("Content-Length") or []
            if h.headers.get_all("Transfer-Encoding") or len(lens)!=1 or not re.fullmatch(r"[1-9][0-9]{0,3}",lens[0]) or int(lens[0])>1024 or h.headers.get_content_type()!="application/json":
                h.close_connection=True;raise Denied()
            raw=h.rfile.read(int(lens[0]))
            if len(raw)!=int(lens[0]):raise Denied()
            data=json.loads(raw)
            required={"create":set(),"status":{"ticket"},"grant":{"ticket","code","confirmed","approval"},"decline":{"ticket","approval"},"redeem":{"ticket","secret"},"cancel":{"ticket","secret"}}[operation]
            if type(data) is not dict or set(data)!=required:raise Denied()
            jar=SimpleCookie();jar.load(h.headers.get("Cookie",""))
            local=jar["bot_session"].value if "bot_session" in jar else ""
            browser=jar["oxygen_qr_browser"].value if "oxygen_qr_browser" in jar else ""
            if operation=="create":
                result,bind=self.create(local)
                h.session_cookie=f"oxygen_qr_browser={bind}; Max-Age={self.ttl}; HttpOnly; SameSite=Strict; Path=/auth/qr; Secure"
                return h._json(200,result)
            if operation=="status":return h._json(200,self.status(data["ticket"],local))
            elif operation=="grant":self.approve(data["ticket"],data["code"],local,data["confirmed"],data["approval"])
            elif operation=="decline":self.decline(data["ticket"],local,data["approval"])
            elif operation=="cancel":self.cancel(data["ticket"],data["secret"],browser)
            elif operation=="redeem":
                cookie=self.redeem(data["ticket"],data["secret"],browser,local)
                if cookie is None:return h._json(200,{"state":"pending"})
                if local: h.server.accounts.revoke_session_connections(h.server,digest(local))
                h.session_cookie=cookie
                return h._json(200,{"state":"approved"})
            return h._json(200,{"ok":True})
        except DirectRequired:
            return h._json(401,{"state":"direct_signin_required"})
        except Ended:
            return h._json(410,{"state":"ended"})
        except (Denied,ValueError,TypeError,CookieError,RecursionError):
            return h._json(403,{"error":"QR sign-in was not completed."})
        except Exception:
            return h._json(503,{"error":"QR sign-in is unavailable."})
