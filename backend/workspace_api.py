"""Account-scoped Space and coding operations. All file identifiers are opaque."""
import base64
import io
import json
import mimetypes
import os
import re
import sqlite3
from backend import storage, file_privacy, file_trash, space_drafts, space_pages
import subprocess
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from PIL import Image
from backend.attachments import (validate_filename, validate_archive, extract_attachment, TEXT_EXTENSIONS,
                         IMAGE_EXTENSIONS, SUPPORTED_EXTENSIONS, DOC_EXTENSIONS, MAX_UPLOAD_BYTES)
from backend.files_gen import build_document, FileGenerationError


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validate(name, data):
    suffix = Path(validate_filename(name)).suffix.lower()
    check(suffix in SUPPORTED_EXTENSIONS, "Unsupported file type.")
    check(0 < len(data) <= MAX_UPLOAD_BYTES, "Choose a non-empty file up to 25 MiB.")
    if suffix in TEXT_EXTENSIONS:
        data.decode("utf-8-sig")
        return "text/plain"
    if suffix in IMAGE_EXTENSIONS:
        with Image.open(io.BytesIO(data)) as img:
            check(img.width * img.height < 40000000, "Image dimensions too large.")
            img.verify()
    elif suffix == ".pdf":
        check(data.startswith(b"%PDF-"), "Invalid PDF.")
    elif suffix in DOC_EXTENSIONS:
        validate_archive(data)
    else:
        check(data.startswith((b"RIFF", b"ID3", b"fLaC", b"OggS", b"\x1aE\xdf\xa3",
                               b"\x30\x26\xb2\x75", b"\xff")) or data[4:8] in (b"ftyp", b"moov", b"mdat"),
              "Unsupported media container.")
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


