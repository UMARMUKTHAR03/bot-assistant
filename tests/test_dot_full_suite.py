import http.client
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from uuid import uuid4
from unittest.mock import patch

import httpx

from PIL import Image

from app import HOST, Chat, Handler, local_personal_keys_allowed
from backend.assistant_state import AssistantState
from backend.connectors import plugin_catalog, send_slack_message
from backend.model import HybridRouterAdapter, detect_auto_memory
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.tts_engine import tts_capabilities


class DummyAdapter:
    def status(self):
        return {"ready": True, "message": "Dummy ready"}

    def warmup(self):
        pass

    def reply(self, messages, **options):
        return f"Dummy reply: {messages[-1]['content']}"

    def call_recap(self, exchanges):
        return "Discussed topics."


class DotFullBackendTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd()))
        self.db = Path(folder) / "dot_full.sqlite3"
        self.chat = Chat(self.db, DummyAdapter())
        handler = partial(Handler, chat=self.chat, transcriber=TranscriptionJobs(TestTranscriptionAdapter()))
        self.server = ThreadingHTTPServer((HOST, 0), handler)
        self.server.local_personal_keys = local_personal_keys_allowed(HOST, {})
        self.port = self.server.server_port
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.chat.browser.close)
        self.addCleanup(self.chat.scheduler.stop)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def _req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection(HOST, self.port, timeout=45)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            return resp.status, dict(resp.getheaders()), resp.read()
        finally:
            conn.close()

    def _post(self, path, payload):
        st, hdrs, raw = self._req(
            "POST", path, body=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}
        )
        return st, hdrs, raw

    def test_conversations_isolation_auto_memory_and_call_transcript(self):
        st, _, raw = self._post("/api/conversations", {"action": "create", "title": "New chat", "mode": "chat"})
        self.assertEqual(st, 200)
        created = json.loads(raw)["created"]
        tid = created["id"]

        # Send in child thread with explicit memory cue
        st, _, raw = self._post("/api/chat", {"message": "Remember that my favorite IDE is VS Code", "threadId": tid})
        self.assertEqual(st, 200)
        child_msgs = json.loads(raw)["messages"]
        self.assertEqual(len(child_msgs), 2)

        # Pinned 'dot' thread remains empty while child thread kept its messages
        self.assertEqual(self.chat.history("dot"), [])
        self.assertEqual(len(self.chat.history(tid)), 2)

        # Auto-memory saved the preference
        mems = self.chat.state.memories()
        self.assertTrue(any("VS Code" in m["note"] for m in mems))

        # Voice call in 'dot' thread -> end call -> fetch /api/calls/<session> transcript
        session_id = str(uuid4())
        turn_id = str(uuid4())
        st, _, _ = self._post("/api/chat", {"message": "Hello Dot", "voice": {"session": session_id, "turn": turn_id}, "threadId": "dot"})
        self.assertEqual(st, 200)
        st, _, _ = self._post("/api/call-end", {
            "session": session_id, "generation": 0, "duration": 12,
            "voice": 1, "typed": 0, "completedVoiceTurns": [turn_id], "threadId": "dot",
        })
        self.assertEqual(st, 200)
        st, _, raw = self._req("GET", f"/api/calls/{session_id}")
        self.assertEqual(st, 200)
        transcript = json.loads(raw)
        self.assertEqual(len(transcript["messages"]), 2)
        self.assertEqual(transcript["messages"][0]["content"], "Hello Dot")

    def test_settings_masking_hybrid_router_and_scheduler(self):
        st, _, raw = self._post("/api/settings", {
            "provider": "gemini",
            "gemini_api_key": "secret-test-key-9876",
            "gemini_model": "gemini-2.5-flash",
            "search_provider": "tavily",
            "search_api_key": "tvly-secret-1234",
        })
        self.assertEqual(st, 200)
        body = json.loads(raw)
        self.assertNotIn("secret-test-key-9876", json.dumps(body))
        self.assertTrue(body["config"]["gemini_api_key_configured"])
        self.assertEqual(body["config"]["gemini_api_key_preview"], "••••9876")

        router = HybridRouterAdapter("qwen3:1.7b", self.chat.state.get_config)
        # Exercise the router without sending the synthetic credential to a live provider.
        with patch("backend.model.httpx.get", return_value=httpx.Response(
            200, json={"name":"models/gemini-2.5-flash"})) as metadata:
            result = router.status()
        self.assertEqual(result["provider"], "gemini")
        self.assertTrue(result["ready"])
        metadata.assert_called_once()

        # Scheduler due task posts proactive message to 'dot' thread
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute(
                """INSERT INTO scheduled_tasks (title, prompt, kind, interval_minutes, next_run_at, enabled, created_at)
                   VALUES ('Standup', 'Join team sync', 'reminder', 0, '2020-01-01T00:00:00+00:00', 1, '2020-01-01T00:00:00+00:00')"""
            )
        ran = self.chat.scheduler.run_due_once()
        self.assertEqual(ran, 1)
        dot_msgs = self.chat.history("dot")
        self.assertTrue(any("Standup" in m["content"] and "Join team sync" in m["content"] for m in dot_msgs))

    def test_tts_and_slack_validation(self):
        # Local voices depend on the installed speech engine.
        self._post("/api/settings", {"tts_mode": "local"})
        st, hdrs, wav_bytes = self._post("/api/tts", {"text": "Hello from Slash voice engine."})
        self.assertEqual(st, 200)
        self.assertEqual(hdrs.get("Content-Type"), "audio/wav")
        self.assertGreater(len(wav_bytes), 44)

        st_ta, _, err_raw = self._post("/api/tts", {"text": "வணக்கம் நண்பா"})
        if "ta" in tts_capabilities()["localLanguages"]:
            self.assertEqual(st_ta, 200)
            self.assertEqual(err_raw[:4], b"RIFF")
            self.assertGreater(len(err_raw), 44)
        else:
            self.assertEqual(st_ta, 422)
            self.assertIn("Tamil", json.loads(err_raw)["error"])

        with self.assertRaises(ValueError):
            send_slack_message("", "Hello")

        # Real plugin catalog reflects honest state
        catalog = plugin_catalog({}, scheduler_count=2, browser_active=False, tts_caps={"localLanguages": ["en"]})
        self.assertEqual(len(catalog), 5)

    def test_live_dot_browser_navigation_screenshot_and_takeover(self):
        target = f"http://{HOST}:{self.port}/manifest.webmanifest"
        st, _, raw = self._post("/api/browser", {"action": "navigate", "url": target})
        self.assertEqual(st, 200, raw[:300])
        status = json.loads(raw)
        self.assertTrue(status["active"])

        st_img, hdrs, jpeg = self._req("GET", "/api/browser/frame.jpg")
        self.assertEqual(st_img, 200)
        self.assertEqual(hdrs.get("Content-Type"), "image/jpeg")
        with Image.open(io.BytesIO(jpeg)) as img:
            self.assertEqual(img.size, (1024, 640))

        st_ctrl, _, raw_ctrl = self._post("/api/browser", {"action": "control", "control": "user"})
        self.assertEqual(st_ctrl, 200)
        self.assertEqual(json.loads(raw_ctrl)["control"], "user")

        st_read, _, raw_read = self._post("/api/browser", {"action": "read"})
        self.assertEqual(st_read, 200)
        self.assertIn("Chat TPG", json.loads(raw_read)["text"])

    def test_conversation_pin_lock_archive_space_and_preview_transcribe(self):
        import struct
        import wave

        st, _, created_raw = self._post("/api/conversations", {"action": "create", "title": "Study Notes"})
        self.assertEqual(st, 200)
        tid = json.loads(created_raw)["created"]["id"]

        # Pin, move to space, and lock
        self._post("/api/conversations", {"action": "pin", "id": tid, "pinned": True})
        self._post("/api/conversations", {"action": "move", "id": tid, "space": "University"})
        st_lock, _, conv_raw = self._post("/api/conversations", {"action": "lock", "id": tid, "locked": True})
        self.assertEqual(st_lock, 200)
        meta = next(c for c in json.loads(conv_raw)["conversations"] if c["id"] == tid)
        self.assertTrue(meta["pinned"])
        self.assertTrue(meta["locked"])
        self.assertEqual(meta["space"], "University")

        # Locked chat blocks new turns (409) and blocks deletion (400)
        st_chat, _, _ = self._post("/api/chat", {"message": "Blocked?", "threadId": tid})
        self.assertEqual(st_chat, 409)
        st_del, _, _ = self._post("/api/conversations", {"action": "delete", "id": tid})
        self.assertEqual(st_del, 400)

        # Archive & Unlock & Delete
        st_arch, _, arch_raw = self._post("/api/conversations", {"action": "archive", "id": tid, "archived": True})
        self.assertEqual(st_arch, 200)
        arch_meta = next(c for c in json.loads(arch_raw)["conversations"] if c["id"] == tid)
        self.assertTrue(arch_meta["archived"])
        self._post("/api/conversations", {"action": "lock", "id": tid, "locked": False})
        st_del_ok, _, _ = self._post("/api/conversations", {"action": "delete", "id": tid})
        self.assertEqual(st_del_ok, 200)

        # Live streaming preview endpoint (/api/transcribe/preview)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(struct.pack("<16000h", *([900, -900] * 8000)))
        st_prev, _, raw_prev = self._req(
            "POST",
            "/api/transcribe/preview",
            body=buf.getvalue(),
            headers={"Content-Type": "audio/wav"},
        )
        self.assertEqual(st_prev, 200)
        prev_data = json.loads(raw_prev)
        self.assertEqual(prev_data["outcome"], "transcript")
        self.assertTrue(prev_data["text"].strip())

    def test_draft_thread_inplace_edit_versions_timestamps_context_and_image_gen(self):
        from backend.model import relevant_history

        # 1. Context retention for multi-turn movie scene follow-up
        hist = [
            {"role": "user", "content": "tell about scene"},
            {"role": "assistant", "content": "Which movie scene would you like me to describe?"},
            {"role": "user", "content": "tamil movie"},
            {"role": "assistant", "content": "Could you share which Tamil movie you mean?"},
        ]
        kept = relevant_history([*hist, {"role": "user", "content": "scene tamil movie"}])
        self.assertGreaterEqual(len(kept), 4)

        # 2. Draft __draft__ thread creation only when first prompt is sent
        st_d, _, raw_d = self._post("/api/chat", {"message": "First draft message", "threadId": "__draft__"})
        self.assertEqual(st_d, 200)
        d_payload = json.loads(raw_d)
        new_tid = d_payload["threadId"]
        self.assertNotIn(new_tid, ("dot", "__draft__"))
        msgs = d_payload["messages"]
        self.assertEqual(len(msgs), 2)
        self.assertTrue(msgs[0].get("createdAt"))
        user_id = msgs[0]["id"]

        # 3. In-place edit adds version 2 without adding extra prompt rows, and switches 1 <-> 2
        st_e, _, raw_e = self._post(
            "/api/chat", {"message": "Edited draft prompt", "threadId": new_tid, "editMessageId": user_id}
        )
        self.assertEqual(st_e, 200)
        e_msgs = json.loads(raw_e)["messages"]
        self.assertEqual(len(e_msgs), 2)
        self.assertEqual(e_msgs[0]["content"], "Edited draft prompt")
        self.assertEqual(e_msgs[0]["versionCount"], 2)
        self.assertEqual(e_msgs[0]["activeVersion"], 2)

        st_v1, _, raw_v1 = self._post("/api/messages/version", {"messageId": user_id, "version": 1})
        self.assertEqual(st_v1, 200)
        v1_msgs = json.loads(raw_v1)["messages"]
        self.assertEqual(v1_msgs[0]["content"], "First draft message")
        self.assertEqual(v1_msgs[0]["activeVersion"], 1)

        # 4. Offline hybrid image generation returns real downloadable PNG card
        st_img, _, raw_img = self._post(
            "/api/chat", {"message": "Generate an image of a calm blue ocean sunset poster", "threadId": new_tid}
        )
        self.assertEqual(st_img, 200)
        img_msgs = json.loads(raw_img)["messages"]
        files = img_msgs[-1].get("files") or []
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0]["mime"], "image/png")
        st_dl, hdrs_dl, png_bytes = self._req("GET", f"/api/files/{files[0]['id']}?inline=1")
        self.assertEqual(st_dl, 200)
        self.assertEqual(hdrs_dl.get("Content-Type"), "image/png")
        with Image.open(io.BytesIO(png_bytes)) as im:
            self.assertEqual(im.size, (1024, 640))
