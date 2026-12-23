"""A reset without verifiable continuity never authorizes a Google-bound workspace.
All identities, sessions, resets and registry files in these tests are synthetic.
"""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace as Record
import unittest
from unittest.mock import patch

from backend.firebase_native import FirebaseExchangeDenied
from backend.signup_provisioning import SignupProvisioning


class PasswordRecoveryBoundary(unittest.TestCase):
    project, uid = "oxygen-fixture", "fixture-uid"
    email, subject = "person@example.org", "immutable-google"
    profile = {"name":"Example", "birthday":"2000-01-10", "acknowledged":True}
    now = 1_800_000_000

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "registry.sqlite3"
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""CREATE TABLE accounts(id TEXT PRIMARY KEY,email TEXT UNIQUE,name TEXT,salt BLOB,password_hash BLOB,created INTEGER);
                CREATE TABLE sessions(digest TEXT PRIMARY KEY,owner TEXT REFERENCES accounts(id),expires INTEGER);""")
        self.pwd = Record(provider_id="password",uid=self.email,email=self.email)
        self.gid = Record(provider_id="google.com",uid=self.subject,email=self.email)
        self.user = Record(uid=self.uid,email=self.email,email_verified=True,disabled=False,
                           provider_data=[self.pwd,self.gid],tokens_valid_after_timestamp=(self.now-60)*1000)
        self.pre_reset_cutoff = self.user.tokens_valid_after_timestamp
        self.svc = self.service()

    def service(self):
        return SignupProvisioning(db=self.path,project=self.project,verifier=self.verify,
          get_user=lambda uid:self.user,limit=10,minimum_age=13,google_enabled=True,
          clock=lambda:self.now)

    def verify(self, token):
        if token != "fresh-synthetic-token":
            raise FirebaseExchangeDenied()
        return self.claims

    def claims_for(self, method):
        ids={"email":[self.email]}
        if any(p.provider_id=="google.com" for p in self.user.provider_data):
            ids["google.com"]=[self.subject]
        return dict(uid=self.uid,sub=self.uid,aud=self.project,iss="https://securetoken.google.com/"+self.project,
                    email=self.email,email_verified=True,auth_time=self.now,iat=self.now,exp=self.now+300,
                    firebase=dict(sign_in_provider=method,identities=ids))

    def submit(self, service=None, profile=None):
        return (service or self.svc).exchange(id_token="fresh-synthetic-token",onboarding=profile)

    def login(self, method="password", profile=None, service=None):
        self.claims = self.claims_for(method)
        return self.submit(service,profile)

    def rows(self, table):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT * FROM "+table).fetchall()

    def linked(self):
        self.login("google.com",self.profile)
        self.login("password")
        return self.rows("oxygen_firebase_native_identity")[0][2]

    def after_external_security_event(self):
        self.user.provider_data=[self.pwd]
        self.user.tokens_valid_after_timestamp=(self.now-1)*1000

    def assert_denied_without_changes(self, *, service=None):
        tables=("accounts","sessions","oxygen_firebase_native_identity","oxygen_google_identity")
        before=[self.rows(t) for t in tables]
        with self.assertRaises(FirebaseExchangeDenied):self.login(service=service)
        self.assertEqual(before,[self.rows(t) for t in tables])

    def test_direct_password_remains_denied_after_completed_reset_when_google_link_absent(self):
        self.linked()
        self.after_external_security_event()
        self.assert_denied_without_changes()
        self.assert_denied_without_changes(service=self.service())
        self.user.provider_data=[self.pwd,self.gid]
        self.login("google.com")
        self.login("password")
        self.assertEqual(len(self.rows("oxygen_firebase_native_identity")),1)

    def test_no_runtime_marker_created_or_backfilled(self):
        self.linked()
        self.service()
        with closing(sqlite3.connect(self.path)) as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name IN (?,?)",
                ("oxygen_password_factor","oxygen_native_identity_owner")).fetchone())

    def test_prior_candidate_table_and_stale_launch_flag_cannot_grant_recovery(self):
        owner=self.linked()
        # Local experiment leftover: startup should neither trust nor delete this data.
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE oxygen_password_factor(project TEXT,uid TEXT,owner TEXT,cutoff_ms INTEGER)")
            db.execute("INSERT INTO oxygen_password_factor VALUES(?,?,?,?)",
                       (self.project,self.uid,owner,self.pre_reset_cutoff))
            db.commit()
        saved=self.rows("oxygen_password_factor")
        self.after_external_security_event()
        with patch.dict("os.environ",{"OXYGEN_PASSWORD_FACTOR_RECOVERY":"1"}):
            self.assert_denied_without_changes(service=self.service())
        self.assertEqual(self.rows("oxygen_password_factor"),saved)

    def test_unobserved_factor_removal_reenrollment_is_not_accepted_as_a_reset_receipt(self):
        self.linked()
        # An external reset and an unobserved unlink/new enrollment can present
        # the same signed-in method, UID, verified email and newer validity cutoff.
        self.after_external_security_event()
        snapshots=[]
        for history in ("reset", "removed-and-reenrolled"):
            with self.subTest(history=history):
                snapshots.append(self.claims_for("password"))
                self.assert_denied_without_changes()
        self.assertEqual(*snapshots)

    def test_mismatched_subject_or_extra_provider_stays_denied(self):
        self.linked()
        other_subject=Record(provider_id="google.com",uid="unrelated-subject",email=self.email)
        extra=Record(provider_id="other.example",uid="another-provider",email=self.email)
        for providers in ([self.pwd,other_subject], [self.pwd,self.gid,extra], [self.pwd,self.pwd]):
            with self.subTest(providers=[p.provider_id for p in providers]):
                self.user.provider_data=providers
                self.assert_denied_without_changes()

    def test_password_first_unbound_workspace_is_unaffected(self):
        self.user.provider_data=[self.pwd]
        self.login(profile=self.profile)
        first_owner=self.rows("oxygen_firebase_native_identity")[0][2]
        self.after_external_security_event()
        self.login()
        self.assertEqual([s[1] for s in self.rows("sessions")],[first_owner]*2)

    def test_local_libsql_driver_restart_does_not_create_a_reset_entitlement(self):
        try:import libsql
        except ImportError:self.skipTest("Optional pinned libsql driver not installed.")
        from backend import storage
        with patch.object(storage,"connect",lambda p:storage.Connection(libsql.connect(database=str(p)))):
            self.svc=self.service()
            self.linked()
            self.after_external_security_event()
            self.assert_denied_without_changes(service=self.service())
