"""Opt-in native session exchange for one explicitly paired Firebase staging user."""
from contextlib import closing
import re
import secrets
import sqlite3
from backend import storage
import time

from backend.accounts import digest

TTL = 900
FRESHNESS = 300


class FirebaseExchangeDenied(Exception):
    """Do not distinguish absent, conflicting, or unverified mappings to clients."""


class FirebaseExchangeUnavailable(Exception):
    """Provider or local database is temporarily unavailable."""


class NativeFirebaseExchange:
    def __init__(self, *, db, project, verifier, email, firebase_uid, owner=None, allow_new=False, limit=50, profile_name=None, clock=time.time):
        if (not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project)
                or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
                or len(email) > 254 or not 0 < len(firebase_uid) <= 128
                or owner is not None and not re.fullmatch(r"[0-9a-f]{32}", owner)
                or owner is None and not allow_new or not callable(verifier)
                or type(limit) is not int or limit < 1):
            raise ValueError("Invalid staging identity configuration.")
        self.db, self.project, self.verify = db, project, verifier
        self.email, self.uid, self.owner = email.casefold(), firebase_uid, owner
        self.clock, self.allow_new, self.limit = clock, allow_new, limit
        self.profile_name = profile_name

    @staticmethod
    def initialize(db):
        """Add a separate optional table; preserve native accounts and sessions schema."""
        with closing(storage.connect(db)) as cn, cn:
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_firebase_native_identity (
                project TEXT NOT NULL,
                uid TEXT NOT NULL,
                owner TEXT NOT NULL UNIQUE REFERENCES accounts(id) ON DELETE CASCADE,
                PRIMARY KEY (project, uid)
            )""")

    def prelink(self):
        """Explicit operator action only, never called by an HTTP exchange."""
        if not self.owner or self.allow_new:
            raise FirebaseExchangeDenied()
        with closing(storage.connect(self.db)) as cn, cn:
            cn.execute("PRAGMA foreign_keys=ON")
            cn.execute("BEGIN IMMEDIATE")
            row = cn.execute("SELECT email FROM accounts WHERE id=?", (self.owner,)).fetchone()
            if not row or row[0].casefold() != self.email:
                raise FirebaseExchangeDenied()
            try:
                cn.execute("INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)",
                           (self.project, self.uid, self.owner))
            except sqlite3.IntegrityError:
                match = cn.execute("SELECT owner FROM oxygen_firebase_native_identity WHERE project=? AND uid=?",
                                   (self.project, self.uid)).fetchone()
                if match != (self.owner,):
                    raise FirebaseExchangeDenied() from None

    def exchange(self, *, id_token, prior_token=""):
        """Return Set-Cookie; route must enforce origin, CSRF, body bound and rate limit first."""
        if not isinstance(id_token, str) or not 1 <= len(id_token) <= 8192:
            raise FirebaseExchangeDenied()
        # Caller injects the official Admin verifier, with revocation checking enabled.
        claims = self.verify(id_token)
        if not isinstance(claims, dict):
            raise FirebaseExchangeDenied()
        now = int(self.clock())
        auth_time, expiry = claims.get("auth_time"), claims.get("exp")
        email, source = claims.get("email"), claims.get("firebase")
        if (claims.get("aud") != self.project
                or claims.get("iss") != "https://securetoken.google.com/" + self.project
                or claims.get("sub") != self.uid or claims.get("uid", self.uid) != self.uid
                or claims.get("email_verified") is not True
                or not isinstance(email, str) or email.casefold() != self.email
                or not isinstance(source, dict) or source.get("sign_in_provider") != "password" or source.get("tenant") is not None
                or type(auth_time) is not int or not now - FRESHNESS <= auth_time <= now
                or type(expiry) is not int or expiry <= now):
            raise FirebaseExchangeDenied()
        label = claims.get("name")
        if self.profile_name is not None:
            profile_label = self.profile_name(self.uid)
            if isinstance(profile_label, str) and profile_label.strip():
                label = profile_label
        label = " ".join(label.split())[:80] if isinstance(label, str) else ""
        if not label or re.search(r"[<>\x00-\x1f\ud800-\udfff]", label):
            label = self.email.split("@", 1)[0][:50]
        age = min(TTL, expiry - now)
        new_token = secrets.token_urlsafe(32)
        try:
            with closing(storage.connect(self.db)) as cn, cn:
                cn.execute("PRAGMA foreign_keys=ON")
                cn.execute("BEGIN IMMEDIATE")
                row = cn.execute("""SELECT a.id, a.email FROM oxygen_firebase_native_identity i
                    JOIN accounts a ON a.id=i.owner WHERE i.project=? AND i.uid=?""",
                    (self.project, self.uid)).fetchone()
                if not row and self.allow_new and self.owner is None:
                    if (cn.execute("SELECT 1 FROM accounts WHERE lower(email)=?", (self.email,)).fetchone()
                            or cn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] >= self.limit):
                        raise FirebaseExchangeDenied()
                    owner = secrets.token_hex(16)
                    name = label
                    # Empty salt marks Firebase-only accounts; the legacy password paths reject it.
                    cn.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)",
                               (owner,self.email,name,b"",secrets.token_bytes(64),now))
                    storage.reserve_workspace(cn,owner)
                    cn.execute("INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)",
                               (self.project,self.uid,owner))
                else:
                    if not row or (self.owner is not None and row[0] != self.owner) or row[1].casefold() != self.email:
                        raise FirebaseExchangeDenied()
                    owner = row[0]
                if isinstance(prior_token, str) and 1 <= len(prior_token) <= 128:
                    cn.execute("DELETE FROM sessions WHERE digest=?", (digest(prior_token),))
                cn.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(new_token), owner, now + age))
        except sqlite3.Error:
            raise FirebaseExchangeUnavailable() from None
        return f"bot_session={new_token}; Max-Age={age}; HttpOnly; SameSite=Lax; Path=/; Secure"
