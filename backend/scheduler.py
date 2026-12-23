"""SQLite-backed background scheduler for Dot reminders and recurring tasks."""

import json
import hashlib
from threading import Lock
from backend.assistant_state import record_activity
import sqlite3
from backend import storage
from contextlib import closing
from datetime import datetime, timedelta, timezone
from threading import Event, Thread


def _revision(values):
    """Optimistic concurrency marker; not an authentication token."""
    return hashlib.sha256(json.dumps(list(values),ensure_ascii=False).encode()).hexdigest()


class DotScheduler:
    def __init__(self, database, state, on_due=None):
        self.database = database
        self.state = state
        self.on_due = on_due
        self._busy = Lock()
        self._stop = Event()
        self._wake = Event()
        with self.state.lock, closing(storage.connect(self.database)) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS scheduled_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'reminder',
                    interval_minutes INTEGER NOT NULL DEFAULT 0,
                    next_run_at TEXT NOT NULL,
                    last_run_at TEXT,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """
            )

            conn.execute("""CREATE TABLE IF NOT EXISTS task_runs(
                id INTEGER PRIMARY KEY, task INTEGER NOT NULL, occurred TEXT NOT NULL,
                status TEXT NOT NULL, detail TEXT NOT NULL)""")
            conn.execute("CREATE INDEX IF NOT EXISTS task_lookup ON task_runs(task,id)")
            conn.execute("""CREATE TRIGGER IF NOT EXISTS delete_task_runs AFTER DELETE ON scheduled_tasks
                BEGIN DELETE FROM task_runs WHERE task=OLD.id; END""")

    def list_tasks(self):
        with self.state.lock, closing(storage.connect(self.database)) as conn:
            rows = conn.execute(
                """SELECT id, title, prompt, kind, interval_minutes, next_run_at, last_run_at, enabled, created_at
                   FROM scheduled_tasks ORDER BY enabled DESC, next_run_at ASC"""
            ).fetchall()
            return [
                {
                    "id": tid,
                    "title": title,
                    "prompt": prompt,
                    "kind": kind,
                    "intervalMinutes": interval,
                    "nextRunAt": next_run,
                    "lastRunAt": last_run,
                    "createdAt": created,
                    "enabled": bool(enabled),
                    "revision": _revision((tid,title,prompt,kind,interval,next_run,last_run,enabled)),
                    "runs": [{"time":stamp,"status":status,"detail":detail}
                             for stamp,status,detail in conn.execute(
                                 "SELECT occurred,status,detail FROM task_runs WHERE task=? ORDER BY id DESC LIMIT 10",(tid,))],
                }
                for tid, title, prompt, kind, interval, next_run, last_run, enabled, created in rows
            ]

    def _check_generation(self,generation):
        # Caller holds the same workspace state lock used by destructive reset.
        # Legacy local/API callers without this optional marker remain supported.
        if generation is not None and (type(generation) is not int or generation!=self.state.generation):
            raise ValueError("Assistant session changed. Reopen Scheduled and try again.")

    def add_task(self, title, prompt, *, delay_minutes=5, interval_minutes=0, kind="reminder",generation=None):
        clean_title = " ".join(str(title or "").split())[:100]
        clean_prompt = " ".join(str(prompt or "").split())[:500]
        if not clean_title or not clean_prompt:
            raise ValueError("Enter a reminder title and message.")
        delay = max(1, min(525_600, int(delay_minutes)))
        interval = max(0, min(525_600, int(interval_minutes)))
        if kind not in ("reminder", "summary", "research", "monitor"):
            raise ValueError("Choose a supported scheduled task.")
        if kind == "reminder" and interval:
            kind = "recurring"
        now = datetime.now(timezone.utc)
        next_run = (now + timedelta(minutes=delay)).isoformat()
        with self.state.lock, closing(storage.connect(self.database)) as conn, conn:
            self._check_generation(generation)
            conn.execute(
                """INSERT INTO scheduled_tasks (title, prompt, kind, interval_minutes, next_run_at, enabled, created_at)
                   VALUES (?, ?, ?, ?, ?, 1, ?)""",
                (clean_title, clean_prompt, kind, interval, next_run, now.isoformat()),
            )
        self._wake.set()
        return self.list_tasks()

    def edit_task(self, task_id, revision, title, prompt, *, kind, interval_minutes, next_run_at,generation=None):
        if type(task_id) is not int or not (0 < task_id <= 2**63-1) or not isinstance(revision,str):
            raise ValueError("Choose a saved task to edit.")
        if not isinstance(title,str) or not isinstance(prompt,str):
            raise ValueError("Enter a task title and instructions.")
        title, prompt = " ".join(title.split()), " ".join(prompt.split())
        if not 0 < len(title) <= 100 or not 0 < len(prompt) <= 500:
            raise ValueError("Use a title of 1–100 characters and instructions of 1–500 characters.")
        if type(interval_minutes) is not int or not 0 <= interval_minutes <= 525600:
            raise ValueError("Use a repeat interval of 0 to 525600 whole minutes.")
        if kind not in ("reminder","summary","research","monitor"):
            raise ValueError("Choose a supported scheduled task.")
        if kind == "reminder" and interval_minutes:
            kind = "recurring"
        if not isinstance(next_run_at,str) or len(next_run_at)>64:
            raise ValueError("Choose a valid next run.")
        with self.state.lock, closing(storage.connect(self.database)) as conn, conn:
            self._check_generation(generation)
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT id,title,prompt,kind,interval_minutes,next_run_at,last_run_at,enabled FROM scheduled_tasks WHERE id=?",(task_id,)).fetchone()
            if row is None:
                raise ValueError("Scheduled task not found.")
            if revision != _revision(row):
                raise ValueError("This task changed. Reopen it before editing.")
            if next_run_at != row[5]:
                try:
                    due = datetime.fromisoformat(next_run_at)
                    if due.tzinfo is None: raise ValueError()
                    due = due.astimezone(timezone.utc)
                    if not timedelta(0) < due-datetime.now(timezone.utc) <= timedelta(days=365): raise ValueError()
                except (ValueError, OverflowError):
                    raise ValueError("Choose a future time within one year.") from None
                next_run_at = due.isoformat()
            conn.execute("UPDATE scheduled_tasks SET title=?,prompt=?,kind=?,interval_minutes=?,next_run_at=? WHERE id=?",
                         (title,prompt,kind,interval_minutes,next_run_at,task_id))
        self._wake.set()
        return self.list_tasks()

    def toggle_task(self, task_id, enabled=None,*,generation=None):
        with self.state.lock, closing(storage.connect(self.database)) as conn, conn:
            self._check_generation(generation)
            row = conn.execute("SELECT enabled FROM scheduled_tasks WHERE id = ?", (int(task_id),)).fetchone()
            if row is None:
                raise ValueError("Scheduled task not found.")
            next_val = (0 if row[0] else 1) if enabled is None else int(bool(enabled))
            conn.execute("UPDATE scheduled_tasks SET enabled = ? WHERE id = ?", (next_val, int(task_id)))
        return self.list_tasks()

    def delete_task(self, task_id,*,generation=None):
        with self.state.lock, closing(storage.connect(self.database)) as conn, conn:
            self._check_generation(generation)
            conn.execute("DELETE FROM scheduled_tasks WHERE id = ?", (int(task_id),))
        return self.list_tasks()

    def run_due_once(self,*,generation=None):
        # One active executor per workspace. Work stays due on crash until the
        # message and schedule advance commit in the same SQLite transaction.
        if not self._busy.acquire(blocking=False):
            return 0
        try:
            now = datetime.now(timezone.utc).isoformat()
            with self.state.lock, closing(storage.connect(self.database)) as conn:
                self._check_generation(generation)
                jobs = conn.execute("""SELECT id,title,prompt,kind,interval_minutes,next_run_at
                    FROM scheduled_tasks WHERE enabled=1 AND next_run_at<=? ORDER BY next_run_at""",(now,)).fetchall()
            return sum(self._execute(job) for job in jobs)
        finally:
            self._busy.release()

    def _execute(self, job):
        tid,title,prompt,kind,interval,due = job
        def valid(conn):
            return conn.execute("""SELECT 1 FROM scheduled_tasks,assistant_profile
                WHERE scheduled_tasks.id=? AND next_run_at=? AND enabled=1 AND paused=0
                AND scheduled_tasks.title=? AND scheduled_tasks.prompt=? AND scheduled_tasks.kind=? AND interval_minutes=?""",
                (tid,due,title,prompt,kind,interval)).fetchone()
        with closing(storage.connect(self.database)) as db:
            if not valid(db):
                return 0
        try:
            body, sources = self.on_due(tid,title,prompt,kind)
            failed = False
        except Exception:
            body, sources, failed = "", [], True
        with self.state.lock, closing(storage.connect(self.database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not valid(db):
                return 0
            now = datetime.now(timezone.utc)
            timestamp = now.isoformat()
            history = db.execute("SELECT status,detail FROM task_runs WHERE task=? ORDER BY id DESC LIMIT 3",(tid,)).fetchall()
            retry = 0
            for status,_ in history:
                if status != "Retry":
                    break
                retry += 1
            retrying = failed and retry < 2
            status = "Retry" if retrying else "Failed" if failed else "Completed"
            detail = "Check model and research availability." if failed else body[:500]
            if kind == "monitor" and not failed and history and history[0][1]==detail:
                status = "Unchanged"
            db.execute("INSERT INTO task_runs(task,occurred,status,detail) VALUES(?,?,?,?)",(tid,timestamp,status,detail))
            db.execute("DELETE FROM task_runs WHERE task=? AND id NOT IN (SELECT id FROM task_runs WHERE task=? ORDER BY id DESC LIMIT 100)",(tid,tid))
            delay = (2**retry) if retrying else interval
            db.execute("UPDATE scheduled_tasks SET next_run_at=?, last_run_at=?, enabled=? WHERE id=?",
                       ((now+timedelta(minutes=delay)).isoformat(),timestamp,int(delay>0),tid))
            if status in ("Completed","Failed"):
                if failed:
                    body = f"**{title}** could not run after three attempts. {detail}"
                db.execute("""INSERT INTO messages(role,content,sources,thread_id,created_at)
                             VALUES('assistant',?,?,'dot',?)""",(body,json.dumps(sources),timestamp))
                self.state.touch_conversation(db,"dot")
            record_activity(db, f"{title}: {status}", timestamp)
            return 1

    def start(self):
        Thread(target=self._loop, daemon=True, name="dot-scheduler").start()

    def _loop(self):
        while not self._stop.is_set():
            try:
                self.run_due_once()
            except sqlite3.Error:
                pass
            self._wake.wait(20.0)
            self._wake.clear()

    def stop(self):
        self._stop.set()
        self._wake.set()
