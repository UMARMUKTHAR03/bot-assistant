"""Same-origin guest dispatch. No account/session object is supplied to the guest handler."""
from threading import BoundedSemaphore
from types import SimpleNamespace
from urllib.parse import urlsplit

# Import from the exact copied public-text-backend source, not from main or a private launcher.
from server import Handler, Limits, ROUTE, MIC, DRAFT

PREVIEW = "/v1/mic/preview"
ROUTES = frozenset((ROUTE, MIC, DRAFT, PREVIEW))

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
                 trusted_https_proxy=False, local_test=False):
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
        self.workers = BoundedSemaphore(12)
        self.state = SimpleNamespace(
            provider=provider, quota=Limits(), mic=mic, draft_enabled=draft_enabled,
            mic_quota=Limits(day=16,minute=4,hour=6,parallel=1),
            draft_quota=Limits(day=24,minute=6,hour=8,parallel=1),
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
            guest.do_POST()
        finally:
            self.workers.release()
        return True
