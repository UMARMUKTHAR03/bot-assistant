"""Dedicated anonymous text endpoint only. Does not import the private pilot or auth server."""
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address, ip_network
from math import ceil
from pathlib import Path
from threading import BoundedSemaphore, Lock
import json
import os
import re
import socket
import sys
import time

# Reuse only the verified fixed-destination HTTPS transport, not its original handler.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"oxygen-private-preview"/"chat-backend"))
from groq_adapter import GroqAdapter, ProviderError
from public_mic import SpeechQuotaError

FRONTEND="https://oxygen-before-login-public.onrender.com"
HOST="oxygen-public-text-api.onrender.com"
ROUTE="/v1/text"
MIC="/v1/mic"
DRAFT="/v1/mic-draft"
MIC_ROUTES=(MIC,DRAFT)
TEXT_RULES=("Answer briefly and accurately in the user's language. "
        "Use the messages supplied from this chat to answer follow-ups, including facts the user just told you. "
        "If the detail is not in those messages, say you don't know or ask for it; do not guess. "
        "You cannot access other chats, saved memories, accounts, files, web search or tools.")
SYSTEM="You are Oxygen's public text preview. "+TEXT_RULES
CHATTPG_SYSTEM=("You are ChatTPG's independent guest text assistant, not ChatGPT or an OpenAI service. "+TEXT_RULES+
    " This text-only turn cannot invoke tools. If asked what ChatTPG can do, distinguish this assistant's abilities from separately chosen guest tools in the interface. "
    " Users may explicitly choose options such as web search, image creation, file parsing, research or dictation when offered. "
    " Never claim that an optional feature is enabled, that you used it, or that an account was accessed without evidence. Explain how the user can choose an available tool when relevant.")
MAX_BODY=10000

class Invalid(ValueError):
    pass

def unique_pairs(pairs):
    out={}
    for k,v in pairs:
        if k in out:
            raise Invalid("Duplicate key")
        out[k]=v
    return out

def content(value,limit):
    if not isinstance(value,str) or not 1<=len(value.strip())<=limit:
        raise Invalid("Invalid text")
    if any((ord(ch)<32 and ch not in "\r\n\t") or 0xD800<=ord(ch)<=0xDFFF for ch in value):
        raise Invalid("Invalid text")
    return value.strip()

def rows(body, *, system_prompt=SYSTEM):
    data=json.loads(body.decode("utf-8"),object_pairs_hook=unique_pairs)
    if not isinstance(data,dict) or set(data)!={"message","context"}:
        raise Invalid("Invalid fields")
    ctx=data["context"]
    if not isinstance(ctx,list) or len(ctx)>4 or len(ctx)%2:
        raise Invalid("Invalid context")
    out=[{"role":"system","content":system_prompt}]
    for i,item in enumerate(ctx):
        role="assistant" if i%2 else "user"
        if not isinstance(item,dict) or set(item)!={"role","content"} or item["role"]!=role:
            raise Invalid("Invalid context")
        out.append({"role":role,"content":content(item["content"],500 if role=="user" else 900)})
    out.append({"role":"user","content":content(data["message"],500)})
    if sum(len(r["content"].encode("utf-8")) for r in out[1:])>5000:
        raise Invalid("Context too long")
    return out

def bucket(peer):
    # Use the actual connection peer, not client-writable forwarded headers.
    addr=ip_address(peer)
    return str(ip_network(f"{addr}/{24 if addr.version==4 else 56}",strict=False))


class Limits:
    def __init__(self, now=time.monotonic, *, day=24, minute=4, hour=3, parallel=2):
        self.now=now
        self.lock=Lock()
        self.events=deque()
        self.active=BoundedSemaphore(parallel)
        self.day,self.minute,self.hour=day,minute,hour

    def charge(self,key):
        with self.lock:
            now=self.now()
            while self.events and self.events[0][0]<=now-86400:
                self.events.popleft()
            # A new request needs capacity in all windows. An expiry at the
            # exact window boundary frees capacity; round up fractional seconds.
            day=[t for t,_ in self.events]
            minute=[t for t in day if t>now-60]
            hour=[t for t,k in self.events if k==key and t>now-3600]
            retry=max(
                (events[-cap]+seconds-now
                 for events, cap, seconds in ((day,self.day,86400),
                                               (minute,self.minute,60),
                                               (hour,self.hour,3600))
                 if len(events)>=cap),
                default=0,
            )
            if retry>0:
                return max(1,ceil(retry))
            self.events.append((now,key))
            return 0

