import http.client, json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"guest/public-text-backend"))
from guest_api import GuestAPI
from groq_adapter import payload as groq_payload

calls=[]
class Fake:
    def complete(self,rows,*_):
        # Capture the real fixed adapter's wire format without contacting it.
        calls.append(json.loads(groq_payload(rows))["messages"])
        return {"reply":"Fixture answer"}
def speech(body, interim):
    calls.append((len(body),interim))
    return {"text":"Fixture speech"}
class Main(BaseHTTPRequestHandler):
    def log_message(self,*_): pass
    def do_POST(self):
        if api.handle(self): return
        self.send_response(418)
        self.end_headers()
    do_GET=do_POST
with ThreadingHTTPServer(("127.0.0.1",0),Main) as main:
    host=f"127.0.0.1:{main.server_port}"
    origin=f"http://{host}"
    api=GuestAPI(origin,provider=Fake(),mic=(9600,1920000,192000,speech),draft_enabled=True,local_test=True)
    Thread(target=main.serve_forever,daemon=True).start()
    def request(path,body,ct,*,method="POST",overrides=None,duplicates=()):
        connection=http.client.HTTPConnection("127.0.0.1", main.server_port,timeout=2)
        headers={"Host":host,"Origin":origin,"Content-Type":ct,"Content-Length":str(len(body))}
        headers.update(overrides or {})
        connection.putrequest(method,path,skip_host=True)
        for k,v in list(headers.items())+list(duplicates): connection.putheader(k,v)
        connection.endheaders(body)
        result=connection.getresponse()
        out=result.status, {k.lower():v for k,v in result.getheaders()}, result.read()
        connection.close()
        return out
    payload=b'{"message":"Fixture prompt","context":[]}'
    try:
        for header in ({"Host":"evil.example"},{"Origin":"https://evil.example"},{"Origin":"null"}):
            assert request("/v1/text",payload,"application/json",overrides=header)[0]==403
        assert request("/v1/text",payload,"application/json",duplicates=(("Origin",origin),))[0]==403
        assert request("/v1/text",payload,"application/json",duplicates=(("Content-Length",str(len(payload))),))[0]==400
        assert request("/v1/text",payload,"application/json",overrides={"Transfer-Encoding":"chunked"})[0]==400
        assert request("/v1/text",payload,"text/plain")[0]==415
        assert request("/v1/text",b"x"*10001,"application/json")[0]==413
        assert request("/v1/text",json.dumps({"message":"a"*501,"context":[]}).encode(),"application/json")[0]==400
        assert not calls
        fact="My favourite colour is blue."
        follow_up="What is my favourite colour?"
        history=[{"role":"user","content":fact},{"role":"assistant","content":"Fixture answer"}]
        for message,context in ((fact,[]),(follow_up,history),(follow_up,[])):
            body=json.dumps({"message":message,"context":context}).encode()
            s,h,b=request("/v1/text",body,"application/json")
            assert s==200 and json.loads(b)["reply"]=="Fixture answer" and "access-control-allow-origin" not in h
            wire=calls[-1]
            assert wire[0]["role"]=="system" and wire[1:]==context+[{"role":"user","content":message}]
        # A new chat from the same connection peer gets neither the old fact nor reply.
        assert "blue" not in json.dumps(calls[2]) and fact in json.dumps(calls[1])
        policy=calls[1][0]["content"].lower()
        assert "chattpg's independent guest text assistant" in policy and "not chatgpt or an openai service" in policy
        assert "oxygen's public text preview" not in policy
        assert "from this chat" in policy and "cannot access other chats" in policy
        s,h,_=request("/v1/text",payload,"application/json")
        assert s==429 and int(h["retry-after"])>0
        assert len(calls)==3
        assert request("/v1/mic",bytes(9601),"application/octet-stream")[0]==400
        assert request("/v1/mic",bytes(9600),"application/octet-stream")[0]==200
        assert request("/v1/mic/preview",bytes(81920),"application/octet-stream")[0]==200
        assert request("/v1/mic-draft",bytes(81920),"application/octet-stream")[0]==200
        assert calls[-3:]==[(9600,False),(81920,True),(81920,True)]
        assert len(api.state.draft_quota.events)==2
        for path,method in (("/api/chat","POST"),("/v1/text","GET"),("/v1/text?ignored=1","POST"),("/v1/mic/preview/","POST")):
            assert request(path,payload,"application/json",method=method)[0]==418
        print("PASS exact guest host/origin and paths, request-local follow-up to Groq payload, new-chat isolation, duplicate/unsafe HTTP inputs, text quota, shared draft alias quota, isolated Mic, main fallthrough.")
    finally: main.shutdown()
