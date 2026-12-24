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
        with patch.dict("os.environ",{"BOT_HOSTED":"1","BOT_SEARCH_PROVIDER":"builtin","BOT_SEARCH_API_KEY":""}),patch("backend.research.httpx.post") as provider:
            self.assertEqual(self.route(self.a,"search",query="test").status_code,400)
            response=self.route(self.a,"search",query="test",manual=True)
            self.assertEqual(response.status_code,400)
            self.assertIn("no supported search provider",response.text)
            self.assertEqual(self.route(self.b,"search",query="test",manual=True).status_code,400)
            provider.assert_not_called()
        self.assertFalse(self.a.get("/api/browser").json()["active"])
        self.assertEqual(self.b.get("/api/browser").json()["control"],"dot")
        self.assertEqual(self.route(self.client(),"search",query="test").status_code,401)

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

    def test_display_urls_are_inert_or_approved(self):
        raw=["https://docs.python.org/3/","https://unlisted.example/","https://127.0.0.1/",
             "https://example.com@localhost/","http://github.com/","https://github.com:444/",
             "https://github.com./","https://bad..example/","https://a.example/\x85",
             "https://github.com\\@evil.example/","https://docs.python.org/3/"]
        items=visible_search_results([{"title":"Result","url":u,"publisher":"fixture","detail":""} for u in raw])
        self.assertEqual([i["url"] for i in items],raw[:2])
        self.assertEqual([i["browserAllowed"] for i in items],[True,False])
