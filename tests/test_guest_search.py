"""Offline Tavily Basic contract and guest search HTTP boundary."""
import http.client
import json
import sys
import threading
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

import httpx

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"public-text-backend"))
from guest_api import GuestAPI
from guest_features import GuestFeatureError
from guest_search import TavilySearch,configured_search,search_results,MAX_JSON


def adapter(handler):
    return TavilySearch("synthetic-local-test",transport=httpx.MockTransport(handler))


class GuestSearchTests(unittest.TestCase):
    def test_config(self):
        env = {"OXYGEN_GUEST_SEARCH":"tavily-basic", "OXYGEN_TAVILY_FREE_PLAN_REVIEWED":"1",
               "OXYGEN_TAVILY_API_KEY":"synthetic-local-test"}
        self.assertIsNone(configured_search({}))
        self.assertIsInstance(configured_search(env), TavilySearch)
        for k in env:
            with self.subTest(k=k), self.assertRaises(ValueError): configured_search(dict(env,**{k:"!"}))

    def test_isolated_basic_contract(self):
        calls=[]
        def fixture(req):
            calls.append(req)
            return httpx.Response(200,json={"query":"echo","answer":"discard","results":[
                {"title":"Guide","url":"https://example.org/guide","content":"a"*800,"raw_content":"discard"}]})
        out=adapter(fixture).search({"query":"  வானம்  "})
        self.assertEqual(out,{"sources":[{"url":"https://example.org/guide","title":"Guide","snippet":"a"*500}]})
        req,=calls
        self.assertEqual((req.method,str(req.url)),("POST","https://api.tavily.com/search"))
        self.assertEqual(json.loads(req.content),{"query":"வானம்","search_depth":"basic","auto_parameters":False,
            "include_answer":False,"include_raw_content":False,"include_images":False,"max_results":5})
        self.assertNotIn("Cookie",req.headers)

    def test_bound_queries(self):
        a=adapter(lambda _:self.fail("should not send"))
        for data in ([],{},{"query":" "},{"query":"word","history":[]},{"query":"x"*301},{"query":"a\x00b"}):
            with self.assertRaises(GuestFeatureError): a.search(data)

    def test_bounded_sources(self):
        self.assertEqual(search_results({"results":[]}),{"sources":[]})
        row={"title":"guide","url":"https://example.org/doc","content":"snippet"}
        for bad in ("http://example.org","https://name@example.org","https://127.0.0.1","https://host.local",
                    "javascript:void(0)","https://example.org\\@host","https://example.org:444/file"):
            with self.assertRaises(ValueError):search_results({"results":[dict(row,url=bad)]})
        self.assertEqual(len(search_results({"results":[row]*8})["sources"]),1)
        self.assertEqual(len(search_results({"results":[dict(row,url=row["url"]+str(i)) for i in range(10)]})["sources"]),5)

    def test_http_failure_bounds(self):
        for res,status in ((httpx.Response(302,headers={"Location":"https://example.org"}),503),
                           (httpx.Response(429,text="sensitive"),429),(httpx.Response(432),429),
                           (httpx.Response(200,json={"unexpected":[]}),502),
                           (httpx.Response(200,content=b"x"*(MAX_JSON+1),headers={"Content-Type":"application/json"}),502)):
            with self.assertRaises(GuestFeatureError) as e:adapter(lambda _,r=res:r).search({"query":"fixture"})
            self.assertEqual(e.exception.status,status);self.assertNotIn("sensitive",str(e.exception))
        def timeout(req):raise httpx.ReadTimeout("fixture",request=req)
        with self.assertRaises(GuestFeatureError) as e: adapter(timeout).search({"query":"fixture"})
        self.assertEqual(e.exception.status,504)

    def test_http_route_lifecycle_and_separate_quota(self):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                if not api.handle(self):
                    self.send_response(404); self.end_headers()
            def log_message(self,*args): pass
        with ThreadingHTTPServer(("127.0.0.1",0), Handler) as server:
            host, port = server.server_address
            origin = f"http://{host}:{port}"
            api = GuestAPI(origin,local_test=True)
            thread = threading.Thread(target=server.serve_forever,daemon=True); thread.start()
            def post(body, **headers):
                c=http.client.HTTPConnection(host,port,timeout=3)
                try:
                    c.request("POST","/v1/search", body, {"Origin":origin,"Content-Type":"application/json",**headers})
                    r=c.getresponse(); return r.status,dict(r.getheaders()),json.loads(r.read())
                finally: c.close()
            req = b'{"query":"fixture"}'
            try:
                self.assertEqual(post(req)[0],503)
                calls=[]
                def ok(r):
                    calls.append(1);return httpx.Response(200,json={"results":[]})
                api.search=adapter(ok)
                for args, status in [((req,{"Origin":"https://wrong.test"}),403),
                                     ((req,{"Content-Type":"text/plain"}),415),
                                     ((req+b' '*8500,{}),413), ((b'{"query":"a","query":"b"}',{}),400),
                                     ((b'{"query":"x","history":[]}',{}),400)]:
                    self.assertEqual(post(args[0],**args[1])[0],status)
                self.assertFalse(calls)
                for _ in range(3):
                    s,h,body=post(req)
                    self.assertEqual((s,body),(200,{"sources":[]}))
                    self.assertEqual(h["Cache-Control"],"no-store")
                s,h,_=post(req)
                self.assertEqual(s,429);self.assertGreater(int(h["Retry-After"]),0)
                self.assertEqual(len(calls),3);self.assertFalse(api.state.quota.events)
            finally: server.shutdown()
