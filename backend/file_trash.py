"""Private reversible file deletion, physically separate from active file tables.

Thirty-day recoverability runs on workspace startup and Space requests, not a
background timer. Trash consumes bounded storage; its IDs are never usable by
ordinary file, chat-attachment or project lookup while trashed.
"""
from datetime import datetime,timedelta,timezone
from backend import file_privacy, space_pages

RETENTION_DAYS=30
MAX_FILES=200
MAX_BYTES=512*1024**2
_TABLES={"generated":("generated_files","size_bytes"),"uploaded":("attachment_blobs","length(data)")}


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS space_trash (
        source TEXT NOT NULL CHECK(source IN ('generated','uploaded')),
        id TEXT NOT NULL, filename TEXT NOT NULL, mime_type TEXT NOT NULL,
        size_bytes INTEGER NOT NULL, data BLOB NOT NULL, created_at TEXT NOT NULL,
        trashed_at TEXT NOT NULL, expires_at TEXT NOT NULL,
        PRIMARY KEY(source,id)
    )""")
    purge_expired(db)


def _time(now=None):
    return now or datetime.now(timezone.utc)


def _identity(source,fid):
    if not isinstance(source,str) or source not in _TABLES or not isinstance(fid,str) or not fid or len(fid)>64:
        raise ValueError("Unknown file.")
    return _TABLES[source]


def _forget(db,source,fid):
    # The active file and its links are already absent; only trash metadata is
    # removed here. Existing message text and other copies are not touched.
    space_pages.detach(db,source,fid)
    db.execute("DELETE FROM space_trash WHERE source=? AND id=?",(source,fid))
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='space_meta'").fetchone():
        db.execute("DELETE FROM space_meta WHERE id=?",(fid,))
    if source=="generated" and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='space_draft_versions'").fetchone():
        db.execute("DELETE FROM space_draft_versions WHERE file_id=?",(fid,))
    if source=="generated" and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='space_draft_notes'").fetchone():
        db.execute("DELETE FROM space_draft_notes WHERE file_id=?",(fid,))
    db.execute("DELETE FROM space_recent WHERE source=? AND id=?",(source,fid))
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='space_favorites'").fetchone():
        db.execute("DELETE FROM space_favorites WHERE source=? AND id=?",(source,fid))
    db.execute("DELETE FROM chat_project_files WHERE source=? AND file_id=?",(source,fid))
    file_privacy.clear(db,source,fid)


def purge_expired(db,now=None):
    for source,fid in db.execute("SELECT source,id FROM space_trash WHERE expires_at<=?",(_time(now).isoformat(),)).fetchall():
        _forget(db,source,fid)


def move(db,source,fid,now=None):
    table,size=_identity(source,fid)
    now=_time(now)
    purge_expired(db,now)
    if file_privacy.hidden(db,source,fid):
        raise ValueError("File unavailable. Check Trash or unlock its original chat.")
    row=db.execute(f"SELECT {size} FROM {table} WHERE id=?",(fid,)).fetchone()
    if not row:raise ValueError("File not found.")
    count,total=db.execute("SELECT count(*),coalesce(sum(size_bytes),0) FROM space_trash").fetchone()
    if count>=MAX_FILES or total+row[0]>MAX_BYTES:
        raise ValueError("Trash is full. Permanently delete unneeded items from Trash first.")
    db.execute(f"""INSERT INTO space_trash(source,id,filename,mime_type,size_bytes,data,created_at,trashed_at,expires_at)
                  SELECT ?,id,filename,mime_type,{size},data,created_at,?,? FROM {table} WHERE id=?""",
               (source,now.isoformat(),(now+timedelta(days=RETENTION_DAYS)).isoformat(),fid))
    space_pages.detach(db,source,fid)
    db.execute(f"DELETE FROM {table} WHERE id=?",(fid,))
    db.execute("DELETE FROM chat_project_files WHERE source=? AND file_id=?",(source,fid))
    db.execute("DELETE FROM space_recent WHERE source=? AND id=?",(source,fid))


def move_exclusive_chat_origins(db, thread):
    """Conservative opt-in: only active, known-origin, exclusive chat files.

    Preserve independently managed Space items, project links, versions/notes,
    and references in any other chat (including locked chats and branches).
    Reference inspection is owner-local and never returned to the client.
    The caller holds the write transaction; a storage failure rolls back both
    file and chat changes. No task linkage is inferred from text.
    """
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {"messages", "message_versions", "chat_file_origins", "space_trash",
            "chat_project_files", "attachment_blobs", "generated_files"} <= tables:
        raise ValueError("Cannot safely assess chat files in this workspace.")
    origins = db.execute("""SELECT source,file_id FROM chat_file_origins WHERE thread_id=?
        AND ((source='uploaded' AND kind='uploaded') OR (source='generated' AND kind='created'))""",
        (thread,)).fetchall()
    for source, fid in origins:
        table, _ = _identity(source, fid)
        if not db.execute(f"SELECT 1 FROM {table} WHERE id=?", (fid,)).fetchone():
            continue
        if db.execute("SELECT 1 FROM chat_project_files WHERE source=? AND file_id=?", (source, fid)).fetchone():
            continue
        # Substring checks deliberately err toward preservation; links and JSON
        # references contain server-generated ASCII IDs even after branching.
        if db.execute("""SELECT 1 FROM messages WHERE thread_id<>? AND (
                instr(content,?)>0 OR instr(attachments,?)>0 OR instr(files,?)>0 OR instr(sources,?)>0) LIMIT 1""",
                (thread, fid, fid, fid, fid)).fetchone():
            continue
        if db.execute("""SELECT 1 FROM message_versions WHERE thread_id<>? AND (
                instr(user_content,?)>0 OR instr(assistant_content,?)>0 OR
                instr(files,?)>0 OR instr(sources,?)>0) LIMIT 1""",
                (thread, fid, fid, fid, fid)).fetchone():
            continue
        if "space_meta" in tables and db.execute("SELECT 1 FROM space_meta WHERE id=?", (fid,)).fetchone():
            continue
        if "space_favorites" in tables and db.execute("SELECT 1 FROM space_favorites WHERE source=? AND id=?", (source,fid)).fetchone():
            continue
        if source == "generated":
            if "space_page_links" in tables and db.execute(
                    "SELECT 1 FROM space_page_links WHERE child_id=? OR parent_id=?", (fid, fid)).fetchone():
                continue
            if any(t in tables and db.execute(f"SELECT 1 FROM {t} WHERE file_id=?", (fid,)).fetchone()
                   for t in ("space_draft_versions", "space_draft_notes")):
                continue
        move(db, source, fid)


def items(db,now=None):
    purge_expired(db,now)
    kinds=file_privacy.file_kinds(db)
    rows=db.execute("""SELECT source,id,filename,mime_type,size_bytes,created_at,trashed_at,expires_at
                       FROM space_trash ORDER BY trashed_at DESC,id DESC""")
    files=[]
    locked_count=0
    for source,fid,name,mime,size,created,trashed,expires in rows:
        if file_privacy.locked_origin(db,source,fid):
            locked_count+=1
            continue
        files.append(dict(source=source,id=fid,name=name,mime=mime,size=size,createdAt=created,
                          trashedAt=trashed,expiresAt=expires,fileKind=kinds.get((source,fid),"unknown")))
    return {"files":files,"lockedCount":locked_count,"retentionDays":RETENTION_DAYS,
            "maxFiles":MAX_FILES,"maxBytes":MAX_BYTES}


def restore(db,source,fid,confirmed,now=None):
    table,_=_identity(source,fid)
    if confirmed is not True:raise ValueError("Confirm restoration.")
    purge_expired(db,now)
    if (not db.execute("SELECT 1 FROM space_trash WHERE source=? AND id=?",(source,fid)).fetchone()
            or file_privacy.locked_origin(db,source,fid)):
        raise ValueError("Item is unavailable. It may have expired or its original chat is locked.")
    if db.execute(f"SELECT 1 FROM {table} WHERE id=?",(fid,)).fetchone():
        raise ValueError("File ID already exists. Cannot restore safely.")
    if source=="generated":
        db.execute("""INSERT INTO generated_files(id,filename,mime_type,size_bytes,data,created_at)
            SELECT id,filename,mime_type,size_bytes,data,created_at FROM space_trash WHERE source=? AND id=?""",(source,fid))
    else:
        db.execute("""INSERT INTO attachment_blobs(id,filename,mime_type,data,created_at)
            SELECT id,filename,mime_type,data,created_at FROM space_trash WHERE source=? AND id=?""",(source,fid))
    db.execute("DELETE FROM space_trash WHERE source=? AND id=?",(source,fid))
    if db.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('space_meta','space_folders')").fetchone()[0]==2:
        db.execute("""UPDATE space_meta SET folder='' WHERE id=? AND folder!=''
                    AND NOT EXISTS(SELECT 1 FROM space_folders WHERE name=space_meta.folder)""",(fid,))
    return {"hidden":False}


def permanently_delete(db,source,fid,confirmed,now=None):
    _identity(source,fid)
    if confirmed is not True:raise ValueError("Confirm permanent deletion.")
    purge_expired(db,now)
    if (not db.execute("SELECT 1 FROM space_trash WHERE source=? AND id=?",(source,fid)).fetchone()
            or file_privacy.locked_origin(db,source,fid)):
        raise ValueError("Item is unavailable. It may have expired or its original chat is locked.")
    _forget(db,source,fid)


def empty(db,confirmed,now=None):
    if confirmed is not True:raise ValueError("Confirm permanent deletion of visible Trash items.")
    purge_expired(db,now)
    for source,fid in db.execute("SELECT source,id FROM space_trash").fetchall():
        if not file_privacy.locked_origin(db,source,fid):_forget(db,source,fid)
