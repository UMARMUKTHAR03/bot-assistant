import io
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from socket import SHUT_RDWR
from threading import Event
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from app import Chat
from backend.model import ModelError, OllamaAdapter, VoiceTurnCancelled


class Adapter:
    def __init__(self):
        self.context = []

    def reply(self, messages, **options):
        self.context = [message["content"] for message in messages]
        return "Answer about " + self.context[-1]


class VoiceHistoryTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd()))
        self.database = Path(directory) / "call-test.sqlite3"
        self.adapter = Adapter()
        self.chat = Chat(self.database, self.adapter)

    def test_hidden_voice_context_and_call_recap_survive_reload(self):
        session = str(uuid4())
        complete = str(uuid4())
        interrupted = str(uuid4())
        self.chat.turn("Typed first")
        self.chat.turn("Spoken first", voice=(session, complete))
        self.chat.turn("Spoken second", voice=(session, interrupted))
        self.assertIn("Answer about Spoken first", self.adapter.context)
        self.chat.state.record_call_end({
            "session": session, "generation": 0, "duration": 20, "voice": 1, "typed": 0,
            "completedVoiceTurns": [complete],
        })
        recap_session, turns, exchanges = self.chat.state.next_call_recap()
        self.assertEqual(recap_session, session)
        self.assertEqual(exchanges, [{"user": "Spoken first", "assistant": "Answer about Spoken first"}])
        self.chat.state.finish_call_recap(session, turns, "Saved recap")
        self.chat.turn("Typed later")
        self.assertNotIn("Spoken first", self.adapter.context)
        self.chat.turn("New call", voice=(str(uuid4()), str(uuid4())))
        self.assertNotIn("Spoken second", self.adapter.context)

        restored = Chat(self.database, self.adapter)
        self.assertEqual([item["content"] for item in restored.history()], [
            "Typed first", "Answer about Typed first", "Typed later", "Answer about Typed later",
        ])
        card, = restored.state.call_cards()
        self.assertEqual((card["after"], card["voice"], card["recap"]), (2, 1, "Saved recap"))
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM messages").fetchone(), (10,))

    def test_interrupted_reply_retains_only_a_transcript(self):
        session,turn=str(uuid4()),str(uuid4())
        self.chat.state.record_call_end(dict(session=session,generation=0,duration=3,voice=0,typed=0,
            interrupted=dict(user="Hello",assistant="Hi.",turn=turn)))
        lines=self.chat.state.call_transcript(session)["messages"]
        self.assertEqual([line["content"] for line in lines],["Hello","Hi."])
        self.assertFalse(self.chat.history())
        self.assertTrue(all(line["interrupted"] for line in lines))

    def test_discard_late_voice_result_and_requests_for_an_ended_call(self):
        session, turn = str(uuid4()), str(uuid4())
        ended = {"session": session, "generation": 0, "duration": 10, "voice": 0, "typed": 0}

        def late_reply(*args, **kwargs):
            self.chat.state.record_call_end(ended)
            return "Late reply"

        with patch.object(self.adapter, "reply", side_effect=late_reply) as reply:
            with self.assertRaises(VoiceTurnCancelled):
                self.chat.turn("Interrupted", voice=(session, turn))
            with self.assertRaises(VoiceTurnCancelled):
                self.chat.turn("Stale request", voice=(session, str(uuid4())))
            self.assertEqual(reply.call_count, 1)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM messages").fetchone(), (0,))

    def test_cancelled_calls_feed_read_does_not_block_the_next_call(self):
        self.chat.state.change({"action": "online-research", "enabled": True})
        started, release, cancelled = Event(), Event(), Event()

        def slow_feed(*args):
            started.set()
            if not release.wait(3):
                raise AssertionError("The feed fixture was never released.")
            return []

        with patch("app.find_sources", side_effect=slow_feed), ThreadPoolExecutor(max_workers=2) as worker:
            previous = worker.submit(self.chat.turn, "Latest cricket news", voice=(str(uuid4()), str(uuid4())),
                                     disconnected=cancelled.is_set)
            try:
                self.assertTrue(started.wait(2))
                cancelled.set()
                new = worker.submit(self.chat.turn, "A new call", voice=(str(uuid4()), str(uuid4())))
                self.assertEqual(new.result(timeout=1)["reply"], "Answer about A new call")
            finally:
                release.set()
            with self.assertRaises(VoiceTurnCancelled):
                previous.result(timeout=2)


class VoiceModelTests(unittest.TestCase):
    def test_stream_times_speakable_content_and_ignores_reasoning(self):
        records = [
            {"message": {"thinking": "Never returned", "content": ""}},
            {"message": {"content": "A full sentence. "}},
            {"message": {"content": "Another sentence."}},
            {"done": True},
        ]
        for early in (True, False):
            with self.subTest(early=early):
                progress = []
                body = io.BytesIO(b"".join(json.dumps(record).encode() + b"\n" for record in records))
                result = OllamaAdapter._read_voice_reply(
                    body, progress.append, lambda: False, perf_counter(), early=early,
                )
                self.assertEqual(result["message"]["content"], "A full sentence. Another sentence.")
                self.assertIn("modelFirstMs", progress[0])
                self.assertGreaterEqual(progress[-1]["modelCompleteMs"], progress[0]["modelFirstMs"])
                self.assertEqual([item["fragment"] for item in progress if "fragment" in item],
                                 ["A full sentence. ", "Another sentence."] if early else [])

    def test_incomplete_stream_is_not_a_completed_reply(self):
        events = io.BytesIO(b'{"message":{"content":"A partial word"}}\n')
        with self.assertRaises(ModelError):
            OllamaAdapter._read_voice_reply(events, lambda _: None, lambda: False, perf_counter(), early=True)

    def test_cancellation_shuts_down_a_blocked_model_request(self):
        started, cancelled, closed = Event(), Event(), Event()

        def wait_for_response():
            started.set()
            if not closed.wait(2):
                raise AssertionError("The cancelled Ollama socket stayed open.")
            raise ConnectionError

        with patch("backend.model.HTTPConnection") as connection, ThreadPoolExecutor(max_workers=1) as worker:
            connection.return_value.getresponse.side_effect = wait_for_response
            connection.return_value.sock.shutdown.side_effect = lambda _: closed.set()
            future = worker.submit(
                OllamaAdapter("qwen3:1.7b").reply,
                [{"role": "user", "content": "A voice question"}],
                progress=lambda _: None, cancelled=cancelled.is_set,
            )
            self.assertTrue(started.wait(2))
            cancelled.set()
            with self.assertRaises(VoiceTurnCancelled):
                future.result(timeout=2)
            connection.return_value.sock.shutdown.assert_called_once_with(SHUT_RDWR)
            self.assertIs(json.loads(connection.return_value.request.call_args.args[2])["think"], False)
