#!/usr/bin/env python3
"""Oxygen loopback gateway; local provider by default, explicitly selected Groq option."""
import argparse
import http.client
import importlib.util
import json
import os
import socket
import sys
import threading
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path
from groq_adapter import GroqAdapter, ProviderError, MODEL as GROQ_MODEL

ROOT = Path(__file__).resolve().parents[1]
MODEL = "qwen3.5:4b"
SYS = "You are Oxygen. Answer directly in the user's language unless they request another. Say when you are unsure. No live web access or external actions are available."
LIMIT = 24000
TEXT_LIMIT = 8000
ANSWER_LIMIT = 6000
PROVIDER_DEADLINE = 95
WIRE_LIMIT = 131072
SSE_LINE_LIMIT = 16384
SPEC = importlib.util.spec_from_file_location("oxygen_whisper_origin", ROOT / "voice-backend" / "server.py")
VOICE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = VOICE
SPEC.loader.exec_module(VOICE)


class Failure(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Turn:
    """Cancel the in-flight local provider connection, even with no first token."""
    def __init__(self):
        self.stopped = threading.Event()
        self.conn = None
        self.socket = None

    def cancel(self):
        self.stopped.set()
        self.break_connection()

    def break_connection(self):
        sock = self.socket or (self.conn and self.conn.sock)
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def check(self):
        if self.stopped.is_set():
            raise Failure(409, "Response stopped.")


def messages(obj):
    history, prompt = obj.get("history"), obj.get("message")
    if set(obj) != {"id", "message", "history"} or not isinstance(history, list) or len(history) > 8 or len(history) % 2:
        raise Failure(400, "Chat context is invalid.")
    result = [{"role": "system", "content": SYS}]
    for i, row in enumerate(history + [{"role": "user", "content": prompt}]):
        expected = "assistant" if i % 2 else "user"
        if not isinstance(row, dict) or set(row) != {"role", "content"} or row["role"] != expected:
            raise Failure(400, "Chat context is invalid.")
        value = row["content"]
        if not isinstance(value, str) or not value.strip():
            raise Failure(400, "Enter a nonempty message.")
        result.append({"role": expected, "content": value.strip()})
    try:
        sizes = [len(row["content"].encode()) for row in result[1:]]
    except UnicodeError:
        raise Failure(400, "Message text is not valid Unicode.") from None
    if sizes[-1] > TEXT_LIMIT:
        raise Failure(400, "This message is too long for the local model.")
    # Retain prior pairs together, preferentially the newest, to bound input size.
    while len(result) > 2 and sum(sizes) > TEXT_LIMIT:
        del sizes[:2]
        del result[1:3]
    return result


class LocalModel:
    def __init__(self, port):
        self.port = port

    def complete(self, rows, turn, emit=None):
        conn = turn.conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=PROVIDER_DEADLINE + 1)
        expired = threading.Event()

        def expire():
            expired.set()
            turn.break_connection()

        timer = threading.Timer(PROVIDER_DEADLINE, expire)
        timer.daemon = True
        timer.start()

        def check():
            turn.check()
            if expired.is_set():
                raise Failure(504, "The local model timed out. You can retry.")

        fallback = "Qwen3.5 4B is unavailable. No AI reply was generated."
        try:
            # Explicit connection lets Stop close it while the request is in flight.
            conn.connect()
            turn.socket = conn.sock
            check()
            params = {"model": MODEL, "stream": emit is not None, "messages": rows, "max_tokens": 256,
                      "temperature": 0.3, "chat_template_kwargs": {"enable_thinking": False}}
            conn.request("POST", "/v1/chat/completions", json.dumps(params, ensure_ascii=False).encode(),
                         {"Content-Type": "application/json"})
            r = conn.getresponse()
            check()
            if r.status == 429:
                raise Failure(429, "The local model is finishing another turn. Retry shortly.")
            if r.status != 200:
                raise ValueError
            if emit is not None:
                return self.read_stream(r, check, emit)
            raw = r.read(WIRE_LIMIT + 1)
            check()
            if len(raw) > WIRE_LIMIT:
                raise ValueError
            data = json.loads(raw)
            choice = data["choices"][0]["message"]
            if data["model"] != MODEL or choice["role"] != "assistant":
                raise ValueError
            reply = choice["content"]
            if not isinstance(reply, str):
                raise ValueError
            reply = reply.rsplit("</think>", 1)[-1].split("<think>", 1)[0].strip()
            if not reply or len(reply) > ANSWER_LIMIT:
                raise ValueError
            reply.encode()
            return {"reply": reply, "model": MODEL}
        except (OSError, ValueError, TypeError, KeyError, IndexError, http.client.HTTPException):
            check()
            raise Failure(503, fallback) from None
        finally:
            timer.cancel()
            conn.close()
            turn.conn = None
            turn.socket = None


    @staticmethod
    def read_stream(response, check, emit):
        if (response.headers.get_content_type() != "text/event-stream"
                or response.getheader("X-Oxygen-Main-Response") != "1"):
            raise Failure(503, "The local provider does not support verified live deltas.")
        total = count = 0
        pieces = []
        while True:
            check()
            line = response.readline(SSE_LINE_LIMIT + 1)
            total += len(line)
            if not line or total > WIRE_LIMIT or len(line) > SSE_LINE_LIMIT or not line.endswith(b"\n"):
                raise Failure(502, "The model stream ended before a completed reply.")
            if line in (b"\n",b"\r\n"):
                continue
            if not line.startswith(b"data: "):
                raise ValueError
            value = line[6:].rstrip(b"\r\n")
            if value == b"[DONE]":
                check()
                reply = "".join(pieces).strip()
                if not reply:
                    raise ValueError
                return {"reply": reply, "model": MODEL}
            data = json.loads(value)
            if data["model"] != MODEL:
                raise ValueError
            piece = data["choices"][0]["delta"].get("content")
            if not isinstance(piece, str):
                raise ValueError
            if not piece:
                continue
            count += len(piece)
            if count > ANSWER_LIMIT:
                raise ValueError
            piece.encode()
            pieces.append(piece)
            emit(piece)


