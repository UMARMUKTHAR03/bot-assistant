"""Offline history search tests across both supported DB interfaces."""
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import Chat
from backend import conversations, storage
from backend.model import MockAdapter


class PortableHistoryTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = Chat(root / "fixture.sqlite3", MockAdapter()).state
        self.other = Chat(root / "other.sqlite3", MockAdapter()).state

    def seed(self, state, title, bodies, *, archived=False, locked=False):
        tid = state.create_conversation(title)["id"]
        with closing(sqlite3.connect(state.database)) as db, db:
            db.executemany("INSERT INTO messages(thread_id,role,content,voice_session) VALUES(?,'assistant',?,?)",
                           [(tid, text, session) for text, session in bodies])
            db.execute("UPDATE conversations SET archived=?,locked=? WHERE id=?", (archived,locked,tid))
        return tid

    def test_owner_lock_archive_voice_and_latest_unicode_excerpt_on_both_adapters(self):
        before = "ß" * 110
        tid = self.seed(self.state, "Archive", [("First apple",None),(before + " Apple café Σ Tamil தமிழ்",None),
                                               ("AppLe vocal", "call-only")], archived=True)
        self.seed(self.state,"hidden APPLE",[("hidden apple",None)],locked=True)
        self.seed(self.other,"Other account",[("different apple",None)])
        only_title = self.seed(self.state,"APPLE title only",[("Voiced Apple", "call-only")])
        self.seed(self.state,"Voiced only",[("secret apple","call-only")])
        unicode_id = self.seed(self.state,"More",[("Straße, ﬃ and Αθήνα",None)])
        deleted = self.seed(self.state,"Removed",[("apple",None)])
        self.state.delete_conversation(deleted)
        for wrap in (False,True):
            def connect(path):
                raw = sqlite3.connect(path)
                return storage.Connection(raw) if wrap else raw
            with self.subTest(remote_interface=wrap), patch.object(storage,"connect",side_effect=connect):
                results={r["id"]:r for r in conversations.search(self.state,"APPLE")}
                self.assertEqual(set(results),{tid,only_title})
                self.assertTrue(results[tid]["archived"])
                self.assertEqual(results[tid]["excerpt"], "ß"*31 + " Apple café Σ Tamil தமிழ்")
                self.assertIsNone(results[only_title]["excerpt"])
                for key in ("STRASSE","FFI","ΑΘΉΝΑ"):
                    self.assertEqual([r["id"] for r in conversations.search(self.state,key)],[unicode_id])
                for key in ("தமிழ்","CAFÉ","σ"):
                    self.assertIn(tid,[r["id"] for r in conversations.search(self.state,key)])

    def test_pagination_and_result_limit_on_remote_interface(self):
        tids=[self.seed(self.state,f"Match {i}",[]) for i in range(55)]
        latest = tids[-1]
        with closing(sqlite3.connect(self.state.database)) as db,db:
            db.execute("INSERT INTO messages(thread_id,role,content) VALUES(?,'user','word Match')",(latest,))
            # Many nonmatching non-ASCII rows must not hide a genuine older hit.
            db.executemany("INSERT INTO messages(thread_id,role,content) VALUES(?,'assistant','தமிழ்')",[(latest,)]*41)
        with patch.object(storage,"connect",side_effect=lambda p: storage.Connection(sqlite3.connect(p))):
            result=conversations.search(self.state,"MATCH")
        self.assertEqual([r["id"] for r in result], list(reversed(tids))[:50])
        self.assertEqual(result[0]["excerpt"],"word Match")
