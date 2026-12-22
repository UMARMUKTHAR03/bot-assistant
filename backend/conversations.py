"""Read and save conversation content within the current account database."""
import sqlite3
from backend import storage
from contextlib import closing
from datetime import datetime, timezone
from uuid import uuid4


def search(state, query):
    """Return one matching excerpt per unlocked thread, including archived chats."""
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 160:
        raise ValueError("Enter up to 160 characters.")
    term = query.strip().casefold()
    with state.lock, closing(storage.connect(state.database)) as db:
        db.create_function("fold", 1, lambda s: s.casefold())
        rows = db.execute("""
            SELECT c.id, c.title, c.archived,
                   (SELECT substr(m.content, max(1, instr(fold(m.content), ?)-32), 112)
                    FROM messages m WHERE m.thread_id=c.id AND m.voice_session IS NULL
                    AND instr(fold(m.content), ?) > 0 ORDER BY m.id DESC LIMIT 1) AS excerpt
            FROM conversations c WHERE c.locked=0
            AND (instr(fold(c.title), ?) > 0 OR excerpt IS NOT NULL)
            ORDER BY c.updated_at DESC LIMIT 50
        """, (term, term, term))
        return [dict(id=cid, title=title, archived=bool(archived), excerpt=text)
                for cid, title, archived, text in rows]


def save_temporary(state, messages):
    """Explicitly promote a text transcript to ordinary history in one transaction."""
    if not isinstance(messages, list) or not messages or len(messages) % 2 or len(messages) > 200:
        raise ValueError("Save between one and 100 completed exchanges.")
    rows = []
    now = datetime.now(timezone.utc).isoformat()
    cid = str(uuid4())
    for i, entry in enumerate(messages):
        role = "assistant" if i % 2 else "user"
        if not isinstance(entry, dict) or entry.get("role") != role:
            raise ValueError("Each question must have a reply.")
        text = entry.get("content")
        if not isinstance(text, str) or not text.strip() or len(text) > 50000 or "\0" in text:
            raise ValueError("Cannot save an empty or oversized message.")
        rows.append((cid, role, text, now))
    title = " ".join(rows[0][2].split())[:44]
    with state.lock, closing(storage.connect(state.database)) as db, db:
        db.execute("""INSERT INTO conversations (id,title,mode,space,pinned,locked,archived,created_at,updated_at)
                      VALUES (?,?,'chat','General',0,0,0,?,?)""", (cid, title, now, now))
        db.executemany("INSERT INTO messages (thread_id,role,content,created_at) VALUES (?,?,?,?)", rows)
    return cid


def usage(state):
    with state.lock, closing(storage.connect(state.database)) as db:
        counts = {}
        for name, sql in {
            "chats": "SELECT count(*) FROM conversations WHERE id != 'dot'",
            "messages": "SELECT count(*) FROM messages WHERE voice_session IS NULL",
            "calls": "SELECT count(*) FROM call_ends",
            "files": "SELECT count(*) FROM generated_files",
        }.items():
            counts[name] = db.execute(sql).fetchone()[0]
        rows = db.execute("""SELECT date(created_at),count(*) FROM messages
                             WHERE created_at >= date('now','-6 days') AND role='user'
                             GROUP BY date(created_at)""")
        return {**counts, "days": dict(rows)}
