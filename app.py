"""Serve the local assistant and persist its messages in SQLite."""

import argparse
import json
import shutil
import socket
import sqlite3
import wave
from contextlib import closing
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from select import select
from threading import Lock

from model import DEFAULT_MODEL, MockAdapter, ModelError, OllamaAdapter
from transcribe import (
    MAX_AUDIO_BYTES, MAX_PREVIEW_BYTES, MAX_SECONDS, MIN_SIGNAL_PEAK, PREVIEW_SECONDS,
    PREVIEW_TIMEOUT, PreviewUnavailable, TestTranscriptionAdapter, TranscriptionCancelled,
    TranscriptionError, TranscriptionJobs, WhisperAdapter, validate_audio,
)


ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
MAX_MESSAGE_LENGTH = 8_000
MAX_REQUEST_BYTES = 64 * 1024
STATIC_ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/chat.js": ("chat.js", "text/javascript; charset=utf-8"),
    "/mic.js": ("mic.js", "text/javascript; charset=utf-8"),
    "/mic-capture.js": ("mic-capture.js", "text/javascript; charset=utf-8"),
}


class Chat:
    def __init__(self, database, adapter):
        self.database = database
        self.adapter = adapter
        self.turn_lock = Lock()
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL
                )
                """
            )

    def history(self):
        with closing(sqlite3.connect(self.database)) as connection:
            return [
                {"role": role, "content": content}
                for role, content in connection.execute(
                    "SELECT role, content FROM messages ORDER BY id"
                )
            ]

    def turn(self, content):
        user = {"role": "user", "content": content}
        with self.turn_lock:
            history = self.history()
            assistant = {"role": "assistant", "content": self.adapter.reply([*history, user])}
            with closing(sqlite3.connect(self.database)) as connection, connection:
                connection.executemany(
                    "INSERT INTO messages (role, content) VALUES (:role, :content)",
                    (user, assistant),
                )
        return [*history, user, assistant]


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args, chat, transcriber, **kwargs):
        self.chat = chat
        self.transcription = transcriber
        super().__init__(*args, **kwargs)

    def do_GET(self):
        if not self._is_local():
            return
        if self.path in STATIC_ROUTES:
            filename, content_type = STATIC_ROUTES[self.path]
            self._send(HTTPStatus.OK, (ROOT / "web" / filename).read_bytes(), content_type)
        elif self.path == "/api/status":
            self._json(HTTPStatus.OK, self.chat.adapter.status())
        elif self.path == "/api/mic":
            self._json(HTTPStatus.OK, {
                **self.transcription.adapter.status(), "maxSeconds": MAX_SECONDS,
                "previewSeconds": PREVIEW_SECONDS, "previewTimeout": PREVIEW_TIMEOUT,
            })
        elif self.path == "/api/history":
            try:
                self._json(HTTPStatus.OK, {"messages": self.chat.history()})
            except sqlite3.Error as exc:
                self._database_error(exc)
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})

    def do_POST(self):
        if not self._is_local():
            return
        if self.path in ("/api/transcribe", "/api/transcribe/preview"):
            self._transcribe(preview=self.path.endswith("/preview"))
            return
        if self.path != "/api/chat":
            self._json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})
            return
        if self.headers.get_content_type() != "application/json":
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected a JSON request."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if size > MAX_REQUEST_BYTES:
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "The request is too large."})
            return
        try:
            if size <= 0:
                raise ValueError
            message = json.loads(self.rfile.read(size)).get("message")
            if not isinstance(message, str) or not message.strip():
                raise ValueError
            message = message.strip()
            message.encode("utf-8")
        except (AttributeError, RecursionError, ValueError):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "Enter a message to send."})
            return
        if len(message) > MAX_MESSAGE_LENGTH:
            self._json(HTTPStatus.BAD_REQUEST, {"error": f"Use at most {MAX_MESSAGE_LENGTH:,} characters."})
            return

        try:
            messages = self.chat.turn(message)
        except ModelError as exc:
            self._json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
        except sqlite3.Error as exc:
            self._database_error(exc)
        else:
            self._json(HTTPStatus.OK, {"messages": messages})

    def _transcribe(self, *, preview):
        if not self.transcription.adapter.status()["ready"]:
            self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Local microphone transcription is not configured."})
            return
        if self.headers.get_content_type() != "audio/wav":
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected microphone audio in WAV format."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        limit = MAX_PREVIEW_BYTES if preview else MAX_AUDIO_BYTES
        if size > limit:
            seconds = PREVIEW_SECONDS if preview else MAX_SECONDS
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": f"Use at most {seconds} seconds of audio."})
            return
        try:
            if size <= 44:
                raise ValueError
            audio = self.rfile.read(size)
            if len(audio) != size:
                return
            signal = validate_audio(audio)
        except ConnectionError:
            return
        except (EOFError, ValueError, wave.Error):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "Invalid microphone WAV. Expected 16 kHz, 16-bit mono PCM."})
            return
        try:
            if signal["peak"] < MIN_SIGNAL_PEAK:
                payload = {"outcome": "no-signal", "audio": signal}
            else:
                text = self.transcription.transcribe(audio, self._client_disconnected, preview=preview)
                payload = {
                    "outcome": "transcript" if text else "no-speech", "text": text, "audio": signal,
                }
        except PreviewUnavailable as exc:
            payload = {"outcome": str(exc)}
        except TranscriptionError as exc:
            self._send_transcription(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
            return
        except TranscriptionCancelled:
            return
        self._send_transcription(HTTPStatus.OK, payload)

    def _send_transcription(self, status, payload):
        try:
            self._json(status, payload)
        except ConnectionError:
            pass

    def _client_disconnected(self):
        try:
            readable, _, _ = select([self.connection], [], [], 0)
            return bool(readable) and not self.connection.recv(1, socket.MSG_PEEK)
        except OSError:
            return True

    def _is_local(self):
        port = self.server.server_port
        host = HOST if port == 80 else f"{HOST}:{port}"
        origin = self.headers.get("Origin")
        if self.headers.get_all("Host") == [host] and origin in (None, f"http://{host}"):
            return True
        self._json(HTTPStatus.FORBIDDEN, {"error": f"Open the app at http://{host}/."})
        return False

    def _database_error(self, exc):
        self.log_error("SQLite error: %s", exc)
        self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Could not access the local chat history."})

    def _json(self, status, payload):
        self._send(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

    def _send(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Permissions-Policy", "microphone=(self)")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        self.end_headers()
        self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser(description="Run the local browser assistant.")
    parser.add_argument("--mock", action="store_true", help="Use a simulated model.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Ollama model tag.")
    parser.add_argument("--port", type=int, default=8000, help="Local HTTP port (0 for a free port).")
    parser.add_argument("--database", type=Path, help="Override the SQLite database path.")
    parser.add_argument("--mic-test", action="store_true", help="Return a simulated microphone transcript.")
    parser.add_argument("--whisper-exe", type=Path, help="Local whisper-cli.exe path.")
    parser.add_argument("--whisper-model", type=Path, help="Local multilingual whisper.cpp model path.")
    args = parser.parse_args()

    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    database_name = "assistant-mock.sqlite3" if args.mock else "assistant.sqlite3"
    adapter = MockAdapter() if args.mock else OllamaAdapter(args.model)
    chat = Chat(args.database or ROOT / database_name, adapter)
    whisper_exe = args.whisper_exe or Path(shutil.which("whisper-cli") or ROOT / "whisper" / "whisper-cli.exe")
    whisper_model = args.whisper_model or ROOT / "models" / "ggml-base.bin"
    transcriber = (
        TestTranscriptionAdapter() if args.mic_test
        else WhisperAdapter(whisper_exe.resolve(), whisper_model.resolve())
    )
    handler = partial(Handler, chat=chat, transcriber=TranscriptionJobs(transcriber))
    with ThreadingHTTPServer((HOST, args.port), handler) as server:
        print(f"Open http://{HOST}:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
