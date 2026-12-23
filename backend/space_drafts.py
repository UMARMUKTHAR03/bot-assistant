"""Private source-backed textual artifact revisions; no collaborative editor claims."""
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from backend import file_privacy, storage
from backend.files_gen import build_document

MAX_VERSIONS=10
MAX_HISTORY_BYTES=8*1024**2
MAX_STORAGE_BYTES=512*1024**2
MAX_NOTES_PER_FILE=30
MAX_NOTES=300
MAX_NOTE_BYTES=1024*1024
EDITABLE_SUFFIXES={".txt",".md",".csv",".json",".html"}


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS space_draft_versions (
       file_id TEXT NOT NULL, version INTEGER NOT NULL, source_text TEXT NOT NULL,
       data BLOB NOT NULL, mime_type TEXT NOT NULL, saved_at TEXT NOT NULL,
       PRIMARY KEY(file_id,version)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS space_draft_notes (
       id TEXT PRIMARY KEY, file_id TEXT NOT NULL, token TEXT NOT NULL,
       start_offset INTEGER NOT NULL, end_offset INTEGER NOT NULL,
       excerpt TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS space_draft_notes_file ON space_draft_notes(file_id,created_at)")


def eligible(source,name,has_source):
    return source=="generated" and bool(has_source) and Path(name).suffix.lower() in EDITABLE_SUFFIXES


def _get(db,source,fid):
    if source!="generated" or not isinstance(fid,str) or not fid or len(fid)>64:
        raise ValueError("Choose an editable Space original.")
    if file_privacy.hidden(db,source,fid):
        raise ValueError("File unavailable. Check Trash or unlock its original chat.")
    row=db.execute("""SELECT g.filename,g.mime_type,g.data,m.source_text
        FROM generated_files g JOIN space_meta m ON m.id=g.id WHERE g.id=?""",(fid,)).fetchone()
    if not row or not eligible(source,row[0],row[3] is not None):
        raise ValueError("This file is not an editable original. Use Edit copy instead.")
    return row


def _token(row):
    name,mime,raw,text=row
    digest=sha256()
    for part in (name.encode(),mime.encode(),raw,text.encode()):
        digest.update(len(part).to_bytes(8,"big"));digest.update(part)
    return digest.hexdigest()


def _current(db,fid,row):
    return {"name":row[0],"text":row[3],"token":_token(row),
            "versions":[dict(version=v,savedAt=saved,size=size) for v,saved,size in db.execute(
              """SELECT version,saved_at,length(data) FROM space_draft_versions
                 WHERE file_id=? ORDER BY version DESC""",(fid,))],
            "maxVersions":MAX_VERSIONS}


def _history_bytes(db):
    return db.execute("SELECT coalesce(sum(length(data)+length(CAST(source_text AS BLOB))),0) FROM space_draft_versions").fetchone()[0]


def _snapshot(db,fid,row,now,new_raw):
    version=db.execute("SELECT coalesce(max(version),0)+1 FROM space_draft_versions WHERE file_id=?",(fid,)).fetchone()[0]
    prior=db.execute("SELECT version FROM space_draft_versions WHERE file_id=? ORDER BY version DESC",(fid,)).fetchall()
    # Oldest versions beyond the stated per-file limit are removed only when
    # committing a new revision. Any quota/constraint failure rolls this back.
    for old, in prior[MAX_VERSIONS-1:]:
        db.execute("DELETE FROM space_draft_versions WHERE file_id=? AND version=?",(fid,old))
    old_text_size=len(row[3].encode("utf-8"))
    extra_history=len(row[2])+old_text_size
    if _history_bytes(db)+extra_history>MAX_HISTORY_BYTES:
        raise ValueError("Draft version storage is full. Permanently delete an unneeded editable file or save a copy.")
    # Current raw bytes become a historical copy, so the true net retained
    # increase is the replacement bytes plus the prior source text.
    additional=len(new_raw)+old_text_size
    storage.check_blob(db,additional)
    if storage.retained_file_bytes(db,"generated")+additional>MAX_STORAGE_BYTES:
        raise ValueError("Storage limit reached. Permanently delete unneeded files from Trash.")
    db.execute("INSERT INTO space_draft_versions VALUES(?,?,?,?,?,?)",
               (fid,version,row[3],row[2],row[1],now))


def _notes(db,fid,row):
    token=_token(row)
    text=row[3]
    notes=[]
    for note_id,anchor,start,end,excerpt,body,created in db.execute("""SELECT id,token,start_offset,end_offset,excerpt,note,created_at
            FROM space_draft_notes WHERE file_id=? ORDER BY created_at,id""",(fid,)):
        anchored=anchor==token and 0<=start<end<=len(text) and text[start:end]==excerpt
        notes.append(dict(id=note_id,start=start,end=end,excerpt=excerpt,note=body,
                          anchored=anchored,createdAt=created))
    return {"notes":notes,"maxNotes":MAX_NOTES_PER_FILE}


def _note_action(db,d,fid,row,now=None):
    action=d["action"]
    if action=="draft-notes":
        return _notes(db,fid,row)
    if action=="draft-note-delete":
        note_id=d.get("noteId")
        if d.get("confirm") is not True:raise ValueError("Confirm private note deletion.")
        if not isinstance(note_id,str) or db.execute("DELETE FROM space_draft_notes WHERE file_id=? AND id=?",(fid,note_id)).rowcount!=1:
            raise ValueError("Private note not found.")
        return _notes(db,fid,row)
    start,end=d.get("start"),d.get("end")
    quote,body=d.get("excerpt"),d.get("note")
    if d.get("expectedToken")!=_token(row):
        raise ValueError("The saved draft changed. Reopen and select the passage again.")
    if (type(start) is not int or type(end) is not int or not 0<=start<end<=len(row[3])
            or end-start>2000 or not isinstance(quote,str) or row[3][start:end]!=quote):
        raise ValueError("Select up to 2,000 characters from the exact saved draft.")
    if not isinstance(body,str) or not body.strip() or len(body)>2000 or "\0" in body:
        raise ValueError("Enter a private note of 1–2,000 characters.")
    body=body.strip()
    num,used=db.execute("SELECT count(*),coalesce(sum(length(CAST(excerpt AS BLOB))+length(CAST(note AS BLOB))),0) FROM space_draft_notes").fetchone()
    file_count=db.execute("SELECT count(*) FROM space_draft_notes WHERE file_id=?",(fid,)).fetchone()[0]
    extra=len(quote.encode("utf-8"))+len(body.encode("utf-8"))
    if file_count>=MAX_NOTES_PER_FILE or num>=MAX_NOTES or used+extra>MAX_NOTE_BYTES:
        raise ValueError("Private note limit reached. Delete an unneeded note.")
    storage.check_blob(db,extra)
    if storage.retained_file_bytes(db,"generated")+extra>MAX_STORAGE_BYTES:
        raise ValueError("Storage limit reached.")
    now=now or datetime.now(timezone.utc).isoformat()
    db.execute("INSERT INTO space_draft_notes VALUES(?,?,?,?,?,?,?,?)",
               (str(uuid4()),fid,_token(row),start,end,quote,body,now))
    return _notes(db,fid,row)


def handle(db,d,now=None):
    action=d["action"]
    source,fid=d.get("source"),d.get("id")
    row=_get(db,source,fid)
    if action in ("draft-notes","draft-note-create","draft-note-delete"):
        return _note_action(db,d,fid,row,now)
    if action=="draft-open":return _current(db,fid,row)
    if action in ("draft-version","draft-restore"):
        version=d.get("version")
        if type(version) is not int or version<=0:
            raise ValueError("Choose a version.")
        saved=db.execute("""SELECT source_text,data,mime_type,saved_at FROM space_draft_versions
                            WHERE file_id=? AND version=?""",(fid,version)).fetchone()
        if not saved:raise ValueError("Version no longer exists.")
        if action=="draft-version":return {"text":saved[0],"version":version,"savedAt":saved[3]}
        if d.get("confirm") is not True:raise ValueError("Confirm version restoration.")
        new_text,new_raw,new_mime=saved[:3]
    elif action=="draft-save":
        new_text=d.get("text")
        if not isinstance(new_text,str) or not new_text.strip() or len(new_text)>100000 or "\0" in new_text:
            raise ValueError("Enter 1–100,000 characters of text.")
        _,new_mime,new_raw=build_document(row[0],new_text)
    else:raise ValueError("Unknown draft operation.")
    if d.get("expectedToken")!=_token(row):
        raise ValueError("This file changed. Reopen the editor before saving or restoring.")
    if (new_text,new_raw,new_mime)==(row[3],row[2],row[1]):
        return _current(db,fid,row)
    now=now or datetime.now(timezone.utc).isoformat()
    _snapshot(db,fid,row,now,new_raw)
    db.execute("UPDATE generated_files SET data=?,size_bytes=?,mime_type=? WHERE id=?",
               (new_raw,len(new_raw),new_mime,fid))
    db.execute("UPDATE space_meta SET source_text=?,modified=? WHERE id=?",(new_text,now,fid))
    return _current(db,fid,(row[0],new_mime,new_raw,new_text))
