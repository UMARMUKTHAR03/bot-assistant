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

    def test_edit_keeps_previous_runs_and_identity(self):
        self.jobs.add_task("Old title","Old instructions",interval_minutes=5)
        self.assertEqual(self.due(),1)
        item=self.jobs.toggle_task(1,False)[0]
        row=self.jobs.edit_task(item["id"],item["revision"],"New","New instructions",kind="reminder",interval_minutes=0,next_run_at=item["nextRunAt"])[0]
        self.assertEqual((row["id"],row["runs"],row["lastRunAt"],row["enabled"]),(item["id"],item["runs"],item["lastRunAt"],False))
        self.assertEqual((row["kind"],row["intervalMinutes"],row["nextRunAt"]),("reminder",0,item["nextRunAt"]))
        with self.assertRaisesRegex(ValueError,"changed"):
            self.jobs.edit_task(item["id"],item["revision"],"Lost update","Old",kind="summary",interval_minutes=0,next_run_at=item["nextRunAt"])

    def test_edit_while_running_drops_outdated_answer_even_if_due_time_unchanged(self):
        self.jobs.add_task("Summary","Before edit",kind="summary")
        def edit(*_args,**_kwargs):
            item=self.jobs.list_tasks()[0]
            self.jobs.edit_task(item["id"],item["revision"],"Summary","After edit",kind="summary",interval_minutes=0,next_run_at=item["nextRunAt"])
            return "Out-of-date answer"
        with patch.object(self.chat.adapter,"reply",side_effect=edit):
            self.assertEqual(self.due(),0)
        self.assertEqual(self.chat.history(),[])
        self.assertEqual(self.jobs.list_tasks()[0]["runs"],[])
        self.assertEqual(self.jobs.list_tasks()[0]["prompt"],"After edit")

    def test_edit_input_validation_leaves_stored_task_unchanged(self):
        item=self.jobs.add_task("Title","Message")[0]
        base=dict(task_id=item["id"],revision=item["revision"],title="Title",prompt="Message",kind="summary",interval_minutes=0,next_run_at=item["nextRunAt"])
        for delta in ({"title":""},{"prompt":"x"*501},{"interval_minutes":True},{"interval_minutes":-1},{"next_run_at":"2099-01-01T00:00:00Z"},{"next_run_at":"2030-01-01T00:00:00"},{"kind":"other"},{"task_id":2**63}):
            with self.subTest(delta=delta),self.assertRaises(ValueError):
                self.jobs.edit_task(**{**base,**delta})
        self.assertEqual(self.jobs.list_tasks()[0],item)

    def test_stale_task_generation_cannot_resurrect_reset_prompts(self):
        old=self.chat.state.generation
        task=self.jobs.add_task("Private prior task","Private prior prompt",generation=old)[0]
        self.chat.state.change({"action":"delete","confirmation":"DELETE"})
        current=self.chat.state.generation
        self.assertNotEqual(current,old)
        for call in (lambda:self.jobs.add_task("Old","Restore prior text",generation=old),
                     lambda:self.jobs.edit_task(task["id"],task["revision"],"Old","Restore prior text",kind="reminder",interval_minutes=0,next_run_at=task["nextRunAt"],generation=old),
                     lambda:self.jobs.toggle_task(task["id"],True,generation=old),
                     lambda:self.jobs.delete_task(task["id"],generation=old),
                     lambda:self.jobs.run_due_once(generation=old)):
            with self.assertRaisesRegex(ValueError,"session changed"):call()
        self.assertEqual(self.jobs.list_tasks(),[])
        self.jobs.add_task("New","Current request",generation=current)
        self.assertEqual(self.jobs.list_tasks()[0]["title"],"New")
