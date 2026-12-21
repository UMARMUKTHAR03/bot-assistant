"""Optional account pilot on the existing API host; ordinary guest routes delegate unchanged."""
from base64 import b64encode
from datetime import datetime, timezone
from pathlib import Path
from threading import BoundedSemaphore
from types import MappingProxyType, SimpleNamespace
import hmac
import json
import re
import sys
import time

from server import Handler, FRONTEND, HOST, start

ROOT=Path(__file__).resolve().parents[1]/"hosted-auth-candidate"
sys.path.insert(0,str(ROOT))
from hosted_auth import BASE, ProviderUnavailable, Rejected, StagedAuth, configure
from profiles import configure_profiles
from workspace_adapter import NativeWorkspaceAdapter, WORKSPACE, ABSOLUTE, workspace_route

ORIGIN="https://"+HOST
GUEST=FRONTEND+"/oxygen-app/"
MAIN="https://bot-assistant-umarmukthar03.onrender.com/"
PREFIX="/oxygen-account/"
API=PREFIX+"_auth/"
PROFILE_COLLECTION="oxygen_public_auth_pilot_profiles_v1"
CREDENTIAL_PATH="/etc/secrets/oxygen-firebase-public-pilot.json"
REALM='Basic realm="Oxygen verified-email pilot", charset="UTF-8"'
VIEWS=frozenset(PREFIX+x for x in ("signup","login","reset","finish","logout"))
STATIC=MappingProxyType({
    PREFIX+"form.js":("account-page.mjs","text/javascript; charset=utf-8"),
    PREFIX+"navigation.js":("workspace-link.mjs","text/javascript; charset=utf-8"),
    PREFIX+"firebase.js":("vendor/firebase-email.bundle.mjs","text/javascript; charset=utf-8"),
    PREFIX+"auth.css":("account-page.css","text/css; charset=utf-8"),
})
SHELL_CSP=("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
           "img-src 'self' data:; connect-src 'none'; worker-src 'none'; frame-ancestors 'none'; "
           "base-uri 'none'; form-action 'none'")
FORM_CSP=("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
          "connect-src 'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com; "
          "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def expiry_at(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",value):return 0
    try:return datetime.strptime(value,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:return 0


def setup(server,env,*,clock=time.time,provider_factory=configure,profile_factory=configure_profiles):
    """Fail closed without reading credentials when any nonsecret setup check fails."""
    server.firebase_pilot=None
    expiration=expiry_at(env.get("OXYGEN_PUBLIC_FIREBASE_EXPIRES_AT",""))
    owner=env.get("OXYGEN_PUBLIC_FIREBASE_OWNER_PASSWORD","")
    inbox=env.get("OXYGEN_PUBLIC_FIREBASE_TEST_INBOX","").lower()
    api_key=env.get("OXYGEN_FIREBASE_WEB_API_KEY","")
    app_id=env.get("OXYGEN_FIREBASE_WEB_APP_ID","")
    project=env.get("OXYGEN_FIREBASE_PROJECT_ID","")
    if (env.get("OXYGEN_PUBLIC_FIREBASE_PILOT")!="on" or env.get("RENDER")!="true"
        or env.get("RENDER_EXTERNAL_HOSTNAME")!=HOST or env.get("OXYGEN_AUTH_ORIGIN")!=ORIGIN
        or env.get("OXYGEN_STAGING_AUTH")!="firebase-email"
        or env.get("OXYGEN_STAGING_PROFILES")!="firestore"
        or env.get("OXYGEN_FIREBASE_CREDENTIAL_FILE")!=CREDENTIAL_PATH
        or not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]",project)
        or project!=env.get("OXYGEN_APPROVED_PROFILE_PROJECT")
        or not clock() < expiration <= clock()+86400
        or not re.fullmatch(r"[\x21-\x39\x3b-\x7e]{32,128}",owner)
        or not re.fullmatch(r"[!-?A-~]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+",inbox)
        or len(inbox)>254 or inbox.endswith((".test",".invalid",".localhost",".example"))
        or not re.fullmatch(r"AIza[A-Za-z0-9_-]{20,80}",api_key)
        or not re.fullmatch(r"1:[0-9]{4,20}:web:[0-9a-f]{10,64}",app_id)):
        return False
    try:
        paths={k:(ROOT/name).read_bytes() for k,(name,_) in STATIC.items()}
        html=(ROOT/"account-page.html").read_bytes()
        sentinel=b'id="account-back" href="/oxygen-app/"'
        if html.count(sentinel)!=1:return False
        html=html.replace(sentinel,b'id="account-back" rel="noreferrer" href="'+GUEST.encode()+b'"')
        workspace=NativeWorkspaceAdapter()
        provider=provider_factory(env,host=HOST,credential_path=CREDENTIAL_PATH,app_name="oxygen-public-email-pilot")
        if provider is None:return False
        store=profile_factory(env,provider,collection=PROFILE_COLLECTION)
        if store is None:return False
    except (OSError,ValueError,KeyError):
        return False
    auth=StagedAuth(provider,clock=clock,profiles=store,host=HOST,pilot_email=inbox)
    public=MappingProxyType(dict(apiKey=api_key,appId=app_id,projectId=project,authDomain=project+".firebaseapp.com"))
    gate=b"Basic "+b64encode(b"oxygen:"+owner.encode("ascii"))
    server.firebase_pilot=SimpleNamespace(expiration=expiration,clock=clock,
        owner=gate,auth=auth,public=public,assets=paths,html=html,workspace=workspace,slots=BoundedSemaphore(2))
    return True