class Turn:
    conn=None
    socket=None
    def check(self):
        pass
    def break_connection(self):
        if self.socket:
            try:self.socket.shutdown(socket.SHUT_RDWR)
            except OSError:pass

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()
    def log_message(self,*_):
        pass
    def send(self,status, data=None, *, cors=False, extra=()):
        encoded=json.dumps(data,ensure_ascii=True,separators=(",",":")).encode() if data is not None else b""
        self.close_connection=True
        self.send_response(status)
        self.send_header("Connection","close")
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Vary","Origin")
        if cors:self.send_header("Access-Control-Allow-Origin",FRONTEND)
        for k,v in extra:self.send_header(k,v)
        self.send_header("Content-Length",str(len(encoded)))
        self.end_headers()
        if self.command!="HEAD":
            try:self.wfile.write(encoded)
            except OSError:pass
    def permitted(self):
        if self.path not in (ROUTE,*MIC_ROUTES):
            self.send(404,{"error":"Not found."});return False
        if (self.headers.get_all("Host")!=[HOST] or self.headers.get_all("X-Forwarded-Proto")!=["https"]
            or self.headers.get_all("Origin")!=[FRONTEND]):
            self.send(403,{"error":"Request denied."});return False
        return True
    def do_OPTIONS(self):
        if not self.permitted():return
        if (self.headers.get_all("Access-Control-Request-Method")!=["POST"]
            or [v.lower() for v in self.headers.get_all("Access-Control-Request-Headers",[])]!=["content-type"]):
            return self.send(403,{"error":"Request denied."})
        return self.send(204,cors=True,extra=(("Access-Control-Allow-Methods","POST"),
                                              ("Access-Control-Allow-Headers","Content-Type")))
    def do_GET(self):
        if self.path=="/healthz":
            return self.send(200,{"status":"ok"})
        return self.send(404,{"error":"Not found."})
    do_HEAD=do_GET

    def do_POST(self):
        if not self.permitted():return
        if self.path in MIC_ROUTES:
            return self.audio()
        if not self.server.provider:
            return self.send(503,{"error":"Live Chat is not configured."},cors=True)
        if self.headers.get_all("Content-Type")!=["application/json"]:
            return self.send(415,{"error":"JSON required."},cors=True)
        lengths=self.headers.get_all("Content-Length",[])
        if len(lengths)!=1 or self.headers.get_all("Transfer-Encoding") or not re.fullmatch(r"[1-9][0-9]{0,4}",lengths[0]):
            return self.send(400,{"error":"Invalid request."},cors=True)
        length=int(lengths[0])
        if length>MAX_BODY:
            return self.send(413,{"error":"Message too long."},cors=True)
        try:
            raw=self.rfile.read(length)
            if len(raw)!=length:raise Invalid("Incomplete")
            ctx=rows(raw,system_prompt=getattr(self.server,"text_system_prompt",SYSTEM))
        except (ValueError,UnicodeError,TypeError,RecursionError,TimeoutError):
            return self.send(400,{"error":"Invalid message or context."},cors=True)
        quota=self.server.quota
        if not quota.active.acquire(False):
            return self.limited(30)
        try:
            wait=quota.charge(bucket(self.client_address[0]))
            if wait:return self.limited(wait)
            result=self.server.provider.complete(ctx,Turn(),lambda _:None)
            reply=result["reply"]
            if not isinstance(reply,str) or not reply.strip() or len(reply)>6000:
                raise ValueError("Invalid provider reply")
            data={"reply":reply}
            if result.get("truncated") is True:data["truncated"]=True
            return self.send(200,data,cors=True)
        except ProviderError as exc:
            if exc.status==429:return self.limited(60)
            return self.send(503,{"error":"Chat unavailable. Try again later."},cors=True)
        except (ValueError,KeyError,TypeError,OSError):
            return self.send(503,{"error":"Chat unavailable. Try again later."},cors=True)
        finally:
            quota.active.release()

    def audio(self):
        pilot=self.server.mic
        if pilot is None or (self.path==DRAFT and not self.server.draft_enabled):
            return self.send(503,{"error":"Dictation is not enabled."},cors=True)
        if self.headers.get_all("Content-Type")!=["application/octet-stream"]:
            return self.send(415,{"error":"PCM audio required."},cors=True)
        lengths=self.headers.get_all("Content-Length",[])
        if len(lengths)!=1 or self.headers.get_all("Transfer-Encoding") or not re.fullmatch(r"[1-9][0-9]{0,6}",lengths[0]):
            return self.send(400,{"error":"Invalid recording."},cors=True)
        length=int(lengths[0])
        interim=self.path==DRAFT
        min_body,max_final,max_draft,transcribe=pilot
        if length>(max_draft if interim else max_final):
            return self.send(413,{"error":"Recording is too long."},cors=True)
        if length<min_body or length%2:
            return self.send(400,{"error":"Invalid recording."},cors=True)
        # Independent speech caps; interim cannot exhaust the final recorder or Chat.
        quota=self.server.draft_quota if interim else self.server.mic_quota
        if not quota.active.acquire(False):
            return self.limited(20)
        try:
            data=self.rfile.read(length)
            if len(data)!=length:
                return self.send(400,{"error":"Incomplete recording."},cors=True)
            wait=quota.charge(bucket(self.client_address[0]))
            if wait:return self.limited(wait)
            result=transcribe(data,interim)
            text=result["text"]
            if not isinstance(text,str) or len(text)>6000:
                raise ValueError("Invalid transcription")
            return self.send(200,{"text":text},cors=True)
        except SpeechQuotaError:
            return self.limited(60)
        except Exception:
            return self.send(503,{"error":"Dictation unavailable. Try again later."},cors=True)
        finally:
            quota.active.release()

    def limited(self, seconds):
        return self.send(429,{"error":"The public preview reached its limit. Try again later."},
                         cors=True,extra=(("Retry-After",str(seconds)),
                                          ("Access-Control-Expose-Headers","Retry-After")))

