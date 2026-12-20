"""HTTP contract tests. Audio is synthesized; this does not run a model."""
import base64
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
import time
import unittest
import uuid

from server import Handler, configure, MODEL_IDS

WEB = Path(__file__).resolve().parents[1] / "before-login"

def fixture(pcm, lang, final):
    assert pcm and len(pcm) % 2 == 0
    return "fixture transcript" if final else "fixture partial"

class Api(unittest.TestCase):
    def setUp(self):
        self.app = configure(ThreadingHTTPServer(("127.0.0.1", 0), Handler), WEB, fixture, "large-v3")
        self.worker = threading.Thread(target=self.app.serve_forever, daemon=True)
        self.worker.start()
        self.id = str(uuid.uuid4())

    def tearDown(self):
        self.app.shutdown()
        self.app.server_close()
        self.app.mic.close()

    def req(self, path, verb="POST", data=b"", overrides=None):
        headers = {"Origin": self.app.origin, "X-Oxygen-Mic": self.id, "X-Oxygen-Language": "te",
                   "Sec-Fetch-Site": "same-origin", "Content-Type": "application/octet-stream"}
        headers.update(overrides or {})
        conn = HTTPConnection("127.0.0.1", self.app.server_port, timeout=4)
        try:
            conn.request(verb, path, data, headers)
            r = conn.getresponse()
            raw = r.read()
            if r.getheader("Content-Type") == "application/json":
                raw = json.loads(raw)
            return r.status, raw
        finally:
            conn.close()

    def get(self, action, payload=b"", **headers):
        return self.req("/oxygen/whisper/" + action, data=payload, overrides=headers)

    def test_whisper_default_and_static(self):
        self.assertIn("large-v3", MODEL_IDS)
        s, b = self.req("/", "GET")
        self.assertEqual(s, 200)
        self.assertIn(b'whisper-mic.js', b)
        self.assertIn(self.app.origin.encode(), b)
        self.assertIn(b"connect-src 'self'", b)
        self.assertEqual(self.req("/voice-backend/.env","GET")[0],404)
        self.assertEqual(self.req("/oxygen/guest/chat")[0],404)

    def test_cross_origin_and_bad_input(self):
        self.assertEqual(self.get("start", Origin="https://other.invalid")[0],403)
        self.assertEqual(self.get("start", Host="example.invalid")[0],403)
        self.assertEqual(self.get("start", **{"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.get("start")[0],200)
        self.assertEqual(self.get("chunk", b"x")[0],400)
        self.assertEqual(self.get("chunk", b"x"*10242)[0],413)
        self.assertEqual(self.get("chunk", b"\0\0", **{"Content-Type":"text/plain"})[0],415)
        self.assertEqual(self.get("finish")[0],400)

    def test_partial_stop_and_single_final(self):
        self.assertEqual(self.get("start")[0],200)
        for _ in range(7):
            self.assertEqual(self.get("chunk", b"\0"*10240)[0],200)
        time.sleep(.05)
        s, p = self.get("chunk", b"\0"*10240)
        self.assertEqual((s,p["partial"],p["samples"]),(200,"fixture partial",40960))
        s, r = self.get("finish")
        deadline = time.monotonic()+2
        while s == 202 and time.monotonic()<deadline:
            time.sleep(.01)
            s,r = self.get("finish")
        self.assertEqual((s,r),(200,{"final":"fixture transcript","samples":40960}))
        self.assertEqual(self.get("finish")[0],410)

    def test_cancel_drops_late_partial(self):
        entered,release=threading.Event(),threading.Event()
        def slow(*a):
            entered.set()
            release.wait(2)
            return "late ignored"
        self.app.mic.infer=slow
        try:
            self.assertEqual(self.get("start")[0],200)
            for _ in range(7):
                self.assertEqual(self.get("chunk",b"\0"*10240)[0],200)
            self.assertTrue(entered.wait(1))
            self.assertEqual(self.get("cancel"),(200,{"canceled":True}))
            release.set()
            self.assertEqual(self.get("finish")[0],410)
        finally:
            release.set()

    def test_unauthorized_hosted_mode_rejected(self):
        self.app.netloc="oxygen.test"
        self.app.origin="https://oxygen.test"
        self.app.credential="Basic "+base64.b64encode(b"oxygen:fake-test-only-not-a-password").decode()
        self.assertEqual(self.get("start", Host="oxygen.test", Origin=self.app.origin)[0],401)
        self.assertEqual(self.get("start", Host="oxygen.test", Origin=self.app.origin, Authorization=self.app.credential)[0],200)
        self.assertEqual(self.get("finish", Host="oxygen.test", Origin="null", Authorization=self.app.credential)[0],403)

if __name__ == "__main__":
    if "--fixture-server" in sys.argv:
        with configure(ThreadingHTTPServer(("127.0.0.1",0),Handler),WEB,fixture,"large-v3") as app:
            print(app.origin,flush=True)
            app.serve_forever()
    else:
        unittest.main()
