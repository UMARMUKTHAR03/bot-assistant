import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import Chat
from backend.model import MockAdapter


class TaskTests(unittest.TestCase):
    def setUp(self):
        d=self.enterContext(tempfile.TemporaryDirectory())
        self.chat=Chat(Path(d)/'tasks.sqlite3',MockAdapter())
        self.jobs=self.chat.scheduler
        self.addCleanup(self.chat.browser.close)

    def due(self):
        with sqlite3.connect(self.chat.database) as db:
            db.execute("UPDATE scheduled_tasks SET next_run_at='2000-01-01T00:00:00+00:00'")
        return self.jobs.run_due_once()

    def test_retry_and_recovery(self):
        self.jobs.add_task("Research","Election",kind="research")
        for expected in ("Retry","Retry","Failed"):
            self.assertEqual(self.due(),1)
            self.assertEqual(self.jobs.list_tasks()[0]["runs"][0]["status"],expected)
        self.assertFalse(self.jobs.list_tasks()[0]["enabled"])
        self.assertEqual(len(self.chat.history()),1)

    def test_monitor_deduplicates(self):
        self.chat.state.change({"action":"online-research","enabled":True})
        self.jobs.add_task("News","AI",kind="monitor",interval_minutes=5)
        with patch("app.find_sources",return_value=[dict(title="Example",url="https://example.com")]):
            self.due()
            self.assertEqual(self.jobs.run_due_once(),0)
            self.due()
        self.assertEqual(len(self.chat.history()),1)
        self.assertEqual(self.jobs.list_tasks()[0]["runs"][0]["status"],"Unchanged")

    def test_cancel_during_run(self):
        self.jobs.add_task("Summary","Summarize",kind="summary")
        def stop(*args,**kwargs):
            self.jobs.delete_task(1)
            return "Ignored"
        with patch.object(self.chat.adapter,"reply",side_effect=stop):
            self.assertEqual(self.due(),0)
        self.assertEqual(self.chat.history(),[])