class Service(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self, *args):
        self.workers=BoundedSemaphore(12)
        self.provider=None
        self.quota=Limits()
        self.mic=None
        self.draft_enabled=False
        self.mic_quota=Limits(day=16,minute=4,hour=6,parallel=1)
        self.draft_quota=Limits(day=24,minute=6,hour=8,parallel=1)
        super().__init__(*args)
    def process_request(self,request,address):
        if not self.workers.acquire(False):
            self.shutdown_request(request)
            return
        try:super().process_request(request,address)
        except BaseException:
            self.workers.release()
            raise
    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:self.workers.release()
    def handle_error(self,request,address):
        pass

def start(handler=Handler, initialize=None):
    with Service(("0.0.0.0",int(os.environ.get("PORT","10000"))),handler) as server:
        right_service=os.environ.get("RENDER")=="true" and os.environ.get("RENDER_EXTERNAL_HOSTNAME")==HOST
        if right_service and os.environ.get("OXYGEN_PUBLIC_TEXT")=="on":
            try:server.provider=GroqAdapter(os.environ.get("OXYGEN_PUBLIC_GROQ_KEY",""))
            except ProviderError:pass
        mode=os.environ.get("OXYGEN_PUBLIC_MIC_MODE","")
        key=os.environ.get("OXYGEN_PUBLIC_GROQ_KEY","")
        if right_service and mode in ("final","draft") and re.fullmatch(r"[A-Za-z0-9_\-]{12,256}",key):
            from public_mic import MAX_BODY as max_audio, MAX_DRAFT_BODY as max_draft, MIN_BODY as min_audio, transcribe
            server.mic=(min_audio,max_audio,max_draft,lambda body,interim:transcribe(body,key,draft=interim))
            server.draft_enabled=(mode=="draft")
        if initialize is not None: initialize(server,os.environ)
        server.serve_forever()

if __name__=="__main__":
    start()
