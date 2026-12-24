"""Optional provider authorization, separate from Firebase and raw local keys."""
import base64
import hashlib
import html
import re
import secrets
import threading
from urllib.parse import urlencode, urlsplit, parse_qs

import httpx

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
DRIVE_CALLBACK = "/provider-auth/drive/callback"
OPENROUTER_CALLBACK = "/provider-auth/openrouter/callback"
FREE_MODEL = "openrouter/free"
DRIVE_IMPORT_MAX = 20 * 1024 * 1024


def drive_import_limit():
    from backend import storage
    return min(DRIVE_IMPORT_MAX, storage.REMOTE_BLOB_MAX) if storage.remote_enabled() else DRIVE_IMPORT_MAX


class Ephemeral:
    """One slot per provider/session/kind; bounded, expiring even without requests."""
    def __init__(self, limit=128):
        self.lock = threading.RLock()
        self.rows = {}
        self.limit = limit

    def put(self, key, owner, value, ttl):
        with self.lock:
            self.drop(key)
            if len(self.rows) >= self.limit:
                raise ValueError("Try the connection again later.")
            def expire():
                with self.lock:
                    row = self.rows.get(key)
                    if row and row[2] is timer:
                        self.drop(key)
            timer = threading.Timer(ttl, expire)
            timer.daemon = True
            self.rows[key] = (owner, value, timer)
            timer.start()

    def drop(self, key):
        with self.lock:
            row = self.rows.pop(key, None)
            if row:
                row[2].cancel()

    def get(self, key, owner, take=False):
        with self.lock:
            row = self.rows.get(key)
            if row is None or row[0] != owner:
                return None
            if take:
                self.drop(key)
            return row[1]

    def revoke(self, session, others_for=None):
        with self.lock:
            for key, row in list(self.rows.items()):
                remove=key[0]==session if others_for is None else row[0]==others_for and key[0]!=session
                if remove:self.drop(key)


def challenge(verifier):
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def test_email_allowlist(raw):
    """Exact, small and fail-closed: no wildcards, suffixes, or client values."""
    if not isinstance(raw,str) or not raw.strip():
        return frozenset()
    addresses = raw.split(",")
    if len(addresses)>10:
        return frozenset()
    normalized = []
    for item in addresses:
        email = item.strip().casefold()
        if (not email.isascii() or len(email)>254 or
                not re.fullmatch(r"[^\s@<>*,]+@[^\s@<>*,]+\.[^\s@<>*,]+",email)):
            return frozenset()
        normalized.append(email)
    return frozenset(normalized)