def is_auth_path(path):
    bare=path.partition("?")[0]
    return bare.startswith(PREFIX)


class FirebasePilotHandler(Handler):
    def _answer(self,status,data=None,*,kind="application/json; charset=utf-8",headers=(),csp=SHELL_CSP):
        if not isinstance(data,bytes):
            data=json.dumps(data,ensure_ascii=True,separators=(",",":")).encode()
        self.close_connection=True
        self.send_response(status)
        for k,v in [("Content-Type",kind),("Content-Length",str(len(data))),("Connection","close"),
                    ("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),
                    ("X-Frame-Options","DENY"),("Referrer-Policy","no-referrer"),
                    ("Cross-Origin-Resource-Policy","same-origin"),
                    ("Permissions-Policy","microphone=(), camera=(), geolocation=()"),
                    ("Content-Security-Policy",csp),*headers]:
            self.send_header(k,v)
        self.end_headers()
        if self.command!="HEAD":
            try:self.wfile.write(data)
            except OSError:pass

    def _stage(self,method):
        if not is_auth_path(self.path):return False
        def answer(status,data=None,**kwargs):
            self._answer(status,data,**kwargs)
            return True
        pilot=getattr(self.server,"firebase_pilot",None)
        if not pilot or not pilot.clock()<pilot.expiration:
            return answer(404,{"error":"Account pilot unavailable."})
        if (self.headers.get_all("Host")!=[HOST]
            or self.headers.get_all("X-Forwarded-Proto")!=["https"]):
            return answer(403,{"error":"Use the exact HTTPS Oxygen account site."})
        auth=self.headers.get_all("Authorization") or []
        if (len(auth)!=1 or not auth[0].isascii() or
            not hmac.compare_digest(auth[0].encode("ascii"),pilot.owner)):
            return answer(401,{"error":"Owner access is required."},headers=(("WWW-Authenticate",REALM),))
        if method not in ("GET","HEAD","POST"):
            return answer(405,{"error":"Method not allowed."})
        if "?" in self.path:
            return answer(404,{"error":"Unexpected account path."})
        path=self.path
        if path.startswith(API):
            metadata=self.headers.get_all("Sec-Fetch-Site")
            if metadata not in (None,["same-origin"]):return answer(403,{"error":"Run this on the account site."})
            if method=="HEAD":return answer(405,{"error":"Method not allowed."})
            if not pilot.slots.acquire(False):return answer(503,{"error":"Account pilot busy. Try again."})
            try:
                body=b""
                if method=="POST":
                    if (self.headers.get_all("Origin")!=[ORIGIN] or self.headers.get_all("X-Oxygen-Auth")!=["1"]):
                        return answer(403,{"error":"Run this on the account site."})
                    lengths=self.headers.get_all("Content-Length") or []
                    if (self.headers.get_all("Transfer-Encoding") or len(lengths)!=1
                        or not re.fullmatch(r"[0-9]{1,5}",lengths[0]) or int(lengths[0])>12288):
                        return answer(400,{"error":"Invalid account request."})
                    try:body=self.rfile.read(int(lengths[0]))
                    except OSError:return answer(400,{"error":"Incomplete account request."})
                    if len(body)!=int(lengths[0]):return answer(400,{"error":"Incomplete account request."})
                res=pilot.auth.route(method,BASE+path.removeprefix(API),self.headers,body,owner_allowed=True,expires=pilot.expiration)
                return answer(res.status,res.body(),headers=(("Set-Cookie",res.cookie),) if res.cookie else ())
            finally:pilot.slots.release()
        if method=="POST":return answer(405,{"error":"Method not allowed."})
        if path in VIEWS:
            return answer(200,pilot.html,kind="text/html; charset=utf-8",csp=FORM_CSP)
        if path==PREFIX+"config":
            return answer(200,dict(pilot.public))
        if path in STATIC:
            return answer(200,pilot.assets[path],kind=STATIC[path][1])
        if workspace_route(path):
            # Exact immutable styles/icons contain no personal information. Avoid a provider round-trip
            # for each asset so account pages never exhaust the existing guest worker pool on cold start.
            if path!=WORKSPACE:
                if path==WORKSPACE+"assets/account.js":
                    asset=("text/javascript; charset=utf-8",pilot.workspace.bridge)
                else:asset=pilot.workspace.lookup(path,"static","Static")
                if asset is None:return answer(404,{"error":"Workspace asset not found."})
                return answer(200,asset[1],kind=asset[0])
            if not pilot.slots.acquire(False):return answer(503,{"error":"Account pilot busy. Try again."})
            try:
                uid,name=pilot.auth.workspace_profile(self.headers,owner_allowed=True,expires=pilot.expiration)
                mime,data=pilot.workspace.lookup(WORKSPACE,uid,name)
                data=data.replace(b'href="/oxygen-app/"',b'rel="noreferrer" href="'+GUEST.encode()+b'"',1)
                # Keep all Basic auth requests in the canonical /oxygen-account/ protection space.
                for asset_path in ABSOLUTE:
                    old=asset_path.encode()
                    new=(WORKSPACE+"assets"+asset_path).encode()
                    for tag in (b'href="',b'src="'):
                        data=data.replace(tag+old+b'"',tag+new+b'"')
                data=data.replace(b'Open guest Chat and Mic</a> &middot; ',
                    b'Open guest Chat and Mic</a> &middot; <a rel="noreferrer" href="'+MAIN.encode()+
                    b'">Open main Oxygen (separate login)</a> &middot; ',1)
                return answer(200,data,kind=mime)
            except Rejected:return answer(401,{"error":"Sign in and complete onboarding first."})
            except ProviderUnavailable:return answer(503,{"error":"Account service unavailable."})
            finally:pilot.slots.release()
        return answer(404,{"error":"Account page not found."})

    def do_GET(self):
        if not self._stage("GET"):super().do_GET()
    def do_HEAD(self):
        if not self._stage("HEAD"):super().do_HEAD()
    def do_POST(self):
        if not self._stage("POST"):super().do_POST()
    def do_OPTIONS(self):
        if not self._stage("OPTIONS"):super().do_OPTIONS()


if __name__=="__main__":
    start(FirebasePilotHandler,setup)
