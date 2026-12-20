"""Owner-only sample boundary for a future reviewed HTTPS edge. No generic app routes."""
from contextlib import contextmanager
from pathlib import Path
from http.server import ThreadingHTTPServer
from types import MappingProxyType
import argparse
import hmac
import ipaddress
import json
import os
import re
import sys
import threading
from urllib.parse import urlsplit

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR.parent / "chat-backend"))
from groq_adapter import GroqAdapter, ProviderError  # noqa: E402
from serve import Chat, Failure, VOICE  # noqa: E402
from sample_mic import public_tamil, transcribe_public_tamil  # noqa: E402
from codespaces_proxy import CodespacesProxy  # noqa: E402
from live_mic import LANGUAGES, MIN_PCM, MAX_PCM, MAX_EXTENDED_PCM, EXTENDED_SECONDS, MAX_INTERIM_PCM, MAX_INTERIM_REQUESTS, transcribe  # noqa: E402

CHAT_SAMPLES = MappingProxyType({
    "ta-math": "7 + 5 எவ்வளவு? ஒரு தமிழ் வாக்கியத்தில் மட்டும் பதில் சொல்லுங்கள்.",
    "te-math": "7 + 5 ఎంత? తెలుగులో ఒక్క వాక్యంతో సమాధానం ఇవ్వండి.",
    "hi-math": "7 + 5 कितना होता है? एक छोटे हिंदी वाक्य में उत्तर दें।",
    "py-sum": "In Python, what does sum([2, 3, 4]) return? Give only the result.",
})
AUDIO_SAMPLE_ID = "public-ta-pesu-cc0"
JSON_LIMIT = 512
TYPED_JSON_LIMIT = 12288
TYPED_CHAR_LIMIT = 500


class PilotBudget:
    """Local admission limit, not a billing guarantee. A restart resets the budget."""
    def __init__(self, remaining=12):
        self.remaining = remaining
        self.lock = threading.Lock()
        self.busy = False

    @contextmanager
    def slot(self):
        with self.lock:
            if self.busy:
                raise Failure(429, "A pilot sample is running. Try again after it finishes.")
            if self.remaining <= 0:
                raise Failure(429, "The temporary pilot sample budget is exhausted.")
            self.remaining -= 1
            self.busy = True
        try:
            yield
        finally:
            with self.lock:
                self.busy = False