def project_files(db, d, now):
    """Explicit account-local links to saved files; never automatic model context."""
    action = d["action"]
    project_id = d.get("projectId")
    check(isinstance(project_id, str) and db.execute(
        "SELECT 1 FROM chat_projects WHERE id=?", (project_id,)).fetchone(),
        "Project no longer exists.")
    if action in {"project-file-upload", "project-file-save-response"}:
        if action == "project-file-upload":
            name = validate_filename(d["name"])
            raw = base64.b64decode(d["data"], validate=True)
            mime = validate(name, raw)
            source = "uploaded"
            table, size = "attachment_blobs", "length(data)"
        else:
            thread, reply_id = d.get("threadId"), d.get("replyId")
            check(isinstance(thread,str) and type(reply_id) is int and reply_id > 0,
                  "Choose a saved project reply.")
            row = db.execute("""SELECT m.content FROM messages m JOIN conversations c ON c.id=m.thread_id
                JOIN chat_projects p ON p.name=c.space
                WHERE p.id=? AND c.id=? AND c.mode='chat' AND c.locked=0
                  AND m.id=? AND m.role='assistant' AND m.voice_session IS NULL""",
                (project_id,thread,reply_id)).fetchone()
            check(row and row[0] == d.get("expectedText"), "Reply changed or is not in this project.")
            raw = row[0].encode("utf-8")
            name, mime, source = f"Reply-{reply_id}.md", "text/markdown", "generated"
            validate(name,raw)
            table, size = "generated_files", "size_bytes"
        storage.check_blob(db,len(raw))
        check(storage.retained_file_bytes(db,source)
              + len(raw) <= 512 * 1024**2, "Storage limit of 512 MiB reached.")
        fid=str(uuid4())
        if source == "uploaded":
            db.execute("INSERT INTO attachment_blobs(id,filename,mime_type,data,created_at) VALUES(?,?,?,?,?)",
                       (fid,name,mime,raw,now))
        else:
            db.execute("INSERT INTO generated_files(id,filename,mime_type,size_bytes,data,created_at) VALUES(?,?,?,?,?,?)",
                       (fid,name,mime,len(raw),raw,now))
        file_privacy.standalone(db,source,fid,"uploaded" if source=="uploaded" else "created")
        db.execute("INSERT INTO chat_project_files VALUES(?,?,?,?)",(project_id,source,fid,now))
        return {"id":fid,"name":name,"source":source}
    if action == "project-files":
        files = []
        kinds=file_privacy.file_kinds(db)
        for table, source, size in (
                ("generated_files", "generated", "f.size_bytes"),
                ("attachment_blobs", "uploaded", "length(f.data)")):
            for fid, name, mime, length, added in db.execute(
                    f"""SELECT f.id,f.filename,f.mime_type,{size},p.added_at
                        FROM chat_project_files p JOIN {table} f ON f.id=p.file_id
                        WHERE p.project_id=? AND p.source=?""",
                    (project_id, source)):
                files.append(dict(id=fid, name=name, mime=mime,
                                  size=length,
                                  source=source, fileKind=kinds.get((source,fid),"unknown"), addedAt=added))
        return {"files": sorted(files, key=lambda f:f["addedAt"], reverse=True)}
    fid, source = d.get("id"), d.get("source")
    check(isinstance(fid,str) and source in ("generated","uploaded"), "Unknown file.")
    key = (project_id, source, fid)
    table = "attachment_blobs" if source == "uploaded" else "generated_files"
    if action == "project-file-add":
        check(not file_privacy.hidden(db,source,fid), "File not found. Unlock the original chat.")
        check(db.execute(f"SELECT 1 FROM {table} WHERE id=?", (fid,)).fetchone(), "File not found.")
        db.execute("INSERT OR IGNORE INTO chat_project_files VALUES(?,?,?,?)", (*key,now))
        return {}
    check(db.execute("SELECT 1 FROM chat_project_files WHERE project_id=? AND source=? AND file_id=?",key).fetchone(),
          "File is not linked to this project.")
    if action == "project-file-remove":
        db.execute("DELETE FROM chat_project_files WHERE project_id=? AND source=? AND file_id=?",key)
        return {}
    if action in {"project-file-download", "project-file-preview"}:
        row = db.execute(f"SELECT filename,mime_type,data FROM {table} WHERE id=?", (fid,)).fetchone()
        check(row, "File not found.")
        if action == "project-file-preview":
            name, mime, raw = row
            suffix=Path(name).suffix.lower()
            if suffix in TEXT_EXTENSIONS:
                return {"text":raw[:100000].decode("utf-8-sig","replace")}
            if suffix in DOC_EXTENSIONS or suffix == ".pdf":
                return {"text":extract_attachment(name,raw)["content"]}
            # Media preview uses the scoped download and browser playback;
            # it is never sent to a transcription or inference provider.
            return {"media":True}
        return {"name":row[0], "mime":row[1], "data":base64.b64encode(row[2]).decode()}
    raise ValueError("Unknown project file operation.")


def recent_space_files(db):
    """Explicit successful Library opens only; no modification of file metadata.
    Suppress recency of any file referenced by a currently locked conversation.
    Existing legacy file access/provenance is separate from this recency feature.
    """
    recent={(source,fid):when for source,fid,when in db.execute("SELECT source,id,opened FROM space_recent")}
    if not recent:
        return recent
    for attachments, generated in db.execute("""SELECT m.attachments,m.files FROM messages m
            JOIN conversations c ON c.id=m.thread_id WHERE c.locked=1"""):
        try:
            for f in json.loads(attachments or "[]"):
                if isinstance(f,dict): recent.pop(("uploaded",f.get("blobId")),None)
            for f in json.loads(generated or "[]"):
                if isinstance(f,dict): recent.pop(("generated",f.get("id")),None)
        except (ValueError,TypeError):
            # Do not recommend possibly locked files with corrupt metadata.
            return {}
    return recent


def record_space_open(db, source, fid, now):
    db.execute("""INSERT INTO space_recent(source,id,opened) VALUES(?,?,?)
        ON CONFLICT(source,id) DO UPDATE SET opened=excluded.opened""",(source,fid,now))


