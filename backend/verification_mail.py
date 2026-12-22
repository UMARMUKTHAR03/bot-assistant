"""Opt-in verification-only mail for an explicitly paired Firebase password user.

No registration, account linking, cookie minting or automatic email delivery.
"""
from contextlib import closing
import hmac
import hashlib
import unicodedata
import json
import re
import sqlite3
from backend import storage
import time
from urllib.parse import urlsplit,parse_qsl,urlencode
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler
from backend.firebase_native import FirebaseExchangeDenied,FirebaseExchangeUnavailable

BREVO="https://api.brevo.com/v3/smtp/email"
COOLDOWN=120
DAY=86400
MAX_DAY=3
MAX_GLOBAL_DAY=20
MAX_GLOBAL_MINUTE=3

class MailRateLimited(Exception):
    pass


def verification_url(link, project, key):
    try:
        if not isinstance(link,str) or not 1<=len(link)<=4096:raise ValueError()
        parsed=urlsplit(link)
        if parsed.scheme!="https" or parsed.netloc!=project+".firebaseapp.com" or parsed.path!="/__/auth/action" or parsed.fragment:
            raise ValueError()
        items=parse_qsl(parsed.query,strict_parsing=True,keep_blank_values=True,max_num_fields=5)
        data=dict(items)
        if len(items)!=len(data) or not {"mode","apiKey","oobCode"}<=data.keys() or set(data)-{"mode","apiKey","oobCode","lang","continueUrl"}:
            raise ValueError()
        origin="https://"+project+".web.app"
        if data["mode"]!="verifyEmail" or not data["apiKey"].isascii() or not hmac.compare_digest(data["apiKey"],key):
            raise ValueError()
        if not re.fullmatch(r"[A-Za-z0-9._~+-]{1,1024}",data["oobCode"]) or ("continueUrl" in data and data["continueUrl"]!=origin) or ("lang" in data and not re.fullmatch(r"[A-Za-z-]{1,20}",data["lang"])):
            raise ValueError()
        return origin+"/auth-action.html#"+urlencode({"mode":"verifyEmail","oobCode":data["oobCode"]})
    except (TypeError,ValueError,KeyError):
        raise FirebaseExchangeUnavailable() from None


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def brevo_sender(key, *, opener=None):
    if not isinstance(key,str) or not re.fullmatch(r"[!-~]{1,512}",key):
        raise ValueError("Invalid server mail credential.")
    send=opener or build_opener(ProxyHandler({}),NoRedirect()).open
    def deliver(payload):
        try:
            req=Request(BREVO,data=json.dumps(payload).encode(),method="POST",headers={
                "Content-Type":"application/json","Accept":"application/json","api-key":key})
            with send(req,timeout=10) as response:
                if response.status!=201 or response.geturl()!=BREVO:
                    raise FirebaseExchangeUnavailable()
        except Exception:
            raise FirebaseExchangeUnavailable() from None
    return deliver


