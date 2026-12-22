"""Account-scoped Space and coding operations. All file identifiers are opaque."""
import base64
import io
import json
import mimetypes
import os
import re
import sqlite3
from backend import storage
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


def space(chat, d):
    action = d["action"]
    fid, folder = d.get("id", ""), d.get("folder", "")
    now = datetime.now(timezone.utc).isoformat()
    with closing(storage.connect(chat.database)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS space_meta(id TEXT PRIMARY KEY, folder TEXT, modified TEXT, source_text TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS space_folders(name TEXT PRIMARY KEY, created TEXT)")
        if action == "list":
            meta = {r[0]: r[1:] for r in db.execute("SELECT id, folder, modified FROM space_meta")}
            files = chat.list_space_files()
            for f in files:
                f["folder"], f["modified"] = meta.get(f["id"], ("", f["createdAt"]))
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
            check(db.execute("SELECT coalesce(sum(size_bytes),0) FROM generated_files").fetchone()[0]
                  + len(data) <= 512 * 1024**2, "Storage limit of 512 MiB reached.")
            fid = chat._store_generated_files(db, [(name, mime, data)])[0]["id"]
            db.execute("INSERT INTO space_meta VALUES(?,?,?,?)", (fid, folder, now, d.get("text") if action == "create" else None))
            return {"id": fid}
        table = "attachment_blobs" if d.get("source") == "uploaded" else "generated_files"
        row = db.execute(f"SELECT filename,data FROM {table} WHERE id=?", (fid,)).fetchone()
        check(row, "File no longer exists.")
        name, raw = row
        if action == "download":
            return {"data": base64.b64encode(raw).decode()}
        if action == "preview":
            original = db.execute("SELECT source_text FROM space_meta WHERE id=?", (fid,)).fetchone()
            if original and original[0]:
                return {"text": original[0]}
            if Path(name).suffix.lower() in TEXT_EXTENSIONS:
                return {"text": raw[:100000].decode("utf-8-sig", "replace")}
            return {"text": extract_attachment(name, raw)["content"]}
        if action == "delete":
            db.execute(f"DELETE FROM {table} WHERE id=?", (fid,))
            db.execute("DELETE FROM space_meta WHERE id=?", (fid,))
            return {}
        if action == "rename":
            new = validate_filename(d["name"])
            check(Path(new).suffix.lower() == Path(name).suffix.lower(), "Keep the original file extension.")
            db.execute(f"UPDATE {table} SET filename=? WHERE id=?", (new, fid))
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
