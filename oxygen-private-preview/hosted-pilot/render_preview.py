"""Temporary password-protected Oxygen preview behind the Render HTTPS edge."""
from dataclasses import dataclass, field
from datetime import datetime
from http.server import ThreadingHTTPServer
import os
import re
import secrets
import sys
from pathlib import Path
import time

from serve_samples import (DIR, Chat, GroqAdapter, PilotBudget, SampleHandler,
                           VOICE, transcribe)


@dataclass(frozen=True)
class RenderEdge:
    hostname: str
    csrf: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)

    def allows_edge(self, _peer, headers):
        return (headers.get_all("Host")==[self.hostname]
                and headers.get_all("X-Forwarded-Proto")==["https"])

    def allows_origin(self, values):
        return values==["https://"+self.hostname]


class RenderHandler(SampleHandler):
    def allowed(self):
        expiry=getattr(self.server,"expires",None)
        if expiry is None or time.time() >= expiry:
            self.reply(503,{"error":"Private Oxygen preview is locked."})
            return False
        return super().allowed()

    def do_GET(self):
        if self.path=="/healthz":
            return self.reply(200,b"ok","text/plain; charset=utf-8")
        return super().do_GET()

    do_HEAD=do_GET


def expiry_time(value):
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ",value):
        return None
    try:
        return datetime.fromisoformat(value[:-1]+"+00:00").timestamp()
    except ValueError:
        return None


def configure(server, host, env, now=None, provider_factory=GroqAdapter, speech_factory=transcribe):
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.onrender\.com",host):
        raise ValueError("Use the exact Render-provided onrender.com hostname.")
    now=time.time() if now is None else now
    password=env.get("OXYGEN_PILOT_PASSWORD","")
    key=env.get("OXYGEN_GROQ_API_KEY","")
    expires=expiry_time(env.get("OXYGEN_PREVIEW_EXPIRES_AT",""))
    enabled=(expires is not None and now < expires <= now+24*3600
             and bool(re.fullmatch(r"[\x21-\x39\x3b-\x7e]{24,256}",password))
             and bool(re.fullmatch(r"[A-Za-z0-9_-]{20,200}",key)))
    origin="https://"+host
    if enabled:
        VOICE.configure(server,DIR,None,"large-v3",origin,password)
        server.mic.close();server.mic=None
    else:
        server.credential=None
    server.codespaces_proxy=RenderEdge(host)
    server.expires=expires if enabled else None
    server.typed_chat=server.oxygen_ui=server.interim_mic=enabled
    server.public_sample=None
    # Expiring, owner-only preview: allow repeat use without making provider calls unlimited.
    server.budget=PilotBudget(32)
    server.mic_budget=PilotBudget(4)
    server.interim_budget=PilotBudget(20)
    server.live_mic=(lambda pcm,lang: speech_factory(pcm,lang,key)) if enabled else None
    server.chat=Chat(provider_factory(key).complete) if enabled else None
    return enabled


def preview_handler(env):
    """The unchanged guest server remains the default; staged auth never broadens its gates."""
    if (env.get("OXYGEN_STAGING_AUTH") != "firebase-email" or env.get("RENDER") != "true"
            or env.get("RENDER_EXTERNAL_HOSTNAME") != "oxygen-chat-mic-private-preview.onrender.com"):
        return RenderHandler, None
    # For the Render start command (__main__), keep a single copy of these definitions.
    sys.modules.setdefault("render_preview", sys.modules[__name__])
    package = str(Path(__file__).resolve().parents[2] / "hosted-auth-candidate")
    if package not in sys.path:
        sys.path.insert(0, package)
    from mount_preview import CandidateHandler, setup_candidate
    return CandidateHandler, setup_candidate


def main():
    env=os.environ
    if env.get("RENDER")!="true":
        raise SystemExit("Start this entry point on Render only.")
    try:
        port=int(env.get("PORT","10000"))
        host=env.get("RENDER_EXTERNAL_HOSTNAME","")
        handler, setup = preview_handler(env)
        with ThreadingHTTPServer(("0.0.0.0",port),handler) as server:
            enabled=configure(server,host,env)
            if setup is not None:
                setup(server,env)
            print("Oxygen temporary preview ready." if enabled else "Oxygen health endpoint ready; preview locked.",flush=True)
            server.serve_forever()
    except (OSError,ValueError):
        raise SystemExit("Render preview configuration could not start.") from None

if __name__=="__main__":
    main()
