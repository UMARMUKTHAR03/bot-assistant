import base64
import tempfile
import unittest
from pathlib import Path

from app import Chat
from backend.assistant_state import AssistantState
from tests.test_avatar import sample_png


class Adapter:
    def __init__(self):
        self.calls = []

    def reply(self, messages, **options):
        self.calls.append((messages, options))
        latest = messages[-1]
        if latest.get("attachments"):
            return "Read: " + latest["attachments"][0]["name"]
        return "Reply: " + latest["content"]


class IdentityAndEditTests(unittest.TestCase):
    def test_identity_saves_name_and_avatar_together_and_persists(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            db = Path(directory) / "identity.sqlite3"
            state = AssistantState(db)
            updated = state.change({
                "action": "identity",
                "name": "Dot",
                "avatar": "custom",
                "image": base64.b64encode(sample_png()).decode(),
            })
            self.assertEqual(updated["name"], "Dot")
            self.assertEqual(updated["avatar"], "custom")
            self.assertTrue(updated["customAvatar"])
            reloaded = AssistantState(db).profile()
            self.assertEqual(reloaded["name"], "Dot")
            self.assertEqual(reloaded["avatar"], "custom")
            with self.assertRaises(ValueError):
                state.change({"action": "identity", "name": "   ", "avatar": "cloud"})

    def test_resubmit_with_reused_attachments_keeps_prior_history_untouched(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            db = Path(directory) / "edit.sqlite3"
            chat = Chat(db, Adapter())
            first = chat.turn("Summarize this", [{"name": "doc.txt", "content": "Secret notes"}])
            original_id = first[0]["id"]
            second = chat.turn("Unrelated question")
            edited = chat.turn("Give one sentence", reuse_attachments_from=original_id)
            self.assertEqual(len(edited), 6)
            self.assertEqual(edited[0]["content"], "Summarize this")
            self.assertEqual(edited[2]["content"], "Unrelated question")
            self.assertEqual(edited[4]["content"], "Give one sentence")
            self.assertEqual(edited[4]["attachments"], [{"name": "doc.txt"}])
            self.assertEqual(edited[5]["content"], "Read: doc.txt")
