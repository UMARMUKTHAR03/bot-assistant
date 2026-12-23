"""Privacy, persistence, search, feedback and effort selection."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app import Chat
from backend import conversations
from backend.model import EmbeddedAdapter, HybridRouterAdapter, MockAdapter


class ConversationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.adapter = Mock(wraps=MockAdapter())
        self.chat = Chat(Path(directory.name) / "account.db", self.adapter)
        self.state = self.chat.state
        self.exchange = [{"role": "user", "content": "A question"},
                         {"role": "assistant", "content": "A Straße near the café"}]

    def test_save_search_archive_and_lock(self):
        cid = conversations.save_temporary(self.state, self.exchange)
        self.assertEqual([m["content"] for m in self.chat.history(cid)],
                         [m["content"] for m in self.exchange])
        self.state.update_conversation_meta(cid, archived=True)
        result, = conversations.search(self.state, "STRASSE")
        self.assertEqual(result["id"], cid)
        self.assertTrue(result["archived"])
        self.assertIn("café", result["excerpt"])
        self.assertEqual(conversations.search(self.state, "question")[0]["title"], "A question")
        self.state.update_conversation_meta(cid, locked=True)
        self.assertFalse(conversations.search(self.state, "question"))
        self.assertFalse(conversations.search(self.state, "café"))

    def test_invalid_transcript_does_not_create_chat(self):
        for data in [None, [], self.exchange[:1], self.exchange[::-1],
                     [*self.exchange, self.exchange[0], {"role": "assistant", "content": " "}]]:
            with self.assertRaises(ValueError):
                conversations.save_temporary(self.state, data)
        self.assertEqual(conversations.usage(self.state)["chats"], 0)

    def test_temporary_memory_requires_opt_in_and_never_saves_automatically(self):
        self.state.change_memory({"action": "save", "note": "Orchids are purple"})
        self.state.update_config({"ui_prefs": '{"personality":"Brief","temporaryPersonalized":true}'})
        self.chat.turn("Orchids", thread_id="__temp__")
        self.assertNotIn("memory", self.adapter.reply.call_args.kwargs)
        self.assertFalse(self.adapter.reply.call_args.kwargs["instructions"])
        self.chat.turn("Orchids", thread_id="__temp__", personalized=True)
        self.assertIn("Brief", self.adapter.reply.call_args.kwargs["instructions"])
        self.assertEqual(self.adapter.reply.call_args.kwargs["memory"], ["Orchids are purple"])
        self.assertEqual(conversations.usage(self.state)["messages"], 0)
        self.assertFalse(conversations.search(self.state, "orchids"))

    def test_usage_and_vote_switch(self):
        cid = conversations.save_temporary(self.state, self.exchange)
        mid = self.chat.history(cid)[1]["id"]
        self.assertEqual(self.chat.toggle_reaction(mid, "👍"), ["👍"])
        self.assertEqual(self.chat.toggle_reaction(mid, "👎"), ["👎"])
        self.assertEqual(self.chat.toggle_reaction(mid, "👎"), [])
        usage = conversations.usage(self.state)
        self.assertEqual(usage["messages"], 2)
        self.assertEqual(sum(usage["days"].values()), 1)

    def test_embedded_recap_uses_completed_answers_in_order(self):
        model = EmbeddedAdapter()
        self.assertIsNone(model.call_recap([]))
        self.assertEqual(model.call_recap([{"assistant":"It is Tuesday. More details."},
                                           {"assistant":"Paris."}, {"assistant":"Paris."}]),
                         "It is Tuesday. Paris.")

    def test_effort_override_and_voice(self):
        router = HybridRouterAdapter("local", self.state.get_config)
        message = [{"role": "user", "content": "Write about birds. " * 30}]
        with patch.object(router, "_active", return_value=(self.adapter, {"reasoning": "fast"})):
            events = []
            router.reply(message, progress=events.append)
            self.assertIn({"effort": "medium"}, events)
            self.state.update_config({"ui_prefs": '{"autoEffort":false}'})
            events.clear()
            router.reply(message, progress=events.append)
            self.assertIn({"effort": "fast"}, events)
            events.clear()
            router.reply(message, progress=events.append, voice_call=True)
            self.assertFalse(any("effort" in e for e in events))
