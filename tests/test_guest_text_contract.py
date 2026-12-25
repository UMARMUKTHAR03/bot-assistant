"""Real local guest HTTP text boundary; no external provider or account."""
import http.client
import io
from email.message import Message
import json
import sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"guest/public-text-backend"))
from guest_api import GuestAPI
from server import rows, SYSTEM, CHATTPG_SYSTEM, Turn
from groq_adapter import GroqAdapter, MODEL, ProviderError


class GuestTextContract(unittest.TestCase):
    def test_own_unified_identity_only_in_system_row(self):
        calls=[]
        class Provider:
            def complete(self, supplied, *_):
                calls.append(supplied)
                flag={ "Current question":None,"Limited":True,"Invalid flag":"true"}[supplied[-1]["content"]]
                return {"reply":"Fixture response","truncated":flag,"model":"not exposed"}
        class Main(BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def do_POST(self):
                if not api.handle(self):self.send_error(404)
        with ThreadingHTTPServer(("127.0.0.1",0),Main) as main:
            origin=f"http://127.0.0.1:{main.server_port}"
            api=GuestAPI(origin,provider=Provider(),local_test=True)
            Thread(target=main.serve_forever,daemon=True).start()
            try:
                context=[{"role":"user","content":"Earlier fact"},{"role":"assistant","content":"Earlier reply"}]
                messages=("Current question","Limited","Invalid flag")
                for message in messages:
                    payload=json.dumps({"message":message,"context":context}).encode()
                    conn=http.client.HTTPConnection("127.0.0.1",main.server_port,timeout=3)
                    try:
                        conn.request("POST","/v1/text",payload,{"Origin":origin,"Content-Type":"application/json"})
                        r=conn.getresponse()
                        self.assertEqual(r.status,200)
                        expected={"reply":"Fixture response","truncated":True} if message=="Limited" else {"reply":"Fixture response"}
                        self.assertEqual(json.loads(r.read()),expected)
                    finally:conn.close()
                self.assertEqual(calls,[[{"role":"system","content":CHATTPG_SYSTEM},*context,
                    {"role":"user","content":message}] for message in messages])
                self.assertIn("ChatTPG's independent guest text assistant",CHATTPG_SYSTEM)
                self.assertIn("not ChatGPT or an OpenAI service",CHATTPG_SYSTEM)
                self.assertIn("cannot access other chats",CHATTPG_SYSTEM)
                self.assertIn("text-only turn cannot invoke tools",CHATTPG_SYSTEM)
                self.assertIn("when offered",CHATTPG_SYSTEM)
                # Historical standalone endpoint remains its own preview.
                self.assertEqual(rows(payload)[0],{"role":"system","content":SYSTEM})
            finally:main.shutdown()

    def test_sse_terminal_reason_truthful_only_after_done(self):
        supplied=[{"role":"system","content":CHATTPG_SYSTEM},{"role":"user","content":"Fixture question"}]
        for finish,done,expected in (("stop",True,False),("length",True,True),("length",False,None),(None,True,None),("tool_calls",True,None)):
            with self.subTest(finish=finish,done=done):
                def event(content,reason):
                    return b"data: "+json.dumps({"model":MODEL,"choices":[{"index":0,"delta":{"content":content},"finish_reason":reason}]}).encode()+b"\n\n"
                data=event("Fixture reply.",None)
                if finish is not None:data+=event("",finish)
                if done:data+=b"data: [DONE]\n\n"
                class Response(io.BytesIO):
                    status=200
                    headers=Message()
                    headers["Content-Type"]="text/event-stream"
                class Connection:
                    sock=None
                    def connect(self):pass
                    def request(self,method,path,body,headers):
                        packet=json.loads(body)
                        assert packet["max_completion_tokens"]==256 and packet["messages"]==supplied
                    def getresponse(self):return Response(data)
                    def close(self):pass
                adapter=GroqAdapter("synthetic_fixture_key",conn_factory=lambda **_:Connection())
                turn=Turn();pieces=[]
                if expected is None:
                    with self.assertRaises(ProviderError):adapter.complete(supplied,turn,pieces.append)
                else:
                    result=adapter.complete(supplied,turn,pieces.append)
                    self.assertEqual(result["reply"],"Fixture reply.")
                    self.assertEqual(result.get("truncated",False),expected)
                    self.assertEqual("truncated" in result,expected)
