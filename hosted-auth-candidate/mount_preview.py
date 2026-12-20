"""Local candidate entry point. No effect on the established Render entry point."""
import json, os, sys
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import MappingProxyType
from hosted_auth import ORIGIN, HOST, BASE, StagedAuth, Rejected, ProviderUnavailable, configure as auth_config
from profiles import configure_profiles
from render_mixin import StagedAuthRoutes
from workspace_adapter import WORKSPACE, NativeWorkspaceAdapter, workspace_route

HERE=Path(__file__).resolve().parent
PILOT=HERE.parent/"oxygen-private-preview"/"hosted-pilot"
sys.path.insert(0,str(PILOT))
from render_preview import RenderHandler, configure as pilot_config
from serve_samples import DIR

PREFIX="/oxygen-account/"
STATIC=MappingProxyType({
    PREFIX+"form.js":("account-page.mjs","text/javascript; charset=utf-8"),
    PREFIX+"navigation.js":("workspace-link.mjs","text/javascript; charset=utf-8"),
    PREFIX+"firebase.js":("vendor/firebase-email.bundle.mjs","text/javascript; charset=utf-8"),
    PREFIX+"auth.css":("account-page.css","text/css; charset=utf-8"),
})
VIEWS={"/oxygen-account/login","/oxygen-account/signup","/oxygen-account/reset","/oxygen-account/finish","/oxygen-account/logout"}
AUTH_CSP=("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
          "connect-src 'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com; "
          "form-action 'none'; frame-ancestors 'none'; base-uri 'none'")


def setup_candidate(server,env):
    # Never broaden or enable the existing Chat/Mic preview through auth setup.
    server.auth_web_config=None
    server.staged_auth=StagedAuth(None)
    server.workspace_adapter=None
    if not getattr(server,"expires",None) or not getattr(server,"credential",None):
        return False
    provider=auth_config(env)
    store=configure_profiles(env,provider)
    pid=env.get("OXYGEN_FIREBASE_PROJECT_ID","")
    config={"projectId":pid,"authDomain":pid+".firebaseapp.com",
            "apiKey":env.get("OXYGEN_FIREBASE_WEB_API_KEY",""),"appId":env.get("OXYGEN_FIREBASE_WEB_APP_ID","")}
    if not (provider and store and config["apiKey"] and config["appId"] and
            (HERE/STATIC[PREFIX+"firebase.js"][0]).is_file()):
        return False
    try:
        server.workspace_adapter=NativeWorkspaceAdapter()
    except (OSError,ValueError,KeyError):
        return False
    server.staged_auth=StagedAuth(provider,profiles=store)
    server.auth_web_config=config
    return True


class CandidateHandler(StagedAuthRoutes,RenderHandler):
    def log_message(self,*_):
        pass # No route/query strings, credentials, request bodies, dates or email logging.

    def send_header(self,k,v):
        if k.lower()=="content-security-policy":
            if workspace_route(self.path):
                v=("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                   "img-src 'self' data:; connect-src 'none'; frame-ancestors 'none'; "
                   "base-uri 'none'; form-action 'none'; worker-src 'none'")
            elif self.path in VIEWS:
                v=AUTH_CSP
        super().send_header(k,v)

    def end_headers(self):
        if workspace_route(self.path) and getattr(self.server,"auth_web_config",None):
            self.send_header("Cross-Origin-Resource-Policy","same-origin")
            self.send_header("Referrer-Policy","no-referrer")
        super().end_headers()

    def _ui(self):
        p=self.path
        if p in ("/oxygen-app/","/oxygen-app/index.html"):
            if not self.server.auth_web_config:
                return False  # exact baseline guest UI and disabled/demo choices
            if not self.allowed(): return True
            home=(DIR.parent/"ui"/"index.html").read_bytes()
            marker=b'<form id="demo-email-form"'
            if home.count(marker)!=1:
                self.reply(503,{"error":"Oxygen account entry unavailable."});return True
            start=home.index(marker)
            replacement=(b'<p><a href="/oxygen-account/login">Log in with an Oxygen email account</a></p>'
                         b'<p><a href="/oxygen-account/signup">Create an Oxygen account</a></p>')
            end=home.index(b"</form>",start)+len(b"</form>")
            # The demo script binds to a fixed form ID, so preserve the hidden, non-interactive fixture.
            fragment=home[start:end].replace(marker,b'<form hidden inert id="demo-email-form"',1)
            self.reply(200,home[:start]+replacement+fragment+home[end:],"text/html; charset=utf-8")
            return True
        if not (p.startswith(PREFIX) or (self.server.auth_web_config and workspace_route(p))): return False
        if not self.allowed(): return True
        if not self.server.auth_web_config:
            self.reply(503,{"error":"Hosted sign-in is unavailable. Use the signed-out preview."});return True
        service=self.server.staged_auth
        try:
            if workspace_route(p):
                uid,name=service.workspace_profile(self.headers,owner_allowed=True,expires=self.server.expires)
                adapter=getattr(self.server,"workspace_adapter",None)
                if adapter is None:
                    self.reply(503,b'<!doctype html><meta charset="utf-8"><title>Oxygen workspace</title><main><h1>Workspace not connected</h1><p>You are signed in. This preview has not been linked to the private workspace.</p><a href="/oxygen-account/logout">Log out</a> <a href="/oxygen-app/">Return to preview</a></main>',"text/html; charset=utf-8");return True
                # Adapter must implement an explicit static allowlist and map data by the verified UID.
                item=adapter.lookup(p,uid,name)
                if item is None: self.reply(404,{"error":"No such workspace item."})
                else: self.reply(200,item[1],item[0])
            elif p in VIEWS:
                self.reply(200,(HERE/"account-page.html").read_bytes(),"text/html; charset=utf-8")
            elif p in STATIC:
                f,ctype=STATIC[p];target=HERE/f
                if not target.is_file():self.reply(503,{"error":"Account interface is unavailable."})
                else:self.reply(200,target.read_bytes(),ctype)
            elif p==PREFIX+"config":
                self.reply(200,self.server.auth_web_config)
            else:
                self.reply(404,{"error":"No such account page."})
        except Rejected:
            self.reply(401,{"error":"Sign in and complete onboarding first."})
        except ProviderUnavailable:
            self.reply(503,{"error":"Account service unavailable."})
        return True

    def do_GET(self):
        if not self._ui(): super().do_GET()

    def do_HEAD(self):
        if not self._ui(): super().do_HEAD()


def main():
    env=os.environ
    if env.get("RENDER")!="true" or env.get("RENDER_EXTERNAL_HOSTNAME")!=HOST:
        raise SystemExit("This optional entry point requires the exact existing preview.")
    with ThreadingHTTPServer(("0.0.0.0",int(env.get("PORT","10000"))),CandidateHandler) as server:
        pilot_config(server,HOST,env)
        setup_candidate(server,env)
        server.serve_forever()

if __name__=="__main__":
    main()
