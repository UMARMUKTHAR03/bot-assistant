"""Oxygen's bounded, self-hosted Whisper dictation HTTP service."""
import argparse
import base64
import hmac
import json
import mimetypes
import os
import re
import ssl
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

RATE = 16000
CHUNK_BYTES = 10240
MAX_BYTES = RATE * 2 * 15
MIN_BYTES = RATE // 2
INTERVAL = RATE * 2 * 2
CANCEL_TTL = 60
MAX_CANCELED = 64
LANG = {"auto", "en", "ta", "te", "hi", "ar", "fr", "es", "ja", "zh"}
MODEL_IDS = {"large-v3": "Systran/faster-whisper-large-v3",
             "large-v3-turbo": "dropbox-dash/faster-whisper-large-v3-turbo"}
REVISIONS = {"large-v3": "edaa852ec7e145841d8ffdb056a99866b5f0a478",
             "large-v3-turbo": "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"}


class Whisper:
    def __init__(self, variant, device, model_dir=None):
        import numpy
        import ctranslate2
        from faster_whisper import WhisperModel
        self.np = numpy
        precision = "float16" if device == "cuda" else "int8"
        if precision not in ctranslate2.get_supported_compute_types(device):
            raise RuntimeError(f"Requested {device}/{precision} is unavailable.")
        opts = {}
        if model_dir:
            opts["local_files_only"] = True
        else:
            opts["revision"] = REVISIONS[variant]
        self.model = WhisperModel(str(model_dir or MODEL_IDS[variant]),
                                  device=device, compute_type=precision, **opts)

    def __call__(self, pcm, lang, final):
        samples = self.np.frombuffer(pcm, dtype="<i2").astype(self.np.float32) / 32768.0
        segments, _ = self.model.transcribe(
            samples, task="transcribe", language=None if lang == "auto" else lang,
            beam_size=3 if final else 1, vad_filter=True, condition_on_previous_text=False)
        return "".join(p.text for p in segments).strip()[:4000]


@dataclass
class Recording:
    ident: str
    language: str
    touched: float
    pcm: bytearray = field(default_factory=bytearray)
    partial: str = ""
    final: str | None = None
    error: bool = False
    finished: bool = False
    scheduled: int = 0
    samples: int = 0