class SampleHandler(VOICE.Handler):
    def allowed(self):
        if not getattr(self.server, "credential", None):
            self.reply(503, {"error": "Private sample access is not configured."})
            return False
        proxy = getattr(self.server,"codespaces_proxy",None)
        if proxy is None:
            return super().allowed()
        if not proxy.allows_edge(self.client_address[0],self.headers):
            self.reply(403,{"error":"Unexpected private edge binding."})
            return False
        values = self.headers.get_all("Authorization") or []
        if (len(values) != 1 or not values[0].isascii()
                or not hmac.compare_digest(values[0],self.server.credential)):
            challenge = ("WWW-Authenticate", 'Basic realm="Oxygen private preview"')
            if self.command == "GET" and self.path == "/":
                self.reply(401, b"<!doctype html><meta charset=utf-8><title>Oxygen private preview</title>"
                           b"<h1>Oxygen private preview</h1><p>Owner sign-in is required.</p>",
                           "text/html; charset=utf-8", extra=challenge)
            else:
                self.reply(401, {"error":"Oxygen private preview access required."}, extra=challenge)
            return False
        return True

    def send_header(self, keyword, value):
        # Strengthen the common owner's gate for a pilot that cannot capture audio.
        if keyword.casefold() == "permissions-policy":
            value = ("microphone=(self), camera=(), geolocation=()" if getattr(self.server,"live_mic",None)
                     else "microphone=(), camera=(), geolocation=()")
        super().send_header(keyword, value)

    def end_headers(self):
        app = self.path.startswith("/oxygen-app/") and getattr(self.server,"oxygen_ui",False)
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; connect-src 'self'; "
                         + ("style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; " if app else "style-src 'unsafe-inline'; ")
                         + "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        super().end_headers()

    def do_GET(self):
        if not self.allowed():
            return
        if self.path == "/":
            return self.reply(200, (DIR / "index.html").read_bytes(), "text/html; charset=utf-8")
        if self.path.startswith("/oxygen-app/") and self.server.oxygen_ui:
            rel=self.path.removeprefix("/oxygen-app/") or "index.html"
            if rel!="index.html" and not re.fullmatch(
                    r"(?:scripts|data|styles|assets)/(?:[A-Za-z0-9_-]+/)?[A-Za-z0-9_.-]+\.(?:js|css|svg|png)",rel):
                return self.reply(404, {"error":"Not an Oxygen UI asset."})
            overlay = (DIR.parent / "ui").resolve()
            base = (DIR.parent.parent / "before-login").resolve()
            target = (overlay / rel).resolve()
            if not target.is_relative_to(overlay) or not target.is_file():
                target = (base / rel).resolve()
                if not target.is_relative_to(base) or not target.is_file():
                    return self.reply(404, {"error":"Oxygen UI asset not found."})
            mime={"js":"text/javascript; charset=utf-8","css":"text/css; charset=utf-8",
                  "html":"text/html; charset=utf-8","svg":"image/svg+xml","png":"image/png"}
            return self.reply(200,target.read_bytes(),mime[target.suffix[1:]])
        if self.path == "/pilot.js" or (self.server.live_mic and self.path in ("/mic-preview.js","/mic-worklet.js")):
            return self.reply(200,(DIR / self.path[1:]).read_bytes(),"text/javascript; charset=utf-8")
        if self.path == "/oxygen/pilot/catalog":
            catalog = {"chat":dict(CHAT_SAMPLES),
                       "speech":[AUDIO_SAMPLE_ID] if self.server.public_sample is not None else []}
            proxy = getattr(self.server,"codespaces_proxy",None)
            if proxy is not None:
                if self.headers.get_all("Sec-Fetch-Site") != ["same-origin"]:
                    return self.reply(403,{"error":"Use the same-origin pilot page to open the sample catalog."})
                catalog["csrf"] = proxy.csrf
            if self.server.typed_chat:
                catalog["typedChat"] = {"maxCharacters": TYPED_CHAR_LIMIT}
            if self.server.live_mic:
                catalog["liveMic"] = sorted(LANGUAGES)
                catalog["interimMic"] = self.server.interim_mic
                if self.server.interim_mic:
                    catalog["micLimits"] = {"seconds":EXTENDED_SECONDS,"bytes":MAX_EXTENDED_PCM,
                                            "previewBytes":MAX_INTERIM_PCM,"previewCount":MAX_INTERIM_REQUESTS}
            return self.reply(200,catalog)
        return self.reply(404,{"error":"Not a pilot route."})

    do_HEAD = do_GET

    def reject_method(self):
        if self.allowed():
            self.reply(405, {"error": "Method not available in the sample pilot."})

    do_OPTIONS = do_PUT = do_DELETE = do_PATCH = do_TRACE = do_CONNECT = reject_method

    def do_POST(self):
        if not self.allowed():
            return
        proxy = getattr(self.server,"codespaces_proxy",None)
        if proxy is None:
            if (self.headers.get_all("Origin") != [self.server.origin]
                    or self.headers.get_all("Sec-Fetch-Site") not in (None, ["same-origin"])):
                return self.reply(403, {"error":"Use the exact private HTTPS pilot origin."})
        else:
            tokens = self.headers.get_all("X-Oxygen-Pilot-CSRF") or []
            if (not proxy.allows_origin(self.headers.get_all("Origin"))
                    or self.headers.get_all("Sec-Fetch-Site") != ["same-origin"]
                    or len(tokens) != 1 or not tokens[0].isascii()
                    or not hmac.compare_digest(tokens[0],proxy.csrf)):
                return self.reply(403,{"error":"Open the same-origin pilot page before sending a sample."})
        op = {"/oxygen/pilot/chat":"chat", "/oxygen/pilot/cancel":"cancel",
              "/oxygen/pilot/public-speech":"speech"}.get(self.path)
        if self.path == "/oxygen/pilot/typed-chat" and self.server.typed_chat:
            op = "typed"
        if self.path == "/oxygen/pilot/mic-final" and self.server.live_mic:
            return self.mic_recording(False)
        if self.path == "/oxygen/pilot/mic-interim" and self.server.interim_mic:
            return self.mic_recording(True)
        if not op:
            return self.reply(404,{"error":"Not a pilot route."})
        try:
            n = self.headers.get_all("Content-Length") or []
            limit = TYPED_JSON_LIMIT if op == "typed" else JSON_LIMIT
            if (self.headers.get_all("Transfer-Encoding") or len(n) != 1 or
                    not re.fullmatch(r"[0-9]{1,5}",n[0]) or not 0 < int(n[0]) <= limit):
                raise Failure(400,"Expected a small fixed sample request.")
            if self.headers.get_content_type() != "application/json":
                raise Failure(415,"Send only the supplied sample ID.")
            body = self.rfile.read(int(n[0]))
            if len(body) != int(n[0]):
                raise Failure(400,"Incomplete sample request.")
            data = json.loads(body)
            if not isinstance(data,dict):
                raise ValueError
            expected = ({"id","message"} if op == "typed" else {"id"} if op == "cancel"
                        else ({"id","sample"} if op == "chat" else {"sample"}))
            if set(data) != expected and not (op=="typed" and set(data)==expected|{"history"}):
                raise Failure(400,"Only the predefined sample request fields are accepted.")
            if op == "cancel":
                return self.reply(200,self.server.chat.act("cancel",data))
            if op == "typed":
                if self.headers.get_all("X-Oxygen-Pilot") != ["typed-test-message"]:
                    raise Failure(403,"Confirm sending this test message to Groq first.")
                message = data["message"]
                if not isinstance(message,str) or not message.strip() or len(message) > TYPED_CHAR_LIMIT:
                    raise Failure(400,"Enter a nonempty test message, 500 characters or fewer.")
                message.encode("utf-8",errors="strict")
                history=data.get("history",[])
                if not isinstance(history,list) or len(history)>6 or len(history)%2:
                    raise Failure(400,"Use up to three recent complete Chat turns.")
                return self.stream({"id":data["id"],"message":message.strip(),"history":history})
            if not isinstance(data["sample"], str):
                raise ValueError
            if self.headers.get_all("X-Oxygen-Pilot") != ["public-samples"]:
                raise Failure(403,"Confirm the fixed public sample transfer first.")
            if op == "speech":
                if data["sample"] != AUDIO_SAMPLE_ID:
                    raise Failure(400,"Unrecognized speech sample ID.")
                if self.server.public_sample is None:
                    raise Failure(503,"The public speech sample adapter is not connected.")
                with self.server.budget.slot():
                    # No bytes, file name, path, or URL originate from the browser. A future
                    # reviewed callback can only submit its fixed, digest-verified public clip.
                    result = self.server.public_sample()
                return self.reply(200,result)
            if data["sample"] not in CHAT_SAMPLES:
                raise Failure(400,"Unrecognized chat sample ID.")
            self.stream({"id":data["id"],"message":CHAT_SAMPLES[data["sample"]],"history":[]})
        except (Failure, ProviderError) as e:
            return self.reply(e.status,{"error":str(e)})
        except (OSError, ValueError, TypeError, RecursionError):
            return self.reply(400,{"error":"Invalid or incomplete sample request."})

    def mic_recording(self,interim):
        consent = "send-one-interim-recording" if interim else "send-one-mic-recording"
        if self.headers.get_all("X-Oxygen-Pilot") != [consent]:
            return self.reply(403, {"error":"Confirm sending this recording to Groq first."})
        sizes = self.headers.get_all("Content-Length") or []
        langs = self.headers.get_all("X-Oxygen-Language") or []
        if (len(langs) != 1 or langs[0] not in LANGUAGES or self.headers.get_all("Transfer-Encoding")
                or self.headers.get_all("Content-Type") != ["application/octet-stream"]
                or len(sizes) != 1 or not re.fullmatch(r"[0-9]{1,7}",sizes[0])):
            return self.reply(400, {"error":"Invalid microphone recording request."})
        size = int(sizes[0])
        limit = MAX_INTERIM_PCM if interim else MAX_EXTENDED_PCM if self.server.interim_mic else MAX_PCM
        if not (MIN_PCM if not interim else 120000) <= size <= limit or size % 2:
            return self.reply(400, {"error":"The recording is outside its audio limit."})
        try:
            pcm = self.rfile.read(size)
            if len(pcm) != size:
                return self.reply(400, {"error":"Incomplete microphone recording."})
            budget=self.server.interim_budget if interim else self.server.mic_budget
            # Acquire shared busy slot first, so an overlapping request doesn't burn its allowance.
            with self.server.budget.slot(), budget.slot():
                result = self.server.live_mic(pcm,langs[0])
            if interim:
                result=dict(result,mode="mic-interim")
            return self.reply(200,result)
        except Failure as e:
            return self.reply(e.status,{"error":str(e)})
        except (OSError, ValueError, RuntimeError, TypeError):
            return self.reply(503,{"error":"The speech provider did not complete the recording."})

    def stream(self,obj):
        opened = False

        def line(record):
            nonlocal opened
            if not opened:
                self.close_connection=True
                self.send_response(200)
                self.send_header("Content-Type","application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control","no-store, no-transform")
                self.send_header("Permissions-Policy","microphone=(), camera=(), geolocation=()")
                self.send_header("X-Content-Type-Options","nosniff")
                self.send_header("X-Frame-Options","DENY")
                self.send_header("X-Accel-Buffering","no")
                self.end_headers()
                opened=True
            self.wfile.write(json.dumps(record,ensure_ascii=False).encode()+b"\n")
            self.wfile.flush()

        try:
            with self.server.budget.slot():
                final=self.server.chat.act("turn",obj,lambda delta:line({"delta":delta}))
            line({"done":final})
        except (Failure, ProviderError) as e:
            if not opened:
                return self.reply(e.status,{"error":str(e)})
            try:
                line({"error":str(e)})
            except OSError:
                pass
        except OSError:
            pass


