"""Serve the exact mounted guest build. Unrelated requests stay with the caller."""
import json
import re
from pathlib import Path

PREFIX = "/oxygen-app/"
MIME = {"html":"text/html; charset=utf-8", "css":"text/css; charset=utf-8",
        "js":"application/javascript; charset=utf-8", "png":"image/png", "svg":"image/svg+xml"}
SAFE = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9_.-]*/)*[A-Za-z0-9][A-Za-z0-9_.-]*")

class GuestStatic:
    def __init__(self, dist):
        dist = Path(dist)
        base = (dist / "oxygen-app").resolve(strict=True)
        manifest = json.loads((dist / "single-host-manifest.json").read_text())
        if not isinstance(manifest, list) or len(manifest) > 100 or "index.html" not in manifest:
            raise ValueError("Invalid guest asset manifest")
        self.assets = {}
        for entry in manifest:
            if not isinstance(entry, str) or not SAFE.fullmatch(entry) or entry in self.assets:
                raise ValueError("Invalid guest asset path")
            filename = base / entry
            if filename.resolve(strict=True) != filename or not filename.is_file():
                raise ValueError("Guest asset is not a regular file")
            mime = MIME.get(filename.suffix.lstrip("."))
            if not mime or (mime.startswith("text/html") and entry != "index.html"):
                raise ValueError("Invalid guest asset type")
            self.assets[entry] = (mime, filename.read_bytes())

    def enable_signup(self):
        """Only the opt-in auth runtime rewrites existing signup CTAs in memory.
        The static build and default guest bytes remain untouched.
        """
        name = "index.html"
        mime, payload = self.assets[name]
        old_mode, new_mode = b'data-guest-auth="login"', b'data-guest-auth="signup"'
        old_cta = b'hidden data-signup-gate href="/auth/firebase/login"'
        if payload.count(old_mode) != 1 or old_cta not in payload:
            raise ValueError("Guest signup CTA changed; review routing.")
        self.assets[name] = (mime, payload.replace(old_mode, new_mode).replace(
            old_cta, b'href="/auth/firebase/login#signup"'))

    def handle(self, handler):
        path = handler.path.partition("?")[0]
        if handler.command not in ("GET", "HEAD") or (path != PREFIX[:-1] and not path.startswith(PREFIX)):
            return False
        if path == PREFIX[:-1]:
            handler.send_response(308)
            handler.send_header("Location", PREFIX)
            self._finish(handler, "text/plain; charset=utf-8", b"")
            return True
        asset = self.assets.get(path[len(PREFIX):] or "index.html")
        if asset is None:
            handler.send_response(404)
            asset = ("text/plain; charset=utf-8", b"Guest asset not found.\n")
        else:
            handler.send_response(200)
        self._finish(handler, *asset)
        return True

    @staticmethod
    def _finish(handler, mime, payload):
        handler.send_header("Content-Type", mime)
        handler.send_header("Content-Length", str(len(payload)))
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header("Referrer-Policy", "no-referrer")
        handler.send_header("Permissions-Policy", "microphone=(self), camera=(), geolocation=()")
        if mime == MIME["html"]:
            # frame-ancestors requires a response header; the existing meta resource policy still applies.
            handler.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            handler.send_header("X-Frame-Options", "DENY")
        handler.end_headers()
        if handler.command == "GET" and payload:
            handler.wfile.write(payload)