class HostedOAuth:
    def __init__(self, origin, *, drive=None, openrouter=False, drive_test_emails="", openrouter_test_emails="", client=httpx):
        u = urlsplit(origin)
        if u.scheme != "https" or not u.hostname or u.username or u.password or u.path or u.query or u.fragment:
            raise ValueError("Provider connections require an exact HTTPS site origin.")
        self.origin, self.host = origin, u.netloc
        self.drive = drive
        self.openrouter = openrouter
        self.test_emails = {"drive":test_email_allowlist(drive_test_emails),
                            "openrouter":test_email_allowlist(openrouter_test_emails)}
        self.store = Ephemeral()
        self.client = client

    @classmethod
    def from_env(cls, env):
        if env.get("OXYGEN_UNIFIED_ENTRY") != "pilot":
            return None
        drive = None
        if env.get("OXYGEN_DRIVE_OAUTH") == "1":
            names = ("OXYGEN_DRIVE_CLIENT_ID", "OXYGEN_DRIVE_CLIENT_SECRET",
                     "OXYGEN_DRIVE_PICKER_KEY", "OXYGEN_DRIVE_PROJECT_NUMBER")
            if all(env.get(n) for n in names):
                drive = dict(zip(("client_id", "client_secret", "picker_key", "project_number"),
                                 (env[n] for n in names)))
        router = env.get("OXYGEN_OPENROUTER_OAUTH") == "1"
        try:
            manager = cls(env.get("BOT_ORIGIN", "").rstrip("/"), drive=drive, openrouter=router,
                          drive_test_emails=env.get("OXYGEN_DRIVE_TEST_EMAILS",""),
                          openrouter_test_emails=env.get("OXYGEN_OPENROUTER_TEST_EMAILS",""))
            return manager if manager.enabled("drive") or manager.enabled("openrouter") else None
        except ValueError:
            return None

    def enabled(self, provider):
        configured = self.drive if provider == "drive" else self.openrouter if provider == "openrouter" else False
        return bool(configured and self.test_emails.get(provider))

    def authorized(self, provider, verified_email):
        return (self.enabled(provider) and isinstance(verified_email,str) and
                verified_email.casefold() in self.test_emails[provider])

    def start(self, provider, session, owner, verified_email):
        if not self.authorized(provider, verified_email):
            raise ValueError("This provider is not configured.")
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        with self.store.lock:
            # Starting a new authorization supersedes all previous attempts
            # and credentials for this login. Never keep an old Drive token.
            self.store.get((session,provider,"credential"),owner,take=True)
            self.store.put((session, provider, "pending"), owner, (state, verifier), 300)
        uri = self.origin + (DRIVE_CALLBACK if provider == "drive" else OPENROUTER_CALLBACK)
        args = {"state": state, "code_challenge": challenge(verifier), "code_challenge_method": "S256"}
        if provider == "drive":
            url = "https://accounts.google.com/o/oauth2/v2/auth"
            args.update(client_id=self.drive["client_id"], redirect_uri=uri, response_type="code",
                        scope=DRIVE_SCOPE, include_granted_scopes="false", access_type="online", prompt="select_account")
        else:
            url = "https://openrouter.ai/auth"
            args.update(callback_url=uri, key_label="Oxygen free models", expiration="1-hour")
        return url + "?" + urlencode(args)

    def finish(self, provider, session, owner, state, code, verified_email, install=None):
        if not self.authorized(provider, verified_email) or not isinstance(code, str) or not re.fullmatch(r"[!-~]{1,2048}", code):
            raise ValueError("Authorization did not complete.")
        # State check and consumption are atomic. Wrong owners never consume another owner’s request.
        key = (session, provider, "pending")
        with self.store.lock:
            pending = self.store.get(key, owner)
            if not pending or not isinstance(state, str) or not secrets.compare_digest(state, pending[0]) or pending[1] is None:
                raise ValueError("Authorization expired or did not match this login.")
            # Keep an expiring in-flight generation under the same slot. A
            # new start, logout, disconnect or denial invalidates it even
            # while the provider token exchange is in progress.
            marker = (state, None)
            self.store.put(key,owner,marker,300)
        verifier = pending[1]
        try:
            if provider == "drive":
                resp = self.client.post("https://oauth2.googleapis.com/token", data={
                    "grant_type": "authorization_code", "code": code, "code_verifier": verifier,
                    "client_id": self.drive["client_id"], "client_secret": self.drive["client_secret"],
                    "redirect_uri": self.origin + DRIVE_CALLBACK}, timeout=12, follow_redirects=False)
            else:
                resp = self.client.post("https://openrouter.ai/api/v1/auth/keys", json={
                    "code": code, "code_verifier": verifier, "code_challenge_method": "S256"},
                    timeout=12, follow_redirects=False)
            if resp.status_code != 200:
                raise ValueError()
            result = resp.json()
            if provider == "drive":
                if set(result.get("scope", "").split()) != {DRIVE_SCOPE} or result.get("refresh_token"):
                    raise ValueError()
                credential, ttl = result["access_token"], min(int(result["expires_in"]), 600)
                if ttl <= 0 or result.get("token_type", "").casefold() != "bearer":
                    raise ValueError()
            else:
                credential, ttl = result["key"], 3600
            if not isinstance(credential, str) or not re.fullmatch(r"[!-~]{8,2048}", credential):
                raise ValueError()
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            self.cancel_attempt(provider,session,owner,state)
            raise ValueError("Provider authorization failed. Reconnect on the provider site.") from None
        with self.store.lock:
            if self.store.get(key,owner)!=marker or not self.authorized(provider,verified_email):
                raise ValueError("Authorization expired or was replaced.")
            self.store.drop(key)
            if install is not None:
                # Install in the session connection map under the same
                # generation lock. No later callback can resurrect a key.
                install(credential)
            else:
                self.store.put((session,provider,"credential"),owner,credential,ttl)
        return True

    def cancel_attempt(self, provider, session, owner, state):
        if not isinstance(state,str):
            return
        key=(session,provider,"pending")
        with self.store.lock:
            pending=self.store.get(key,owner)
            if pending and secrets.compare_digest(pending[0],state):
                self.store.drop(key)

    def disconnect(self, provider, session, owner):
        # Local session cleanup only. Google revocation may revoke an entire
        # project's grant; leave that consequential action to account settings.
        with self.store.lock:
            self.store.get((session, provider, "pending"), owner, take=True)
            self.store.get((session, provider, "credential"), owner, take=True)
        return True


def clean_redirect(h, path):
    h.send_response(303)
    h.send_header("Location", path)
    h.send_header("Cache-Control", "no-store")
    h.send_header("Referrer-Policy", "no-referrer")
    h.send_header("Content-Length", "0")
    h.end_headers()