def configure_pilot(srv, origin, password, complete, public_sample=None, *,
                    codespaces_proxy=False, codespaces_upstream_host=None,
                    codespaces_rewritten_origin=None, environment=None, typed_chat=False, live_mic=None,
                    oxygen_ui=False, interim_mic=False):
    # The proxy must be in the same private namespace; never bind the application all-addresses.
    if srv.server_address[0] != "127.0.0.1":
        raise ValueError("Bind the pilot only to IPv4 loopback.")
    if not isinstance(origin,str) or not re.fullmatch(
            r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}(?::[0-9]{1,5})?", origin):
        raise ValueError("Set one exact DNS-based HTTPS origin, without a trailing slash.")
    parts=urlsplit(origin)
    if parts.hostname in ("localhost","localhost.localdomain") or parts.port == 0:
        raise ValueError("Use the approved private HTTPS edge origin.")
    try:
        ipaddress.ip_address(parts.hostname)
    except ValueError:
        pass
    else:
        raise ValueError("Use the approved private HTTPS edge DNS origin.")
    if (not isinstance(password,str) or not 24 <= len(password) <= 256
            or not re.fullmatch(r"[\x21-\x39\x3b-\x7e]+",password)):
        raise ValueError("A separate strong pilot owner credential is required.")
    if not codespaces_proxy and (codespaces_upstream_host is not None or codespaces_rewritten_origin is not None):
        raise ValueError("Codespaces edge options require explicit Codespaces proxy mode.")
    if (typed_chat or live_mic) and not codespaces_proxy:
        raise ValueError("Typed and microphone tests require the private Codespaces proxy.")
    if oxygen_ui and not (typed_chat and live_mic and codespaces_proxy):
        raise ValueError("The integrated UI requires both private Chat and microphone tests.")
    if interim_mic and not oxygen_ui:
        raise ValueError("Interim capture is only available in the reviewed private integrated UI.")
    srv.codespaces_proxy = CodespacesProxy.configure(
        *srv.server_address[:2],origin,environment if environment is not None else os.environ,
        codespaces_upstream_host,codespaces_rewritten_origin) if codespaces_proxy else None
    VOICE.configure(srv,DIR,None,"large-v3",origin,password)
    # Reuse Host + HTTP Basic checks only, not any live voice/auth HTTP routing.
    srv.mic.close()
    srv.mic=None
    srv.chat=Chat(complete)
    srv.budget=PilotBudget()
    srv.public_sample=public_sample
    srv.typed_chat=bool(typed_chat)
    srv.live_mic=live_mic
    srv.oxygen_ui=bool(oxygen_ui)
    srv.interim_mic=bool(interim_mic)
    srv.mic_budget=PilotBudget(1)
    srv.interim_budget=PilotBudget(MAX_INTERIM_REQUESTS)
    return srv


