"""Task 5: no actual Cloudflare account, token or inference. Synthetic raster only."""
import base64
import http.client
import io
import json
import sys
import threading
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import httpx
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "guest/public-text-backend"))
from guest_api import GuestAPI
from guest_features import GuestFeatureError
from guest_images import CloudflareImages, configured_images, validated_result, MAX_JSON


def fixture_image(size=(4, 3)):
    b = io.BytesIO()
    Image.new("RGB", size, "purple").save(b, format="PNG")
    return base64.b64encode(b.getvalue()).decode()


def adapter(handler):
    return CloudflareImages("1"*32, "fixture-test-only", transport=httpx.MockTransport(handler))


class GuestImageTests(unittest.TestCase):
    def test_disabled_and_config(self):
        env = dict(OXYGEN_GUEST_IMAGES="cloudflare-free", OXYGEN_CF_FREE_PLAN_REVIEWED="1",
                   OXYGEN_CF_ACCOUNT_ID="1"*32, OXYGEN_CF_AI_TOKEN="fixture-test-only")
        self.assertIsNone(configured_images({}))
        self.assertIsInstance(configured_images(env), CloudflareImages)
        for key in list(env):
            bad = dict(env, **{key:"invalid\n"})
            with self.subTest(key=key), self.assertRaises(ValueError): configured_images(bad)

    def test_fixed_request_and_sanitized_output(self):
        calls = []
        def handler(req):
            calls.append(req)
            return httpx.Response(200, json={"success":True, "result":{"image":fixture_image()}})
        r = adapter(handler).generate_image({"prompt":"  flower  "})
        self.assertFalse(r["isFixture"])
        with Image.open(io.BytesIO(base64.b64decode(r["dataBase64"]))) as im:
            self.assertEqual((im.format,im.size),("JPEG",(4,3)))
        req, = calls
        self.assertEqual(req.method,"POST")
        self.assertEqual(str(req.url),"https://api.cloudflare.com/client/v4/accounts/"+("1"*32)+"/ai/run/@cf/black-forest-labs/flux-1-schnell")
        self.assertEqual(json.loads(req.content), {"prompt":"flower","steps":4})
        self.assertNotIn("Cookie",req.headers)

    def test_documented_result_only_envelope_and_explicit_errors(self):
        image = {"image":fixture_image()}
        def respond(payload):
            return adapter(lambda _:httpx.Response(200,json=payload)).generate_image({"prompt":"test"})
        self.assertEqual(respond({"result":image})["mimeType"], "image/jpeg")
        for extra in ({"success":False},{"success":None},{"errors":[{"code":1234}]},
                      {"success":True,"errors":[{"code":1234}]}):
            with self.subTest(extra=extra), self.assertRaises(GuestFeatureError):
                respond({"result":image, **extra})

    def test_no_unsupported_inputs_forwarded(self):
        a = adapter(lambda _: self.fail("Unexpected HTTP request"))
        for data in [{}, {"prompt":"   "}, {"prompt":"x"*1001}, {"prompt":"a","aspectRatio":"landscape"},
                     {"prompt":"x","image":"not allowed"}, {"prompt":"\ud800"}]:
            with self.subTest(data=str(data)[:18]), self.assertRaises(GuestFeatureError): a.generate_image(data)

    def test_provider_failure_bounds(self):
        for res,status in [(httpx.Response(302,headers={"Location":"https://example.test"}),503),
                           (httpx.Response(429),429), (httpx.Response(400,text="private message"),503),
                           (httpx.Response(200,json={"success":False}),502),
                           (httpx.Response(200,json={"success":True,"result":{"image":"not base64"}}),502),
                           (httpx.Response(200,text="text"),502),
                           (httpx.Response(200,json={},headers={"Content-Length":str(MAX_JSON+1)}),502)]:
            with self.subTest(status=res.status_code):
                a = adapter(lambda req, res=res:res)
                with self.assertRaises(GuestFeatureError) as e: a.generate_image({"prompt":"a"})
                self.assertEqual(e.exception.status,status)
                self.assertNotIn("private", str(e.exception))
        def timeout(req): raise httpx.ReadTimeout("private details",request=req)
        with self.assertRaises(GuestFeatureError) as e: adapter(timeout).generate_image({"prompt":"a"})
        self.assertEqual(e.exception.status,504)

    def test_invalid_rasters(self):
        for raw in [base64.b64encode(b"<svg/>").decode(), fixture_image((2049,1)), "AA=="]:
            with self.assertRaises(GuestFeatureError): validated_result(raw)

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
                    c.request("POST","/v1/images", body, {"Origin":origin,"Content-Type":"application/json",**headers})
                    r=c.getresponse(); return r.status,dict(r.getheaders()),json.loads(r.read())
                finally: c.close()
            req = b'{"prompt":"fixture"}'
            try:
                self.assertEqual(post(req)[0],503)
                calls=[]
                def ok(r):
                    calls.append(1);return httpx.Response(200,json={"success":True,"result":{"image":fixture_image()}})
                api.images=adapter(ok)
                for args, status in [((req,{"Origin":"https://wrong.test"}),403),
                                     ((req,{"Content-Type":"text/plain"}),415),
                                     ((req+b' '*8500,{}),413), ((b'{"prompt":"a","prompt":"b"}',{}),400),
                                     ((b'{"prompt":"x","history":[]}',{}),400)]:
                    self.assertEqual(post(args[0],**args[1])[0],status)
                self.assertFalse(calls)
                for _ in range(2):
                    s,h,body=post(req)
                    self.assertEqual((s, body["mimeType"]),(200,"image/jpeg"))
                    self.assertEqual(h["Cache-Control"],"no-store")
                s,h,_=post(req)
                self.assertEqual(s,429);self.assertGreater(int(h["Retry-After"]),0)
                self.assertEqual(len(calls),2);self.assertFalse(api.state.quota.events)
            finally: server.shutdown()