class Chat:
    def __init__(self, complete):
        self.complete = complete
        self.active = {}
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(2)

    def act(self, op, data, emit=None):
        try:
            ident = data["id"]
            ref = uuid.UUID(ident)
            if ref.version != 4 or str(ref) != ident:
                raise ValueError
        except (KeyError, ValueError, TypeError, AttributeError):
            raise Failure(400, "Invalid request identifier.") from None
        if op == "cancel":
            if set(data) != {"id"}:
                raise Failure(400, "Invalid cancel request.")
            with self.lock:
                t = self.active.get(ident)
            if t:
                t.cancel()
            return {"stopped": bool(t)}
        rows = messages(data)
        if not self.slots.acquire(blocking=False):
            raise Failure(429, "The local model is busy. Retry shortly.")
        t = Turn()
        try:
            with self.lock:
                if ident in self.active:
                    raise Failure(409, "This request is already active.")
                self.active[ident] = t
            result = self.complete(rows, t, emit) if emit else self.complete(rows, t)
            t.check()
            return result
        finally:
            with self.lock:
                if self.active.get(ident) is t:
                    self.active.pop(ident)
            self.slots.release()


class Handler(VOICE.Handler):
    def reply(self, code, data, mime="application/json", extra=None):
        if code == 200 and mime == "text/html" and b'<script src="./scripts/oxygen-text-chat.js" defer></script>' in data:
            meta = f'<meta name="oxygen-text-chat-origin" content="{self.server.origin}">'.encode()
            if getattr(self.server, "chat_provider", "local") == "groq":
                meta += f'<meta name="oxygen-text-chat-model" content="{GROQ_MODEL}">'.encode()
            data = data.replace(b"</head>", meta + b"</head>", 1)
            if self.server.mic is None:
                # Preserve Mic code on disk; no microphone requests without an attached Whisper runtime.
                data = data.replace(b'<meta name="oxygen-whisper-mic-origin" content="' + self.server.origin.encode() + b'">', b"", 1)
        return super().reply(code, data, mime, extra)

    def do_GET(self):
        if self.path == "/oxygen/whisper/status" and self.server.mic is None:
            if self.allowed():
                self.reply(503, {"error": "Whisper is not connected in this text-only test."})
            return
        return super().do_GET()

    do_HEAD = do_GET

    def do_POST(self):
        if not self.path.startswith("/oxygen/chat/"):
            if self.server.mic is None:
                if self.allowed():
                    self.reply(503, {"error": "Whisper is not connected in this text-only test."})
                return
            return super().do_POST()
        if not self.allowed():
            return
        if self.headers.get_all("Origin") != [self.server.origin] or self.headers.get_all("Sec-Fetch-Site") not in (None, ["same-origin"]):
            return self.reply(403, {"error": "Only the exact preview origin may send chat requests."})
        op = self.path.removeprefix("/oxygen/chat/")
        if op not in {"turn", "cancel", "stream"}:
            return self.reply(404, {"error": "Not found."})
        if getattr(self.server, "chat_provider", "local") == "groq" and op != "cancel":
            if op != "stream" or self.headers.get_all("X-Oxygen-Cloud-Chat") != ["groq"]:
                return self.reply(403, {"error": "Allow Groq for this tab before sending a chat."})
        try:
            n = self.headers.get_all("Content-Length") or []
            if self.headers.get_all("Transfer-Encoding") or len(n) != 1 or not n[0].isascii() or not n[0].isdigit() or len(n[0]) > 6:
                raise Failure(400, "Invalid request length.")
            size = int(n[0])
            if not 0 < size <= LIMIT:
                raise Failure(413, "The request is too large.")
            if self.headers.get_content_type() != "application/json":
                raise Failure(415, "Expected JSON.")
            body = self.rfile.read(size)
            if len(body) != size:
                raise Failure(400, "Incomplete request.")
            obj = json.loads(body)
            if not isinstance(obj, dict):
                raise ValueError
            if op == "stream":
                return self.stream(obj)
            result = self.server.chat.act(op, obj)
            return self.reply(200, result)
        except Failure as e:
            return self.reply(e.status, {"error": str(e)})
        except OSError:
            return self.reply(408, {"error": "Incomplete request."})
        except (ValueError, UnicodeError, RecursionError):
            return self.reply(400, {"error": "Invalid JSON."})


    def stream(self, obj):
        opened = False

        def line(record):
            nonlocal opened
            if not opened:
                self.close_connection = True
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control", "no-store, no-transform")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()
                opened = True
            self.wfile.write(json.dumps(record, ensure_ascii=False).encode() + b"\n")
            self.wfile.flush()

        try:
            final = self.server.chat.act("turn", obj, emit=lambda delta: line({"delta": delta}))
            line({"done": final})
        except (Failure, ProviderError) as e:
            if not opened:
                return self.reply(e.status, {"error": str(e)})
            try:
                line({"error": str(e)})
            except OSError:
                pass
        except OSError:
            pass  # The reader closed; Chat's finally releases the model slot.


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", default=8779, type=int)
    p.add_argument("--model-port", default=8778, type=int)
    p.add_argument("--chat-provider", choices=("local", "groq"), default="local")
    p.add_argument("--allow-external-chat", action="store_true",
                   help="Explicit operator opt-in to send chat turns to Groq. Not a hosting approval.")
    p.add_argument("--with-mic", action="store_true", help="Enable the existing local Whisper backend.")
    p.add_argument("--mic-model", choices=VOICE.MODEL_IDS, default="large-v3")
    p.add_argument("--mic-device", choices=("cuda", "cpu"), default="cuda")
    p.add_argument("--mic-model-dir", type=Path, help="Required with --with-mic. No implicit download.")
    a = p.parse_args()
    if a.with_mic and not a.mic_model_dir:
        p.error("--with-mic requires a trusted local --mic-model-dir.")
    if not 1 <= a.model_port <= 65535 or not 0 <= a.port <= 65535 or a.port == a.model_port:
        p.error("Specify distinct valid gateway and model ports.")
    if a.chat_provider == "groq" and not a.allow_external_chat:
        p.error("External chat is off. Groq requires explicit operator opt-in.")
    try:
        # Do not even look up a Groq secret unless the operator opted into this provider.
        chat_model = (GroqAdapter(os.getenv("OXYGEN_GROQ_API_KEY")) if a.chat_provider == "groq"
                      else LocalModel(a.model_port))
    except ProviderError as e:
        p.error(str(e))
    whisper = VOICE.Whisper(a.mic_model, a.mic_device, a.mic_model_dir) if a.with_mic else None
    with ThreadingHTTPServer(("127.0.0.1", a.port), Handler) as srv:
        VOICE.configure(srv, ROOT / "before-login", whisper, a.mic_model)
        if not whisper:
            srv.mic.close()
            srv.mic = None
        srv.chat_provider = a.chat_provider
        srv.chat = Chat(chat_model.complete)
        print(f"Private Oxygen text chat: {srv.origin}", flush=True)
        try:
            srv.serve_forever()
        finally:
            if srv.mic:
                srv.mic.close()


if __name__ == "__main__":
    main()