PUBLIC_TAMIL = DIR / "fixtures" / "ta.wav"


def make_public_sample(key, transcribe=transcribe_public_tamil):
    # Authoritative immutable bytes are revalidated inside the provider adapter on every request.
    public_tamil(PUBLIC_TAMIL)

    def submit():
        try:
            return transcribe(PUBLIC_TAMIL, key)
        except (OSError, RuntimeError, ValueError):
            raise ProviderError(503, "Groq did not complete the public speech sample.") from None
    return submit


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--origin",required=True)
    p.add_argument("--port",default=8790,type=int)
    p.add_argument("--enable-reviewed-groq-public-samples",action="store_true")
    p.add_argument("--codespaces-proxy",action="store_true",
                   help="Enable only the verified private Codespaces edge transport.")
    p.add_argument("--codespaces-upstream-host",
                   help="One exact observed loopback Host, default localhost:app-port.")
    p.add_argument("--codespaces-rewritten-origin",
                   help="One explicitly observed loopback HTTP Origin; no exception by default.")
    p.add_argument("--enable-typed-test", action="store_true",
                   help="Allow one explicitly confirmed short typed test message at a time.")
    p.add_argument("--enable-mic-test", action="store_true",
                   help="Allow one separately confirmed short microphone recording.")
    p.add_argument("--enable-oxygen-ui", action="store_true",
                   help="Serve the actual Oxygen before-login UI behind the same private gate.")
    p.add_argument("--enable-interim-mic", action="store_true",
                   help="Allow bounded explicitly approved audio snapshots while recording.")
    a=p.parse_args()
    if not a.enable_reviewed_groq_public_samples:
        p.error("Disabled. This is a sample-only review-mode entry point.")
    try:
        # Not read until explicitly selected in the eventual reviewed runtime; no live Mic provider is wired.
        key=os.getenv("OXYGEN_GROQ_API_KEY")
        chat=GroqAdapter(key)
        speech=None
        with ThreadingHTTPServer(("127.0.0.1",a.port),SampleHandler) as srv:
            configure_pilot(srv,a.origin,os.getenv("OXYGEN_PILOT_PASSWORD"),chat.complete,speech,
                            codespaces_proxy=a.codespaces_proxy,
                            codespaces_upstream_host=a.codespaces_upstream_host,
                            codespaces_rewritten_origin=a.codespaces_rewritten_origin,
                            typed_chat=a.enable_typed_test,
                            live_mic=(lambda pcm, language: transcribe(pcm,language,key))
                                     if a.enable_mic_test else None, oxygen_ui=a.enable_oxygen_ui,
                            interim_mic=a.enable_interim_mic)
            print("Oxygen sample pilot available only behind the reviewed owner edge.",flush=True)
            srv.serve_forever()
    except (ValueError,ProviderError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
