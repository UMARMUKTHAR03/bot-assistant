"""Default-off Groq streaming transport. Invoked only by the reviewed gateway."""
import http.client
import json
import re
import ssl
import threading

HOST = "api.groq.com"
PATH = "/openai/v1/chat/completions"
MODEL = "qwen/qwen3.8-27b"
DEADLINE = 35
WIRE_LIMIT = 131072
LINE_LIMIT = 16384
ANSWER_LIMIT = 6000


class ProviderError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


GENERIC = "Groq chat is unavailable. No completed reply was generated."


def default_connection(*, host, port, timeout, context):
    return http.client.HTTPSConnection(host, port, timeout=timeout, context=context)


def payload(rows):
    if (not isinstance(rows, list) or len(rows) < 2 or len(rows) > 10
            or rows[0]["role"] != "system" or rows[-1]["role"] != "user"):
        raise ProviderError(400, "Chat context was not valid.")
    if sum(len(row["content"].encode()) for row in rows[1:]) > 8000:
        raise ProviderError(400, "Chat context is too long for this preview.")
    return json.dumps({
        "model": MODEL, "messages": rows, "stream": True,
        "reasoning_effort": "none", "reasoning_format": "hidden",
        "max_completion_tokens": 256, "temperature": 0.3,
    }, ensure_ascii=False).encode()


class VisibleText:
    # Official hidden reasoning shouldn't contain raw tags. Fail closed even if a
    # provider response begins to split a raw marker across several delta events.
    MARKERS = ("<think", "</think")

    def __init__(self, emit):
        self.emit = emit
        self.text = ""
        self.tail = ""

    def _flush(self, text):
        if text:
            text.encode()
            if len(self.text) + len(text) > ANSWER_LIMIT:
                raise ProviderError(502, GENERIC)
            self.text += text
            self.emit(text)

    def add(self, piece):
        full = self.tail + piece
        low = full.lower()
        if any(marker in low for marker in self.MARKERS):
            raise ProviderError(502, GENERIC)
        keep = max((n for marker in self.MARKERS for n in range(1, len(marker))
                    if low.endswith(marker[:n])), default=0)
        self.tail = full[-keep:] if keep else ""
        self._flush(full[:-keep] if keep else full)

    def reply(self):
        self._flush(self.tail)
        if not self.text.strip():
            raise ProviderError(502, GENERIC)
        return {"reply": self.text.strip(), "model": MODEL}


def events(response, check):
    """Read bounded SSE data events, one potentially multi-line event at a time."""
    seen = 0
    pending = []
    payload_size = 0
    while True:
        check()
        raw = response.readline(LINE_LIMIT + 1)
        seen += len(raw)
        if not raw or seen > WIRE_LIMIT or len(raw) > LINE_LIMIT or not raw.endswith(b"\n"):
            raise ProviderError(502, "Groq's stream ended before a completed reply.")
        line = raw.rstrip(b"\r\n")
        if not line:
            if pending:
                yield b"\n".join(pending)
            pending = []
            payload_size = 0
        elif line.startswith(b"data:"):
            value = line[5:]
            if value.startswith(b" "):
                value = value[1:]
            payload_size += len(value)
            if payload_size > LINE_LIMIT:
                raise ProviderError(502, GENERIC)
            pending.append(value)
        elif not line.startswith((b":", b"event:", b"id:", b"retry:")):
            raise ProviderError(502, GENERIC)


class GroqAdapter:
    def __init__(self, credential, conn_factory=default_connection):
        if not isinstance(credential, str) or not re.fullmatch(r"[A-Za-z0-9_\-]{12,256}", credential):
            raise ProviderError(503, "Groq chat is not configured on the server.")
        self._credential = credential
        self._conn_factory = conn_factory

    def complete(self, rows, turn, emit=None):
        if emit is None:
            raise ProviderError(400, "Groq chat in this preview supports only the streaming route.")
        body = payload(rows)
        conn = None
        expired = threading.Event()

        def expire():
            expired.set()
            turn.break_connection()

        timer = threading.Timer(DEADLINE, expire)
        timer.daemon = True

        def check():
            turn.check()
            if expired.is_set():
                raise ProviderError(504, "Groq took too long. No completed reply was recorded.")

        try:
            check()
            conn = self._conn_factory(host=HOST, port=443, timeout=DEADLINE + 1,
                                      context=ssl.create_default_context())
            turn.conn = conn
            timer.start()
            conn.connect()
            turn.socket = conn.sock
            check()
            conn.request("POST", PATH, body, {
                "Authorization": "Bearer " + self._credential,
                "Accept": "text/event-stream",
                "Content-Type": "application/json",
                "Cache-Control": "no-store",
            })
            r = conn.getresponse()
            check()
            if r.status == 429:
                raise ProviderError(429, "Groq's quota or rate limit was reached. You can retry later.")
            # Do not follow redirects, parse provider error bodies, or retry automatically.
            if r.status != 200 or r.headers.get_content_type() != "text/event-stream":
                raise ProviderError(503, GENERIC)
            visible = VisibleText(emit)
            finished = None
            for raw in events(r, check):
                if raw == b"[DONE]":
                    check()
                    if not finished:
                        raise ProviderError(502, GENERIC)
                    result=visible.reply()
                    if finished=="length":result["truncated"]=True
                    return result
                data = json.loads(raw)
                if data.get("error") or data.get("model") != MODEL:
                    raise ProviderError(502, GENERIC)
                choices = data.get("choices")
                if choices == []:  # possible terminal usage event; never disclose usage metadata
                    continue
                if not isinstance(choices, list) or len(choices) != 1 or finished:
                    raise ProviderError(502, GENERIC)
                choice = choices[0]
                if choice.get("index") != 0:
                    raise ProviderError(502, GENERIC)
                delta = choice.get("delta")
                if not isinstance(delta, dict) or delta.get("role") not in (None, "assistant"):
                    raise ProviderError(502, GENERIC)
                if delta.get("tool_calls") or delta.get("function_call"):
                    raise ProviderError(502, GENERIC)
                piece = delta.get("content")
                if piece is not None:
                    if not isinstance(piece, str):
                        raise ProviderError(502, GENERIC)
                    visible.add(piece)  # never emit reasoning, usage, IDs, or other fields
                finish = choice.get("finish_reason")
                if finish is not None:
                    if finish not in ("stop", "length"):
                        raise ProviderError(502, GENERIC)
                    finished = finish
        except (ValueError, TypeError, AttributeError, KeyError, IndexError, OSError, http.client.HTTPException):
            check()
            raise ProviderError(503, GENERIC) from None
        finally:
            timer.cancel()
            if conn:
                conn.close()
            turn.conn = None
            turn.socket = None
