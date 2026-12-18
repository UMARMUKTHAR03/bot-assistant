from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from app import Chat
from backend.assistant_state import AssistantUnavailable
from backend.model import OllamaAdapter, ReplyCancelled
from backend.research import FEED_HOST, FEEDS, fetch_feed, find_sources, parse_feed, terms, topic_for


def feed(*, date=None):
    date = date or format_datetime(datetime.now(timezone.utc) - timedelta(hours=2))
    return f"""<rss><channel>
        <item><title>India wins the cricket final</title><description>India beat Australia by five runs.</description>
        <link>https://www.bbc.com/sport/cricket/articles/example</link><pubDate>{date}</pubDate></item>
        <item><title>Ignore this link</title><link>https://www.bbc.com.example.org/sport/fixture</link>
        <pubDate>{date}</pubDate></item>
        <item><title>Undated report</title><link>https://www.bbc.com/news/undated</link></item>
        </channel></rss>""".encode()


class Adapter:
    def __init__(self):
        self.calls = []

    def reply(self, messages, **options):
        self.calls.append((messages, options))
        return "A model reply."


class AssistantFlowTests(unittest.TestCase):
    def test_memory_edit_forget_and_related_context(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            database = Path(directory) / "disposable.sqlite3"
            adapter = Adapter()
            chat = Chat(database, adapter)
            chat.state.change_memory({"action": "save", "note": "நூலகம் opens at nine."})
            chat.state.change_memory({"action": "save", "note": "I wrote a few sentences about a greenhouse."})
            item = chat.state.change_memory({"action": "save", "note": "My bicycle is green."})[0]
            self.assertEqual(chat.history(), [])
            chat.state.change_memory({"action": "save", "id": item["id"], "note": "My bicycle is silver."})
            chat = Chat(database, adapter)
            chat.turn("என் bicycle நிறம் என்ன?")
            self.assertEqual(adapter.calls[-1][1]["memory"], ["My bicycle is silver."])
            with self.assertRaises(ValueError):
                chat.state.change_memory({"action": "save", "note": "x" * 601})
            chat.state.change_memory({"action": "forget", "id": item["id"]})
            chat.turn("What about my bicycle?")
            self.assertNotIn("memory", adapter.calls[-1][1])
            chat.turn("நூலகம் எப்போது திறக்கும்?")
            self.assertEqual(adapter.calls[-1][1]["memory"], ["நூலகம் opens at nine."])
            chat.turn("Give a few sentences about cricket.")
            self.assertNotIn("memory", adapter.calls[-1][1])

    def test_sources_are_real_dated_records_and_requests_are_fixed(self):
        self.assertEqual(topic_for("இன்றைய cricket score என்ன?"), "cricket")
        self.assertEqual(terms("இன்றைய cricket செய்திகள் என்ன? தமிழில் பதில்."), set())
        self.assertEqual(topic_for("What is the latest news?"), "news")
        self.assertIsNone(topic_for("Explain the rules of cricket"))
        self.assertIsNone(topic_for("How do you score runs in cricket?"))
        self.assertEqual(topic_for("Who won the cricket final?"), "cricket")
        self.assertEqual(len(parse_feed(feed())), 1)
        self.assertEqual(parse_feed(b"<!DOCTYPE rss><rss/>"), [])
        with patch("backend.research.HTTPSConnection") as transport:
            connection = transport.return_value
            response = connection.getresponse.return_value
            response.status = 200
            response.read.return_value = feed()
            articles = find_sources("cricket", "latest cricket score India")
            self.assertEqual(len(articles), 1)
            transport.assert_called_once_with(FEED_HOST, timeout=6)
            connection.request.assert_called_once_with(
                "GET", FEEDS["cricket"], headers={"Accept": "application/rss+xml, application/xml"}
            )
            self.assertEqual(find_sources("cricket", "latest cricket score private-needle"), [])
            response.status = 302
            self.assertEqual(fetch_feed("news"), b"")

    def test_opt_in_offline_and_saved_links_for_text_and_voice(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            database = Path(directory) / "disposable.sqlite3"
            adapter = Adapter()
            chat = Chat(database, adapter)
            with patch("backend.research.fetch_feed", return_value=feed()) as fetch:
                result = chat.turn("What's today's cricket score?")
                self.assertIn("Enable Online research", result[-1]["content"])
                self.assertNotIn("sources", result[-1])
                self.assertEqual(adapter.calls, [])
                fetch.assert_not_called()
                chat.state.change({"action": "online-research", "enabled": True})
                result = chat.turn("latest cricket score India", voice=("session", "turn"))
                self.assertEqual(result["sources"][0]["publisher"], "BBC")
                self.assertIn("published", result["sources"][0])
                self.assertEqual(adapter.calls[-1][1]["articles"][0]["detail"], "India beat Australia by five runs.")
                fetch.assert_called_once_with("cricket")
                fetch.return_value = b""
                result = chat.turn("இன்றைய கிரிக்கெட் செய்திகள் என்ன?")
                self.assertIn("ஆதாரங்களை", result[-1]["content"])
                self.assertNotIn("sources", result[-1])
                self.assertEqual(len(adapter.calls), 1)
            restored = Chat(database, adapter)
            self.assertEqual(len(restored.history()), 4)
            with closing(sqlite3.connect(database)) as connection:
                encoded, = connection.execute("SELECT sources FROM messages WHERE voice_turn = 'turn' AND role = 'assistant'").fetchone()
            self.assertEqual(json.loads(encoded)[0]["url"], "https://www.bbc.com/sport/cricket/articles/example")
            self.assertTrue(restored.state.profile()["onlineResearch"])

    def test_model_links_are_supplied_by_app(self):
        adapter = OllamaAdapter("qwen3:1.7b")
        with patch.object(adapter, "_request", return_value={"message": {"content": "See https://made-up.example/"}}) as request:
            reply = adapter.reply([{"role": "user", "content": "Latest cricket news"}], articles=parse_feed(feed()))
            self.assertNotIn("made-up", reply)
            call = request.call_args.args[2]
            self.assertFalse(any("https://www.bbc" in message["content"] for message in call["messages"]))
            self.assertIn("datedFeedExcerpts", call["messages"][-1]["content"])

    def test_standalone_replies_exclude_stale_history_and_followups_keep_context(self):
        adapter = OllamaAdapter("qwen3:1.7b")
        earlier = [
            {"role": "user", "content": "My old project is a greenhouse controller."},
            {"role": "assistant", "content": "For that project, renew the sensor battery."},
        ]
        with patch.object(adapter, "_request", return_value={"message": {"content": "A reply."}}) as request:
            adapter.reply([*earlier, {"role": "user", "content": "How are you?"}])
            payload = request.call_args.args[2]
            self.assertEqual([item["role"] for item in payload["messages"]], ["system", "user"])
            self.assertIs(payload["think"], False)
            self.assertGreater(payload["options"]["num_predict"], 0)
            adapter.reply([*earlier, {"role": "user", "content": "How do I check that battery?"}])
            self.assertEqual(request.call_args.args[2]["messages"][1:-1], earlier)
            adapter.reply([*earlier, {"role": "user", "content": "What is my old project?"}])
            self.assertEqual(request.call_args.args[2]["messages"][1:-1], earlier)

    def test_generation_limit_keeps_only_complete_sentences(self):
        adapter = OllamaAdapter("qwen3:1.7b")
        bounded = {"message": {"content": "A complete answer. A partial next"}, "done_reason": "length"}
        with patch.object(adapter, "_request", return_value=bounded):
            reply = adapter.reply([{"role": "user", "content": "Tell me a fact."}])
        self.assertEqual(reply, "A complete answer.")


class TypedSendTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd()))
        self.database = Path(folder) / "typed.sqlite3"
        self.adapter = Adapter()
        self.chat = Chat(self.database, self.adapter)
        self.turn_id = str(uuid4())

    def test_saved_send_retry_survives_reload_and_reuses_the_original_pair(self):
        self.chat.turn("A legacy message")
        files = [{"name": "note.txt", "content": "Keep this text."}]
        saved = self.chat.turn("Sent once", files, request_id=self.turn_id)
        self.assertEqual(saved[-2]["requestId"], self.turn_id)
        restored = Chat(self.database, Adapter())
        self.assertEqual(restored.turn("Sent once", files, request_id=self.turn_id), saved)
        self.assertEqual(restored.adapter.calls, [])
        with self.assertRaises(AssistantUnavailable):
            restored.turn("Different message", files, request_id=self.turn_id)
        self.assertEqual(restored.history(), saved)

    def test_two_overlapping_posts_for_the_same_id_use_one_model_reply(self):
        started, release = Event(), Event()

        def answer(*args, **options):
            started.set()
            if not release.wait(5):
                raise AssertionError("The test did not release generation.")
            return "Only one reply."

        with patch.object(self.adapter, "reply", side_effect=answer) as reply, ThreadPoolExecutor(2) as worker:
            first = worker.submit(self.chat.turn, "Once", request_id=self.turn_id)
            try:
                self.assertTrue(started.wait(5))
                second = worker.submit(self.chat.turn, "Once", request_id=self.turn_id)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=5), second.result(timeout=5))
            self.assertEqual(reply.call_count, 1)
        self.assertEqual(len(self.chat.history()), 2)

    def test_disconnected_turn_cannot_save_a_late_result(self):
        disconnected = Event()

        def late_reply(*args, **options):
            disconnected.set()
            return "A late result."

        with patch.object(self.adapter, "reply", side_effect=late_reply):
            with self.assertRaises(ReplyCancelled):
                self.chat.turn("Retry me", request_id=self.turn_id, disconnected=disconnected.is_set)
        self.assertEqual(self.chat.history(), [])
        saved = self.chat.turn("Retry me", request_id=self.turn_id)
        self.assertEqual([item["content"] for item in saved], ["Retry me", "A model reply."])