def space(chat, d):
    action = d["action"]
    fid, folder = d.get("id", ""), d.get("folder", "")
    now = datetime.now(timezone.utc).isoformat()
    with chat.state.lock, closing(storage.connect(chat.database)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        file_trash.purge_expired(db)
        if action == "trash-list":
            return file_trash.items(db)
        if action == "trash-restore":
            return file_trash.restore(db,d.get("source"),d.get("id"),d.get("confirm"))
        if action == "trash-delete":
            file_trash.permanently_delete(db,d.get("source"),d.get("id"),d.get("confirm"))
            return {}
        if action == "trash-empty":
            file_trash.empty(db,d.get("confirm"))
            return {}
        if action == "delete":
            file_trash.move(db,d.get("source","generated"),fid)
            return {}
        if action in {"project-files", "project-file-add", "project-file-remove", "project-file-download",
                      "project-file-upload", "project-file-preview", "project-file-save-response"}:
            return project_files(db, d, now)
        db.execute("CREATE TABLE IF NOT EXISTS space_meta(id TEXT PRIMARY KEY, folder TEXT, modified TEXT, source_text TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS space_folders(name TEXT PRIMARY KEY, created TEXT)")
        if action in {"page-navigation","page-create-child"}:
            return space_pages.handle(chat,db,d,now)
        if action in {"draft-open","draft-save","draft-version","draft-restore","draft-notes","draft-note-create","draft-note-delete"}:
            return space_drafts.handle(db,d,now)
        if action == "list":
            meta = {r[0]: r[1:] for r in db.execute("SELECT id, folder, modified, source_text IS NOT NULL FROM space_meta")}
            files = []
            hidden=file_privacy.hidden_files(db)
            kinds=file_privacy.file_kinds(db)
            for table, source, url, size in (
                    ("generated_files", "generated", "files", "size_bytes"),
                    ("attachment_blobs", "uploaded", "blobs", "length(data)")):
                for fid, name, mime, length, created in db.execute(
                        f"SELECT id,filename,mime_type,{size},created_at FROM {table}"):
                    if (source,fid) in hidden: continue
                    files.append(dict(id=fid, name=name, mime=mime, size=length,
                                      createdAt=created, source=source, fileKind=kinds.get((source,fid),"unknown"), url=f"/api/{url}/{fid}"))
            files.sort(key=lambda item: item["createdAt"] or "", reverse=True)
            recent=recent_space_files(db)
            favorites={tuple(row) for row in db.execute("SELECT source,id FROM space_favorites")}
            for f in files:
                f["folder"], f["modified"], has_source = meta.get(f["id"], ("", f["createdAt"], False))
                f["editable"]=space_drafts.eligible(f["source"],f["name"],has_source)
                f["openedAt"]=recent.get((f["source"],f["id"]))
                f["favorite"]=(f["source"],f["id"]) in favorites
            return {"files": files, "folders": [r[0] for r in db.execute("SELECT name FROM space_folders ORDER BY name")]}
        if action == "folder":
            validate_filename(folder)
            check(folder.strip(), "Enter a space name.")
            db.execute("INSERT INTO space_folders VALUES(?,?)", (folder, now))
            return {}
        if folder:
            check(db.execute("SELECT 1 FROM space_folders WHERE name=?", (folder,)).fetchone(), "Unknown space.")
        if action in {"create", "upload"}:
            name = validate_filename(d["name"])
            if action == "create":
                name, mime, data = build_document(name, d["text"])
            else:
                data = base64.b64decode(d["data"], validate=True)
                mime = validate(name, data)
            check(storage.retained_file_bytes(db,"generated")
                  + len(data) <= 512 * 1024**2, "Storage limit of 512 MiB reached.")
            fid = chat._store_generated_files(db, [(name, mime, data)], file_kind="uploaded" if action=="upload" else "created")[0]["id"]
            db.execute("INSERT INTO space_meta VALUES(?,?,?,?)", (fid, folder, now, d.get("text") if action == "create" else None))
            return {"id": fid}
        source = d.get("source", "generated")
        check(source in ("uploaded", "generated"), "Unknown file source.")
        table = "attachment_blobs" if source == "uploaded" else "generated_files"
        check(not file_privacy.hidden(db,source,fid), "File not found. Unlock the original chat.")
        if action in {"favorite","favorite-state"}:
            check(db.execute(f"SELECT 1 FROM {table} WHERE id=?", (fid,)).fetchone(),"File no longer exists.")
            if action=="favorite-state":
                return {"favorite":bool(db.execute("SELECT 1 FROM space_favorites WHERE source=? AND id=?",(source,fid)).fetchone())}
            flag=d.get("favorite")
            check(type(flag) is bool,"Choose a favorite or remove it.")
            if flag:
                db.execute("INSERT OR IGNORE INTO space_favorites(source,id) VALUES(?,?)",(source,fid))
            else:
                db.execute("DELETE FROM space_favorites WHERE source=? AND id=?",(source,fid))
            return {"favorite":flag}
        row = db.execute(f"SELECT filename,data FROM {table} WHERE id=?", (fid,)).fetchone()
        check(row, "File no longer exists.")
        name, raw = row
        if action == "download":
            record_space_open(db,source,fid,now)
            return {"data": base64.b64encode(raw).decode()}
        if action == "preview":
            original = db.execute("SELECT source_text FROM space_meta WHERE id=?", (fid,)).fetchone()
            if original and original[0]:
                preview=original[0]
            elif Path(name).suffix.lower() in TEXT_EXTENSIONS:
                preview=raw[:100000].decode("utf-8-sig", "replace")
            else:
                preview=extract_attachment(name, raw)["content"]
            record_space_open(db,source,fid,now)
            return {"text":preview,"editable":space_drafts.eligible(source,name,original is not None and original[0] is not None),
                    "privatePage":source=="generated" and bool(space_pages.page(db,fid))}
        if action == "rename":
            new = validate_filename(d["name"])
            check(Path(new).suffix.lower() == Path(name).suffix.lower(), "Keep the original file extension.")
            db.execute(f"UPDATE {table} SET filename=? WHERE id=?", (new, fid))
            existing = db.execute("SELECT folder FROM space_meta WHERE id=?", (fid,)).fetchone()
            folder = existing[0] if existing else ""
        elif action != "move":
            raise ValueError("Unknown operation.")
        db.execute("INSERT INTO space_meta VALUES(?,?,?,NULL) ON CONFLICT(id) DO UPDATE SET folder=?, modified=?",
                   (fid, folder, now, folder, now))
        return {}


def coding(chat, d):
    repo = d.get("repo", "Default")
    check(re.fullmatch(r"[a-zA-Z0-9][\w-]{0,39}", repo), "Use letters, numbers, hyphens or underscores.")
    if not storage.remote_enabled():
        return _coding(chat,d,repo,Path(chat.database).with_suffix(".projects")/repo)
    # Remote database is authoritative. Each operation materializes private
    # temporary Git state, commits a complete new revision before success,
    # and discards the scratch checkout.
    from tempfile import TemporaryDirectory
    from backend.project_storage import ProjectStore,archive,restore
    store=ProjectStore(chat.database)
    revision,raw=store.load(repo)
    with TemporaryDirectory(prefix="oxygen-project-") as directory:
        path=Path(directory)/repo
        path.mkdir(mode=0o700)
        if raw is not None:restore(raw,path)
        result=_coding(chat,d,repo,path,known_repos=sorted(set(store.list()+[repo])))
        if revision is None or d.get("action")=="save" or (d.get("action")=="command" and d.get("command")=="git commit"):
            store.save(repo,revision,archive(path))
        return result


def _coding(chat,d,repo,path,known_repos=None):
    path.mkdir(parents=True, exist_ok=True)
    check(not path.is_symlink(), "Invalid repository.")
    def git(*args):
        result = subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, "-c", "user.name=Workspace",
                                 "-c", "user.email=local@workspace.invalid", *args], cwd=path,
                                capture_output=True, timeout=5, env={"PATH": os.environ["PATH"],
                                "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                                "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": ""})
        check(not result.returncode, "Git operation failed. Check for uncommitted changes.")
        return result.stdout[:100000].decode(errors="replace")
    if not (path / ".git" / "config").exists():
        git("init", "-q")
    action = d["action"]
    name = d.get("name", "main.js")
    check(re.fullmatch(r"[a-zA-Z0-9][\w.-]{0,80}", name) and Path(name).suffix.lower() in TEXT_EXTENSIONS, "Choose a simple source filename.")
    target = path / name
    check(not target.is_symlink(), "Invalid file.")
    files = sorted(f.name for f in path.iterdir() if not f.is_symlink() and f.is_file())
    source = target.read_text("utf-8") if target.exists() else ""
    if action == "save":
        check(len(d["text"].encode()) <= 100000 and (name in files or len(files)<50), "Limit 50 files of 100 KB each.")
        target.write_text(d["text"], encoding="utf-8")
        git("add", "--intent-to-add", "--", name)
        return {"output": git("diff", "--", name), "files": sorted(set(files+[name]))}
    if action == "search":
        matches = []
        for f in files:
            for n, line in enumerate((path/f).read_text("utf-8").splitlines(), 1):
                if d["query"].casefold() in line.casefold():
                    matches.append(f"{f}:{n}: {line[:250]}")
                    if len(matches) >= 200:
                        return {"output": "\n".join(matches)}
        return {"output": "\n".join(matches) or "No matches."}
    if action == "command":
        command = d["command"]
        if command == "git commit":
            git("add", "-u")
            return {"output": git("commit", "-m", "Save workspace changes")}
        if command == "Check Python syntax":
            try:
                compile(source, name, "exec")
                return {"output": "Syntax check passed."}
            except SyntaxError as exc:
                return {"output": str(exc)}
        commands = {"git status": ["status", "--short"], "git diff": ["diff"], "git log": ["log", "-20", "--oneline"]}
        check(command in commands, "Command is not approved.")
        return {"output": git(*commands[command]) or "No changes."}
    with closing(storage.connect(chat.database)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS code_tasks(repo TEXT, prompt TEXT, result TEXT)")
        if action == "ask":
            prompt = d["prompt"].strip()
            check(0 < len(prompt) <= 4000, "Enter a task of up to 4,000 characters.")
            answer = chat.adapter.reply([{"role":"user","content":f"File {name}:\n{source[:8000]}\nTask: {prompt}"}],
                                        instructions="Help with the code. For changes return the complete file in one fenced code block.")
            db.execute("INSERT INTO code_tasks VALUES(?,?,?)", (repo,prompt,answer))
            return {"output": answer}
        check(action == "open", "Unknown operation.")
        history = db.execute("SELECT prompt,result FROM code_tasks WHERE repo=? ORDER BY rowid DESC LIMIT 30",(repo,)).fetchall()
        return {"files": files, "text": source, "history": history, "repos": known_repos if known_repos is not None else sorted(f.name for f in path.parent.iterdir() if f.is_dir())}


def handle(handler):
    try:
        data = handler._read_json_body(36*1024*1024)
        result = coding(handler.chat, data) if data.get("mode") == "code" else space(handler.chat, data)
        handler._json(200, result)
    except (ValueError, FileGenerationError) as exc:
        handler._json(400, {"error": str(exc)[:250]})
    except sqlite3.IntegrityError:
        handler._json(409, {"error": "Name already exists."})
    except Exception:
        handler._json(400, {"error": "Operation failed. Check the file, model or workspace configuration."})
