"""Read and save conversation content within the current account database."""
import sqlite3
from backend import storage
from contextlib import closing
from datetime import datetime, timezone
from uuid import uuid4


# Search stays within the account database. Both sqlite3 and the direct remote
# libSQL adapter support this SQL; the latter cannot register Python functions.
_THREAD_PAGE = 32
_MESSAGE_PAGE = 16
_SEARCH_LIMIT = 50


def _excerpt(text, term):
    """Match casefolded text but return the original spelling and offsets."""
    start = text.casefold().find(term)
    if start < 0:
        return None
    if not text.isascii():
        # A source character may expand (ß → ss, ﬃ → ffi). Folded offsets
        # are not indices in the original text; avoid a second full index map.
        folded = 0
        for index, char in enumerate(text):
            folded += len(char.casefold())
            if folded > start:
                start = index
                break
    start = max(0, start - 32)
    return text[start:start + 112]


def search(state, query):
    """Newest unlocked threads, including archived; exclude calls and other accounts."""
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 160:
        raise ValueError("Enter up to 160 characters.")
    term = query.strip().casefold()
    results = []
    with state.lock, closing(storage.connect(state.database)) as db:
        after = None
        while True:
            where = " AND (updated_at, id) < (?, ?)" if after else ""
            threads = db.execute(
                "SELECT id, title, archived, updated_at FROM conversations WHERE locked=0" +
                where + " ORDER BY updated_at DESC, id DESC LIMIT ?",
                (*after, _THREAD_PAGE) if after else (_THREAD_PAGE,),
            ).fetchall()
            if not threads:
                return results
            ids = {row[0] for row in threads}
            excerpts = {}
            before_id = None
            while ids:
                placeholders = ",".join("?" for _ in ids)
                # Stock SQLite lower handles ASCII only: never discard a non-ASCII
                # candidate based solely on it. No DB-wide transfer or persistent
                # copy of transcript text; only bounded pages for unlocked threads.
                parts = ["thread_id IN (" + placeholders + ")", "voice_session IS NULL",
                         "(instr(lower(content), ?) > 0 OR length(CAST(content AS BLOB)) != length(content))"]
                params = [*ids, term]
                if before_id is not None:
                    parts.append("id < ?")
                    params.append(before_id)
                page = db.execute(
                    "SELECT id, thread_id, content FROM messages WHERE " +
                    " AND ".join(parts) + " ORDER BY id DESC LIMIT ?", (*params, _MESSAGE_PAGE),
                ).fetchall()
                for mid, cid, body in page:
                    if cid in ids:
                        snippet = _excerpt(body, term)
                        if snippet is not None:
                            excerpts[cid] = snippet
                            ids.remove(cid)
                if len(page) < _MESSAGE_PAGE:
                    break
                before_id = page[-1][0]
            for cid, title, archived, updated_at in threads:
                if cid in excerpts or term in title.casefold():
                    results.append(dict(id=cid, title=title, archived=bool(archived),
                                        excerpt=excerpts.get(cid)))
                    if len(results) == _SEARCH_LIMIT:
                        return results
            if len(threads) < _THREAD_PAGE:
                return results
            after = (threads[-1][3], threads[-1][0])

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


def branch_at_reply(state, thread, reply_id):
    """Snapshot this owner's active text turns through a saved assistant reply."""
    if not isinstance(thread, str) or len(thread) != 36 or type(reply_id) is not int or not 0 < reply_id < 2**63:
        raise ValueError("Choose a saved reply in an ordinary chat.")
    now = datetime.now(timezone.utc).isoformat()
    cid = str(uuid4())
    with state.lock, closing(storage.connect(state.database)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        source = db.execute("""SELECT c.title,c.space FROM conversations c JOIN messages m
            ON m.thread_id=c.id WHERE c.id=? AND c.mode='chat' AND c.locked=0
            AND m.id=? AND m.role='assistant' AND m.voice_session IS NULL""", (thread,reply_id)).fetchone()
        if source is None:
            raise ValueError("This reply cannot be branched. Open an unlocked chat and choose a saved reply.")
        count, size = db.execute("""SELECT count(*),coalesce(sum(length(CAST(content AS BLOB)) +
            length(CAST(attachments AS BLOB)) + length(CAST(sources AS BLOB)) +
            length(CAST(files AS BLOB))),0) FROM messages
            WHERE thread_id=? AND voice_session IS NULL AND id<=?""", (thread,reply_id)).fetchone()
        if count > 400 or size > 1_048_576:
            raise ValueError("This branch is too large. Choose an earlier reply or start a new chat.")
        db.execute("""INSERT INTO conversations(id,title,mode,space,pinned,locked,archived,created_at,updated_at)
            VALUES (?,?,'chat',?,0,0,0,?,?)""",(cid, ("Branch: " + source[0])[:80], source[1], now, now))
        # Reuse same-owner file references; never copy raw blobs, request IDs,
        # reactions, prior versions, call events or temporary conversations.
        db.execute("""INSERT INTO messages(thread_id,role,content,attachments,sources,files,created_at)
            SELECT ?,role,content,attachments,sources,files,created_at FROM messages
            WHERE thread_id=? AND voice_session IS NULL AND id<=? ORDER BY id""", (cid,thread,reply_id))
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
