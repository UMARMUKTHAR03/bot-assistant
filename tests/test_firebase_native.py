import tempfile
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from backend.accounts import Accounts, digest
from backend.firebase_native import NativeFirebaseExchange, FirebaseExchangeDenied

OWNER = "a"*32
SECOND = "b"*32
PROJECT = "oxygen-auth-staging"
EMAIL = "dry@example.com"

class Tests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.accounts = Accounts(Path(self.t.name), lambda path: path)
        self.now = 1000
        self.claim = dict(aud=PROJECT, iss=f"https://securetoken.google.com/{PROJECT}",
                          sub="sample", uid="sample", email=EMAIL, email_verified=True,
                          auth_time=990, exp=5000, firebase={"sign_in_provider":"password"})
        self.kw = dict(db=self.accounts.db, project=PROJECT, verifier=lambda _: dict(self.claim),
                       email=EMAIL, firebase_uid="sample", owner=OWNER, clock=lambda:self.now)
        self.x = NativeFirebaseExchange(**self.kw)
        self.x.initialize(self.accounts.db)
        with sqlite3.connect(self.accounts.db) as db:
            db.executemany("INSERT INTO accounts VALUES(?,?,?,?,?,?)",
                           [(OWNER, EMAIL, "Fixture", b"salt", b"hash", 1),
                            (SECOND, "second@example.com", "Other", b"salt", b"hash", 1)])
    def test_no_mapping_before_explicit_link(self):
        with self.assertRaises(FirebaseExchangeDenied):
            self.x.exchange(id_token="fixture")
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM accounts").fetchone(), (2,))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sessions").fetchone(), (0,))
    def test_rotation_and_existing_workspace_after_restart(self):
        self.x.prelink()
        with sqlite3.connect(self.accounts.db) as db:
            db.execute("INSERT INTO sessions VALUES(?,?,?)",(digest("prior"),OWNER,5000))
        reopened=NativeFirebaseExchange(**self.kw)
        cookie=reopened.exchange(id_token="fixture",prior_token="prior")
        self.assertIn("Max-Age=900; HttpOnly; SameSite=Lax; Path=/; Secure",cookie)
        token=cookie.split(";",1)[0].split("=",1)[1]
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute("SELECT * FROM sessions").fetchall(), [(digest(token), OWNER, 1900)])
        self.assertEqual(self.accounts.workspace(OWNER),Path(self.t.name)/f"{OWNER}.sqlite3")
    def test_denied_claims(self):
        self.x.prelink()
        for key,value in (("aud","other"),("iss","https://elsewhere.example"),("sub","different"),
                          ("uid","different"),("email_verified",False),("email","other@example.com"),
                          ("auth_time",699),("auth_time",1001),("exp",1000),
                          ("firebase",{"sign_in_provider":"google.com"})):
            with self.subTest(key=key):
                prior=self.claim[key]; self.claim[key]=value
                with self.assertRaises(FirebaseExchangeDenied):
                    self.x.exchange(id_token="fixture")
                self.claim[key]=prior
    def test_short_expiry_conflicting_mapping_concurrency(self):
        self.x.prelink()
        self.x.prelink()
        other=NativeFirebaseExchange(**(self.kw|{"firebase_uid":"second"}))
        with self.assertRaises(FirebaseExchangeDenied):
            other.prelink()
        self.claim["exp"]=1050
        with ThreadPoolExecutor(2) as pool:
            cookies=list(pool.map(lambda _: self.x.exchange(id_token="fixture"),range(2)))
        self.assertNotEqual(*cookies)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute("SELECT owner,expires FROM sessions").fetchall(), [(OWNER,1050)]*2)

    def test_disposable_verified_profile_creates_once_with_display_name(self):
        with sqlite3.connect(self.accounts.db) as db:
            db.execute("DELETE FROM accounts WHERE id=?", (OWNER,))
        x=NativeFirebaseExchange(**(self.kw|{"owner":None,"allow_new":True,
            "profile_name":lambda uid: "Chosen profile " + uid}))
        with ThreadPoolExecutor(2) as pool:
            cookies=list(pool.map(lambda _: x.exchange(id_token="fixture"),range(2)))
        self.assertNotEqual(*cookies)
        with sqlite3.connect(self.accounts.db) as db:
            row=db.execute("SELECT id,name,salt FROM accounts WHERE email=?", (EMAIL,)).fetchone()
            self.assertEqual(row[1:], ("Chosen profile sample",b""))
            self.assertEqual(db.execute("SELECT owner FROM sessions").fetchall(),[(row[0],)]*2)

    def test_disposable_does_not_claim_existing_email(self):
        x=NativeFirebaseExchange(**(self.kw|{"owner":None,"allow_new":True}))
        with self.assertRaises(FirebaseExchangeDenied):
            x.exchange(id_token="fixture")
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute("SELECT name FROM accounts WHERE id=?", (OWNER,)).fetchone(),("Fixture",))