def callback_session_required(h):
    """Recover a missing navigation cookie without authorizing another session.

    Some external/in-app browsers omit the Lax cookie on the initial return.
    A user-initiated link on our own HTTPS origin gives the same browser one
    chance to send its existing cookie. A new login has a different session
    digest and cannot consume the original pending PKCE state.
    """
    manager = getattr(h.server, "hosted_oauth", None)
    if (not manager or not manager.enabled("openrouter") or h.command != "GET"
            or h.headers.get_all("Host") != [manager.host]
            or h.path.partition("?")[0] != OPENROUTER_CALLBACK):
        return False
    retry = ""
    try:
        query = urlsplit(h.path).query
        if len(query) <= 4096:
            q = parse_qs(query, keep_blank_values=True, max_num_fields=8)
            state, code = q.get("state", []), q.get("code", [])
            if ("error" not in q and "_retry" not in q and len(state) == len(code) == 1
                    and re.fullmatch(r"[A-Za-z0-9_-]{43}", state[0])
                    and re.fullmatch(r"[!-~]{1,2048}", code[0])):
                # Never use an incoming redirect destination, echo arbitrary
                # parameters, or allow external scripts, iframes or referrers.
                target = OPENROUTER_CALLBACK + "?" + urlencode({
                    "state": state[0], "code": code[0], "_retry": "1"})
                retry = '<p><a href="' + html.escape(target, quote=True) + '">Retry in this browser</a></p>'
    except (ValueError, TypeError):
        pass
    body = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>Restore your ChatTPG session</title><h1>Sign in session required</h1>"
            "<p>The original workspace session was not available on return from OpenRouter. "
            "This authorization response did not connect a key to ChatTPG.</p>" + retry +
            "<p>If retry still fails, return to your original browser, sign in to ChatTPG and start a fresh connection. "
            "A fresh login cannot reuse this authorization. Review any created key on the OpenRouter account page.</p>"
            "<p><a href='/'>Return to ChatTPG</a></p>").encode()
    h.send_response(401)
    for key, value in (
        ("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
        ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"),
        ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")):
        h.send_header(key, value)
    h.end_headers()
    h.wfile.write(body)
    return True


def handle(h, root):
    """Called only after accounts has authenticated the owner and session."""
    path = h.path.partition("?")[0]
    manager = getattr(h.server, "hosted_oauth", None)
    if not manager or h.headers.get_all("Host") != [manager.host] or not getattr(h,"owner",None):
        return h._json(404, {"error": "Provider connections unavailable."})
    if h.command == "POST" and (h.headers.get_all("Origin") != [manager.origin] or h.path != path
                                  or not h.server.accounts.allow("oauth:" + h.owner, 20)):
        return h._json(403, {"error": "Retry from your ChatTPG account."})
    session, owner = h.session_id, h.owner
    # These fields exist only after Accounts verified the native Firebase owner
    # and looked up the registered email from the authenticated account.
    verified_email = getattr(h,"oauth_email",None)
    def allowed(provider):
        return manager.authorized(provider,verified_email)
    if path == "/provider-auth/status" and h.command == "GET":
        if not (allowed("drive") or allowed("openrouter")):
            return h._json(404, {"error":"Provider connections unavailable."})
        return h._json(200, {"drive": allowed("drive"), "openrouter": allowed("openrouter")})
    # A formerly authorized account may still clean up its own local secret,
    # but has no capability to authorize, read or use a connection.
    if path in ("/provider-auth/drive/disconnect","/provider-auth/openrouter/disconnect") and h.command == "POST":
        try:
            if h._read_json_body(128) != {}: raise ValueError()
            provider = path.split("/")[2]
            with manager.store.lock:
                manager.disconnect(provider,session,owner)
                if provider=="openrouter":
                    h.server.accounts.providers.disconnect_authorized_openrouter(session,owner)
                    return h._json(200, {"ok":True})
            return h._json(200, {"disconnected":True})
        except ValueError:
            return h._json(400, {"error":"Connection did not complete."})
    if path.startswith("/provider-auth/openrouter/") and allowed("openrouter"):
        action = path.removeprefix("/provider-auth/openrouter/")
        try:
            if action == "start" and h.command == "POST":
                if h._read_json_body(128) != {}:
                    raise ValueError("Invalid request.")
                with manager.store.lock:
                    h.server.accounts.providers.disconnect_authorized_openrouter(session,owner)
                    url=manager.start("openrouter",session,owner,verified_email)
                return h._json(200,{"url":url})
            if action == "callback" and h.command == "GET":
                q = parse_qs(urlsplit(h.path).query, keep_blank_values=True, max_num_fields=8)
                if "error" in q or len(q.get("state", [])) != 1 or len(q.get("code", [])) != 1:
                    if len(q.get("state",[]))==1: manager.cancel_attempt("openrouter",session,owner,q["state"][0])
                    raise ValueError("Authorization did not complete.")
                manager.finish("openrouter", session, owner, q["state"][0], q["code"][0], verified_email,
                    install=lambda key:h.server.accounts.providers.connect_authorized_openrouter(session, owner, key))
                return clean_redirect(h, "/provider-auth/openrouter/connected")
            if action in ("connected","failed") and h.command == "GET" and h.path == path:
                conn = h.server.accounts.providers.get(session)
                connected = action == "connected" and conn and conn.provider == "openrouter"
                message = ("Connected to OpenRouter free text chat." if connected else
                           "Authorization did not complete. Return to ChatTPG to retry.")
                html = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
                        "<title>ChatTPG model connection</title><h1>ChatTPG model connection</h1><p>"
                        +message+"</p><p>Independent ChatTPG workspace. Manage or revoke your own key in OpenRouter account settings.</p>"
                        "<a href='/'>Return to ChatTPG</a>")
                return h._send(200,html.encode(),"text/html; charset=utf-8")
        except ValueError:
            if action == "callback":
                return clean_redirect(h, "/provider-auth/openrouter/failed")
            return h._json(400, {"error": "Connection did not complete."})
        return h._json(404, {"error": "Provider connection unavailable."})
    if not path.startswith("/provider-auth/drive/") or not allowed("drive"):
        return h._json(404, {"error": "Provider connection unavailable."})
    action = path.removeprefix("/provider-auth/drive/")
    try:
        if action == "state" and h.command == "GET" and h.path == path:
            return h._json(200, {"connected": bool(manager.store.get((session,"drive","credential"),owner)), "maxBytes": drive_import_limit()})
        if action == "start" and h.command == "POST":
            if h._read_json_body(128) != {}:
                raise ValueError("Invalid request.")
            return h._json(200, {"url": manager.start("drive", session, owner, verified_email)})
        if action == "callback" and h.command == "GET":
            q = parse_qs(urlsplit(h.path).query, keep_blank_values=True, max_num_fields=8)
            if "error" in q or len(q.get("state", [])) != 1 or len(q.get("code", [])) != 1:
                if len(q.get("state",[]))==1: manager.cancel_attempt("drive",session,owner,q["state"][0])
                raise ValueError("Authorization was denied or canceled.")
            manager.finish("drive", session, owner, q["state"][0], q["code"][0], verified_email)
            return clean_redirect(h, "/provider-auth/drive/picker")
        if action == "failed" and h.command == "GET" and h.path == path:
            html = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
                    "<title>Drive connection not completed · ChatTPG</title><h1>Connection not completed</h1>"
                    "<p>Google Drive authorization was canceled, denied, expired, or replaced. Nothing was imported.</p>"
                    "<p>Return to your ChatTPG workspace to start a new connection.</p><a href='/'>Return to ChatTPG</a>")
            return h._send(200,html.encode(),"text/html; charset=utf-8")
        if action == "picker" and h.command == "GET" and h.path == path:
            if not manager.store.get((session,"drive","credential"),owner):
                return clean_redirect(h,"/provider-auth/drive/failed")
            from backend.accounts import digest
            ctx = digest("oxygen-workspace-context-v1:" + session)
            data = (root / "web/drive-picker.html").read_text().replace("__WORKSPACE_CONTEXT__", ctx).encode()
            h.send_response(200)
            for key, value in (
                ("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(data))),
                ("Cache-Control","no-store"), ("Referrer-Policy","strict-origin"),
                ("X-Content-Type-Options","nosniff"), ("X-Frame-Options","DENY"),
                ("Content-Security-Policy","default-src 'none'; script-src 'self' https://apis.google.com; "
                 "frame-src https://docs.google.com https://drive.google.com; connect-src 'self' https://www.googleapis.com "
                 "https://apis.google.com; style-src 'self' 'unsafe-inline'; img-src data: https:; "
                 "frame-ancestors 'none'; form-action 'none'; base-uri 'none'")):
                h.send_header(key,value)
            h.end_headers()
            h.wfile.write(data)
            return
        if action == "token" and h.command == "POST":
            from backend.accounts import digest
            if h.headers.get_all("X-Oxygen-Workspace-Context") != [digest("oxygen-workspace-context-v1:" + session)]:
                raise ValueError("This login changed.")
            if h._read_json_body(128) != {}:
                raise ValueError("Invalid request.")
            token = manager.store.get((session, "drive", "credential"), owner)
            if not token:
                raise ValueError("Connection expired. Reconnect to Google Drive.")
            return h._json(200, {"accessToken": token, "pickerKey": manager.drive["picker_key"],
                                 "appId": manager.drive["project_number"], "maxBytes": drive_import_limit()})
    except ValueError:
        if action == "callback":
            return clean_redirect(h, "/provider-auth/drive/failed")
        return h._json(400, {"error": "Connection did not complete. Please reconnect."})
    return h._json(404, {"error": "Provider connection unavailable."})
