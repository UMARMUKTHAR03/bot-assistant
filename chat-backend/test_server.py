import http.client
import json
import threading
import unittest
from unittest.mock import patch
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from serve import Chat, Handler, LocalModel, MODEL, VOICE, messages


class Upstream(BaseHTTPRequestHandler):
    def log_message(self,*_):
        pass

    def do_POST(self):
        size = int(self.headers["Content-Length"])
        req = json.loads(self.rfile.read(size))
        self.server.requested.append((self.path, req))
        if req.get("stream") and self.server.stream_mode:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("X-Oxygen-Main-Response", "1")
            self.end_headers()

            def event(text):
                row = {"model": self.server.label, "choices": [{"delta":
                    {"content": text, "reasoning_content": "not a public reply"}}]}
                self.wfile.write(b"data: " + json.dumps(row, ensure_ascii=False).encode() + b"\n\n")
                self.wfile.flush()

            event("வணக்")
            self.server.started.set()
            if self.server.stream_mode == "hold":
                self.server.release.wait(3)
            if self.server.stream_mode != "truncate":
                event("கம்")
                self.wfile.write(b"data: [DONE]\n\n")
            return
        if self.server.block:
            self.server.started.set()
            self.server.release.wait(3)
        body = json.dumps({"model": self.server.label, "choices": [{"message":
            {"role": "assistant", "content": "<think>test scratch</think>controlled answer"}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass


class Integration(unittest.TestCase):
    def setUp(self):
        self.up = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        self.up.label, self.up.requested, self.up.block = MODEL, [], False
        self.up.started, self.up.release = threading.Event(), threading.Event()
        self.up.stream_mode = None
        self.app = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        VOICE.configure(self.app, Path(__file__).resolve().parents[1] / "before-login", None, "large-v3")
        self.app.mic.close()
        self.app.mic = None
        self.app.chat = Chat(LocalModel(self.up.server_port).complete)
        for s in self.up, self.app:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.valid = {"id": str(uuid.uuid4()), "message": "Synthetic question", "history": []}

    def tearDown(self):
        self.up.release.set()
        for s in self.up, self.app:
            s.shutdown()
            s.server_close()

    def fetch(self, op, data=None, origin=None, host=None, dup_origin=False, content_type="application/json"):
        body = json.dumps(data,ensure_ascii=False).encode() if data is not None else b""
        c = http.client.HTTPConnection("127.0.0.1", self.app.server_port, timeout=8)
        c.putrequest("POST" if data is not None else "GET",op,skip_host=True)
        c.putheader("Host",host or self.app.netloc)
        if data is not None:
            c.putheader("Content-Length",str(len(body)))
            c.putheader("Origin",origin or self.app.origin)
            if dup_origin:
                c.putheader("Origin",self.app.origin)
            c.putheader("Content-Type",content_type)
        c.endheaders(body)
        try:
            r=c.getresponse()
            raw=r.read()
            return r.status,raw
        finally:
            c.close()

    def turn(self, **kw):
        return self.fetch("/oxygen/chat/turn", self.valid, **kw)

    def test_durable_fail_closed_and_no_capture_metadata(self):
        code,p=self.fetch("/")
        self.assertEqual(200,code)
        self.assertIn(b'oxygen-text-chat-origin',p)
        self.assertNotIn(b'oxygen-whisper-mic-origin',p)
        self.assertIn(b'oxygen-text-chat.js',p)

    def test_bad_origin_duplicate_origin_host_and_content_type_rejected(self):
        for kw,expect in [({"origin":"https://not-this-site.example"},403),
                          ({"dup_origin":True},403),({"host":"localhost:1"},403),
                          ({"content_type":"text/plain"},415)]:
            self.assertEqual(expect,self.turn(**kw)[0])
        self.assertEqual([],self.up.requested)

    def test_wrong_model_and_output_scratch_handled(self):
        code,body=self.turn()
        self.assertEqual(code,200)
        self.assertEqual(json.loads(body),{"model":MODEL,"reply":"controlled answer"})
        self.assertEqual(self.up.requested[0][0],"/v1/chat/completions")
        self.assertEqual(self.up.requested[0][1]["messages"][-1]["content"],self.valid["message"])
        self.up.label="other"
        self.assertEqual(self.turn()[0],503)

    def test_bounded_roles_and_history(self):
        rows=messages(dict(self.valid, history=[{"role":"user","content":"x"*6000},{"role":"assistant","content":"y"*6000}]))
        self.assertEqual([row["role"] for row in rows],["system","user"])
        for history in ([{}],[{"role":"system","content":"bad"},{"role":"assistant","content":"ok"}]):
            self.assertEqual(self.fetch("/oxygen/chat/turn",dict(self.valid,history=history))[0],400)
        self.assertEqual(self.fetch("/oxygen/chat/turn",dict(self.valid,message="á"*4100))[0],400)

    def test_incremental_delivery_before_provider_is_allowed_to_finish(self):
        self.up.stream_mode = "hold"
        c = http.client.HTTPConnection("127.0.0.1", self.app.server_port, timeout=2)
        try:
            c.request("POST", "/oxygen/chat/stream", json.dumps(self.valid), {
                "Origin": self.app.origin, "Content-Type": "application/json"})
            r = c.getresponse()
            self.assertEqual(200,r.status)
            self.assertEqual("application/x-ndjson",r.headers.get_content_type())
            first = json.loads(r.readline())
            self.assertEqual({"delta": "வணக்"},first)
            self.assertFalse(self.up.release.is_set())
            self.up.release.set()
            parts = [json.loads(line) for line in r]
            self.assertEqual(parts,[{"delta":"கம்"},{"done":{"reply":"வணக்கம்","model":MODEL}}])
        finally:
            c.close()

    def test_truncated_stream_and_untrusted_fallback_are_explicit(self):
        self.up.stream_mode = "truncate"
        code, body = self.fetch("/oxygen/chat/stream", self.valid)
        self.assertEqual(code,200)
        records = [json.loads(line) for line in body.splitlines()]
        self.assertEqual(records[0],{"delta":"வணக்"})
        self.assertNotIn("done",records[1])
        self.assertIn("error",records[1])
        self.up.stream_mode = None
        code, body = self.fetch("/oxygen/chat/stream", self.valid)
        self.assertEqual(code,503)
        self.assertNotIn(b"controlled answer",body)

    def test_absolute_provider_deadline(self):
        self.up.block = True
        with patch("serve.PROVIDER_DEADLINE", 0.15):
            code, body = self.turn()
        self.assertEqual(code, 504)
        self.assertIn(b"timed out", body)
        self.up.release.set()

    def test_cancel_real_http_connection(self):
        self.up.block=True
        result=[]
        t=threading.Thread(target=lambda:result.append(self.turn()[0]))
        t.start()
        self.assertTrue(self.up.started.wait(2))
        code,b=self.fetch("/oxygen/chat/cancel",{"id":self.valid["id"]})
        self.assertEqual(code,200)
        self.assertTrue(json.loads(b)["stopped"])
        t.join(1)
        self.assertEqual(result,[409])
        self.up.release.set()


if __name__ == "__main__":
    unittest.main()
