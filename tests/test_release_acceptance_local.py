"""Release candidate acceptance with disposable fixtures; no external provider or user data."""
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from backend import storage
from backend.accounts import Accounts, digest
from backend.firebase_native import NativeFirebaseExchange
from backend.qr_signin import QRSignIn, Ended

OWNER = "a"*32
PROJECT = "oxygen-fixture"
UID = "release-fixture"
DIRECT = "synthetic-direct-session"
NOW = 1700000000


class LocalReleaseAcceptance(unittest.TestCase):
    def test_qr_confirmed_handoff_and_expiry(self):
        with TemporaryDirectory() as tmp:
            accounts = Accounts(Path(tmp), lambda p: p)
            clock = [NOW]
            qr = QRSignIn(accounts.db, PROJECT, "https://oxygen.example", clock=lambda:clock[0])
            NativeFirebaseExchange.initialize(accounts.db)
            QRSignIn.initialize(accounts.db)
            with closing(sqlite3.connect(accounts.db)) as db, db:
                db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)",
                           (OWNER, "qa@example.org", "QR fixture", b"", b"fixture", NOW))
                db.execute("INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)",(PROJECT,UID,OWNER))
                db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(DIRECT),OWNER,NOW+1800))
                db.execute("INSERT INTO oxygen_qr_direct_session VALUES(?,?,?,?)",
                           (digest(DIRECT), PROJECT, UID, "password"))
            challenge, binding = qr.create("")
            self.assertTrue(challenge["image"].startswith("data:image/png;base64,"))
            ticket, secret = challenge["ticket"], challenge["secret"]
            self.assertIsNone(qr.redeem(ticket, secret, binding, ""))
            state = qr.status(ticket, DIRECT)
            self.assertEqual(state["name"], "QR fixture")
            qr.approve(ticket, challenge["code"], DIRECT, True, state["approval"])
            cookie = SimpleCookie(qr.redeem(ticket, secret, binding, ""))["bot_session"]
            self.assertTrue(cookie["secure"] and cookie["httponly"])
            with closing(sqlite3.connect(accounts.db)) as db:
                self.assertEqual(db.execute("SELECT owner FROM sessions WHERE digest=?",
                                            (digest(cookie.value),)).fetchone(),(OWNER,))
            fresh, _ = qr.create("")
            clock[0] += fresh["expiresIn"]+1
            with self.assertRaises(Ended):
                qr.status(fresh["ticket"], DIRECT)

    def test_disposable_storage_slot_reopens_after_runtime_replacement(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            registry = storage.Endpoint("fixture://registry", "synthetic-only")
            slot = storage.Endpoint("fixture://slot", "synthetic-only")
            files = {registry.url:root/"registry.db", slot.url:root/"slot.db"}
            # The transport is a local SQLite double; never contact a remote database.
            def driver(*, database, auth_token):
                self.assertEqual(auth_token, "synthetic-only")
                return sqlite3.connect(files[database])
            for run in (1, 2):
                runtime = root/f"runtime-{run}"
                router = storage.Router(runtime, registry, {"slot-01":slot}, driver)
                with patch.object(storage, "_router", router):
                    accounts = Accounts(runtime, lambda p:p)
                    storage.verify_startup()
                    self.assertFalse(storage.production_ready())
                    with closing(storage.connect(accounts.db)) as db, db:
                        if run==1:
                            db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)",
                                       (OWNER,"qa@example.org","Fixture",b"",b"fixture",NOW))
                            storage.reserve_workspace(db, OWNER)
                        self.assertEqual(tuple(db.execute("SELECT id,name FROM accounts").fetchone()),(OWNER,"Fixture"))
                    with closing(storage.connect(accounts.workspace(OWNER))) as db, db:
                        if run==1:
                            db.execute("CREATE TABLE fixture_drafts(text TEXT)")
                            db.execute("INSERT INTO fixture_drafts VALUES(?)",("saved fixture",))
                        self.assertEqual(tuple(db.execute("SELECT text FROM fixture_drafts").fetchone()),("saved fixture",))