class VerificationMail:
    def __init__(self, *, db, project, public_key, owner, uid, email, sender,
                 verify, get_user, generate, deliver, clock=time.time, allow_signup=False,reply_to=None,fresh_signup_only=False):
        if (not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]",project) or not re.fullmatch(r"AIza[A-Za-z0-9_-]{35}",public_key)
            or type(fresh_signup_only) is not bool
            or (fresh_signup_only and (owner or uid or email or not allow_signup))
            or (not fresh_signup_only and (not re.fullmatch(r"[0-9a-f]{32}",owner) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",uid)))
            or not all(isinstance(x,str) and len(x)<=254 and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",x) for x in ((sender,) if fresh_signup_only else (email,sender)))
            or reply_to is not None and (not isinstance(reply_to,str) or len(reply_to)>254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",reply_to))
            or type(allow_signup) is not bool or not all(callable(x) for x in (verify,get_user,generate,deliver))):
            raise ValueError("Incomplete verification mail configuration.")
        self.db,self.project,self.key,self.owner,self.uid,self.email,self.sender=db,project,public_key,owner,uid,email,sender
        self.verify,self.get_user,self.generate,self.deliver,self.clock=verify,get_user,generate,deliver,clock
        self.allow_signup=allow_signup
        self.fresh_signup_only=fresh_signup_only
        self.reply_to=reply_to
        with closing(storage.connect(db)) as cn,cn:
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_verification_mail_attempts
                (project TEXT NOT NULL, uid TEXT NOT NULL, created INTEGER NOT NULL)""")
            cn.execute("CREATE INDEX IF NOT EXISTS oxygen_verification_mail_attempts_idx ON oxygen_verification_mail_attempts(project,uid,created)")
            cn.execute("CREATE INDEX IF NOT EXISTS oxygen_verification_mail_global_idx ON oxygen_verification_mail_attempts(project,created)")
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_verification_mail_address_attempts
                (project TEXT NOT NULL, address_digest TEXT NOT NULL, created INTEGER NOT NULL)""")
            cn.execute("CREATE INDEX IF NOT EXISTS oxygen_verification_mail_address_idx ON oxygen_verification_mail_address_attempts(project,address_digest,created)")

    def issue(self, token):
        if not isinstance(token,str) or not 1<=len(token)<=8192:
            raise FirebaseExchangeDenied()
        try:
            claims=self.verify(token)
            now=int(self.clock())
            if type(claims) is not dict:raise FirebaseExchangeDenied()
            uid,email,source=claims.get("sub"),claims.get("email"),claims.get("firebase",{})
            if (claims.get("aud")!=self.project or claims.get("iss")!="https://securetoken.google.com/"+self.project
                or not isinstance(uid,str) or not 1<=len(uid)<=128 or any(unicodedata.category(c).startswith("C") for c in uid)
                or claims.get("uid",uid)!=uid or not isinstance(email,str) or not 1<=len(email)<=254
                or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email)
                or claims.get("email_verified") is not False or not isinstance(source,dict)
                or source.get("sign_in_provider")!="password" or source.get("tenant") is not None
                or type(claims.get("auth_time")) is not int or not now-300<=claims["auth_time"]<=now
                or type(claims.get("exp")) is not int or claims["exp"]<=now):
                raise FirebaseExchangeDenied()
            paired=not self.fresh_signup_only and uid==self.uid
            if paired and email!=self.email:
                raise FirebaseExchangeDenied()
            if not paired and (not self.allow_signup or not email.isascii() or email.casefold()==self.email.casefold()):
                raise FirebaseExchangeDenied()
            user=self.get_user(uid)
            if user.uid!=uid or user.email!=email or user.email_verified is not False or user.disabled:
                raise FirebaseExchangeDenied()
            # Recipient is the fresh server-side provider account, never a request field.
            recipient=user.email
            normalized=recipient.casefold()
            address_digest=hashlib.sha256((self.project+"\0"+normalized).encode()).hexdigest()
            with closing(storage.connect(self.db)) as cn,cn:
                cn.execute("BEGIN IMMEDIATE")
                row=cn.execute("""SELECT a.id,a.email FROM oxygen_firebase_native_identity i
                    JOIN accounts a ON i.owner=a.id WHERE i.project=? AND i.uid=?""",(self.project,uid)).fetchone()
                if paired:
                    if row!=(self.owner,self.email):raise FirebaseExchangeDenied()
                else:
                    # This enrolment path must not recover or take over existing native accounts.
                    if row or any(address.casefold()==normalized for address, in cn.execute("SELECT email FROM accounts WHERE email IS NOT NULL")):
                        raise FirebaseExchangeDenied()
                cn.execute("DELETE FROM oxygen_verification_mail_attempts WHERE created<=?",(now-DAY,))
                cn.execute("DELETE FROM oxygen_verification_mail_address_attempts WHERE created<=?",(now-DAY,))
                attempts=cn.execute("SELECT count(*),max(created) FROM oxygen_verification_mail_attempts WHERE project=? AND uid=?",(self.project,uid)).fetchone()
                address_attempts=cn.execute("SELECT count(*),max(created) FROM oxygen_verification_mail_address_attempts WHERE project=? AND address_digest=?",(self.project,address_digest)).fetchone()
                global_count=cn.execute("SELECT count(*) FROM oxygen_verification_mail_attempts WHERE project=?",(self.project,)).fetchone()[0]
                minute_count=cn.execute("SELECT count(*) FROM oxygen_verification_mail_attempts WHERE project=? AND created>?",(self.project,now-60)).fetchone()[0]
                if (global_count>=MAX_GLOBAL_DAY or minute_count>=MAX_GLOBAL_MINUTE or
                    any(count>=MAX_DAY or latest is not None and now-latest<COOLDOWN for count,latest in (attempts,address_attempts))):
                    raise MailRateLimited()
                # Reserve every budget before external generation; no automatic retry.
                cn.execute("INSERT INTO oxygen_verification_mail_attempts VALUES(?,?,?)",(self.project,uid,now))
                cn.execute("INSERT INTO oxygen_verification_mail_address_attempts VALUES(?,?,?)",(self.project,address_digest,now))
            # Recheck the provider state at the dispatch boundary; reservation remains on failure.
            current=self.get_user(uid)
            if current.uid!=uid or current.email!=recipient or current.email_verified is not False or current.disabled:
                raise FirebaseExchangeDenied()
            link=verification_url(self.generate(recipient),self.project,self.key)
            payload={"sender":{"email":self.sender,"name":"Oxygen"},
                     "to":[{"email":recipient,"contactPixelTrackingConsent":False}],
                     "subject":"Verify your Oxygen email",
                     "textContent":"Open the direct Oxygen verification page and explicitly choose Verify email. If you did not request this, ignore this email.\n\n"+link}
            current=self.get_user(uid)
            if current.uid!=uid or current.email!=recipient or current.email_verified is not False or current.disabled:
                raise FirebaseExchangeDenied()
            if self.reply_to is not None:payload["replyTo"]={"email":self.reply_to,"name":"Oxygen"}
            self.deliver(payload)
        except (FirebaseExchangeDenied,FirebaseExchangeUnavailable,MailRateLimited):
            raise
        except Exception:
            raise FirebaseExchangeUnavailable() from None