class Mic:
    def __init__(self, infer):
        self.infer = infer
        self.lock = threading.RLock()
        self.slot = None
        self.job = None
        self.closed = False
        self.canceled = {}
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whisper")
        self.stopped = threading.Event()
        threading.Thread(target=self._reap, daemon=True).start()

    def _reap(self):
        while not self.stopped.wait(2):
            with self.lock:
                self._expire_locked(time.monotonic())

    def _expire_locked(self, now):
        if self.slot and now - self.slot.touched > 60:
            self.slot.pcm.clear()
            self.slot = None
        for ident, until in tuple(self.canceled.items()):
            if until <= now:
                del self.canceled[ident]

    def close(self):
        with self.lock:
            self.closed = True
            self.canceled.clear()
            if self.slot:
                self.slot.pcm.clear()
            self.slot = None
        self.stopped.set()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def _submit(self, s, final):
        if self.closed or self.job is not None:
            return
        pcm = bytes(s.pcm)
        s.scheduled = len(pcm)
        self.job = self.pool.submit(self.infer, pcm, s.language, final)

        def done(job):
            with self.lock:
                self.job = None
                if self.closed or self.slot is not s:
                    return
                try:
                    value = job.result()
                except Exception:
                    if final:
                        s.error = True
                        s.pcm.clear()
                else:
                    if final:
                        s.final = value
                        s.pcm.clear()
                    else:
                        s.partial = value
                if s.finished and not final:
                    self._submit(s, True)

        self.job.add_done_callback(done)

    def act(self, verb, ident, language, data):
        now = time.monotonic()
        with self.lock:
            self._expire_locked(now)
            s = self.slot
            if verb == "start":
                if data or language not in LANG:
                    return 400, {"error": "Invalid recording setup."}
                if ident in self.canceled:
                    return 409, {"error": "This recording was canceled. Start a new recording."}
                if s:
                    return 409, {"error": "Finish or cancel the current recording first."}
                self.slot = Recording(ident, language, now)
                return 200, {"recording": True}
            if verb == "cancel":
                self.canceled.pop(ident, None)
                self.canceled[ident] = now + CANCEL_TTL
                if len(self.canceled) > MAX_CANCELED:
                    del self.canceled[next(iter(self.canceled))]
                if s and s.ident == ident:
                    s.pcm.clear()
                    self.slot = None
                return 200, {"canceled": True}
            if not s or s.ident != ident:
                return 410, {"error": "Recording expired or canceled."}
            s.touched = now
            if verb == "chunk":
                if s.finished or not data or len(data) % 2 or len(s.pcm) + len(data) > MAX_BYTES:
                    return 400, {"error": "Invalid or overlimit audio chunk."}
                s.pcm.extend(data)
                s.samples += len(data) // 2
                if len(s.pcm) - s.scheduled >= INTERVAL:
                    self._submit(s, False)
                return 200, {"partial": s.partial, "samples": s.samples}
            if data:
                return 400, {"error": "Stop does not accept audio."}
            if not s.finished and len(s.pcm) < MIN_BYTES:
                s.pcm.clear()
                self.slot = None
                return 400, {"error": "No usable recording."}
            s.finished = True
            if s.error:
                self.slot = None
                return 503, {"error": "Whisper could not finish this recording."}
            if s.final is not None:
                self.slot = None
                return 200, {"final": s.final, "samples": s.samples}
            self._submit(s, True)
            return 202, {"pending": True}


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_message(self, *_):
        pass

    def reply(self, code, data, mime="application/json", extra=None):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Permissions-Policy", "microphone=(self), camera=()")
        if extra:
            self.send_header(*extra)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(data)
            except OSError:
                pass

    def allowed(self):
        if self.headers.get_all("Host") != [self.server.netloc]:
            self.reply(403, {"error": "Unexpected host."})
            return False
        if self.server.credential is not None:
            value = self.headers.get_all("Authorization") or []
            if len(value) != 1 or not value[0].isascii() or not hmac.compare_digest(value[0], self.server.credential):
                self.reply(401, {"error": "Oxygen private preview access required."},
                           extra=("WWW-Authenticate", 'Basic realm="Oxygen private preview"'))
                return False
        return True

    def do_GET(self):
        if not self.allowed():
            return
        parsed = urlsplit(self.path)
        if parsed.netloc or parsed.scheme:
            return self.reply(400, {"error": "Invalid path."})
        p = parsed.path
        if p == "/oxygen/whisper/status":
            return self.reply(200, {"ready": True, "model": self.server.variant})
        printable = p.lstrip("/") or "index.html"
        if not re.fullmatch(r"(?:index\.html|(?:scripts|data|styles|assets)/[a-zA-Z0-9/_-]+\.(?:js|css|svg|png|jpg|webp))", printable):
            return self.reply(404, {"error": "Not found."})
        f = (self.server.web / printable).resolve()
        if not f.is_relative_to(self.server.web) or not f.is_file():
            return self.reply(404, {"error": "Not found."})
        body = f.read_bytes()
        if printable == "index.html":
            if body.count(b"connect-src 'none'") != 1 or body.count(b"</body>") != 1:
                return self.reply(503, {"error": "The Mic adapter could not attach to this version."})
            body = body.replace(b"connect-src 'none'", b"connect-src 'self'", 1)
            meta = f'<meta name="oxygen-whisper-mic-origin" content="{self.server.origin}">'.encode()
            body = body.replace(b"</head>", meta + b"</head>", 1)
        return self.reply(200, body, mimetypes.guess_type(f.name)[0] or "application/octet-stream")

    do_HEAD = do_GET

    def do_POST(self):
        if not self.allowed():
            return
        if self.headers.get_all("Origin") != [self.server.origin] or self.headers.get_all("Sec-Fetch-Site") not in (None, ["same-origin"]):
            return self.reply(403, {"error": "Only this exact preview origin may use Mic."})
        match = re.fullmatch(r"/oxygen/whisper/(start|chunk|finish|cancel)", self.path)
        if not match:
            return self.reply(404, {"error": "Not found."})
        tag = self.headers.get_all("X-Oxygen-Mic") or []
        value = self.headers.get_all("Content-Length") or []
        if len(tag) != 1 or len(value) != 1 or self.headers.get_all("Transfer-Encoding"):
            return self.reply(400, {"error": "Invalid recording headers."})
        try:
            u = uuid.UUID(tag[0])
            if u.version != 4 or str(u) != tag[0] or not re.fullmatch(r"[0-9]{1,5}", value[0]):
                raise ValueError
        except ValueError:
            return self.reply(400, {"error": "Invalid recording headers."})
        size = int(value[0])
        action = match[1]
        if size > CHUNK_BYTES or (action != "chunk" and size != 0):
            self.close_connection = True
            return self.reply(413, {"error": "Request body too large."})
        if action == "chunk" and self.headers.get_content_type() != "application/octet-stream":
            return self.reply(415, {"error": "Expected PCM16 bytes."})
        try:
            data = self.rfile.read(size)
        except OSError:
            return self.reply(408, {"error": "Incomplete request."})
        if len(data) != size:
            return self.reply(400, {"error": "Incomplete request."})
        status, output = self.server.mic.act(action, tag[0], self.headers.get("X-Oxygen-Language"), data)
        return self.reply(status, output)


