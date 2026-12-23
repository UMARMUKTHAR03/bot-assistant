"""Guest error/limit contract at the real HTTP boundary with synthetic providers only."""
import http.client
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "guest/public-text-backend"))
from guest_api import GuestAPI
from guest_images import CloudflareImages
from guest_search import TavilySearch
from server import Limits


class GuestProviderStatusTests(unittest.TestCase):
    def setUp(self):
        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                if not self.server.api.handle(self):
                    self.send_error(404)
            def log_message(self, *_):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.origin = "http://%s:%d" % self.server.server_address
        self.api = self.server.api = GuestAPI(self.origin, local_test=True, research=True)
        t = threading.Thread(target=self.server.serve_forever, daemon=True)
        t.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def post(self, kind):
        body = {"images":{"prompt":"test"}, "search":{"query":"test"},
                "research":{"query":"Compare solar and wind energy in the UAE","synthesize":False}}[kind]
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=4)
        try:
            conn.request("POST", "/v1/" + kind, json.dumps(body),
                         {"Origin":self.origin, "Content-Type":"application/json"})
            r = conn.getresponse()
            return r.status, dict(r.getheaders()), json.loads(r.read())
        finally:
            conn.close()

    def fail_with(self, status, retry=None):
        def upstream(_):
            return httpx.Response(status, headers={"Retry-After":retry} if retry is not None else {},
                                  json={"errors":[{"message":"private upstream text"}]})
        self.api.search = TavilySearch("fixture-only", transport=httpx.MockTransport(upstream))
        self.api.images = CloudflareImages("1"*32, "fixture-only", transport=httpx.MockTransport(upstream))

    def assert_reason(self, kind, expected, reason, seconds=None):
        status, headers, data = self.post(kind)
        self.assertEqual(status, expected)
        self.assertEqual(data["reason"], reason)
        self.assertEqual(headers["X-Oxygen-Reason"], reason)
        self.assertEqual(headers.get("Retry-After"), seconds)
        self.assertNotIn("private upstream", json.dumps(data))

    def test_image_timeout_then_upstream_throttle_then_local_throttle(self):
        # Attempts are still charged. Do not count provider failures as successful images
        # or misidentify an Oxygen quota as a Cloudflare quota.
        self.api.state.images_quota = Limits(now=lambda:100.0, minute=2)
        self.fail_with(408)
        self.assert_reason("images", 504, "provider_timeout")
        self.fail_with(429, "17")
        self.assert_reason("images", 429, "provider_limited", "17")
        self.assert_reason("images", 429, "local_quota", "60")

    def test_tavily_limit_categories_for_brief_without_groq(self):
        for upstream, http_status, reason, retry, exposed in [
                (429,429,"provider_limited",None,None), (432,429,"provider_quota","12","12"),
                (433,429,"provider_quota","10000000",None), (434,503,"provider_busy","later",None),
                (504,504,"provider_timeout",None,None), (401,503,"provider_unavailable",None,None)]:
            with self.subTest(upstream=upstream):
                self.api.state.search_quota = Limits()
                self.fail_with(upstream, retry)
                self.assert_reason("research", http_status, reason, exposed)

    def test_shared_search_bucket_and_partial_brief(self):
        self.api.state.search_quota = Limits(now=lambda:200.0, day=16, minute=3, hour=4)
        calls = []
        def answer(request):
            calls.append(request)
            return httpx.Response(200, json={"results":[{"url":"https://example.org/a",
                "title":"A","content":"Synthetic excerpt"}]})
        self.api.search = TavilySearch("fixture-only", transport=httpx.MockTransport(answer))
        self.assertEqual(self.post("search")[0], 200)
        self.assertEqual(self.post("search")[0], 200)
        status, _, result = self.post("research")
        self.assertEqual((status, result["partial"],result["passes"],result["sources"][0]["id"]),
                         (200,"quota",1,1))
        self.assert_reason("research", 429, "local_quota", "60")
        self.assertEqual(len(calls), 3)
