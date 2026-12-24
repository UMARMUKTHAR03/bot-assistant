"""Actual authenticated browser endpoint, fixed-provider mock only."""
import unittest
from unittest.mock import patch
from tests import test_accounts as fixture
import httpx
from backend.browser_agent import visible_search_results

class BrowserSearchTests(unittest.TestCase):
    setUp=fixture.HostedTests.setUp
    client=fixture.HostedTests.client
    signup=fixture.HostedTests.signup

    def route(self, client, action, **kwargs):
        return client.post("/api/browser",json={"action":action,**kwargs})

    def test_missing_provider_and_owner_scope(self):
        self.signup(self.a,"BrowserA")
        self.signup(self.b,"BrowserB")
        self.route(self.a,"control",control="user").raise_for_status()
        with patch.dict("os.environ",{"BOT_HOSTED":"1","BOT_SEARCH_PROVIDER":"tavily","BOT_SEARCH_API_KEY":""}),patch("backend.research.httpx.post") as provider:
            self.assertEqual(self.route(self.a,"search",query="test").status_code,400)
            response=self.route(self.a,"search",query="test",manual=True)
            self.assertEqual(response.status_code,400)
            self.assertIn("no supported search provider",response.text)
            self.assertEqual(self.route(self.b,"search",query="test",manual=True).status_code,400)
            provider.assert_not_called()
        self.assertFalse(self.a.get("/api/browser").json()["active"])
        self.assertEqual(self.b.get("/api/browser").json()["control"],"dot")
        self.assertEqual(self.route(self.client(),"search",query="test").status_code,401)

    def test_keyless_wikipedia_is_labeled_and_bounded(self):
        self.signup(self.a,"WikiA")
        self.signup(self.b,"WikiB")
        wiki = {"query":{"search":[
            {"title":"YouTube","snippet":"<span>Public</span> video site"},
            {"title":"YouTube Music","snippet":"Music &amp; video"},
            {"title":"A<script>","snippet":"literal"},
            {"title":"Not included","snippet":"beyond limit"},
        ]}}
        with patch.dict("os.environ",{"BOT_HOSTED":"1","BOT_SEARCH_PROVIDER":"builtin","BOT_SEARCH_API_KEY":""}),patch("backend.research._wiki_json",return_value=wiki) as provider:
            result=self.route(self.a,"search",query="  YouTube  ").json()["search"]
            self.assertEqual(result["query"],"YouTube")
            self.assertIn("not general web search",result["source"])
            self.assertEqual(len(result["results"]),3)
            self.assertEqual(result["results"][0],{"title":"YouTube","url":"https://en.wikipedia.org/wiki/YouTube","detail":"Public video site","publisher":"Wikipedia (EN)","browserAllowed":True})
            self.assertEqual(result["results"][1]["detail"],"Music & video")
            self.assertEqual(provider.call_args.args[0],"en.wikipedia.org")
            self.assertIn("srsearch=YouTube",provider.call_args.args[1])
            self.assertIn("srlimit=3",provider.call_args.args[1])
            self.route(self.b,"search",query="தமிழ்").raise_for_status()
            self.assertEqual(provider.call_args.args[0],"ta.wikipedia.org")
            provider.return_value={"query":{"search":[]}}
            self.assertEqual(self.route(self.a,"search",query="empty").json()["search"]["results"],[])
            provider.return_value=None
            failed=self.route(self.a,"search",query="failed")
            self.assertEqual(failed.status_code,400)
            self.assertIn("Wikipedia article search is temporarily unavailable",failed.text)
            self.assertEqual(provider.call_count,4)
        self.assertFalse(self.a.get("/api/browser").json()["active"])

    def test_exact_query_safe_results_rate_and_failures(self):
        self.signup(self.a,"SearchA")
        self.signup(self.b,"SearchB")
        data={"results":[
            {"title":"<script>literal</script>","url":"https://docs.python.org/3/","content":"reference"},
            {"title":"Other","url":"https://unlisted.example/path","content":"public result"},
            {"title":"Unsafe","url":"https://user:secret@localhost/path","content":"unsafe"}]}
        with patch.dict("os.environ",{"BOT_HOSTED":"1","BOT_SEARCH_PROVIDER":"tavily","BOT_SEARCH_API_KEY":"fixture-key"}),patch("backend.research.httpx.post") as provider:
            self.assertEqual(self.route(self.a,"search",query="bad\nline").status_code,400)
            self.assertEqual(self.route(self.a,"search",query="bad\x85line").status_code,400)
            provider.assert_not_called()
            provider.return_value=httpx.Response(200,json=data)
            result=self.route(self.a,"search",query="  Exact  Keywords  ").json()
            self.assertEqual(result["search"]["query"],"Exact  Keywords")
            self.assertEqual(provider.call_args.kwargs["json"]["query"],"Exact  Keywords")
            self.assertEqual(provider.call_args.args[0],"https://api.tavily.com/search")
            self.assertEqual([x["browserAllowed"] for x in result["search"]["results"]],[True,False])
            self.assertEqual(result["search"]["results"][0]["title"],"<script>literal</script>")
            self.assertFalse(result["active"])
            provider.return_value=httpx.Response(429,json={"error":"private upstream detail"})
            response=self.route(self.a,"search",query="failure")
            self.assertEqual(response.status_code,400)
            self.assertNotIn("private upstream detail",response.text)
            provider.return_value=httpx.Response(200,json={"invalid":"shape"})
            self.assertEqual(self.route(self.a,"search",query="malformed").status_code,400)
            provider.return_value=httpx.Response(200,json={"results":[]})
            self.assertEqual(self.route(self.a,"search",query="empty").json()["search"]["results"],[])
            for _ in range(2):self.route(self.a,"search",query="again").raise_for_status()
            self.assertEqual(self.route(self.a,"search",query="limited").status_code,429)
            self.route(self.b,"search",query="different owner").raise_for_status()
        self.assertTrue(all(not x.browser.status()["active"] for x in self.accounts.workspaces.values()))

    def test_actor_rechecked_after_provider_reply(self):
        self.signup(self.a,"ChangingControl")
        self.a.get("/api/browser").raise_for_status()
        manager=next(iter(self.accounts.workspaces.values())).browser
        def reply(*args,**kwargs):
            manager.set_control("user")
            return httpx.Response(200,json={"results":[]})
        with patch.dict("os.environ",{"BOT_HOSTED":"1","BOT_SEARCH_PROVIDER":"tavily","BOT_SEARCH_API_KEY":"fixture-key"}),patch("backend.research.httpx.post",side_effect=reply):
            response=self.route(self.a,"search",query="control change")
            self.assertEqual(response.status_code,400)
            self.assertNotIn('"search":',response.text)
            self.assertFalse(manager.status()["active"])

    def test_workspace_reuses_reviewed_guest_provider_and_shared_limits(self):
        import json
        import sys
        from pathlib import Path
        from types import SimpleNamespace
        from backend.accounts import workspace_context
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"guest/public-text-backend"))
        from guest_api import GuestAPI
        from guest_search import TavilySearch
        self.signup(self.a,"SharedFreeA")
        self.signup(self.b,"SharedFreeB")
        calls=[]
        def upstream(req):
            calls.append(req)
            return httpx.Response(200,json={"results":[
                {"title":"YouTube","url":"https://www.youtube.com/","content":"Public video service"},
                {"title":"Guide","url":"https://docs.python.org/3/","content":"Public reference"},
            ]})
        guest=GuestAPI(self.origin,search=TavilySearch("fixture-reviewed-key",transport=httpx.MockTransport(upstream)),local_test=True)
        self.server.oxygen_unified=SimpleNamespace(guest_api=guest,handle=guest.handle)
        self.a.headers["X-Oxygen-Workspace-Context"]=workspace_context(self.a.cookies.get("bot_session"))
        self.b.headers["X-Oxygen-Workspace-Context"]=workspace_context(self.b.cookies.get("bot_session"))
        clock=[1000.]
        guest.state.search_quota.now=lambda:clock[0]
        with patch.dict("os.environ",{"BOT_HOSTED":"1","BOT_SEARCH_PROVIDER":"builtin"}),patch("backend.research._wiki_json") as wiki:
            no_context=workspace_context("different session")
            denied=self.a.post("/api/browser",json={"action":"search","query":"test"},headers={"X-Oxygen-Workspace-Context":no_context})
            self.assertEqual(denied.status_code,401)
            self.assertEqual(self.route(self.client(),"search",query="test").status_code,401)
            self.assertEqual(self.route(self.a,"search",query="test",history=["private"]).status_code,403)
            self.assertFalse(calls)
            # One shared global minute window, shared across anonymous and authenticated users.
            self.a.post("/v1/search",json={"query":"guest one"}).raise_for_status()
            result=self.route(self.a,"search",query="  YouTube  ").json()["search"]
            self.assertEqual(result["source"],"Tavily Web (shared free search)")
            self.assertEqual(result["results"][0]["title"],"YouTube")
            self.assertEqual(result["results"][0]["publisher"],"Tavily Web")
            self.assertFalse(result["results"][0]["browserAllowed"])
            self.assertTrue(result["results"][1]["browserAllowed"])
            self.b.post("/v1/search",json={"query":"guest three"}).raise_for_status()
            self.assertEqual(self.route(self.b,"search",query="limit").status_code,429)
            self.assertEqual(len(calls),3)
            # The same actual connection peer's hourly cap applies after minute expiry.
            clock[0]+=61
            self.route(self.b,"search",query="fourth").raise_for_status()
            self.assertEqual(self.route(self.b,"search",query="hour cap").status_code,429)
            self.assertEqual(len(calls),4)
            quota=guest.state.search_quota
            self.assertEqual(len({key for _,key in quota.events}),1)
            clock[0]+=3601
            quota.active.acquire()
            try:
                self.assertEqual(self.route(self.b,"search",query="parallel limit").status_code,429)
                self.assertEqual(len(calls),4)
            finally:
                quota.active.release()
            self.route(self.b,"search",query="released").raise_for_status()
            self.assertEqual(len(calls),5)
            # Simulate 16 mixed-peer requests in the rolling day, but no
            # recent global minute or same-peer hour usage.
            quota.events.clear()
            quota.events.extend((clock[0]-7200-(15-i)*3600, f"peer-{i}") for i in range(16))
            self.assertEqual(self.route(self.b,"search",query="global day cap").status_code,429)
            self.assertEqual(len(calls),5)
            self.assertEqual(json.loads(calls[1].content),{"query":"YouTube","search_depth":"basic","auto_parameters":False,
                 "include_answer":False,"include_raw_content":False,"include_images":False,"max_results":5})
            self.assertNotIn("Cookie",calls[1].headers)
            wiki.assert_not_called()

    def test_shared_free_provider_failure_no_fallback_and_explicit_provider_precedence(self):
        import sys
        from pathlib import Path
        from types import SimpleNamespace
        from backend.accounts import workspace_context
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"guest/public-text-backend"))
        from guest_api import GuestAPI
        from guest_search import TavilySearch
        self.signup(self.a,"SharedFailure")
        calls=[]
        def upstream(req):
            calls.append(req)
            if len(calls)>1:
                raise RuntimeError("unexpected fixture secret")
            return httpx.Response(429,text="private fixture provider detail",headers={"Retry-After":"30"})
        guest=GuestAPI(self.origin,search=TavilySearch("fixture-reviewed-key",transport=httpx.MockTransport(upstream)),local_test=True)
        self.server.oxygen_unified=SimpleNamespace(guest_api=guest,handle=guest.handle)
        self.a.headers["X-Oxygen-Workspace-Context"]=workspace_context(self.a.cookies.get("bot_session"))
        with patch.dict("os.environ",{"BOT_HOSTED":"1","BOT_SEARCH_PROVIDER":"builtin"}),patch("backend.research._wiki_json") as wiki:
            response=self.route(self.a,"search",query="limited")
            self.assertEqual(response.status_code,429)
            self.assertEqual(response.json()["retryAfter"],30)
            self.assertNotIn("private fixture",response.text)
            self.assertEqual(len(calls),1)
            wiki.assert_not_called()
            with patch.dict("os.environ",{"BOT_SEARCH_PROVIDER":"tavily","BOT_SEARCH_API_KEY":"fixture-explicit-key"}),patch("backend.research.httpx.post",return_value=httpx.Response(200,json={"results":[]})) as explicit:
                self.assertEqual(self.route(self.a,"search",query="explicit").json()["search"]["source"],"Configured web search")
                explicit.assert_called_once()
                self.assertEqual(len(calls),1)
            failed=self.route(self.a,"search",query="unexpected")
            self.assertEqual(failed.status_code,503)
            self.assertNotIn("unexpected fixture secret",failed.text)
            self.assertEqual(len(calls),2)
            wiki.assert_not_called()

    def test_display_urls_are_inert_or_approved(self):
        raw=["https://docs.python.org/3/","https://unlisted.example/","https://127.0.0.1/",
             "https://example.com@localhost/","http://github.com/","https://github.com:444/",
             "https://github.com./","https://bad..example/","https://a.example/\x85",
             "https://github.com\\@evil.example/","https://docs.python.org/3/"]
        items=visible_search_results([{"title":"Result","url":u,"publisher":"fixture","detail":""} for u in raw])
        self.assertEqual([i["url"] for i in items],raw[:2])
        self.assertEqual([i["browserAllowed"] for i in items],[True,False])