def configure(server, web, infer, variant, origin=None, password=None):
    address, port = server.server_address[:2]
    if origin is None:
        if address != "127.0.0.1":
            raise ValueError("Without HTTPS origin, bind loopback only.")
        origin = f"http://127.0.0.1:{port}"
    else:
        if not re.fullmatch(r"https://[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?::[0-9]{1,5})?", origin):
            raise ValueError("Set the exact HTTPS origin (no trailing slash).")
        if not password or len(password) < 24 or not password.isascii() or ":" in password:
            raise ValueError("Use an owner-only ASCII password of at least 24 characters.")
    server.origin = origin
    server.netloc = urlsplit(origin).netloc
    server.credential = ("Basic " + base64.b64encode(("oxygen:" + password).encode()).decode()) if password else None
    server.web = web.resolve()
    server.variant = variant
    server.mic = Mic(infer)
    return server


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", choices=MODEL_IDS, default="large-v3")
    p.add_argument("--device", choices=("cuda", "cpu"), default="cuda")
    p.add_argument("--model-dir", type=Path, help="Trusted pre-downloaded CTranslate2 model directory.")
    p.add_argument("--web", type=Path, default=Path(__file__).resolve().parents[1] / "before-login")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--origin", help="Exact public HTTPS origin when behind a loopback TLS proxy.")
    p.add_argument("--tls-cert", type=Path)
    p.add_argument("--tls-key", type=Path)
    a = p.parse_args()
    if bool(a.tls_cert) != bool(a.tls_key) or (a.tls_cert and not a.origin):
        p.error("Direct TLS needs a certificate, key and exact HTTPS origin.")
    password = os.getenv("OXYGEN_MIC_PASSWORD")
    if a.origin and (not password or len(password) < 24 or not password.isascii() or ":" in password):
        p.error("Hosted mode requires a unique owner password through OXYGEN_MIC_PASSWORD.")
    model = Whisper(a.model, a.device, a.model_dir)
    model(bytes(RATE * 2), "en", False)  # fail before serving if the runtime cannot infer
    with ThreadingHTTPServer(("0.0.0.0" if a.tls_cert else "127.0.0.1", a.port), Handler) as raw:
        app = configure(raw, a.web, model, a.model, a.origin, password)
        if a.tls_cert:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.load_cert_chain(a.tls_cert, a.tls_key)
            app.socket = ctx.wrap_socket(app.socket, server_side=True)
        print(f"Oxygen Whisper {a.model} ({a.device}): {app.origin}", flush=True)
        try:
            app.serve_forever()
        finally:
            app.mic.close()


if __name__ == "__main__":
    main()
