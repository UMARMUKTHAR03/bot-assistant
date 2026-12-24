"""Account and session registry. User workspace filenames use only server-generated IDs."""
from collections import defaultdict, deque
from contextlib import closing
from hashlib import scrypt, sha256
from http.cookies import SimpleCookie, CookieError
import json
import os
import re
import secrets
import sqlite3
from backend import storage
import threading
from backend.providers import SessionConnections
import time
from urllib.parse import urlsplit

TTL = 7 * 86400


def digest(token):
    return sha256(token.encode()).hexdigest()


def workspace_context(token):
    # A non-credential correlation tag, distinct from the stored session digest.
    # It guards a workspace document against cookie changes in another tab.
    return digest("oxygen-workspace-context-v1:" + digest(token))


def hash_password(password, salt):
    return scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 << 20)


class Accounts:
    def __init__(self, folder, factory):
        self.folder = folder
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = folder / "accounts.sqlite3"
        self.factory = factory
        self.workspaces = {}
        self.providers = SessionConnections()
        self.lock = threading.Lock()
        self.buckets = defaultdict(deque)
        self.limit = int(os.getenv("BOT_ACCOUNT_LIMIT", "50"))
        if storage.capacity() is not None:self.limit=min(self.limit,storage.capacity())
        self.origin = os.getenv("BOT_ORIGIN", "").rstrip("/")
        with closing(storage.connect(self.db)) as db, db:
            db.executescript("""
                PRAGMA foreign_keys=ON;
                CREATE TABLE IF NOT EXISTS accounts(
                    id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
                    salt BLOB NOT NULL, password_hash BLOB NOT NULL, created INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions(
                    digest TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                    expires INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS owner_sessions ON sessions(owner,expires);
            """)
            storage.initialize_registry(db)

    def resume(self):
        with closing(storage.connect(self.db)) as db:
            for uid, in db.execute("SELECT id FROM accounts"):
                self.workspace(uid)

    def workspace(self, uid):
        with self.lock:
            if uid not in self.workspaces:
                self.workspaces[uid] = self.factory(self.folder / f"{uid}.sqlite3")
            return self.workspaces[uid]

    def allow(self, key, limit):
        now = time.monotonic()
        with self.lock:
            events = self.buckets[key]
            while events and events[0] < now - 60:
                events.popleft()
            if len(events) >= limit:
                return False
            events.append(now)
            return True

    def revoke_session_connections(self, server, session, others_for=None):
        """Invalidate in-flight provider exchanges and installed local keys together."""
        oauth=getattr(server,"hosted_oauth",None)
        if oauth:
            with oauth.store.lock:
                oauth.store.revoke(session,others_for=others_for)
                self.providers.revoke(session,others_for=others_for)
        else:
            self.providers.revoke(session,others_for=others_for)

    def handle(self, h):
        path = urlsplit(h.path).path
        if path == "/api/health":
            h._json(200, {"status": "ok"})
            return False
        origin = h.headers.get("Origin")
        host = h.headers.get("Host", "")
        allowed = [self.origin] if self.origin else ["https://" + host, "http://" + host]
        if (not host or h.headers.get("Sec-Fetch-Site") == "cross-site" and h.command == "POST"
                or origin and origin not in allowed or h.command == "POST" and not origin):
            h._json(403, {"error": "Open the assistant from its own site."})
            return False
        if path in ("/login.css", "/login.js", "/favicon.ico", "/manifest.webmanifest", "/sw.js",
                    "/icon-180.png", "/icon-192.png", "/icon-512.png"):
            return True
        jar = SimpleCookie()
        try:
            jar.load(h.headers.get("Cookie", ""))
        except CookieError:
            jar.clear()
        token = jar["bot_session"].value if "bot_session" in jar else ""
        unified = getattr(h.server, "oxygen_unified", None)
        def sign_in_required():
            # The client distinguishes account-session failures from unrelated
            # provider errors. It never tries to silently renew credentials.
            h.workspace_sign_in = "/auth/firebase/login" if unified else "/"
            # OAuth top-level returns need a safe recovery page if the
            # external navigation omitted the session cookie. API 401s still
            # lock a stale workspace, and a different login cannot claim state.
            if unified and context is None and path == "/provider-auth/openrouter/callback":
                from backend.hosted_oauth import callback_session_required
                if callback_session_required(h):
                    return False
            if h.command == "POST":
                h.close_connection = True
            h._json(401, {"error": "Sign in to continue."})
            return False

        context = h.headers.get_all("X-Oxygen-Workspace-Context")
        if context is not None and (not token or len(context) != 1 or
                context[0] != workspace_context(token)):
            return sign_in_required()
        if unified and path == "/auth/register" and h.command == "POST":
            h._json(410, {"error": "Use ChatTPG sign up from the start page."})
            return False
        with closing(storage.connect(self.db)) as db, db:
            if path in ("/auth/register","/auth/login","/auth/logout") and h.command == "POST":
                self.authenticate(h, db, token, path)
                return False
            account = db.execute("""SELECT id,name,email,CASE WHEN length(salt)>0 THEN 1 ELSE 0 END FROM sessions JOIN accounts ON owner=id
                                    WHERE digest=? AND expires>?""", (digest(token), time.time())).fetchone()
        if not account:
            if path == "/" and h.command in ("GET", "HEAD"):
                if unified:
                    h.send_response(303)
                    h.send_header("Location", "/oxygen-app/")
                    h.send_header("Cache-Control", "no-store")
                    h.send_header("Content-Length", "0")
                    h.end_headers()
                    return False
                from pathlib import Path
                page = (Path(__file__).resolve().parents[1] / "web/login.html").read_bytes()
                if os.getenv("BOT_EPHEMERAL") == "1" and not storage.production_ready():
                    page = page.replace(b"Your own workspace for chats, files, and Dot.",
                        b"Free server. Accounts, files and chats may disappear after sleep or restart. Use a unique password and avoid sensitive data.")
                h._send(200, page, "text/html; charset=utf-8")
            else:
                return sign_in_required()
            return False
        uid, name, email, legacy_password = account
        oauth = getattr(h.server, "hosted_oauth", None)
        # The provider test cohort is limited to verified email principals
        # already provisioned in the current unified Firebase registry.
        # Legacy local-password and phone-only accounts do not qualify.
        h.oauth_email = None
        if (oauth and unified and not legacy_password and isinstance(email,str)
                and any(oauth.authorized(provider,email) for provider in ("drive","openrouter"))):
            identity = getattr(unified,"signup_exchange",None) or getattr(unified,"exchange",None)
            project = getattr(identity,"project",None)
            if project:
                try:
                    with closing(storage.connect(self.db)) as db:
                        bound = db.execute("SELECT 1 FROM oxygen_firebase_native_identity WHERE owner=? AND project=?",(uid,project)).fetchone()
                    if bound: h.oauth_email = email
                except Exception:
                    pass # registry unavailable means feature OFF, not an email-only grant
        if path in ("/auth/password", "/auth/logout-others") and h.command == "POST":
            if not self.allow("security:" + uid, 6):
                return h._json(429, {"error": "Try again in a minute."})
            with closing(storage.connect(self.db)) as db, db:
                if path == "/auth/password":
                    try:
                        fields = h._read_json_body(4096)
                        current, new = fields["current"], fields["new"]
                        if not all(isinstance(v, str) and 10 <= len(v) <= 256 for v in (current,new)) or current == new:
                            raise ValueError
                        salt, expected = db.execute("SELECT salt,password_hash FROM accounts WHERE id=?", (uid,)).fetchone()
                        if not salt or not secrets.compare_digest(hash_password(current, salt), expected):
                            return h._json(403, {"error": "Current password is incorrect."})
                        fresh = secrets.token_bytes(16)
                        changed = db.execute("UPDATE accounts SET salt=?,password_hash=? WHERE id=? AND password_hash=?",
                                             (fresh,hash_password(new,fresh),uid,expected))
                        if not changed.rowcount:
                            return h._json(409, {"error": "Account changed. Sign in again."})
                    except (KeyError, ValueError, RecursionError):
                        return h._json(400, {"error": "Use a different password of 10–256 characters."})
                db.execute("DELETE FROM sessions WHERE owner=? AND digest<>?", (uid,digest(token)))
            self.revoke_session_connections(h.server,digest(token),others_for=uid)
            h._json(200, {"ok":True})
            return False
        if path == "/account.js":
            body = "window.account=" + json.dumps(dict(name=name, email=email, passwordManagement="local" if legacy_password and not unified else "sign-in-provider", referenceCatalog=bool(unified), driveOAuth=bool(oauth and oauth.authorized("drive",h.oauth_email)), openRouterOAuth=bool(oauth and oauth.authorized("openrouter",h.oauth_email)), sessionContext=workspace_context(token), **({"storageKey":"phone-"+uid,"signInMethod":"phone"} if email is None else {}))) + ";"
            h._send(200, body.encode(), "text/javascript; charset=utf-8")
            return False
        if path == "/api/session" and h.command == "GET":
            h._json(200, {"ok": True})
            return False
        if h.command == "POST" and not self.allow(uid, 100):
            h._json(429, {"error": "Too many requests. Try again in a minute."})
            return False
        h.session_id, h.owner = digest(token), uid
        connection = self.providers.get(h.session_id)
        h.personal = connection if (connection and (
            (connection.provider == "openrouter" and oauth and oauth.authorized("openrouter",h.oauth_email)) or
            (connection.provider != "openrouter" and getattr(h.server,"local_personal_keys",False) is True))) else None
        if path in ("/api/skydive", "/api/chat", "/api/tts", "/api/transcribe", "/api/transcribe/preview") and h.command == "POST":
            if h.headers.get("X-Oxygen-Provider", "") != (h.personal.revision if h.personal else ""):
                h._json(409, {"error": "API connection changed or expired. Refresh before sending."})
                return False
        h.chat = self.workspace(uid)
        return True

    def authenticate(self, h, db, token, path):
        secure = "; Secure" if h.headers["Origin"].startswith("https://") else ""
        flags = "; HttpOnly; SameSite=Lax; Path=/" + secure
        if path == "/auth/logout":
            db.execute("DELETE FROM sessions WHERE digest=?", (digest(token),))
            self.revoke_session_connections(h.server,digest(token))
            h.session_cookie = "bot_session=; Max-Age=0" + flags
            h._json(200, {"ok": True})
            return
        if path not in ("/auth/register", "/auth/login"):
            return h._json(404, {"error": "Unknown action."})
        if not self.allow("login:" + h.client_address[0], 24):
            return h._json(429, {"error": "Try again in one minute."})
        try:
            size = int(h.headers.get("Content-Length", 0))
            if not 0 < size <= 4096 or h.headers.get_content_type() != "application/json":
                raise ValueError
            data = json.loads(h.rfile.read(size))
            email = data["email"].strip().casefold()
            password = data["password"]
            name = " ".join(data.get("name", "").split())
            if (len(email) > 254 or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", email)
                    or not isinstance(password, str) or not 10 <= len(password) <= 256
                    or path == "/auth/register" and (not 1 <= len(name) <= 50 or re.search(r"[<>]", name))):
                raise ValueError
            (email + password + name).encode()
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return h._json(400, {"error": "Check your name, email and password (10–256 characters)."})
        now = int(time.time())
        if path == "/auth/register":
            uid = secrets.token_hex(16)
            salt = secrets.token_bytes(16)
            hashed = hash_password(password, salt)
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] >= self.limit:
                return h._json(503, {"error": "Registration capacity reached."})
            try:
                db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)", (uid, email, name, salt, hashed, now))
                storage.reserve_workspace(db,uid)
            except sqlite3.IntegrityError:
                return h._json(409, {"error": "This email is already registered. Try signing in."})
        else:
            row = db.execute("SELECT id,salt,password_hash FROM accounts WHERE email=?", (email,)).fetchone()
            candidate = hash_password(password, row[1] if row and row[1] else bytes(16))
            if not row or not row[1] or not secrets.compare_digest(candidate, row[2]):
                return h._json(401, {"error": "Incorrect email or password."})
            uid = row[0]
        self.revoke_session_connections(h.server,digest(token))
        new_token = secrets.token_urlsafe(32)
        db.execute("DELETE FROM sessions WHERE expires<=? OR digest=?", (now, digest(token)))
        db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(new_token), uid, now + TTL))
        db.commit()
        h.session_cookie = f"bot_session={new_token}; Max-Age={TTL}" + flags
        h._json(200, {"ok": True})
