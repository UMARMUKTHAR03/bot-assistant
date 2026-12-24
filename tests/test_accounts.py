import secrets
import sqlite3
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path
import httpx
from backend.accounts import Accounts, digest, workspace_context
from app import Chat, Handler, ThreadingHTTPServer
from backend.model import MockAdapter
from backend.transcribe import TranscriptionJobs, TestTranscriptionAdapter


class HostedTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(self.root, lambda path: Chat(path, MockAdapter()))
        self.server = server
        self.accounts = server.accounts
        self.origin = f"http://127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.password = secrets.token_urlsafe()
        self.a = self.client()
        self.b = self.client()

    def client(self):
        c = httpx.Client(base_url=self.origin, headers={"Origin":self.origin}, trust_env=False, timeout=30.0)
        self.addCleanup(c.close)
        return c

    def signup(self, client, name):
        fields = dict(name=name, email=name+"@example.org", password=self.password)
        response = client.post("/auth/register", json=fields)
        self.assertEqual(response.status_code, 200)
        self.assertIn("HttpOnly",response.headers["set-cookie"])
        return fields

    def test_head_matches_public_pages_without_returning_a_body(self):
        for route in ("/", "/api/health"):
            with self.subTest(route=route):
                head = self.a.head(route)
                self.assertEqual(head.status_code, 200)
                self.assertEqual(head.content, b"")
                self.assertEqual(int(head.headers["Content-Length"]), len(self.a.get(route).content))
        self.assertEqual(self.a.head("/api/history").status_code, 405)

    def test_microphone_status_requires_login(self):
        self.assertEqual(self.a.get("/api/mic").status_code, 401)
        self.signup(self.a, "Alex")
        status = self.a.get("/api/mic").json()
        self.assertTrue(status["ready"])
        self.assertGreater(status["maxSeconds"], status["previewSeconds"])

    def test_login_logout_and_csrf(self):
        self.assertEqual(self.a.get("/api/history").status_code,401)
        self.assertEqual(self.a.post("/auth/login",json={},headers={"Origin":"https://other.example"}).status_code,403)
        self.assertEqual(self.a.post("/auth/register",json={"password":"weak"}).status_code,400)
        fields = self.signup(self.a, "Alex")
        old = self.a.cookies.get("bot_session")
        self.assertNotIn(old.encode(), (self.root / "accounts.sqlite3").read_bytes())
        self.assertNotIn(self.password.encode(), (self.root / "accounts.sqlite3").read_bytes())
        self.a.post("/auth/logout",json={}).raise_for_status()
        self.assertEqual(self.b.get("/api/settings",headers={"Cookie":"bot_session="+old}).status_code,401)
        self.assertEqual(self.a.post("/auth/login",json={**fields,"password":"wrong-password"}).status_code,401)
        self.a.post("/auth/login", json=fields).raise_for_status()
        self.assertIn("Alex",self.a.get("/account.js").text)

    def test_account_password_management_and_storage_mode(self):
        self.signup(self.a, "Management")
        account = self.a.get("/account.js")
        self.assertIn('"passwordManagement": "local"', account.text)
        self.assertIn('"referenceCatalog": false', account.text)
        self.assertNotIn(self.password, account.text)
        self.assertEqual(self.a.get("/api/storage").json()["storageMode"], "server-file")
        from unittest.mock import patch
        with patch.dict("os.environ", {"BOT_EPHEMERAL":"1"}):
            self.assertEqual(self.a.get("/api/storage").json()["storageMode"], "ephemeral")
        with sqlite3.connect(self.root / "accounts.sqlite3") as db:
            db.execute("UPDATE accounts SET salt=? WHERE email=?", (b"", "management@example.org"))
        self.assertIn('"passwordManagement": "sign-in-provider"', self.a.get("/account.js").text)
        response = self.a.post("/auth/password", json={"current":self.password,"new":secrets.token_urlsafe()})
        self.assertEqual(response.status_code,403)

    def test_workspace_context_expiration_and_account_switch(self):
        self.signup(self.a, "OldContext")
        old_token = self.a.cookies.get("bot_session")
        old_tag = workspace_context(old_token)
        self.assertNotEqual(old_tag, digest(old_token))
        self.assertIn(old_tag, self.a.get("/account.js").text)
        self.assertNotIn(old_token, self.a.get("/account.js").text)
        context = {"X-Oxygen-Workspace-Context": old_tag}
        self.assertEqual(self.a.get("/api/session", headers=context).status_code, 200)
        with sqlite3.connect(self.root / "accounts.sqlite3") as db:
            db.execute("UPDATE sessions SET expires=0 WHERE digest=?", (digest(old_token),))
        for path in ("/api/tasks", "/api/settings", "/api/session"):
            response = self.a.get(path, headers=context)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["X-Oxygen-Sign-In"], "/")
        self.assertEqual(self.a.post("/api/workspace", json={"action": "list"}, headers=context).status_code, 401)
        self.signup(self.b, "NewContext")
        # A stale document must not read or mutate a replacement cookie's owner,
        # including logging that newer account out.
        for path in ("/api/session", "/api/conversations", "/api/settings"):
            self.assertEqual(self.b.get(path, headers=context).status_code,401)
        self.assertEqual(self.b.post("/api/workspace",json={"action":"create","name":"stale.txt","text":"stale"},headers=context).status_code,401)
        self.assertEqual(self.b.post("/auth/logout",json={},headers=context).status_code,401)
        new_tag = workspace_context(self.b.cookies.get("bot_session"))
        new_context = {"X-Oxygen-Workspace-Context": new_tag}
        self.assertEqual(self.b.get("/api/session",headers=new_context).status_code,200)
        self.assertEqual(self.b.post("/api/workspace",json={"action":"list"},headers=new_context).json()["files"],[])
        # This correlation tag alone is not an authentication credential.
        self.a.cookies.clear()
        self.assertEqual(self.a.get("/api/session",headers=new_context).status_code,401)

    def test_isolation_and_temp(self):
        self.signup(self.a,"Alex")
        self.signup(self.b,"Casey")
        self.a.post("/api/conversations",json={"action":"create","title":"Private project"}).raise_for_status()
        self.assertNotIn("Private project",self.b.get("/api/conversations").text)
        result = self.a.post("/api/chat",json={"threadId":"__temp__","message":"Two","temporaryContext":[{"role":"user","content":"One"}]})
        self.assertEqual(len(result.json()["messages"]),2)
        self.assertTrue(result.json()["temporary"])
        self.assertEqual(self.a.get("/api/history?thread=__temp__").json()["messages"],[])
        self.assertEqual(self.a.post("/api/settings",json={"openai_base_url":"http://localhost"}).status_code,400)
        self.a.post("/api/workspace",json={"action":"create","name":"private.txt","text":"private"}).raise_for_status()
        fid=self.a.post("/api/workspace",json={"action":"list"}).json()["files"][0]["id"]
        self.assertEqual(self.b.get("/api/files/"+fid).status_code,404)

    def test_attachment_download_isolation(self):
        self.signup(self.a, "Files")
        self.signup(self.b, "Visitor")
        headers={"X-File-Name":"hello.txt"}
        r=self.a.post("/api/attachments",content=b"hello",headers=headers)
        link="/api/blobs/"+r.json()["blobId"]
        self.assertEqual(self.a.get(link).content,b"hello")
        self.assertEqual(self.b.get(link).status_code,404)
        headers["X-Temporary"]="1"
        self.assertNotIn("blobId", self.a.post("/api/attachments",content=b"temp",headers=headers).json())

    def test_password_rotation(self):
        fields=self.signup(self.a,"Morgan")
        self.b.post("/auth/login",json=fields).raise_for_status()
        change={"current":self.password,"new":secrets.token_urlsafe()}
        self.assertEqual(self.b.post("/auth/password",json={**change,"current":"wrong-password"}).status_code,403)
        self.a.post("/auth/password",json=change).raise_for_status()
        self.assertEqual(self.b.get("/api/history").status_code,401)
        self.assertEqual(self.b.post("/auth/login",json=fields).status_code,401)
        self.b.post("/auth/login",json={**fields,"password":change["new"]}).raise_for_status()

    def test_local_secret_storage(self):
        path = self.root / "local.sqlite3"
        state = Chat(path,MockAdapter()).state
        state.update_config({"openai_api_key":self.password})
        self.assertEqual(state.get_config()["openai_api_key"],self.password)
        self.assertNotIn(self.password.encode(),path.read_bytes())
        self.assertNotIn("openai_api_key",state.public_config())
