"""Same-origin guest dispatch. No account/session object is supplied to the guest handler."""
import json
import re
from threading import BoundedSemaphore
from time import monotonic
from types import SimpleNamespace
from urllib.parse import urlsplit

# Import from the exact copied public-text-backend source, not from main or a private launcher.
from server import Handler, Limits, ROUTE, MIC, DRAFT, CHATTPG_SYSTEM, bucket, unique_pairs
from guest_features import GuestFeatureError, MAX_FILE_BYTES
from guest_files import parse_guest_file

PREVIEW = "/v1/mic/preview"
FILES = "/v1/files"
IMAGES = "/v1/images"
SEARCH = "/v1/search"
RESEARCH = "/v1/research"
ROUTES = frozenset((ROUTE, MIC, DRAFT, PREVIEW, FILES, IMAGES, SEARCH, RESEARCH))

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
                 files_enabled=False, images=None, search=None, research=False, synthesis=False, trusted_https_proxy=False, local_test=False, workspace_dictation=False):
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
        self.images = images
        self.research, self.synthesis = research, synthesis
        self.search = search
        self.files_enabled = bool(files_enabled)
        self.workspace_dictation = bool(workspace_dictation and mic is not None)
        self.workers = BoundedSemaphore(12)
        self.state = SimpleNamespace(
            provider=provider, text_system_prompt=CHATTPG_SYSTEM, quota=Limits(), mic=mic, draft_enabled=draft_enabled,
            mic_quota=Limits(day=16,minute=4,hour=6,parallel=1),
            draft_quota=Limits(day=24,minute=6,hour=8,parallel=1),
            search_quota=Limits(day=16,minute=3,hour=4,parallel=1),
            images_quota=Limits(day=8, minute=2, hour=3, parallel=1),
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
            if main.path in (IMAGES, SEARCH, RESEARCH):
                self._feature_error(guest, 429, "service", "local_busy", 30)
            else:
                guest.limited(30)
            return True
        try:
            guest.request.settimeout(5)
            if main.path == FILES:
                self._handle_files(guest)
            elif main.path == RESEARCH:
                if not self.research or self.search is None:
                    guest.send(503, {"error":"Research brief is off."})
                else:
                    from guest_research import validate_run, evidence_brief
                    peer = bucket(guest.client_address[0])
                    quota = self.state.search_quota
                    def validate(data):
                        q, flag = validate_run(data)
                        if flag and not self.synthesis:
                            raise GuestFeatureError("Optional interpretation is off.")
                        return q, flag
                    self._handle_json(guest, validate, lambda pair: evidence_brief(*pair,
                        search=self.search, charge_next=lambda:quota.charge(peer),
                        provider=self.state.provider if self.synthesis else None,
                        chat_quota=self.state.quota, peer=peer), quota, 2048, "research")
            elif main.path == SEARCH:
                if self.search is None:
                    guest.send(503, {"error":"Guest search is off."})
                else:
                    from guest_search import search_query
                    self._handle_json(guest, search_query, lambda q:self.search.search({"query":q}),
                                      self.state.search_quota, 2048, "search")
            elif main.path == IMAGES:
                self._handle_images(guest)
            else:
                guest.do_POST()
        finally:
            self.workers.release()
        return True

    def dictation_for_workspace(self, pcm, peer, *, preview, language="", cancelled=lambda: False):
        """Only the authenticated host may call this with explicitly consented audio.
        Same *instances* of guest quotas, same fixed reviewed transport. No owner,
        cookie, provider credential, chats or account data cross this boundary.
        """
        from public_mic import SpeechQuotaError
        if not self.workspace_dictation or (preview and not self.state.draft_enabled):
            return 503, {"error":"Shared free dictation unavailable."}
        minimum, maximum, draft_max, _ = self.state.mic
        try:
            peer = bucket(peer)
            if type(pcm) is not bytes or not minimum <= len(pcm) <= (draft_max if preview else maximum) or len(pcm) % 2:
                return 400, {"error":"Invalid recording length."}
        except (ValueError, TypeError):
            return 400, {"error":"Invalid recording."}
        quota = self.state.draft_quota if preview else self.state.mic_quota
        if not self.workers.acquire(False):
            return 429, {"error":"Shared free dictation busy. Try again later.", "retryAfter":20}
        try:
            if not quota.active.acquire(False):
                return 429, {"error":"Shared free dictation busy. Try again later.", "retryAfter":20}
            try:
                if cancelled():
                    return 409, {"error":"Dictation session changed."}
                wait = quota.charge(peer)
                if wait:
                    return 429, {"error":"Shared free dictation limit reached. Try again later.", "retryAfter":wait}
                try:
                    result = self.state.mic[3](pcm, preview, language)
                    if cancelled():
                        return 409, {"error":"Dictation session changed."}
                    text = result.get("text")
                    if not isinstance(text,str) or not text.strip() or len(text)>2000:
                        return 200, {"outcome":"no-speech","text":""}
                    return 200, {"outcome":"transcript","text":text.strip()}
                except SpeechQuotaError:
                    return 429, {"error":"Free speech provider limit reached. Try again later.", "retryAfter":60}
                except Exception:
                    return 503, {"error":"Shared free dictation provider unavailable. No automatic fallback."}
            finally:
                quota.active.release()
        finally:
            self.workers.release()

    def search_for_workspace(self, query, peer):
        """Reuse the reviewed free adapter AND its existing shared limits.

        The authenticated host validates the workspace session and request
        origin before calling. Accept only the explicit text and actual
        connection peer; never accept account, cookie, history or files.
        """
        if self.search is None:
            return 503, {"error": "Web search is unavailable."}
        from guest_search import search_query
        try:
            query = search_query({"query": query})
            peer = bucket(peer)
        except (ValueError, TypeError):
            return 400, {"error": "Invalid search query."}
        quota = self.state.search_quota
        if not self.workers.acquire(False):
            return 429, {"error": "Web search is busy. Try again later."}
        try:
            if not quota.active.acquire(False):
                return 429, {"error": "Web search is busy. Try again later."}
            try:
                wait = quota.charge(peer)
                if wait:
                    return 429, {"error": "Shared free web search limit reached. Try again later.", "retryAfter": wait}
                try:
                    result = self.search.search({"query": query})
                    rows = [{"title": row["title"], "url": row["url"], "detail": row["snippet"],
                             "publisher": "Tavily Web"} for row in result["sources"][:5]]
                    return 200, {"results": rows}
                except GuestFeatureError as exc:
                    if exc.status == 429:
                        return 429, {"error": "Free web search provider limit reached. Try again later.",
                                     **({"retryAfter": exc.retry_after} if exc.retry_after else {})}
                    if exc.status == 504:
                        return 504, {"error": "Web search timed out. Try again later."}
                    return 503, {"error": "Web search provider is temporarily unavailable."}
                except Exception:
                    # Never let an unexpected provider/transport exception
                    # expose upstream details through the host error handler.
                    return 503, {"error": "Web search provider is temporarily unavailable."}
            finally:
                quota.active.release()
        finally:
            self.workers.release()

    def _handle_images(self, guest):
        if self.images is None:
            return guest.send(503, {"error":"Guest image generation is off."})
        from guest_images import image_prompt
        return self._handle_json(guest, image_prompt, lambda p:self.images.generate_image({"prompt":p}),
                                 self.state.images_quota, 8192, "image")

    @staticmethod
    def _feature_error(guest, status, kind, reason, wait=None):
        # Fixed public categories only; no provider text, payload or credentials.
        if reason not in {"local_quota", "local_busy", "provider_limited", "provider_quota",
                           "provider_timeout", "provider_busy", "provider_unavailable"}:
            reason = "provider_unavailable"
        extra = [("X-Oxygen-Reason", reason)]
        if type(wait) is int and 0 < wait <= 86400:
            extra.append(("Retry-After", str(wait)))
        guest.send(status, {"error":f"Guest {kind} unavailable.", "reason":reason}, extra=extra)

    def _handle_json(self, guest, validate, generate, quota, max_bytes, kind):
        if guest.headers.get_all("Content-Type") != ["application/json"] or guest.headers.get_all("Content-Encoding"):
            return guest.send(415, {"error":"JSON required."})
        lengths = guest.headers.get_all("Content-Length", [])
        if guest.headers.get_all("Transfer-Encoding") or len(lengths) != 1 or not re.fullmatch("[1-9][0-9]{0,7}", lengths[0]):
            return guest.send(400, {"error":"Invalid request."})
        length = int(lengths[0])
        if length > max_bytes:
            return guest.send(413, {"error":"Request too large."})
        try:
            deadline = monotonic() + 5
            body = bytearray()
            while len(body) < length:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError
                guest.request.settimeout(remaining)
                chunk = guest.rfile.read1(length-len(body))
                if not chunk:
                    raise ValueError
                body.extend(chunk)
            value = validate(json.loads(body.decode("utf-8"), object_pairs_hook=unique_pairs))
        except (ValueError, TypeError, OSError, RecursionError):
            return guest.send(400, {"error":"Invalid request or unsupported options."})
        if not quota.active.acquire(False):
            return self._feature_error(guest, 429, kind, "local_busy", 30)
        try:
            wait = quota.charge(bucket(guest.client_address[0]))
            if wait:
                return self._feature_error(guest, 429, kind, "local_quota", wait)
            guest.send(200, generate(value))
        except GuestFeatureError as exc:
            reason = exc.reason or {429:"provider_limited", 504:"provider_timeout"}.get(exc.status, "provider_unavailable")
            self._feature_error(guest, exc.status, kind, reason, exc.retry_after)
        finally:
            quota.active.release()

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
