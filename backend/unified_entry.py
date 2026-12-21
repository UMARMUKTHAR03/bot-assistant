"""Opt-in, same-host entry point. Native account routes stay default-off."""
from http.cookies import CookieError, SimpleCookie
import json
import re
from urllib.parse import urlsplit

from backend.accounts import digest
from backend.firebase_native import FirebaseExchangeDenied, FirebaseExchangeUnavailable


class UnifiedEntry:
    def __init__(self, *, guest, exchange, origin, guest_api=None, pages=None):
        parsed = urlsplit(origin)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or parsed.password or parsed.path or parsed.query or parsed.fragment):
            raise ValueError("Set the exact HTTPS Oxygen origin.")
        self.host, self.origin, self.guest, self.exchange = parsed.netloc, origin, guest, exchange
        self.guest_api, self.pages = guest_api, pages

    def handle(self, h):
        if self.guest_api and self.guest_api.handle(h):
            return True
        path = h.path.partition("?")[0]
        if self.pages and path in self.pages:
            self._page(h, path)
            return True
        if path in ("/oxygen-app", "/oxygen-app/") or path.startswith("/oxygen-app/"):
            if h.headers.get_all("Host") != [self.host]:
                h._json(403, {"error": "Open Oxygen at its own address."})
                return True
            return self.guest.handle(h)
        if path != "/auth/firebase/session":
            return False
        if (h.command != "POST" or h.path != path
                or h.headers.get_all("Host") != [self.host]
                or h.headers.get_all("Origin") != [self.origin]
                or h.headers.get_all("Sec-Fetch-Site") not in (None, ["same-origin"])
                or h.headers.get_all("X-Oxygen-Auth") != ["1"]):
            h._json(403, {"error": "Open Oxygen at its own address."})
            return True
        accounts = h.server.accounts
        if not accounts.allow("firebase-native:" + h.client_address[0], 12):
            h._json(429, {"error": "Try again in one minute."})
            return True
        lengths = h.headers.get_all("Content-Length") or []
        if (h.headers.get_all("Transfer-Encoding") or len(lengths) != 1
                or not re.fullmatch(r"[1-9][0-9]{0,4}", lengths[0])
                or int(lengths[0]) > 12288
                or h.headers.get_content_type() != "application/json"):
            h.close_connection = True
            h._json(400, {"error": "Invalid request."})
            return True
        try:
            raw = h.rfile.read(int(lengths[0]))
            if len(raw) != int(lengths[0]):
                raise ValueError()
            data = json.loads(raw)
            if type(data) is not dict or set(data) != {"idToken"}:
                raise ValueError()
            jar = SimpleCookie()
            try:
                jar.load(h.headers.get("Cookie", ""))
            except CookieError:
                jar.clear()
            prior = jar["bot_session"].value if "bot_session" in jar else ""
            h.session_cookie = self.exchange.exchange(id_token=data["idToken"], prior_token=prior)
        except (ValueError, RecursionError):
            h._json(400, {"error": "Invalid request."})
        except FirebaseExchangeDenied:
            h._json(401, {"error": "Could not confirm this account."})
        except FirebaseExchangeUnavailable:
            h._json(503, {"error": "Account access is temporarily unavailable."})
        else:
            if prior:
                accounts.providers.revoke(digest(prior))
            h._json(200, {"ok": True, "next": "/"})
        return True

    def _page(self, h, path):
        if (h.command not in ("GET", "HEAD") or h.path != path
                or h.headers.get_all("Host") != [self.host]):
            h._json(403, {"error": "Open Oxygen at its own address."})
            return
        mime, data = self.pages[path]
        h.send_response(200)
        for label, value in (
            ("Content-Type", mime), ("Content-Length", str(len(data))),
            ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
            ("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; "
             "connect-src 'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com; "
             "frame-ancestors 'none'; form-action 'none'; base-uri 'none'"),
        ):
            h.send_header(label, value)
        h.end_headers()
        if h.command != "HEAD":
            h.wfile.write(data)
