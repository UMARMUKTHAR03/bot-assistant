"""Same-origin guest dispatch. No account/session object is supplied to the guest handler."""
from threading import BoundedSemaphore
from time import monotonic
from types import SimpleNamespace
from urllib.parse import urlsplit

# Import from the exact copied public-text-backend source, not from main or a private launcher.
from server import Handler, Limits, ROUTE, MIC, DRAFT, bucket
from guest_features import GuestFeatureError, MAX_FILE_BYTES
from guest_files import parse_guest_file

PREVIEW = "/v1/mic/preview"
FILES = "/v1/files"
ROUTES = frozenset((ROUTE, MIC, DRAFT, PREVIEW, FILES))

class _BoundGuestHandler(Handler):
    """Re-use POST implementation and bounds, overriding only origin and CORS."""
    def permitted(self):
        return True  # Only constructed after exact route, method, host and origin checks.
    def send(self, status, data=None, *, cors=False, extra=()):
        super().send(status, data, cors=False, extra=tuple(
            (key,value) for key,value in extra if key.lower() != "access-control-expose-headers"
        ))

class GuestAPI:
    def __init__(self, origin, *, provider=None, mic=None, draft_enabled=False,
                 files_enabled=False, trusted_https_proxy=False, local_test=False):
        url = urlsplit(origin)
        if (not url.hostname or url.username is not None or url.password is not None
                or origin != f"{url.scheme}://{url.netloc}"
                or url.scheme not in ("https","http")):
            raise ValueError("Expected a canonical guest origin")
        if url.scheme == "http" and (not local_test or url.hostname not in ("127.0.0.1","localhost","::1")):
            raise ValueError("HTTPS required outside loopback fixtures")
        self.host, self.origin = url.netloc, origin
        self.trusted_https_proxy = trusted_https_proxy
        self.scheme = url.scheme
        self.files_enabled = bool(files_enabled)
        self.workers = BoundedSemaphore(12)
        self.state = SimpleNamespace(
            provider=provider, quota=Limits(), mic=mic, draft_enabled=draft_enabled,
            mic_quota=Limits(day=16,minute=4,hour=6,parallel=1),
            draft_quota=Limits(day=24,minute=6,hour=8,parallel=1),
            files_quota=Limits(day=30,minute=6,hour=10,parallel=2),
        )

    def handle(self, main):
        if main.command != "POST" or main.path not in ROUTES:
            return False
        guest = object.__new__(_BoundGuestHandler)
        for name in ("request","rfile","wfile","headers","command","request_version","requestline","client_address"):
            setattr(guest,name,getattr(main,name))
        guest.path = DRAFT if main.path == PREVIEW else main.path
        guest.server = self.state
        main.close_connection = True
        if (main.headers.get_all("Host") != [self.host]
                or main.headers.get_all("Origin") != [self.origin]
                or (self.scheme == "https" and not (
                    hasattr(main.request,"cipher") and callable(main.request.cipher)
                    or self.trusted_https_proxy and main.headers.get_all("X-Forwarded-Proto") == ["https"]
                ))):
            guest.send(403,{"error":"Request denied."})
            return True
        if not self.workers.acquire(False):
            guest.limited(30)
            return True
        try:
            guest.request.settimeout(5)
            if main.path == FILES:
                self._handle_files(guest)
            else:
                guest.do_POST()
        finally:
            self.workers.release()
        return True

    def _handle_files(self, guest):
        import re
        if not self.files_enabled:
            guest.send(503, {"error": "Guest file parsing is not enabled."})
            return
        lengths = guest.headers.get_all("Content-Length") or []
        if guest.headers.get_all("Transfer-Encoding") or len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,8}", lengths[0]):
            guest.send(400, {"error": "Invalid file request."})
            return
        length = int(lengths[0])
        if length <= 0:
            guest.send(400, {"error": "File is empty."})
            return
        if length > MAX_FILE_BYTES:
            guest.send(413, {"error": "File exceeds the 2 MB guest limit."})
            return
        if (len(guest.headers.get_all("Content-Type", [])) != 1
                or len(guest.headers.get_all("X-Oxygen-Filename", [])) != 1
                or guest.headers.get_all("Content-Encoding")):
            guest.send(400, {"error": "Invalid file headers."})
            return
        quota = self.state.files_quota
        if not quota.active.acquire(False):
            guest.limited(20)
            return
        try:
            wait = quota.charge(bucket(guest.client_address[0]))
            if wait:
                guest.limited(wait)
                return
            # Bound total request-body time, not merely socket inactivity.
            deadline = monotonic() + 5
            raw = bytearray()
            while len(raw) < length:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError("File body deadline")
                guest.request.settimeout(remaining)
                part = guest.rfile.read1(min(65536, length - len(raw)))
                if not part:
                    break
                raw.extend(part)
            if len(raw) != length:
                guest.send(400, {"error": "Incomplete file upload."})
                return
            filename = guest.headers.get("X-Oxygen-Filename", "")
            mime = guest.headers.get("Content-Type", "")
            result = parse_guest_file(filename, mime, raw)
            guest.send(200, result)
        except GuestFeatureError as exc:
            guest.send(exc.status, {"error": str(exc)})
        except (OSError, TimeoutError):
            guest.send(400, {"error": "Incomplete or timed-out file upload."})
        finally:
            quota.active.release()
