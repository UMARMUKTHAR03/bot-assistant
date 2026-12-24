"""Synthetic integrations: no real provider requests or credentials."""
import unittest
import sqlite3
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from unittest.mock import Mock
from backend.hosted_oauth import HostedOAuth, DRIVE_SCOPE
from backend.accounts import workspace_context
from tests import test_accounts


class OAuthFixture(unittest.TestCase):
    setUp = test_accounts.HostedTests.setUp
    client = test_accounts.HostedTests.client
    signup = test_accounts.HostedTests.signup

    def configured(self, cohort="demo-first@example.org,demo-other@example.org"):
        self.signup(self.a, "demo-first")
        self.signup(self.b, "demo-other")
        origin = self.origin.replace("http:", "https:")
        self.accounts.origin = origin
        self.a.headers["Origin"] = origin
        self.b.headers["Origin"] = origin
        # Model an already verified, provisioned native account registry.
        # Production HTTPS browser fixture uses the real Firebase exchange;
        # this unit fixture never supplies an email through a provider request.
        from backend.firebase_native import NativeFirebaseExchange
        NativeFirebaseExchange.initialize(self.accounts.db)
        project="oxygen-test-fixture"
        with sqlite3.connect(self.accounts.db) as db:
            for name in ("demo-first","demo-other"):
                owner,=db.execute("SELECT id FROM accounts WHERE email=?",(name+"@example.org",)).fetchone()
                db.execute("UPDATE accounts SET salt=?,password_hash=? WHERE id=?",(b"",b"",owner))
                db.execute("INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)",(project,name,owner))
        self.server.oxygen_unified=SimpleNamespace(handle=lambda _:False,signup_exchange=SimpleNamespace(project=project),exchange=None)
        self.stub = Mock()
        self.stub.post.return_value.status_code = 200
        self.stub.post.return_value.json.return_value = {
            "scope": DRIVE_SCOPE, "expires_in": 300, "access_token": "synthetic-access-only", "token_type": "Bearer"}
        self.manager = self.server.hosted_oauth = HostedOAuth(origin, drive={
            "client_id": "fixture", "client_secret": "fixture-only", "picker_key": "public-fixture",
            "project_number": "42"}, drive_test_emails=cohort, openrouter_test_emails=cohort, client=self.stub)
        self.session = workspace_context(self.a.cookies.get("bot_session"))

    def start(self):
        result = self.a.post("/provider-auth/drive/start", json={})
        self.assertEqual(result.status_code, 200, result.text)
        destination=urlsplit(result.json()["url"])
        self.assertEqual(destination.netloc,"accounts.google.com")
        args=parse_qs(destination.query)
        self.assertEqual(args["scope"], [DRIVE_SCOPE])
        self.assertEqual(args["access_type"], ["online"])
        self.assertEqual(args["code_challenge_method"], ["S256"])
        return args["state"][0]

    def callback(self, client, state):
        return client.get("/provider-auth/drive/callback",params={"state":state,"code":"synthetic-code"},follow_redirects=False)

    def test_default_off_and_no_raw_keys(self):
        self.signup(self.a,"demo")
        self.assertEqual(self.a.get("/provider-auth/status").status_code,404)
        self.assertEqual(self.a.post("/api/provider",json={"action":"discover","key":"fixture-only"}).status_code,403)
        self.assertIsNone(HostedOAuth.from_env({}))
        self.assertIsNone(HostedOAuth.from_env({"OXYGEN_UNIFIED_ENTRY":"pilot","OXYGEN_DRIVE_OAUTH":"1"}))
        env={"OXYGEN_UNIFIED_ENTRY":"pilot","BOT_ORIGIN":"https://oxygen.example",
             "OXYGEN_DRIVE_OAUTH":"1","OXYGEN_OPENROUTER_OAUTH":"1",
             "OXYGEN_DRIVE_CLIENT_ID":"fixture","OXYGEN_DRIVE_CLIENT_SECRET":"fixture",
             "OXYGEN_DRIVE_PICKER_KEY":"fixture","OXYGEN_DRIVE_PROJECT_NUMBER":"42"}
        self.assertIsNone(HostedOAuth.from_env(env)) # complete config still OFF without allowlist
        env["OXYGEN_DRIVE_TEST_EMAILS"]="*@example.org"
        self.assertIsNone(HostedOAuth.from_env(env))
        env["OXYGEN_DRIVE_TEST_EMAILS"]=" Tester@Example.org "
        manager=HostedOAuth.from_env(env)
        self.assertTrue(manager.authorized("drive","tester@example.org"))
        self.assertFalse(manager.authorized("drive","other@example.org"))
        self.assertFalse(manager.enabled("openrouter"))
        env["OXYGEN_DRIVE_TEST_EMAILS"]="tester@example.org,invalid"
        self.assertIsNone(HostedOAuth.from_env(env))

    def test_allowlist_native_owner_and_revoked_authorization(self):
        self.configured("demo-first@example.org")
        self.manager.openrouter=True
        self.assertEqual(self.a.get("/provider-auth/status").json(),{"drive":True,"openrouter":True})
        self.assertIn('"driveOAuth": true',self.a.get("/account.js").text)
        self.assertIn('"driveOAuth": false',self.b.get("/account.js").text)
        self.assertIn('"openRouterOAuth": false',self.b.get("/account.js").text)
        self.assertEqual(self.b.get("/provider-auth/status").status_code,404)
        spoof={"X-Oxygen-Verified-Email":"demo-first@example.org"}
        for provider in ("drive","openrouter"):
            self.assertEqual(self.b.post(f"/provider-auth/{provider}/start",json={},headers=spoof).status_code,404)
            self.assertEqual(self.b.get(f"/provider-auth/{provider}/callback?state=bogus&code=bogus",headers=spoof).status_code,404)
        self.assertEqual(self.b.get("/provider-auth/drive/picker",headers=spoof).status_code,404)
        self.assertEqual(self.b.post("/provider-auth/drive/token",json={},headers=spoof).status_code,404)
        self.stub.post.assert_not_called()
        state=self.start()
        self.assertEqual(self.callback(self.a,state).headers["location"],"/provider-auth/drive/picker")
        # Previously authorized connection loses all data/use permissions if the
        # test cohort is removed, but its own disconnect can still clean up.
        self.manager.test_emails["drive"]=frozenset()
        self.assertEqual(self.a.get("/provider-auth/status").json(),{"drive":False,"openrouter":True})
        self.assertEqual(self.a.get("/provider-auth/drive/picker").status_code,404)
        self.assertEqual(self.a.post("/provider-auth/drive/token",json={},headers={"X-Oxygen-Workspace-Context":self.session}).status_code,404)
        self.assertEqual(self.a.post("/provider-auth/drive/disconnect",json={}).status_code,200)
        self.stub.post.return_value.json.return_value={"key":"synthetic-router-key"}
        start=self.a.post("/provider-auth/openrouter/start",json={}).json()["url"]
        state=parse_qs(urlsplit(start).query)["state"][0]
        result=self.a.get("/provider-auth/openrouter/callback",params={"state":state,"code":"synthetic-router-code"})
        self.assertEqual(result.headers["location"],"/provider-auth/openrouter/connected")
        status=self.a.get("/api/status").json()
        revision=status["personal"]["revision"]
        self.manager.test_emails["openrouter"]=frozenset()
        self.assertEqual(self.a.get("/provider-auth/status").status_code,404)
        self.assertNotIn("personal",self.a.get("/api/status").json())
        self.assertEqual(self.a.post("/api/chat",json={"threadId":"__temp__","message":"Hello"},
            headers={"X-Oxygen-Workspace-Context":self.session,"X-Oxygen-Provider":revision}).status_code,409)
        self.assertEqual(self.a.post("/provider-auth/openrouter/disconnect",json={}).status_code,200)

    def test_email_alone_and_wrong_registry_do_not_grant_access(self):
        self.configured("demo-first@example.org")
        with sqlite3.connect(self.accounts.db) as db:
            db.execute("UPDATE accounts SET salt=? WHERE email=?",(b"legacy","demo-first@example.org"))
        self.assertEqual(self.a.get("/provider-auth/status").status_code,404)
        self.assertEqual(self.a.post("/provider-auth/drive/start",json={}).status_code,404)
        with sqlite3.connect(self.accounts.db) as db:
            db.execute("UPDATE accounts SET salt=? WHERE email=?",(b"","demo-first@example.org"))
            db.execute("UPDATE oxygen_firebase_native_identity SET project=? WHERE uid=?",("foreign-project","demo-first"))
        self.assertEqual(self.a.get("/provider-auth/status").status_code,404)
        self.assertEqual(self.a.post("/provider-auth/drive/start",json={}).status_code,404)
        self.stub.post.assert_not_called()

    def test_scope_state_owner_replay_token_context_and_revoke(self):
        self.configured()
        state=self.start()
        self.assertEqual(self.callback(self.b,state).status_code,303)
        self.assertEqual(self.callback(self.a,"wrong-state").status_code,303)
        self.stub.post.assert_not_called()
        self.assertEqual(self.callback(self.a,state).headers["location"],"/provider-auth/drive/picker")
        self.assertEqual(self.stub.post.call_count,1)
        self.assertEqual(self.callback(self.a,state).status_code,303)
        self.assertEqual(self.stub.post.call_count,1)
        self.assertEqual(self.a.post("/provider-auth/drive/token",json={}).status_code,400)
        self.assertEqual(self.b.post("/provider-auth/drive/token",json={},headers={"X-Oxygen-Workspace-Context":self.session}).status_code,401)
        result=self.a.post("/provider-auth/drive/token",json={},headers={"X-Oxygen-Workspace-Context":self.session})
        self.assertEqual(result.json()["accessToken"],"synthetic-access-only")
        page=self.a.get("/provider-auth/drive/picker")
        self.assertEqual(page.status_code,200)
        self.assertIn("frame-ancestors 'none'",page.headers["Content-Security-Policy"])
        self.assertEqual(page.headers["Referrer-Policy"],"strict-origin")
        self.assertNotIn("synthetic-access-only",page.text)
        import base64
        upload = self.a.post("/api/workspace",json={"action":"upload","name":"fixture.txt","folder":"","data":base64.b64encode(b"selected harmless document").decode()},headers={"X-Oxygen-Workspace-Context":self.session})
        self.assertEqual(upload.status_code,200)
        fid=upload.json()["id"]
        self.assertEqual(self.a.get("/api/files/"+fid).status_code,200)
        self.assertEqual(self.b.get("/api/files/"+fid).status_code,404)
        self.assertEqual(self.a.post("/provider-auth/drive/disconnect",json={}).json(),{"disconnected":True})
        self.assertEqual(self.stub.post.call_count,1) # no project-wide Google revocation
        self.assertEqual(self.a.post("/provider-auth/drive/token",json={},headers={"X-Oxygen-Workspace-Context":self.session}).status_code,400)

    def test_overbroad_scope_and_denied_callback(self):
        self.configured()
        state=self.start()
        self.stub.post.return_value.json.return_value["scope"] += " https://www.googleapis.com/auth/drive"
        self.assertEqual(self.callback(self.a,state).headers["location"],"/provider-auth/drive/failed")
        self.assertEqual(self.a.post("/provider-auth/drive/token",json={},headers={"X-Oxygen-Workspace-Context":self.session}).status_code,400)
        self.assertNotIn("synthetic-access-only",(self.root/"accounts.sqlite3").read_bytes().decode("latin1"))

    def test_drive_new_start_denial_and_stale_completion(self):
        import threading
        self.configured()
        old=self.start()
        self.assertEqual(self.callback(self.a,old).headers["location"],"/provider-auth/drive/picker")
        headers={"X-Oxygen-Workspace-Context":self.session}
        self.assertEqual(self.a.post("/provider-auth/drive/token",json={},headers=headers).status_code,200)
        state=self.start()
        self.assertEqual(self.a.post("/provider-auth/drive/token",json={},headers=headers).status_code,400)
        denied=self.a.get("/provider-auth/drive/callback",params={"state":state,"error":"access_denied"},follow_redirects=False)
        self.assertEqual(denied.headers["location"],"/provider-auth/drive/failed")
        self.assertIn("Connection not completed",self.a.get(denied.headers["location"]).text)
        self.assertEqual(self.callback(self.a,state).headers["location"],"/provider-auth/drive/failed")
        self.assertEqual(self.a.get("/provider-auth/drive/picker",follow_redirects=False).headers["location"],"/provider-auth/drive/failed")
        self.assertEqual(self.stub.post.call_count,1)
        # Simulate an exchange already in flight while a new connection or
        # local disconnect supersedes it. No token can be resurrected.
        from backend.accounts import digest
        session=digest(self.a.cookies.get("bot_session"))
        with sqlite3.connect(self.accounts.db) as db:
            owner,=db.execute("SELECT id FROM accounts WHERE email=?",("demo-first@example.org",)).fetchone()
        for action in ("restart","disconnect","logout"):
            entered,release=threading.Event(),threading.Event()
            response=self.stub.post.return_value
            def delayed(*a,**kw):
                entered.set();self.assertTrue(release.wait(5));return response
            self.stub.post.side_effect=delayed
            state=self.manager.start("drive",session,owner,"demo-first@example.org")
            state=parse_qs(urlsplit(state).query)["state"][0]
            failures=[]
            def complete():
                try: self.manager.finish("drive",session,owner,state,"fixture-code","demo-first@example.org")
                except ValueError: failures.append(True)
            worker=threading.Thread(target=complete)
            worker.start();self.assertTrue(entered.wait(5))
            if action=="restart": self.manager.start("drive",session,owner,"demo-first@example.org")
            elif action=="disconnect": self.manager.disconnect("drive",session,owner)
            else: self.manager.store.revoke(session)
            release.set();worker.join(5);self.assertFalse(worker.is_alive())
            self.assertEqual(failures,[True])
            self.assertIsNone(self.manager.store.get((session,"drive","credential"),owner))
    def test_logout_clears_connection(self):
        self.configured()
        self.callback(self.a,self.start())
        self.a.post("/auth/logout",json={}).raise_for_status()
        self.assertFalse(self.manager.store.rows)

    def test_openrouter_callback_missing_cookie_recovery_remains_session_bound(self):
        import base64
        import hashlib
        import html
        import re
        import secrets
        import time
        from backend.accounts import digest
        self.configured()
        self.manager.openrouter=True
        self.stub.post.return_value.json.return_value={"key":"synthetic-router-key"}
        start=self.a.post("/provider-auth/openrouter/start",json={})
        authorization=urlsplit(start.json()["url"])
        challenge_args=parse_qs(authorization.query)
        state=challenge_args["state"][0]
        cb="/provider-auth/openrouter/callback"
        self.assertEqual(authorization.hostname,"openrouter.ai")
        self.assertEqual(authorization.path,"/auth")
        self.assertEqual(challenge_args["callback_url"],[self.accounts.origin+cb])
        no_cookie=self.client()
        no_cookie.headers["Origin"]=self.accounts.origin
        params={"state":state,"code":"synthetic-router-code","next":"https://evil.test"}
        response=no_cookie.get(cb,params=params)
        self.assertEqual(response.status_code,401)
        self.assertEqual(response.headers["cache-control"],"no-store")
        self.assertEqual(response.headers["referrer-policy"],"no-referrer")
        self.assertIn("default-src 'none'",response.headers["content-security-policy"])
        self.assertIn("Retry in this browser",response.text)
        self.assertNotIn("evil.test",response.text)
        retry=html.unescape(re.search(r'href="([^"]+)">Retry in this browser',response.text).group(1))
        self.assertTrue(retry.startswith(cb+"?"))
        self.stub.post.assert_not_called()
        # Another anonymous attempt has no recovery loop and no code echo.
        repeat=no_cookie.get(retry)
        self.assertEqual(repeat.status_code,401)
        self.assertNotIn("Retry in this browser",repeat.text)
        self.assertNotIn("synthetic-router-code",repeat.text)
        # A different logged-in owner cannot consume original pending PKCE.
        self.assertEqual(self.b.get(retry).headers["location"],"/provider-auth/openrouter/failed")
        # A new independent session for even the same native owner cannot
        # inherit this pending attempt; fixture creates no provider login.
        fresh_token=secrets.token_urlsafe(32)
        with sqlite3.connect(self.accounts.db) as db:
            owner,=db.execute("SELECT id FROM accounts WHERE email=?",("demo-first@example.org",)).fetchone()
            db.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(fresh_token),owner,time.time()+300))
        new_login=self.client()
        new_login.headers.update({"Origin":self.accounts.origin,"Cookie":"bot_session="+fresh_token})
        self.assertEqual(new_login.get(retry).headers["location"],"/provider-auth/openrouter/failed")
        self.stub.post.assert_not_called()
        # If the browser restores its original cookie on the user-initiated
        # same-origin retry, existing session/state guards permit one exchange.
        self.assertEqual(self.a.get(retry).headers["location"],"/provider-auth/openrouter/connected")
        self.assertEqual(self.stub.post.call_count,1)
        exchange=self.stub.post.call_args
        self.assertEqual(exchange.args,("https://openrouter.ai/api/v1/auth/keys",))
        self.assertFalse(exchange.kwargs["follow_redirects"])
        payload=exchange.kwargs["json"]
        self.assertEqual(set(payload),{"code","code_verifier","code_challenge_method"})
        self.assertEqual(payload["code"],"synthetic-router-code")
        self.assertEqual(payload["code_challenge_method"],"S256")
        expected=base64.urlsafe_b64encode(hashlib.sha256(payload["code_verifier"].encode()).digest()).decode().rstrip("=")
        self.assertEqual(challenge_args["code_challenge"],[expected])
        self.assertEqual(self.a.get(retry).headers["location"],"/provider-auth/openrouter/failed")
        self.assertEqual(self.stub.post.call_count,1)

    def test_openrouter_session_free_route_and_raw_key_rejection(self):
        from unittest.mock import patch, MagicMock
        from backend.providers import OPENROUTER_FREE
        self.configured()
        self.manager.openrouter = True
        # Real saved project chat includes prior private message/attachment and
        # account-level memory/instructions. Seed before connecting the provider.
        project=self.a.post("/api/conversations",json={"action":"project-create","name":"Private project"}).json()["projects"][0]["id"]
        self.a.post("/api/conversations",json={"action":"project-instructions","id":project,"instructions":"PRIVATE_PROJECT_MARKER","expectedInstructions":""}).raise_for_status()
        with sqlite3.connect(self.accounts.db) as db:
            owner,=db.execute("SELECT id FROM accounts WHERE email=?",("demo-first@example.org",)).fetchone()
        workspace=self.accounts.workspace(owner)
        resolved={}
        workspace.turn("PRIVATE_HISTORY_MARKER",attachments=[{"name":"private.txt","content":"PRIVATE_ATTACHMENT_MARKER"}],
            thread_id="__draft__",draft_project="Private project",draft_project_id=project,resolved_thread=resolved)
        saved_chat=resolved["id"]
        workspace.state.change_memory({"action":"save","note":"PRIVATE_MEMORY_MARKER"})
        with sqlite3.connect(workspace.database) as db:
            db.execute("UPDATE assistant_profile SET instructions=? WHERE id=1",("PRIVATE_INSTRUCTIONS_MARKER",))
        self.stub.post.return_value.json.return_value = {"key": "synthetic-router-key"}
        start=self.a.post("/provider-auth/openrouter/start",json={})
        self.assertEqual(start.status_code,200)
        url=urlsplit(start.json()["url"]); q=parse_qs(url.query)
        self.assertEqual(url.netloc,"openrouter.ai")
        self.assertEqual(q["expiration"],["1-hour"])
        self.assertEqual(q["code_challenge_method"],["S256"])
        cb="/provider-auth/openrouter/callback"
        params={"state":q["state"][0],"code":"synthetic-router-code"}
        self.assertEqual(self.b.get(cb,params=params).headers["location"],"/provider-auth/openrouter/failed")
        self.stub.post.assert_not_called()
        self.assertEqual(self.a.get(cb,params=params).headers["location"],"/provider-auth/openrouter/connected")
        self.assertEqual(self.a.get(cb,params=params).headers["location"],"/provider-auth/openrouter/failed")
        self.assertEqual(self.stub.post.call_count,1)
        status=self.a.get("/api/status").json()
        self.assertEqual(status["personal"]["model"],OPENROUTER_FREE)
        self.assertNotIn("synthetic-router-key",str(status))
        self.assertNotIn("personal", self.b.get("/api/status").json())
        self.assertEqual(self.a.post("/api/provider",json={"action":"discover","key":"raw-key-fixture"}).status_code,403)
        headers={"X-Oxygen-Workspace-Context":self.session,"X-Oxygen-Provider":status["personal"]["revision"]}
        chat={"threadId":"__temp__","message":"Hello","openRouterCurrentTurn":True,
              "temporaryContext":[{"role":"user","content":"PRIVATE_TEMP_HISTORY"}],"personalized":True}
        self.assertEqual(self.a.post("/api/chat",json=chat).status_code,409)
        self.assertEqual(self.a.post("/api/chat",json={"threadId":"__temp__","message":"Hello"},headers=headers).status_code,400)
        stream=MagicMock()
        response=stream.return_value.__enter__.return_value
        response.status_code=200
        response.iter_lines.return_value=[
            'data: {"choices":[{"delta":{"content":"Free fixture reply"},"finish_reason":null}]}',
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}',
            'data: [DONE]']
        with patch("backend.providers.httpx.stream",stream), \
             patch.object(workspace.browser,"evidence",side_effect=AssertionError("Private evidence read")), \
             patch.object(workspace.state,"relevant_memories",side_effect=AssertionError("Private memory read")), \
             patch("backend.providers.prepare_prompt",side_effect=AssertionError("History prompt constructed")), \
             patch("backend.providers.vision_inputs",side_effect=AssertionError("Private attachment read")):
            for request in (chat,{"threadId":saved_chat,"message":"Current typed question","openRouterCurrentTurn":True}):
                result=self.a.post("/api/chat",json=request,headers=headers)
                self.assertEqual(result.status_code,200,result.text)
                self.assertIn("Free fixture reply",result.text)
                url=stream.call_args.args[1]; body=stream.call_args.kwargs["json"]
                self.assertEqual(url,"https://openrouter.ai/api/v1/chat/completions")
                self.assertEqual(body["model"],OPENROUTER_FREE)
                self.assertEqual(body["messages"],[{"role":"user","content":request["message"]}])
                self.assertNotIn("PRIVATE_",str(body))
                self.assertEqual(body["provider"]["max_price"],{"prompt":0,"completion":0,"request":0})
                self.assertFalse(body["provider"]["allow_fallbacks"])
                self.assertNotIn("models",body); self.assertNotIn("tools",body)
            count=stream.call_count
            for bad in ({"attachments":[{"name":"secret.txt","content":"private"}]},
                        {"reuseAttachmentsFrom":1},{"editMessageId":1},{"planOnly":True},{"studyMode":True},
                        {"voice":{"session":"fixture","turn":"fixture"}},{"frame":"fake"}):
                self.assertEqual(self.a.post("/api/chat",json={**chat,**bad},headers=headers).status_code,400)
            self.assertEqual(self.a.post("/api/skydive",headers=headers,json={}).status_code,400)
            self.assertEqual(stream.call_count,count)
        self.b.post("/provider-auth/openrouter/disconnect",json={}).raise_for_status()
        self.assertEqual(self.a.get("/api/status").json()["personal"]["model"],OPENROUTER_FREE)
        self.a.post("/provider-auth/openrouter/disconnect",json={}).raise_for_status()
        self.assertNotIn("personal",self.a.get("/api/status").json())
        self.assertEqual(self.a.post("/api/chat",json=chat,headers=headers).status_code,409)
        self.assertNotIn(b"synthetic-router-key",(self.root/"accounts.sqlite3").read_bytes())

    def test_openrouter_late_exchange_cannot_install_key_after_cancel(self):
        import threading
        self.configured()
        self.manager.openrouter=True
        self.stub.post.return_value.json.return_value={"key":"synthetic-router-key"}
        from backend.accounts import digest
        session=digest(self.a.cookies.get("bot_session"))
        with sqlite3.connect(self.accounts.db) as db:
            owner,=db.execute("SELECT id FROM accounts WHERE email=?",("demo-first@example.org",)).fetchone()
        for action in ("restart","disconnect","logout"):
            entered,release=threading.Event(),threading.Event()
            response=self.stub.post.return_value
            def delayed(*a,**kw):
                entered.set();self.assertTrue(release.wait(5));return response
            self.stub.post.side_effect=delayed
            state=parse_qs(urlsplit(self.manager.start("openrouter",session,owner,"demo-first@example.org")).query)["state"][0]
            failures=[]
            def complete():
                try:
                    self.manager.finish("openrouter",session,owner,state,"fixture-code","demo-first@example.org",
                        install=lambda key:self.accounts.providers.connect_authorized_openrouter(session,owner,key))
                except ValueError:failures.append(True)
            worker=threading.Thread(target=complete)
            worker.start();self.assertTrue(entered.wait(5))
            if action=="restart": self.manager.start("openrouter",session,owner,"demo-first@example.org")
            elif action=="disconnect": self.manager.disconnect("openrouter",session,owner)
            else: self.manager.store.revoke(session)
            release.set();worker.join(5);self.assertFalse(worker.is_alive())
            self.assertEqual(failures,[True])
            self.assertIsNone(self.accounts.providers.get(session))
    def test_openrouter_refuses_nonfree_model_tools_and_image(self):
        from backend.providers import Connection, payload, ModelError
        prompt=[{"role":"system","content":"fixture"},{"role":"user","content":"hi"}]
        free=Connection("openrouter","fixture",("openrouter/free",),model="openrouter/free")
        with self.assertRaises(ModelError):payload(free,prompt,[],False,100)
        _,body=payload(free,[{"role":"user","content":"Current text only"}],[],False,100)
        self.assertEqual(body["messages"],[{"role":"user","content":"Current text only"}])
        for conn, pictures, search in [
            (Connection("openrouter","fixture",("paid",),model="paid"),[],False),
            (Connection("openrouter","fixture",("openrouter/free",),model="openrouter/free"),["fixture"],False),
            (Connection("openrouter","fixture",("openrouter/free",),model="openrouter/free"),[],True)
        ]:
            with self.assertRaises(ModelError):payload(conn,prompt,pictures,search,100)
