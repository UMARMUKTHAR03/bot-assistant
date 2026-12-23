"""Known local file provenance for Oxygen's read-only chat lock.

No inference from legacy message references. A committed chat-created file is
hidden while its origin conversation is locked, unless independently linked to a
project before the lock. This is not PIN authentication, encryption, or a claim
that transcripts, downloaded copies or earlier branches have been revoked.
"""
def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS chat_file_origins (
        source TEXT NOT NULL CHECK(source IN ('uploaded','generated')),
        file_id TEXT NOT NULL,
        thread_id TEXT,
        kind TEXT NOT NULL DEFAULT 'unknown',
        PRIMARY KEY(source,file_id)
    )""")
    if "kind" not in {r[1] for r in db.execute("PRAGMA table_info(chat_file_origins)")}:
        db.execute("ALTER TABLE chat_file_origins ADD COLUMN kind TEXT NOT NULL DEFAULT 'unknown'")
        # The preceding provenance-only version only wrote chat-generated or
        # explicit pending composer uploads, so these specific markers are known.
        db.execute("""UPDATE chat_file_origins SET kind=CASE
                      WHEN source='generated' THEN 'created'
                      WHEN thread_id IS NULL THEN 'pending-upload' ELSE 'uploaded' END""")


def pending_upload(db, file_id):
    db.execute("INSERT INTO chat_file_origins(source,file_id,thread_id,kind) VALUES('uploaded',?,NULL,'pending-upload')",(file_id,))


def bind_uploads(db, attachments, thread_id):
    for entry in attachments:
        if fid:=entry.get("blobId"):
            # Only explicitly marked new composer uploads, never old ambiguous
            # file IDs, standalone uploads or copies from an earlier chat.
            db.execute("""UPDATE chat_file_origins SET thread_id=?,kind='uploaded' WHERE source='uploaded'
                          AND file_id=? AND thread_id IS NULL AND kind='pending-upload'""",(thread_id,fid))


def generated(db, file_id, thread_id):
    db.execute("INSERT INTO chat_file_origins(source,file_id,thread_id,kind) VALUES('generated',?,?,'created')",(file_id,thread_id))


def standalone(db, source, file_id, kind):
    if kind not in ("created","uploaded"):
        raise ValueError("Unknown file kind.")
    db.execute("INSERT INTO chat_file_origins(source,file_id,thread_id,kind) VALUES(?,?,NULL,?)",
               (source,file_id,kind))


def file_kinds(db):
    """New ingress metadata only; storage table names do not establish kind."""
    return {(source,fid):"uploaded" if kind=="pending-upload" else kind
            for source,fid,kind in db.execute("SELECT source,file_id,kind FROM chat_file_origins")}


def clear(db, source, file_id):
    db.execute("DELETE FROM chat_file_origins WHERE source=? AND file_id=?",(source,file_id))


_HIDDEN = """FROM chat_file_origins o JOIN conversations c ON c.id=o.thread_id
             WHERE c.locked=1 AND NOT EXISTS (
                SELECT 1 FROM chat_project_files p
                WHERE p.file_id=o.file_id AND p.source=o.source)"""


def hidden_files(db):
    return set(tuple(r) for r in db.execute("SELECT o.source,o.file_id "+_HIDDEN)) | set(tuple(r) for r in db.execute("SELECT source,id FROM space_trash"))


def locked_origin(db,source,file_id):
    return bool(db.execute("SELECT 1 "+_HIDDEN+" AND o.source=? AND o.file_id=?",(source,file_id)).fetchone())


def hidden(db, source, file_id):
    return bool(db.execute("SELECT 1 FROM space_trash WHERE source=? AND id=?",(source,file_id)).fetchone() or
                locked_origin(db,source,file_id))
