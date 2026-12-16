"""SQLite-backed background scheduler for Dot reminders and recurring tasks."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from threading import Event, Thread


class DotScheduler:
    def __init__(self, database, state, on_due=None):
        self.database = database
        self.state = state
        self.on_due = on_due
        self._stop = Event()
        self._wake = Event()
        with self.state.lock, closing(sqlite3.connect(self.database)) as conn, conn:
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

    def list_tasks(self):
        with self.state.lock, closing(sqlite3.connect(self.database)) as conn:
            rows = conn.execute(
                """SELECT id, title, prompt, kind, interval_minutes, next_run_at, last_run_at, enabled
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
                    "enabled": bool(enabled),
                }
                for tid, title, prompt, kind, interval, next_run, last_run, enabled in rows
            ]

    def add_task(self, title, prompt, *, delay_minutes=5, interval_minutes=0):
        clean_title = " ".join(str(title or "").split())[:100]
        clean_prompt = " ".join(str(prompt or "").split())[:500]
        if not clean_title or not clean_prompt:
            raise ValueError("Enter a reminder title and message.")
        delay = max(1, min(525_600, int(delay_minutes)))
        interval = max(0, min(525_600, int(interval_minutes)))
        kind = "recurring" if interval > 0 else "reminder"
        now = datetime.now(timezone.utc)
        next_run = (now + timedelta(minutes=delay)).isoformat()
        with self.state.lock, closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute(
                """INSERT INTO scheduled_tasks (title, prompt, kind, interval_minutes, next_run_at, enabled, created_at)
                   VALUES (?, ?, ?, ?, ?, 1, ?)""",
                (clean_title, clean_prompt, kind, interval, next_run, now.isoformat()),
            )
        self._wake.set()
        return self.list_tasks()

    def toggle_task(self, task_id, enabled=None):
        with self.state.lock, closing(sqlite3.connect(self.database)) as conn, conn:
            row = conn.execute("SELECT enabled FROM scheduled_tasks WHERE id = ?", (int(task_id),)).fetchone()
            if row is None:
                raise ValueError("Scheduled task not found.")
            next_val = (0 if row[0] else 1) if enabled is None else int(bool(enabled))
            conn.execute("UPDATE scheduled_tasks SET enabled = ? WHERE id = ?", (next_val, int(task_id)))
        return self.list_tasks()

    def delete_task(self, task_id):
        with self.state.lock, closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute("DELETE FROM scheduled_tasks WHERE id = ?", (int(task_id),))
        return self.list_tasks()

    def run_due_once(self):
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        due = []
        with self.state.lock, closing(sqlite3.connect(self.database)) as conn, conn:
            if conn.execute("SELECT paused FROM assistant_profile WHERE id = 1").fetchone()[0]:
                return 0
            rows = conn.execute(
                """SELECT id, title, prompt, kind, interval_minutes
                   FROM scheduled_tasks WHERE enabled = 1 AND next_run_at <= ?""",
                (now_iso,),
            ).fetchall()
            for tid, title, prompt, kind, interval in rows:
                due.append((tid, title, prompt))
                if kind == "recurring" and interval > 0:
                    nxt = (now_dt + timedelta(minutes=interval)).isoformat()
                    conn.execute(
                        "UPDATE scheduled_tasks SET last_run_at = ?, next_run_at = ? WHERE id = ?",
                        (now_iso, nxt, tid),
                    )
                else:
                    conn.execute(
                        "UPDATE scheduled_tasks SET last_run_at = ?, enabled = 0 WHERE id = ?",
                        (now_iso, tid),
                    )
        for tid, title, prompt in due:
            if self.on_due:
                self.on_due(tid, title, prompt)
        return len(due)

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
