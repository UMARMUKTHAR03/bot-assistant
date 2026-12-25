"""Serve the local assistant and persist its messages in SQLite."""

import argparse
import io
import json
import logging
import mimetypes
import os
import re
import shutil
import socket
import sqlite3
from backend import storage
import wave
from contextlib import closing
from datetime import datetime, timezone
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from select import select
from threading import Event, Lock, Thread
from time import perf_counter
from urllib.parse import parse_qs, quote, unquote, urlsplit
from uuid import uuid4

from backend import conversations, content_search, projects, file_privacy, file_trash, providers, screen_guide
from backend.local_images import visitor_workspace
from backend.assistant_state import AssistantState, AssistantUnavailable, call_uuid, record_activity
from backend.attachments import (
    IMAGE_EXTENSIONS, AttachmentError, MAX_ATTACHMENTS, MAX_TOTAL_ATTACHMENT_BYTES,
    MAX_UPLOAD_BYTES, extract_attachment, validate_filename,
)
from backend.avatar import MAX_AVATAR_REQUEST
from backend.browser_agent import DotBrowserManager, visible_search_results
from backend.connectors import plugin_catalog, send_slack_message
from backend.files_gen import (
    FileGenerationBlocked, FileGenerationError, build_audio_from_text,
    build_docx_from_text, build_generated_image, build_pdf_from_text, convert_image_to_pdf,
    convert_pdf_to_images, detect_file_action,
)
from backend.model import (
    DEFAULT_MODEL, HybridRouterAdapter, MockAdapter, ModelError, OllamaAdapter,
    ReplyCancelled, VoiceTurnCancelled, detect_auto_memory,
)
from backend.research import find_sources, research_unavailable, topic_for, search_browser_web, browser_search_provider
from backend.scheduler import DotScheduler
from backend.tts_engine import synthesize_speech, tts_capabilities
from backend.transcribe import (
    MAX_AUDIO_BYTES, MAX_PREVIEW_BYTES, MAX_SECONDS, MIN_SIGNAL_PEAK, PREVIEW_SECONDS,
    PREVIEW_TIMEOUT, PreviewUnavailable, TestTranscriptionAdapter, TranscriptionCancelled,
    TranscriptionError, TranscriptionJobs, WhisperAdapter, validate_audio,
)


ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
MAX_MESSAGE_LENGTH = 20_000
MAX_REQUEST_BYTES = 256 * 1024
MAX_ATTACHMENT_BYTES = MAX_TOTAL_ATTACHMENT_BYTES
logger = logging.getLogger(__name__)
STUDY_GUIDANCE = (
    "Study mode is on for this chat. Tutor the learner using what they have said here. "
    "If their level or goal is unclear, ask one focused question. Give a manageable hint or "
    "worked step, then let them try. On a follow-up, give specific feedback before moving on. "
    "Use their preferred language and available course material; distinguish an example from "
    "an established fact. If they ask for a direct explanation, give it. Do not claim to "
    "check their work, read a file, browse, or take an action that you did not perform."
)
PLAN_GUIDANCE = (
    "Plan-first mode: return a proposed, concise plan with ordered steps, assumptions, dependencies, "
    "verification criteria and decisions that need the user's approval. Ask a focused question when "
    "required information is missing. Do not execute, search the web, create files, send messages, "
    "schedule tasks, change settings, or claim a step happened. The user can send a separate request "
    "when ready to proceed."
)
STATIC_ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/sw.js": ("js/sw.js", "text/javascript; charset=utf-8"),
    **{f"/icon-{size}.png": (f"icons/icon-{size}.png", "image/png") for size in (180,192,512)},
    **{f"/plugin-category/{slug}.png": (f"icons/plugin-category-icons/{slug}.png", "image/png")
       for slug in ("featured", "new-and-noteworthy", "small-business", "real-estate", "productivity",
                    "creativity", "developer-tools", "sales-curated", "marketing", "legal", "accounting",
                    "business-and-operations", "data-and-analytics", "communication", "education-and-research",
                    "scientific-research", "security", "finance", "healthcare", "travel", "other")},
    "/favicon.ico": ("dot.svg", "image/svg+xml"),
    "/runner.html": ("runner.html", "text/html; charset=utf-8"),
}
# Read-only directory data and reviewed artwork shared by the guest and workspace.
# This is an explicit allowlist, never a general repository file server.
PLUGIN_REFERENCE_ASSETS = {
    "/plugin-reference/catalog.js": ("data/plugin-catalog.js", "text/javascript; charset=utf-8"),
    "/plugin-reference/marks.js": ("data/plugin-logo-registry.js", "text/javascript; charset=utf-8"),
    "/plugin-reference/assets/github-mark.svg": ("assets/github-mark.svg", "image/svg+xml"),
    "/plugin-reference/assets/google-drive.png": ("assets/google-drive.png", "image/png"),
    **{"/plugin-reference/assets/plugin-logos/"+name+".svg":
       ("assets/plugin-logos/"+name+".svg", "image/svg+xml")
       for name in ("cal-com", "figma", "hugging-face", "linear", "neon", "netlify",
                    "posthog", "redis", "clickup", "framer", "supabase", "vercel")},
    **{"/plugin-reference/assets/plugin-logos/"+name+".png":
       ("assets/plugin-logos/"+name+".png", "image/png")
       for name in ("firecrawl", "metabase", "prisma", "mongodb-atlas", "pinecone", "trello", "airtable")},
}

# Keep public URLs stable. Only serve these bundled scripts and styles.
for folder, assets in {
    "js": ("appearance-bootstrap", "drive-picker", "account", "chat", "mic", "mic-capture", "call", "profile", "memory",
           "space", "browser", "shell", "login", "runner", "mobile", "providers", "platform", "vision", "skydive", "media-diagnostics", "dot", "study", "reply-tools"),
    "css": ("styles", "profile", "voice", "space", "browser", "shell", "login", "mobile", "platform", "skydive"),
}.items():
    for asset in assets:
        filename = f"{asset}.{folder}"
        mime = "text/javascript" if folder == "js" else "text/css"
        STATIC_ROUTES["/" + filename] = (f"{folder}/{filename}", mime + "; charset=utf-8")


ALLOWED_REACTIONS = ("👍", "👎", "❤️", "😂", "🎉", "🤔")
MAX_BLOB_BYTES = 512 * 1024**2


def read_attachments(value):
    if not isinstance(value, list) or len(value) > MAX_ATTACHMENTS:
        raise ValueError(f"Attach up to {MAX_ATTACHMENTS} files.")
    attachments = []
    total = 0
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("Invalid attachment.")
        name, content = item.get("name"), item.get("content")
        try:
            name = validate_filename(name)
        except AttachmentError as exc:
            raise ValueError(str(exc)) from exc
        if not isinstance(content, str) or any(
            (ord(char) < 32 and char not in "\t\n\r") or 127 <= ord(char) <= 159 for char in content
        ):
            raise ValueError("Attachments must contain readable UTF-8 text.")
        try:
            total += len(content.encode("utf-8"))
        except UnicodeError as exc:
            raise ValueError("Attachments must contain readable UTF-8 text.") from exc
        if total > MAX_ATTACHMENT_BYTES:
            raise ValueError("Extracted attachment text is too large.")
        entry = {"name": name, "content": content}
        if "blobId" in item and item["blobId"] is not None:
            entry["blobId"] = call_uuid(item["blobId"])
        attachments.append(entry)
    return attachments


class Chat:
    def __init__(self, database, adapter, *, local_visitor=False):
        self.local_visitor = local_visitor
        self.database = database
        self.adapter = adapter
        if isinstance(adapter, HybridRouterAdapter):
            adapter.database = database
        self.turn_lock = Lock()
        self.recap_ready = Event()
        with closing(storage.connect(database)) as connection, connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL
                )
                """
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(messages)")}
            if "attachments" not in columns:
                connection.execute("ALTER TABLE messages ADD COLUMN attachments TEXT NOT NULL DEFAULT '[]'")
            if "voice_session" not in columns:
                connection.execute("ALTER TABLE messages ADD COLUMN voice_session TEXT")
            if "voice_turn" not in columns:
                connection.execute("ALTER TABLE messages ADD COLUMN voice_turn TEXT")
            if "sources" not in columns:
                connection.execute("ALTER TABLE messages ADD COLUMN sources TEXT NOT NULL DEFAULT '[]'")
            if "client_turn" not in columns:
                connection.execute("ALTER TABLE messages ADD COLUMN client_turn TEXT")
            if "reactions" not in columns:
                connection.execute("ALTER TABLE messages ADD COLUMN reactions TEXT NOT NULL DEFAULT '[]'")
            if "files" not in columns:
                connection.execute("ALTER TABLE messages ADD COLUMN files TEXT NOT NULL DEFAULT '[]'")
            if "thread_id" not in columns:
                connection.execute("ALTER TABLE messages ADD COLUMN thread_id TEXT NOT NULL DEFAULT 'dot'")
            if "created_at" not in columns:
                connection.execute("ALTER TABLE messages ADD COLUMN created_at TEXT")
            if "active_version" not in columns:
                connection.execute("ALTER TABLE messages ADD COLUMN active_version INTEGER NOT NULL DEFAULT 1")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS message_versions (
                    id INTEGER PRIMARY KEY,
                    root_user_id INTEGER NOT NULL,
                    thread_id TEXT NOT NULL,
                    user_content TEXT NOT NULL,
                    assistant_content TEXT NOT NULL,
                    sources TEXT NOT NULL DEFAULT '[]',
                    files TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS client_turn_role ON messages(client_turn, role) "
                "WHERE client_turn IS NOT NULL"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS attachment_blobs (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    data BLOB NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS generated_files (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    data BLOB NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
        self.state = AssistantState(database)
        self.browser = DotBrowserManager()
        self.scheduler = DotScheduler(database, self.state, on_due=self._on_scheduled_due)

    def _on_scheduled_due(self, task_id, title, prompt, kind):
        if kind in ("reminder", "recurring"):
            return f"**Scheduled Reminder: {title}**\n\n{prompt}", []
        articles = []
        if kind in ("monitor", "research"):
            with closing(storage.connect(self.database)) as db:
                if not self.state.online_research(db):
                    raise AssistantUnavailable("Online research is disabled.")
            topic = topic_for(prompt) or ("deep" if kind == "research" else "search")
            articles = find_sources(topic, prompt, config=self.state.get_config())
            if not articles:
                raise AssistantUnavailable("No verified sources available.")
        sources = [{k:v for k,v in a.items() if k!="detail"} for a in articles]
        if kind=="monitor":
            answer = "\n".join("- " + a["title"] for a in articles)
        else:
            context = self.history("dot")[-6:] if kind=="summary" else []
            answer = self.adapter.reply([*context, {"role":"user","content":prompt}],
                articles=articles, instructions="Write a concise scheduled report using only the supplied evidence or recent conversation.")
        return f"**{title}**\n\n{answer}", sources

    def start_recaps(self):
        Thread(target=self._run_recaps, daemon=True, name="call-recaps").start()
        self.recap_ready.set()

    def _run_recaps(self):
        while True:
            self.recap_ready.wait()
            self.recap_ready.clear()
            try:
                while job := self.state.next_call_recap():
                    session, turns, exchanges = job
                    recap = None
                    if exchanges:
                        # Wait for any foreground turn already underway, without holding
                        # its lock during the separate Ollama request.
                        with self.turn_lock:
                            pass
                        try:
                            recap = self.adapter.call_recap(exchanges)
                        except ModelError:
                            logger.warning("Local call recap could not be generated.")
                    self.state.finish_call_recap(session, turns, recap)
            except sqlite3.Error:
                logger.warning("Could not process pending call recaps.")

    def history(self, thread_id="dot"):
        with closing(storage.connect(self.database)) as connection:
            return self._messages(connection, thread_id=thread_id)

    @staticmethod
    def _messages(connection, *, context_after=None, context_before=None, voice_session=None, thread_id="dot"):
        clauses = ["id > ?", "thread_id = ?", "(voice_session IS NULL OR voice_session = ?)"]
        params = [context_after or 0, thread_id or "dot", voice_session]
        if context_before is not None:
            clauses.append("id < ?")
            params.append(context_before)
        rows = connection.execute(
            f"""SELECT id, role, content, attachments, sources, client_turn, reactions, files, created_at, active_version
                FROM messages WHERE {' AND '.join(clauses)} ORDER BY id""",
            tuple(params),
        )
        version_counts = {}
        if context_after is None:
            for uid, cnt in connection.execute(
                "SELECT root_user_id, COUNT(*) FROM message_versions WHERE thread_id = ? GROUP BY root_user_id",
                (thread_id or "dot",),
            ):
                version_counts[uid] = cnt
        messages = []
        for row_id, role, content, encoded, source_json, client_turn, react_json, files_json, created_at, active_version in rows:
            message = {"role": role, "content": content}
            if context_after is None:
                message["id"] = row_id
                if created_at:
                    message["createdAt"] = created_at
                if role == "user" and row_id in version_counts:
                    message["versionCount"] = version_counts[row_id]
                    message["activeVersion"] = active_version or 1
            files = json.loads(encoded)
            if files:
                message["attachments"] = files if context_after is not None else [
                    {"name": item["name"]} for item in files
                ]
            if context_after is None and (sources := json.loads(source_json)):
                message["sources"] = sources
            if context_after is None and role == "user" and client_turn is not None:
                message["requestId"] = client_turn
            if context_after is None and (reactions := json.loads(react_json)):
                message["reactions"] = reactions
            if context_after is None and (generated := json.loads(files_json)):
                message["files"] = generated
            messages.append(message)
        return messages

    def save_blob(self, filename, raw, *, from_chat=False):
        blob_id = str(uuid4())
        mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        now = datetime.now(timezone.utc).isoformat()
        with self.state.lock, closing(storage.connect(self.database)) as connection, connection:
            try:storage.check_blob(connection,len(raw))
            except ValueError as exc:raise AttachmentError(str(exc)) from None
            used = storage.retained_file_bytes(connection,"uploaded")
            if used + len(raw) > MAX_BLOB_BYTES:
                raise AttachmentError("Attachment storage is full. Permanently remove unneeded files from Trash.")
            connection.execute(
                "INSERT INTO attachment_blobs (id, filename, mime_type, data, created_at) VALUES (?, ?, ?, ?, ?)",
                (blob_id, filename, mime_type, raw, now),
            )
            if from_chat: file_privacy.pending_upload(connection,blob_id)
            else: file_privacy.standalone(connection,"uploaded",blob_id,"uploaded")
        return blob_id

    def get_generated_file(self, file_id, *, uploaded=False):
        file_id = call_uuid(file_id)
        with self.state.lock, closing(storage.connect(self.database)) as connection:
            table = "attachment_blobs" if uploaded else "generated_files"
            if file_privacy.hidden(connection,"uploaded" if uploaded else "generated",file_id):
                return None
            return connection.execute(
                f"SELECT filename, mime_type, data FROM {table} WHERE id = ?",
                (file_id,),
            ).fetchone()

    def toggle_reaction(self, message_id, emoji):
        if type(message_id) is not int or message_id <= 0:
            raise ValueError("Invalid message ID.")
        if emoji not in ALLOWED_REACTIONS:
            raise ValueError("Unsupported reaction emoji.")
        with self.state.lock, closing(storage.connect(self.database)) as connection, connection:
            row = connection.execute(
                "SELECT reactions FROM messages WHERE id = ? AND voice_session IS NULL",
                (message_id,),
            ).fetchone()
            if row is None:
                raise ValueError("Message not found.")
            reactions = json.loads(row[0])
            if emoji in reactions:
                reactions = [item for item in reactions if item != emoji]
            else:
                if emoji in ("👍", "👎"):
                    reactions = [item for item in reactions if item not in ("👍", "👎")]
                reactions.append(emoji)
            connection.execute(
                "UPDATE messages SET reactions = ? WHERE id = ?",
                (json.dumps(reactions), message_id),
            )
            return reactions

    @staticmethod
    def _version_info(connection, message_id, version, expected_thread):
        if any(type(value) is not int or not 0 < value < 2**63 for value in (message_id, version)):
            raise ValueError("Invalid message version request.")
        row = connection.execute("""SELECT m.thread_id, m.active_version FROM messages m
            JOIN conversations c ON c.id=m.thread_id WHERE m.id=? AND m.role='user'
            AND m.voice_session IS NULL AND c.locked=0""", (message_id,)).fetchone()
        if not row or (expected_thread is not None and row[0] != expected_thread):
            raise ValueError("This message is not available in this conversation.")
        thread_id, active = row
        total = connection.execute("SELECT COUNT(*) FROM message_versions WHERE thread_id=? AND root_user_id=?",
                                   (thread_id, message_id)).fetchone()[0]
        if version > total:
            raise ValueError("Requested version does not exist.")
        return thread_id, active, total

    def preview_message_version(self, thread_id, message_id, version):
        if not isinstance(thread_id, str) or not 1 <= len(thread_id) <= 64:
            raise ValueError("Choose a saved conversation.")
        with self.state.lock, closing(storage.connect(self.database)) as db:
            tid, active, total = self._version_info(db, message_id, version, thread_id)
            item = db.execute("""SELECT substr(user_content,1,20000), substr(assistant_content,1,64000),
                          length(assistant_content)>64000 FROM message_versions
                          WHERE thread_id=? AND root_user_id=? ORDER BY id LIMIT 1 OFFSET ?""",
                              (tid, message_id, version-1)).fetchone()
            if not item:
                raise ValueError("Requested version does not exist.")
            # Scope: an edited prompt + its associated reply only. No hidden tail, files or metadata.
            return dict(version=version, active=active, total=total, prompt=item[0],
                        reply=item[1], clipped=bool(item[2]))

    def switch_message_version(self, message_id, version, *, expected_thread=None, expected_active=None):
        with self.state.lock, closing(storage.connect(self.database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            thread_id, active, _ = self._version_info(connection,message_id,version,expected_thread)
            if expected_active is not None and (type(expected_active) is not int or expected_active != active):
                raise ValueError("The active version changed. Reopen the preview first.")
            u_text, a_text, src_json, files_json, ts = connection.execute(
                """SELECT user_content, assistant_content, sources, files, created_at FROM message_versions
                   WHERE thread_id=? AND root_user_id=? ORDER BY id LIMIT 1 OFFSET ?""",
                (thread_id,message_id,version-1)).fetchone()
            connection.execute(
                "UPDATE messages SET content = ?, active_version = ? WHERE id = ?",
                (u_text, version, message_id),
            )
            paired = connection.execute(
                """SELECT id FROM messages
                   WHERE id > ? AND thread_id = ? AND voice_session IS NULL AND role = 'assistant'
                   ORDER BY id ASC LIMIT 1""",
                (message_id, thread_id),
            ).fetchone()
            if paired is not None:
                connection.execute(
                    "UPDATE messages SET content = ?, sources = ?, files = ?, created_at = ? WHERE id = ?",
                    (a_text, src_json, files_json, ts, paired[0]),
                )
            return self._messages(connection, thread_id=thread_id)

    @staticmethod
    def _find_blob_for_kind(connection, attachments, context, suffixes):
        candidates = list(attachments)
        for msg in reversed(context):
            if msg.get("role") == "user" and msg.get("attachments"):
                candidates.extend(msg["attachments"])
        for item in candidates:
            blob_id = item.get("blobId")
            name = item.get("name", "")
            if blob_id and Path(name).suffix.lower() in suffixes:
                if file_privacy.hidden(connection,"uploaded",blob_id): continue
                row = connection.execute(
                    "SELECT filename, mime_type, data FROM attachment_blobs WHERE id = ?",
                    (blob_id,),
                ).fetchone()
                if row is not None:
                    return row
        return None

    def _store_generated_files(self, connection, items, *, origin_thread=None, file_kind="created"):
        now = datetime.now(timezone.utc).isoformat()
        stored = []
        for filename, mime_type, data in items:
            storage.check_blob(connection,len(data))
            file_id = str(uuid4())
            connection.execute(
                """INSERT INTO generated_files (id, filename, mime_type, size_bytes, data, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (file_id, filename, mime_type, len(data), data, now),
            )
            if origin_thread is not None: file_privacy.generated(connection,file_id,origin_thread)
            else: file_privacy.standalone(connection,"generated",file_id,file_kind)
            stored.append({"id": file_id, "name": filename, "mime": mime_type, "size": len(data)})
        return stored

    @staticmethod
    def _literal_or_referenced_text(content, context):
        if m := re.search(r'(?:"([^"]{2,})"|:\s*(.+))$', content.strip(), re.S):
            candidate = (m.group(1) or m.group(2) or "").strip()
            if candidate:
                return candidate
        if re.search(r"\b(?:that|this|above|previous|last\s+reply|it)\b", content, re.I):
            for msg in reversed(context):
                if msg.get("role") == "assistant" and msg.get("content", "").strip():
                    return msg["content"].strip()
        return ""

    def _run_file_action(self, action, content, attachments, context, instructions, memory, progress, cancelled, adapter):
        if action == "image_to_pdf":
            with self.state.lock, closing(storage.connect(self.database)) as connection:
                blob = self._find_blob_for_kind(connection, attachments, context, IMAGE_EXTENSIONS)
            if blob is None:
                return "No uploaded image was found in this conversation. Attach a PNG, JPEG, WEBP, BMP, or GIF image and ask again.", []
            filename, _, raw = blob
            try:
                out_name, mime, data = convert_image_to_pdf(filename, raw)
            except FileGenerationError as exc:
                return str(exc), []
            return f"Converted **{filename}** to PDF: **{out_name}**.", [(out_name, mime, data)]

        if action == "pdf_to_images":
            with self.state.lock, closing(storage.connect(self.database)) as connection:
                blob = self._find_blob_for_kind(connection, attachments, context, {".pdf"})
            if blob is None:
                return "No uploaded PDF was found in this conversation. Attach a PDF file and ask again.", []
            filename, _, raw = blob
            try:
                outputs = convert_pdf_to_images(filename, raw)
            except FileGenerationError as exc:
                return str(exc), []
            return f"Converted **{filename}** into {len(outputs)} PNG page image(s).", outputs

        if action == "create_audio":
            spoken = self._literal_or_referenced_text(content, context)
            if not spoken:
                user_msg = {"role": "user", "content": content}
                if attachments:
                    user_msg["attachments"] = attachments
                spoken = adapter.reply([*context, user_msg], instructions=instructions, memory=memory, cancelled=cancelled)
            fmt = "mp3" if re.search(r"\bmp3\b", content, re.I) else "wav"
            try:
                out_name, mime, data = build_audio_from_text(spoken, fmt=fmt)
            except FileGenerationError as exc:
                return str(exc), []
            return f"Created audio file **{out_name}**.", [(out_name, mime, data)]

        if action == "create_image":
            try:
                out_name, mime, data, note = build_generated_image(content, cfg=self.state.get_config(), cancelled=cancelled, local_visitor=self.local_visitor)
            except FileGenerationError as exc:
                return str(exc), []
            return note, [(out_name, mime, data)]

        if action in ("create_pdf", "create_docx", "create_xlsx", "create_pptx", "create_md", "create_csv", "create_json", "create_txt"):
            doc_text = ""
            if re.search(r"\b(?:with\s+(?:exact\s+)?text|containing|saying)\b", content, re.I) or (
                re.search(r"\b(?:that|this|above|previous|last\s+reply)\b", content, re.I) and not attachments
            ):
                doc_text = self._literal_or_referenced_text(content, context)
            if not doc_text:
                draft_prompt = (
                    f"Write only the clean document text (using headings and bullet points where helpful) "
                    f"for this user request, without meta commentary about creating files:\n{content}"
                )
                if action in {"create_xlsx", "create_csv"}:
                    draft_prompt += "\nUse only comma-separated values with a header row, no markdown."
                elif action == "create_pptx":
                    draft_prompt += "\nStart each slide title with ## and put its bullets on separate lines."
                elif action == "create_json":
                    draft_prompt += "\nReturn only valid JSON."
                user_msg = {"role": "user", "content": draft_prompt}
                if attachments:
                    user_msg["attachments"] = attachments
                doc_text = adapter.reply([*context, user_msg], instructions=instructions, memory=memory, cancelled=cancelled)
            try:
                if action not in {"create_pdf", "create_docx"}:
                    from backend.files_gen import build_document
                    out = build_document("document." + action[7:], doc_text)
                    return f"Created **{out[0]}**.", [out]
                if action == "create_pdf":
                    out_name, mime, data = build_pdf_from_text("Document", doc_text, "document.pdf")
                    return f"Created PDF **{out_name}**.\n\n{doc_text}", [(out_name, mime, data)]
                out_name, mime, data = build_docx_from_text("Document", doc_text, "document.docx")
                return f"Created Word document **{out_name}**.\n\n{doc_text}", [(out_name, mime, data)]
            except FileGenerationError as exc:
                return str(exc), []
        return None, []

    def turn(self, content, attachments=(), *, voice=(None, None), progress=None, disconnected=None,
             request_id=None, generation=None, timing=None, reuse_attachments_from=None,
             edit_message_id=None, thread_id="dot", resolved_thread=None, temporary_context=None, personalized=False, personal=None, visual_frame=None, draft_project="General", draft_project_id=None, study_mode=None, plan_only=False):
        attachments = list(attachments)
        current_text_only=bool(personal and personal.provider=="openrouter")
        if current_text_only and (attachments or reuse_attachments_from is not None or edit_message_id is not None or
                voice[0] is not None or visual_frame or plan_only or study_mode is True or detect_file_action(content)):
            raise AssistantUnavailable("OpenRouter free is for a new typed text message only, without files, voice, Study or Plan.")
        is_draft = (thread_id == "__draft__")
        if is_draft:
            try: draft_project = projects.project_name(draft_project or "General", general=True)
            except ValueError as exc: raise AssistantUnavailable(str(exc)) from exc
        thread_id = "dot" if not thread_id else str(thread_id)[:64]
        generation = self.state.ensure_available(generation)
        voice_session = voice[0]
        if plan_only and (voice_session or thread_id in ("dot", "__temp__") or visual_frame or edit_message_id):
            raise AssistantUnavailable("Plan first is available for a new typed request in a saved or draft chat.")
        received_at = datetime.now(timezone.utc).isoformat() if voice_session else None
        cfg = self.state.get_config()

        def lookup_sources(topic_name):
            if progress:
                progress({"searching": True})
            if cfg.get("search_provider", "builtin") != "builtin" and cfg.get("search_api_key"):
                return find_sources(topic_name, content, config=cfg)
            return find_sources(topic_name, content)

        def cancelled():
            return generation != self.state.generation or (disconnected is not None and disconnected())

        def check_voice(connection):
            if voice_session is not None and (cancelled() or connection.execute(
                "SELECT 1 FROM call_ends WHERE session = ?", (voice_session,)
            ).fetchone()):
                raise VoiceTurnCancelled

        reminder = voice_session and re.match(r"^(?:hey (?:dot|oxygen)[, ]+)?(?:please )?remind me\b", content, re.I)
        topic = None if current_text_only or plan_only or reminder or visual_frame or (voice_session is None and detect_file_action(content)) else topic_for(content)
        # Personal web tools have their own, explicit per-session consent.
        personal_search = bool(not plan_only and personal and personal.search != "off" and
                               (topic or personal.search == "always"))
        if personal_search:
            topic = None
        voice_research = None
        if voice_session is not None and topic:
            # A public feed read can outlast an ended call. Do not hold up the next turn.
            with self.state.lock, closing(storage.connect(self.database)) as connection:
                check_voice(connection)
                enabled = self.state.online_research(connection) and not personal
            voice_research = enabled, lookup_sources(topic) if enabled else []

        queued_at = perf_counter()
        with self.turn_lock:
            if timing is not None:
                timing["queue"] = (perf_counter() - queued_at) * 1000
            with self.state.lock, closing(storage.connect(self.database)) as connection:
                self.state.check_generation(generation)
                check_voice(connection)
                if is_draft:
                    try: draft_project = projects.require(connection, draft_project, draft_project_id)
                    except ValueError as exc: raise AssistantUnavailable(str(exc)) from exc
                if not attachments and reuse_attachments_from is not None:
                    source_row = connection.execute(
                        "SELECT attachments FROM messages WHERE id = ? AND role = 'user' AND voice_session IS NULL",
                        (reuse_attachments_from,),
                    ).fetchone()
                    if source_row is not None:
                        attachments = json.loads(source_row[0])
                if any(f.get("blobId") and (file_privacy.hidden(connection,"uploaded",f["blobId"]) or
                           not connection.execute("SELECT 1 FROM attachment_blobs WHERE id=?",(f["blobId"],)).fetchone())
                       for f in attachments):
                    raise AssistantUnavailable("File unavailable. Restore it from Trash, unlock the original chat, or attach it again.")
                user = {"role": "user", "content": content}
                if attachments:
                    user["attachments"] = attachments
                if request_id is not None:
                    if cancelled():
                        raise ReplyCancelled
                    saved = connection.execute(
                        "SELECT content, attachments FROM messages WHERE client_turn = ? AND role = 'user'",
                        (request_id,),
                    ).fetchone()
                    if saved is not None:
                        if saved[0] != content or json.loads(saved[1]) != list(attachments):
                            raise AssistantUnavailable("This send ID belongs to a different message.")
                        return self._messages(connection, thread_id=thread_id)
                _, _, instructions, _, context_after, _ = self.state.snapshot(connection)
                prefs = json.loads(cfg.get("ui_prefs") or "{}")
                if prefs.get("customInstructionsEnabled") is False:
                    instructions = ""
                project_context = projects.instruction_context(connection, thread_id, draft_project=draft_project)
                if project_context[1]:
                    # Explicit project guidance overrides global custom instructions.
                    instructions = "Project instructions (only for this conversation’s current project):\n" + project_context[1]
                if voice_session is not None:
                    studying = False  # Live calls use their separate permission and turn flow.
                elif thread_id in ("__draft__", "__temp__"):
                    studying = study_mode is True
                    if studying and (project_context[0] or (is_draft and draft_project != "General")):
                        raise AssistantUnavailable("Study is available in ordinary and Temporary chats, not projects.")
                else:
                    mode_row = connection.execute("""SELECT study FROM conversations WHERE id=? AND mode='chat'
                                                  AND space='General' AND locked=0 AND archived=0""", (thread_id,)).fetchone()
                    studying = bool(mode_row and mode_row[0])
                    if study_mode is not None and study_mode != studying:
                        raise AssistantUnavailable("Study setting changed. Reopen this chat and retry.")
                guidance = AssistantState.preference_prompt(cfg)
                if guidance:
                    instructions = (instructions + "\n" + guidance).strip()
                context_thread = "dot" if is_draft else thread_id
                context = [] if (is_draft or current_text_only) else self._messages(
                    connection,
                    context_after=context_after,
                    context_before=edit_message_id,
                    voice_session=voice_session,
                    thread_id=context_thread,
                )
                if current_text_only:
                    if studying:
                        raise AssistantUnavailable("Turn off Study to send a current text message with OpenRouter free.")
                    instructions, memory = "", []
                elif thread_id == "__temp__":
                    context = temporary_context or []
                    if personalized:
                        memory = self.state.relevant_memories(connection, content) if prefs.get("memory", True) else []
                    else:
                        instructions, memory = "", []
                else:
                    memory = self.state.relevant_memories(connection, content) if prefs.get("memory", True) else []
                if plan_only:
                    if studying:
                        raise AssistantUnavailable("Turn off Study before choosing Plan first.")
                    if not is_draft and not connection.execute("SELECT 1 FROM conversations WHERE id=? AND mode='chat' AND locked=0 AND archived=0", (thread_id,)).fetchone():
                        raise AssistantUnavailable("Choose an active chat for Plan first.")
                    instructions = (instructions + "\n" + PLAN_GUIDANCE).strip()
                    topic = None
                    personal_search = False
                if studying:
                    # Apply after stripping personal instructions in unpersonalized Temporary Chat.
                    instructions = (instructions + "\n" + STUDY_GUIDANCE).strip()
                    # Study mode uses the selected conversational model, not implicit file/online actions.
                    topic = None
                    personal_search = False
                research_enabled = self.state.online_research(connection) and not personal
            try:
                browser_source = self.browser.evidence(content) if not (current_text_only or studying or plan_only) and voice_session is None and thread_id != "__temp__" else None
            except (ValueError, OSError) as exc:
                raise AssistantUnavailable(str(exc)) from exc
            if browser_source:
                articles = [browser_source]
            elif voice_research is None:
                articles = lookup_sources(topic) if topic and research_enabled else []
            else:
                research_enabled, articles = voice_research
            sources = [
                {key: value for key, value in article.items() if key != "detail"} for article in articles
            ]
            file_action = detect_file_action(content) if not (current_text_only or studying or plan_only) and voice_session is None and not browser_source else None
            adapter = self.adapter
            if personal:
                adapter = providers.PersonalAdapter(personal, self.database, sources,
                                                     personal_search and not browser_source, cfg.get("reasoning"),
                                                     prefs.get("autoEffort", True))
            generated_blobs = []
            if file_action is not None and thread_id == "__temp__":
                raise AssistantUnavailable("Use a saved chat to generate files.")
            if file_action is not None:
                model_started = perf_counter()
                try:
                    answer, generated_blobs = self._run_file_action(
                        file_action, content, attachments, context, instructions, memory, progress, cancelled, adapter
                    )
                    if progress is not None and answer:
                        progress({"modelFirstMs": round((perf_counter() - model_started) * 1000), "fragment": answer})
                        progress({"modelCompleteMs": round((perf_counter() - model_started) * 1000)})
                finally:
                    if timing is not None:
                        timing["model"] = (perf_counter() - model_started) * 1000
            elif reminder:
                answer = "Open the call transcript and choose Review reminder to confirm the time. Nothing is scheduled yet."
            elif visual_frame:
                if progress:
                    progress({"viewing": True})
                try:
                    guide = screen_guide.inspect_frame(visual_frame, content, personal=personal, database=self.database,
                                                       voice=True, context=context, cancelled=cancelled, instructions=instructions)
                except ValueError as exc:
                    raise AssistantUnavailable("Unable to read this frame. Stop sharing and try again.") from exc
                answer = guide["answer"]
            elif (topic in ("weather", "currency") and articles and
                  articles[0].get("publisher") in ("Open-Meteo", "Frankfurter · ECB")):
                answer = articles[0]["detail"]
            elif (articles and topic and not browser_source and not personal
                  and os.getenv("BOT_HOSTED") == "1" and os.getenv("BOT_PROVIDER") == "embedded"):
                # Quote the evidence directly on the tiny CPU model, which can invent numbers.
                excerpts = articles[:1 if voice_session else 3]
                answer = "\n\n".join(f"{item['title']}. {item['detail']}" if voice_session else
                                      f"{item['title']} [{i}]\n{item['detail']}"
                                      for i, item in enumerate(excerpts, 1))
            elif topic and not articles:
                answer = ("Web search is off for this model. Choose Auto or Always in API settings to check live sources."
                          if personal else research_unavailable(content, enabled=research_enabled))
            else:
                options = {}
                if (studying or plan_only) and isinstance(adapter, HybridRouterAdapter):
                    options["guided_study"] = True
                if memory:
                    options["memory"] = memory
                if articles:
                    options["articles"] = articles
                if progress is not None:
                    options.update(progress=progress, cancelled=cancelled, voice_call=(voice_session is not None))
                elif request_id is not None:
                    options["cancelled"] = cancelled
                model_started = perf_counter()
                try:
                    answer = adapter.reply([*context, user], instructions=instructions, **options)
                finally:
                    if timing is not None:
                        timing["model"] = (perf_counter() - model_started) * 1000
            if plan_only:
                answer = "**Plan only — no scheduled task, search, browser or file-generation action was run.**\n\n" + answer
            with self.state.lock, closing(storage.connect(self.database)) as connection, connection:
                self.state.check_generation(generation)
                check_voice(connection)
                if request_id is not None and cancelled():
                    raise ReplyCancelled
                now_ts = datetime.now(timezone.utc).isoformat()
                if thread_id == "__temp__":
                    return [
                        {**user, "requestId": request_id, "createdAt": now_ts},
                        {"role": "assistant", "content": answer, "sources": sources, "files": [], "createdAt": now_ts},
                    ]
                connection.execute("BEGIN IMMEDIATE")
                if is_draft:
                    try: draft_project = projects.require(connection, draft_project, draft_project_id)
                    except ValueError as exc: raise AssistantUnavailable(str(exc)) from exc
                # Prevent an in-flight reply generated under one project's private
                # instructions from being stored under a different project.
                if project_context != projects.instruction_context(connection, thread_id, draft_project=draft_project):
                    raise AssistantUnavailable("Project or project instructions changed. Retry the message.")
                if is_draft:
                    new_id = str(uuid4())
                    title = " ".join(content.split())[:44] or "New chat"
                    connection.execute(
                        """INSERT INTO conversations (id, title, mode, space, pinned, locked, archived, created_at, updated_at, study)
                           VALUES (?, ?, 'chat', ?, 0, 0, 0, ?, ?, ?)""",
                        (new_id, title, draft_project, now_ts, now_ts, int(studying)),
                    )
                    thread_id = new_id
                if isinstance(resolved_thread, dict):
                    resolved_thread["id"] = thread_id
                file_privacy.bind_uploads(connection,attachments,thread_id)
                stored_files = self._store_generated_files(connection, generated_blobs, origin_thread=thread_id) if generated_blobs else []
                if edit_message_id is not None and voice_session is None:
                    existing_user = connection.execute(
                        "SELECT content, created_at FROM messages WHERE id = ? AND thread_id = ? AND role = 'user' AND voice_session IS NULL",
                        (edit_message_id, thread_id),
                    ).fetchone()
                    paired_asst = connection.execute(
                        """SELECT id, content, sources, files, created_at FROM messages
                           WHERE id > ? AND thread_id = ? AND voice_session IS NULL AND role = 'assistant'
                           ORDER BY id ASC LIMIT 1""",
                        (edit_message_id, thread_id),
                    ).fetchone()
                    if existing_user is not None and paired_asst is not None:
                        existing_versions = connection.execute(
                            "SELECT COUNT(*) FROM message_versions WHERE thread_id = ? AND root_user_id = ?", (thread_id, edit_message_id)
                        ).fetchone()[0]
                        if existing_versions == 0:
                            connection.execute(
                                """INSERT INTO message_versions
                                   (root_user_id, thread_id, user_content, assistant_content, sources, files, created_at)
                                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                                (
                                    edit_message_id, thread_id, existing_user[0], paired_asst[1],
                                    paired_asst[2], paired_asst[3], existing_user[1] or now_ts,
                                ),
                            )
                        connection.execute(
                            """INSERT INTO message_versions
                               (root_user_id, thread_id, user_content, assistant_content, sources, files, created_at)
                               VALUES (?, ?, ?, ?, ?, ?, ?)""",
                            (
                                edit_message_id, thread_id, content, answer,
                                json.dumps(sources), json.dumps(stored_files), now_ts,
                            ),
                        )
                        next_v = connection.execute(
                            "SELECT COUNT(*) FROM message_versions WHERE thread_id = ? AND root_user_id = ?", (thread_id, edit_message_id)
                        ).fetchone()[0]
                        connection.execute(
                            "UPDATE messages SET content = ?, attachments = ?, created_at = ?, active_version = ? WHERE id = ?",
                            (content, json.dumps(attachments), now_ts, next_v, edit_message_id),
                        )
                        connection.execute(
                            "UPDATE messages SET content = ?, sources = ?, files = ?, created_at = ? WHERE id = ?",
                            (answer, json.dumps(sources), json.dumps(stored_files), now_ts, paired_asst[0]),
                        )
                    else:
                        edit_message_id = None
                if edit_message_id is None:
                    connection.executemany(
                        """INSERT INTO messages
                           (role, content, attachments, voice_session, voice_turn, sources, client_turn, files, thread_id, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            ("user", content, json.dumps(attachments), *voice, "[]", request_id, "[]", thread_id, received_at or now_ts),
                            ("assistant", answer, "[]", *voice, json.dumps(sources), request_id, json.dumps(stored_files), thread_id, now_ts),
                        ),
                    )
                self.state.touch_conversation(connection, thread_id, fallback_title=content)
                if not plan_only and prefs.get("memory", True) and cfg.get("auto_memory", "1") == "1":
                    existing = self.state._memories(connection)
                    if candidate := detect_auto_memory(content, existing):
                        now = datetime.now(timezone.utc).isoformat()
                        if len(existing) < 100:
                            connection.execute(
                                "INSERT INTO assistant_memories (note, updated_at) VALUES (?, ?)", (candidate, now)
                            )
                            record_activity(connection, "Auto-saved memory note", now)
                self.state.record_reply(connection)
                return {"reply": answer, "sources": sources} if voice_session is not None else self._messages(connection, thread_id=thread_id)

    def list_space_files(self):
        with self.state.lock, closing(storage.connect(self.database)) as connection:
            gen_rows = connection.execute(
                "SELECT id, filename, mime_type, size_bytes, created_at FROM generated_files ORDER BY created_at DESC"
            ).fetchall()
            blob_rows = connection.execute(
                "SELECT id, filename, mime_type, LENGTH(data), created_at FROM attachment_blobs ORDER BY created_at DESC"
            ).fetchall()
            hidden = file_privacy.hidden_files(connection)
            kinds = file_privacy.file_kinds(connection)
        files = []
        for fid, name, mime, size_b, created in gen_rows:
            if ("generated",fid) in hidden: continue
            files.append({
                "id": fid, "name": name, "mime": mime, "size": size_b,
                "createdAt": created, "source": "generated", "fileKind":kinds.get(("generated",fid),"unknown"), "url": f"/api/files/{fid}",
            })
        for bid, name, mime, size_b, created in blob_rows:
            if ("uploaded",bid) in hidden: continue
            files.append({
                "id": bid, "name": name, "mime": mime, "size": size_b,
                "createdAt": created, "source": "uploaded", "fileKind":kinds.get(("uploaded",bid),"unknown"), "url": f"/api/blobs/{bid}",
            })
        files.sort(key=lambda item: item.get("createdAt") or "", reverse=True)
        return files

    def delete_space_file(self, file_id, source="generated"):
        file_id = call_uuid(file_id)
        with self.state.lock, closing(storage.connect(self.database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            file_trash.move(connection,source,file_id)
        return self.list_space_files()

    def storage_stats(self):
        db_bytes = self.database.stat().st_size if self.database.exists() else 0
        with self.state.lock, closing(storage.connect(self.database)) as connection:
            if storage.remote_enabled():
                db_bytes=connection.execute("PRAGMA page_count").fetchone()[0]*connection.execute("PRAGMA page_size").fetchone()[0]
            msg_count = connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            conv_count = connection.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
            gen_count, gen_bytes = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(size_bytes), 0) FROM generated_files"
            ).fetchone()
            blob_count, blob_bytes = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(LENGTH(data)), 0) FROM attachment_blobs"
            ).fetchone()
            trash_count,trash_bytes=connection.execute("SELECT count(*),coalesce(sum(size_bytes),0) FROM space_trash").fetchone()
            revision_count,revision_bytes=connection.execute("SELECT count(*),coalesce(sum(length(data)+length(CAST(source_text AS BLOB))),0) FROM space_draft_versions").fetchone()
            note_count,note_bytes=connection.execute("SELECT count(*),coalesce(sum(length(CAST(excerpt AS BLOB))+length(CAST(note AS BLOB))),0) FROM space_draft_notes").fetchone()
        return {
            "storageMode": "remote" if storage.remote_enabled() else "ephemeral" if os.getenv("BOT_EPHEMERAL") == "1" else "server-file",
            "databaseBytes": db_bytes,
            "messagesCount": msg_count,
            "conversationsCount": conv_count,
            "generatedFilesCount": gen_count,
            "generatedFilesBytes": gen_bytes,
            "uploadedBlobsCount": blob_count,
            "uploadedBlobsBytes": blob_bytes,
            "trashFilesCount":trash_count,
            "trashFilesBytes":trash_bytes,
            "draftVersionsCount":revision_count,
            "draftVersionsBytes":revision_bytes,
            "draftNotesCount":note_count,
            "draftNotesBytes":note_bytes,
        }


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        # OAuth helper query strings may contain a single-use code or state. Never log them.
        path=getattr(self,"path","").partition("?")[0]
        if path.startswith("/auth/qr/"):
            self.log_message("QR sign-in HTTP %s",code)
            return
        if path.startswith("/provider-auth/"):
            self.log_message("Provider authorization HTTP %s", code)
            return
        if path.startswith("/__/auth/"):
            self.log_message("Firebase auth helper HTTP %s", code)
            return
        super().log_request(code,size)

    def __init__(self, *args, chat, transcriber, **kwargs):
        self.chat = chat
        self.transcription = transcriber
        super().__init__(*args, **kwargs)

    personal = None

    def _model_status(self):
        if self.personal:
            return self.personal.status(self.chat.state.get_config().get("reasoning", "fast"))
        return self.chat.adapter.status()

    def _allows_personal_keys(self):
        # Set once from launch configuration, never from Host, Origin, or client data.
        return getattr(self.server, "local_personal_keys", False) is True

    def _provider_change(self):
        if not self._allows_personal_keys():
            self.close_connection = True  # no need to read any credential-bearing body
            return self._json(403, {"error": "Personal API keys are available only in a local ChatTPG installation."})
        accounts = getattr(self.server, "accounts", None)
        if not accounts:
            return self._json(400, {"error": "Use local model settings in single-user mode."})
        origin = urlsplit(self.headers.get("Origin", ""))
        if origin.scheme != "https" and origin.hostname not in ("localhost", "127.0.0.1", "::1"):
            return self._json(403, {"error": "API connections require HTTPS or localhost."})
        if not accounts.allow("provider:" + self.owner, 15):
            return self._json(429, {"error": "Wait a minute before changing connections again."})
        try:
            result = accounts.providers.change(self.session_id, self.owner, self._read_json_body(4096))
        except (ValueError, ModelError, RecursionError) as exc:
            message = str(exc) if isinstance(exc, ModelError) or type(exc) is ValueError else "Invalid connection request."
            return self._json(400, {"error": message})
        return self._json(200, result)

    def _public_not_found(self, unified):
        """Only a plain, unknown public document navigation; never an auth/API route."""
        if not unified or self.command not in ("GET", "HEAD"):
            return False
        path = self.path
        # Deliberately conservative: ordinary single-segment public URLs,
        # no query, encoded path, extension, reserved endpoint or workspace
        # header. Keep unknown API/assets/private requests on existing gates.
        if (not re.fullmatch(r"/[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", path)
                or path in STATIC_ROUTES or path in PLUGIN_REFERENCE_ASSETS
                or path.lower() in ("/api", "/auth", "/provider-auth", "/oxygen-app", "/v1",
                                    "/account", "/workspace", "/plugin-reference")
                or self.headers.get_all("Host") != [unified.host]
                or self.headers.get_all("Origin") not in (None, [unified.origin])
                or any(name.lower().startswith("x-oxygen-") for name in self.headers.keys())
                or self.headers.get_all("Authorization") is not None
                or self.headers.get_all("Sec-Fetch-Dest") not in (None, ["document"])
                or self.headers.get_all("Sec-Fetch-Mode") not in (None, ["navigate"])
                or not any(item.split(";", 1)[0].strip().lower() == "text/html"
                           for item in self.headers.get("Accept", "").split(","))):
            return False
        body = (ROOT / "web/public-not-found.html").read_bytes()
        self.send_response(404)
        for name, value in (
            ("Content-Type", "text/html; charset=utf-8"),
            ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
            ("Content-Security-Policy", "default-src 'none'; style-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'"),
            ("X-Frame-Options", "DENY"),
        ):
            self.send_header(name, value)
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(body)
        return True

    def do_HEAD(self):
        unified = getattr(self.server, "oxygen_unified", None)
        if unified and unified.handle(self):
            return
        if self._public_not_found(unified):
            return
        if self.path.partition("?")[0] not in ("/", "/api/health"):
            return self.send_error(405)
        self.do_GET()

    def do_GET(self):
        unified = getattr(self.server, "oxygen_unified", None)
        if unified and unified.handle(self):
            return
        if self._public_not_found(unified):
            return
        if not self._is_local():
            return
        path_only, _, raw_query = self.path.partition("?")
        if path_only.startswith("/provider-auth/"):
            from backend.hosted_oauth import handle
            return handle(self, ROOT)
        query_params = parse_qs(raw_query)
        thread_id = (query_params.get("thread") or ["dot"])[0] or "dot"
        if path_only == "/api/health":
            return self._json(200, {"status": "ok"})
        if path_only in STATIC_ROUTES:
            if not (ROOT / "web" / STATIC_ROUTES[path_only][0]).is_file():
                return self._json(404, {"error": "Asset unavailable."})
            filename, content_type = STATIC_ROUTES[path_only]
            body = (ROOT / "web" / filename).read_bytes()
            if path_only == "/" and self._allows_personal_keys():
                # Public HTML contains no personal key form. Add it ONLY to local responses.
                prefix, start, rest = body.partition(b"<!-- local-provider-dialog:start -->")
                _, end, suffix = rest.partition(b"<!-- local-provider-dialog:end -->")
                if start and end:
                    body = prefix + (ROOT / "web/local-provider-settings.html").read_bytes() + suffix
            self._send(HTTPStatus.OK, body, content_type)
        elif path_only in PLUGIN_REFERENCE_ASSETS:
            asset, content_type = PLUGIN_REFERENCE_ASSETS[path_only]
            # Unified hosting already holds the deterministic, validated guest
            # build in memory. Local installs use the exact same checked-in source.
            mounted = unified.guest.assets.get(asset) if unified else None
            if mounted is not None:
                self._send(HTTPStatus.OK, mounted[1], content_type)
            else:
                filename = ROOT / "guest" / "before-login" / asset
                if not filename.is_file() or filename.is_symlink():
                    return self._json(404, {"error": "Directory asset unavailable."})
                self._send(HTTPStatus.OK, filename.read_bytes(), content_type)
        elif path_only == "/manifest.webmanifest":
            manifest = {
                "name": "ChatTPG — TOD",
                "short_name": "ChatTPG",
                "id": "/", "scope": "/",
                "icons": [{"src": f"/icon-{s}.png", "type": "image/png", "sizes": f"{s}x{s}"} for s in (192,512)],
                "shortcuts": [{"name":"New chat", "url":"/?view=new"}, {"name":"TOD", "url":"/?thread=dot"}],
                "start_url": "/",
                "display": "standalone",
                "background_color": "#ffffff",
                "theme_color": "#ffffff",
            }
            self._send(HTTPStatus.OK, json.dumps(manifest).encode("utf-8"), "application/manifest+json; charset=utf-8")
        elif path_only == "/api/status":
            self._json(HTTPStatus.OK, self._model_status())
        elif path_only == "/api/mic":
            self._json(HTTPStatus.OK, {
                **self.transcription.adapter.status(), "maxSeconds": MAX_SECONDS,
                **({"cloud": True, "ready": True, "message": "OpenAI transcription"} if self.personal and self.personal.speech else {}),
                "previewSeconds": PREVIEW_SECONDS, "previewTimeout": PREVIEW_TIMEOUT,
                "sharedFreeDictation": bool(getattr(self, "owner", None) and
                    getattr(getattr(unified, "guest_api", None), "workspace_dictation", False)),
            })
        elif path_only == "/api/conversations":
            try:
                self._json(HTTPStatus.OK, {"conversations": self.chat.state.list_conversations(), "projects": projects.list_projects(self.chat.state)})
            except sqlite3.Error as exc:
                self._database_error(exc)
        elif path_only == "/api/messages/version-preview":
            try:
                key = (query_params.get("message") or [""])[0]
                version = (query_params.get("version") or [""])[0]
                preview = self.chat.preview_message_version((query_params.get("thread") or [""])[0], int(key), int(version))
            except (ValueError, OverflowError):
                self._json(400, {"error":"This message version is not available in this conversation."})
            except sqlite3.Error as exc:
                self._database_error(exc)
            else:
                self._json(200, preview)
        elif path_only == "/api/history":
            try:
                self._json(HTTPStatus.OK, {
                    "messages": self.chat.history(thread_id=thread_id),
                    "calls": self.chat.state.call_cards(thread_id=thread_id),
                    "thread": thread_id,
                })
            except sqlite3.Error as exc:
                self._database_error(exc)
        elif path_only == "/api/space/files":
            try:
                self._json(HTTPStatus.OK, {"files": self.chat.list_space_files()})
            except sqlite3.Error as exc:
                self._database_error(exc)
        elif path_only == "/api/usage":
            self._json(200, conversations.usage(self.chat.state))
        elif path_only == "/api/storage":
            try:
                self._json(HTTPStatus.OK, self.chat.storage_stats())
            except sqlite3.Error as exc:
                self._database_error(exc)
        elif path_only == "/api/profile":
            try:
                self._json(HTTPStatus.OK, self.chat.state.profile())
            except sqlite3.Error as exc:
                self._database_error(exc)
        elif path_only == "/api/settings":
            try:
                raw_cfg = self.chat.state.get_config()
                tts = tts_capabilities(raw_cfg)
                tasks = self.chat.scheduler.list_tasks()
                self._json(HTTPStatus.OK, {
                    "config": self.chat.state.public_config(),
                    "tts": tts,
                    "plugins": plugin_catalog(
                        raw_cfg,
                        scheduler_count=len(tasks),
                        browser_active=self.chat.browser.status()["active"],
                        tts_caps=tts,
                    ),
                    "modelStatus": self._model_status(),
                })
            except sqlite3.Error as exc:
                self._database_error(exc)
        elif path_only == "/api/tasks":
            try:
                self._json(HTTPStatus.OK, {"tasks": self.chat.scheduler.list_tasks()})
            except sqlite3.Error as exc:
                self._database_error(exc)
        elif path_only == "/api/browser":
            self._json(HTTPStatus.OK, self.chat.browser.status())
        elif path_only == "/api/browser/frame.jpg":
            try:
                data = self.chat.browser.screenshot() or self.chat.browser.cached_screenshot()
            except Exception as exc:
                self._json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
            else:
                if not data:
                    self._json(HTTPStatus.NOT_FOUND, {"error": "Browser is not open."})
                else:
                    self._send(HTTPStatus.OK, data, "image/jpeg")
        elif path_only == "/api/avatar-image":
            try:
                image = self.chat.state.avatar_image()
            except sqlite3.Error as exc:
                self._database_error(exc)
            else:
                if image:
                    self._send(HTTPStatus.OK, image, "image/png")
                else:
                    self._json(HTTPStatus.NOT_FOUND, {"error": "No custom avatar is saved."})
        elif path_only == "/api/calls":
            try:
                self._json(HTTPStatus.OK, {"calls": self.chat.state.call_cards(thread_id=thread_id)})
            except sqlite3.Error as exc:
                self._database_error(exc)
        elif path_only.startswith("/api/calls/"):
            session_id = path_only[len("/api/calls/"):]
            try:
                transcript = self.chat.state.call_transcript(session_id)
            except ValueError:
                self._json(HTTPStatus.BAD_REQUEST, {"error": "Invalid call session ID."})
            except sqlite3.Error as exc:
                self._database_error(exc)
            else:
                self._json(HTTPStatus.OK, transcript)
        elif path_only == "/api/memory":
            try:
                self._json(HTTPStatus.OK, {"memories": self.chat.state.memories()})
            except sqlite3.Error as exc:
                self._database_error(exc)
        elif path_only.startswith(("/api/files/", "/api/blobs/")):
            file_id = path_only[len("/api/files/"):]
            try:
                row = self.chat.get_generated_file(file_id, uploaded=path_only.startswith("/api/blobs/"))
            except ValueError:
                self._json(HTTPStatus.BAD_REQUEST, {"error": "Invalid file ID."})
            except sqlite3.Error as exc:
                self._database_error(exc)
            else:
                if row is None:
                    self._json(HTTPStatus.NOT_FOUND, {"error": "File not found."})
                else:
                    filename, mime_type, data = row
                    ascii_name = re.sub(r'[^A-Za-z0-9._-]', "_", filename) or "download"
                    disposition = "inline" if "inline=1" in raw_query.split("&") else "attachment"
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
                    self.send_header("Content-Type", mime_type)
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header(
                        "Content-Disposition",
                        f'{disposition}; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(filename)}',
                    )
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    self.wfile.write(data)
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})

    def do_POST(self):
        unified = getattr(self.server, "oxygen_unified", None)
        if unified and unified.handle(self):
            return
        if not self._is_local():
            return
        if self.path.startswith("/provider-auth/"):
            from backend.hosted_oauth import handle
            return handle(self, ROOT)
        if self.path == "/api/skydive":
            if self.personal and self.personal.provider=="openrouter":
                return self._json(400,{"error":"OpenRouter free does not accept screen or camera frames. Disconnect to use Skydive."})
            return screen_guide.handle(self)
        if self.path == "/api/provider":
            return self._provider_change()
        if self.path == "/api/workspace":
            from backend.workspace_api import handle
            return handle(self)
        if self.path in ("/api/transcribe", "/api/transcribe/preview"):
            self._transcribe(preview=self.path.endswith("/preview"))
            return
        if self.path == "/api/profile":
            self._update_profile()
            return
        if self.path == "/api/conversations":
            self._update_conversations()
            return
        if self.path == "/api/settings":
            self._update_settings()
            return
        if self.path == "/api/tasks":
            self._update_tasks()
            return
        if self.path == "/api/browser":
            self._update_browser()
            return
        if self.path == "/api/slack":
            self._send_slack()
            return
        if self.path == "/api/tts":
            self._speak_tts()
            return
        if self.path == "/api/memory":
            self._update_memory()
            return
        if self.path == "/api/call-end":
            self._record_call_end()
            return
        if self.path == "/api/attachments":
            self._extract_attachment()
            return
        if self.path == "/api/reactions":
            self._toggle_reaction()
            return
        if self.path == "/api/messages/version":
            self._switch_message_version()
            return
        if self.path == "/api/space/files":
            try:
                data = self._read_json_body(1024)
                if data.get("action") == "delete":
                    files = self.chat.delete_space_file(data.get("id"), data.get("source", "generated"))
                    self._json(HTTPStatus.OK, {"files": files})
                else:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "Unsupported Space action."})
            except (ValueError, sqlite3.Error) as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if self.path != "/api/chat":
            self._json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})
            return
        if self.headers.get_content_type() != "application/json":
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected a JSON request."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if size > MAX_REQUEST_BYTES + screen_guide.MAX_FRAME:
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "The request is too large."})
            return
        try:
            if size <= 0:
                raise ValueError
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict) or not isinstance(payload.get("message"), str):
                raise ValueError
            if size > MAX_REQUEST_BYTES and not (
                    "voice" in payload and isinstance(payload.get("frame"), str) and
                    size - len(payload["frame"]) <= MAX_REQUEST_BYTES):
                return self._json(413, {"error":"The request is too large."})
            message = payload["message"].strip()
            message.encode("utf-8")
        except (AttributeError, RecursionError, ValueError):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "Enter a message to send."})
            return
        router = self.personal and self.personal.provider=="openrouter"
        if router:
            if (payload.get("openRouterCurrentTurn") is not True or not message or "voice" in payload
                    or payload.get("frame") is not None or payload.get("attachments")
                    or payload.get("reuseAttachmentsFrom") is not None or payload.get("editMessageId") is not None
                    or payload.get("studyMode") is True or payload.get("planOnly") is True):
                return self._json(400, {"error":"OpenRouter free sends only an explicitly submitted current typed message, without files, voice, edits, Study or Plan."})
        elif payload.get("openRouterCurrentTurn") is True:
            return self._json(409, {"error":"OpenRouter connection changed. Reconnect before sending."})
        try:
            attachments = read_attachments(payload.get("attachments", []))
        except ValueError as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        voice = (None, None)
        if "voice" in payload:
            source = payload["voice"]
            try:
                if not isinstance(source, dict) or not message or attachments:
                    raise ValueError
                voice = (call_uuid(source.get("session")), call_uuid(source.get("turn")))
            except ValueError:
                self._json(HTTPStatus.BAD_REQUEST, {"error": "Invalid voice turn."})
                return
        thread_id = str(payload.get("threadId") or "dot")[:64]
        if thread_id != "__draft__" and self.chat.state.is_locked(thread_id):
            self._json(HTTPStatus.CONFLICT, {"error": "This conversation is locked. Unlock it from the sidebar menu first."})
            return
        if len(message) > MAX_MESSAGE_LENGTH:
            self._json(HTTPStatus.BAD_REQUEST, {"error": f"Use at most {MAX_MESSAGE_LENGTH:,} characters."})
            return
        plan_only = payload.get("planOnly", False)
        if type(plan_only) is not bool:
            return self._json(400, {"error":"Choose Plan first on or off."})
        if plan_only and voice[0] is not None:
            return self._json(400, {"error":"Plan first is for typed chat requests only."})
        if voice[0] is not None:
            frame = payload.get("frame")
            if frame is not None and (not isinstance(frame,str) or not 64 <= len(frame) <= screen_guide.MAX_FRAME):
                return self._json(400, {"error":"Invalid visual input."})
            self._voice_reply(message, voice, thread_id=thread_id, frame=frame)
            return

        request_id = None
        generation = payload.get("generation")
        reuse_from = payload.get("reuseAttachmentsFrom")
        edit_message_id = payload.get("editMessageId")
        stream = bool(payload.get("stream"))
        try:
            if "requestId" in payload:
                request_id = call_uuid(payload["requestId"])
            if generation is not None and (type(generation) is not int or generation < 0):
                raise ValueError
            if reuse_from is not None and (type(reuse_from) is not int or reuse_from <= 0):
                raise ValueError
            if edit_message_id is not None and (type(edit_message_id) is not int or edit_message_id <= 0):
                raise ValueError
        except ValueError:
            self._json(HTTPStatus.BAD_REQUEST, {"error": "Invalid send ID or assistant session."})
            return
        if not message and not attachments and reuse_from is None:
            self._json(HTTPStatus.BAD_REQUEST, {"error": "Enter a message or choose an attachment."})
            return
        study_mode = payload.get("studyMode")
        if "studyMode" in payload and type(study_mode) is not bool:
            return self._json(400, {"error": "Choose Study on or off."})
        self.temp_history = []
        if thread_id == "__temp__":
            recent = payload.get("temporaryContext", [])
            if not isinstance(recent, list) or len(recent) > 24 or reuse_from or edit_message_id:
                return self._json(400, {"error": "Invalid temporary context."})
            for entry in recent:
                if (not isinstance(entry, dict) or entry.get("role") not in ("user", "assistant")
                        or not isinstance(entry.get("content"), str)):
                    return self._json(400, {"error": "Invalid temporary message."})
                self.temp_history.append({"role": entry["role"], "content": entry["content"][:20000]})
        self._typed_reply(message, attachments, request_id, generation, stream=stream, reuse_from=reuse_from,
                          edit_message_id=edit_message_id, thread_id=thread_id,
                          study_mode=study_mode, plan_only=plan_only, personalized=payload.get("personalized") is True, draft_project=payload.get("draftProject", "General"), draft_project_id=payload.get("draftProjectId"))

    def _typed_reply(self, message, attachments, request_id, generation, *, stream=False, reuse_from=None,
                     edit_message_id=None, thread_id="dot", personalized=False, draft_project="General", draft_project_id=None, study_mode=None, plan_only=False):
        started = perf_counter()
        timing = {}
        resolved_thread = {"id": thread_id}
        label = request_id[:8] if request_id else "legacy"
        self.log_message("Text send %s started", label)
        if stream:
            def send(event):
                self.wfile.write((json.dumps(event) + "\n").encode("utf-8"))
                self.wfile.flush()

            try:
                self.close_connection = True
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Connection", "close")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                try:
                    messages = self.chat.turn(
                        message, attachments, request_id=request_id, generation=generation,
                        timing=timing, progress=send, disconnected=self._client_disconnected,
                        reuse_attachments_from=reuse_from, edit_message_id=edit_message_id,
                        thread_id=thread_id, resolved_thread=resolved_thread, temporary_context=self.temp_history,
                        personalized=personalized, personal=self.personal, draft_project=draft_project, draft_project_id=draft_project_id, study_mode=study_mode, plan_only=plan_only,
                    )
                except ReplyCancelled:
                    if not self._client_disconnected():
                        send({"error": "Stopped."})
                except (AssistantUnavailable, ModelError) as exc:
                    send({"error": str(exc)})
                except sqlite3.Error:
                    send({"error": "Could not access the local chat history."})
                else:
                    timing["total"] = round((perf_counter() - started) * 1000)
                    out = {"messages": messages, "timing": timing, "threadId": resolved_thread["id"]}
                    if thread_id == "__temp__":
                        out["temporary"] = True
                    if thread_id == "__draft__":
                        out["conversations"] = self.chat.state.list_conversations()
                    send(out)
            except ConnectionError:
                pass
            finally:
                self.log_message("Text send %s finished in %.0f ms (queue %.0f ms, model %.0f ms)", label,
                                 (perf_counter() - started) * 1000, timing.get("queue", 0), timing.get("model", 0))
            return
        try:
            try:
                messages = self.chat.turn(message, attachments, request_id=request_id, generation=generation,
                                          timing=timing, disconnected=self._client_disconnected,
                                          reuse_attachments_from=reuse_from, edit_message_id=edit_message_id,
                                          thread_id=thread_id, resolved_thread=resolved_thread, temporary_context=self.temp_history,
                                          personalized=personalized, personal=self.personal, draft_project=draft_project, draft_project_id=draft_project_id, study_mode=study_mode, plan_only=plan_only)
            except ReplyCancelled:
                if not self._client_disconnected():
                    self._json(HTTPStatus.CONFLICT, {"error": "This send was interrupted. Retry when ready."})
            except AssistantUnavailable as exc:
                self._json(HTTPStatus.CONFLICT, {"error": str(exc)})
            except ModelError as exc:
                self._json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
            except sqlite3.Error as exc:
                self._database_error(exc)
            else:
                out = {"messages": messages, "threadId": resolved_thread["id"]}
                if thread_id == "__temp__":
                    out["temporary"] = True
                if thread_id == "__draft__":
                    out["conversations"] = self.chat.state.list_conversations()
                self._json(HTTPStatus.OK, out)
        except ConnectionError:
            pass
        finally:
            self.log_message("Text send %s finished in %.0f ms (queue %.0f ms, model %.0f ms)", label,
                             (perf_counter() - started) * 1000, timing.get("queue", 0), timing.get("model", 0))

    def _voice_reply(self, message, voice, *, thread_id="dot", frame=None):
        def send(event):
            self.wfile.write((json.dumps(event) + "\n").encode("utf-8"))

        try:
            self.close_connection = True
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Connection", "close")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                result = self.chat.turn(
                    message, voice=voice, progress=send, disconnected=self._client_disconnected, thread_id=thread_id,
                    personal=self.personal, visual_frame=frame
                )
            except VoiceTurnCancelled:
                return
            except (AssistantUnavailable, ModelError) as exc:
                send({"error": str(exc)})
            except sqlite3.Error:
                send({"error": "Could not access the local chat history."})
            else:
                send(result)
        except ConnectionError:
            pass

    def _update_profile(self):
        if self.headers.get_content_type() != "application/json":
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected a JSON request."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_AVATAR_REQUEST:
                raise ValueError("Invalid assistant settings request size.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict) or not isinstance(data.get("action"), str):
                raise ValueError("Choose an assistant action.")
            result = self.chat.state.change(data)
        except (ValueError, RecursionError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except sqlite3.Error as exc:
            self._database_error(exc)
        else:
            if data["action"] == "resume":
                self.chat.recap_ready.set()
            self._json(HTTPStatus.OK, result)

    def _update_memory(self):
        if self.headers.get_content_type() != "application/json":
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected a JSON request."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                raise ValueError("Invalid memory request size.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Invalid memory request.")
            memories = self.chat.state.change_memory(data)
        except (ValueError, RecursionError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except sqlite3.Error as exc:
            self._database_error(exc)
        else:
            self._json(HTTPStatus.OK, {"memories": memories})

    def _record_call_end(self):
        if self.headers.get_content_type() != "application/json":
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected a JSON request."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_REQUEST_BYTES:
                raise ValueError("Invalid call record.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Invalid call record.")
            calls = self.chat.state.record_call_end(data)
        except (ValueError, RecursionError):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "Invalid call record."})
        except AssistantUnavailable as exc:
            self._json(HTTPStatus.CONFLICT, {"error": str(exc)})
        except sqlite3.Error as exc:
            self._database_error(exc)
        else:
            self.chat.recap_ready.set()
            self._json(HTTPStatus.OK, {"calls": calls})

    def _toggle_reaction(self):
        if self.headers.get_content_type() != "application/json":
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected a JSON request."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1024:
                raise ValueError("Invalid reaction request.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Invalid reaction request.")
            reactions = self.chat.toggle_reaction(data.get("messageId"), data.get("emoji"))
        except (ValueError, RecursionError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except sqlite3.Error as exc:
            self._database_error(exc)
        else:
            self._json(HTTPStatus.OK, {"messageId": data["messageId"], "reactions": reactions})

    def _switch_message_version(self):
        try:
            data = self._read_json_body(1024)
            messages = self.chat.switch_message_version(data.get("messageId"), data.get("version"),
                                                        expected_thread=data.get("threadId"), expected_active=data.get("expectedActive"))
        except (ValueError, RecursionError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except sqlite3.Error as exc:
            self._database_error(exc)
        else:
            self._json(HTTPStatus.OK, {"messages": messages})

    def _extract_attachment(self):
        try:
            self.chat.state.ensure_available()
        except AssistantUnavailable as exc:
            self._json(HTTPStatus.CONFLICT, {"error": str(exc)})
            return
        raw_name = self.headers.get("X-File-Name", "")
        filename = unquote(raw_name).strip()
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if size <= 0:
            self._json(HTTPStatus.BAD_REQUEST, {"error": f"{filename or 'File'} is empty."})
            return
        if storage.remote_enabled() and size>storage.REMOTE_BLOB_MAX:
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE,{"error":"Durable file limit is 1 MiB per file."});return
        if size > MAX_UPLOAD_BYTES:
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {
                "error": f"{filename or 'File'} exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MiB upload limit."
            })
            return
        try:
            raw = self.rfile.read(size)
            if len(raw) != size:
                return
            extracted = extract_attachment(filename, raw, transcriber_adapter=self.transcription.adapter)
            if self.headers.get("X-Temporary") != "1":
                extracted["blobId"] = self.chat.save_blob(extracted["name"], raw, from_chat=self.headers.get("X-Chat-Upload") == "1")
        except AttachmentError as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except sqlite3.Error as exc:
            self._database_error(exc)
        except Exception:
            self.log_error("Attachment extraction error for %s", filename)
            self._json(HTTPStatus.BAD_REQUEST, {"error": f"Could not read {filename or 'this attachment'}."})
        else:
            self._json(HTTPStatus.OK, extracted)

    def _transcribe(self, *, preview):
        # This explicit marker is sent only after per-recording consent in
        # the normal-chat dictation UI. Calls/TOD continue on the old route.
        markers = self.headers.get_all("X-Workspace-Dictation", [])
        guest = getattr(getattr(self.server, "oxygen_unified", None), "guest_api", None)
        shared = markers == ["groq-free-v1"]
        if markers and (not shared or not getattr(self, "owner", None) or
                not getattr(guest, "workspace_dictation", False) or
                len(self.headers.get_all("X-Oxygen-Workspace-Context", [])) != 1 or
                self.headers.get_all("Host") != [guest.host] or
                self.headers.get_all("Origin") != [guest.origin] or
                (guest.scheme == "https" and not (
                    callable(getattr(self.request, "cipher", None)) or
                    guest.trusted_https_proxy and self.headers.get_all("X-Forwarded-Proto") == ["https"]
                ))):
            self.close_connection = True
            self._send_transcription(403, {"error":"Shared free dictation unavailable for this request."})
            return
        try:
            generation = self.chat.state.ensure_available()
        except AssistantUnavailable as exc:
            self._send_transcription(HTTPStatus.CONFLICT, {"error": str(exc)})
            return
        cloud = self.personal and self.personal.speech
        if not shared and not cloud and not self.transcription.adapter.status()["ready"]:
            self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Local microphone transcription is not configured."})
            return
        if self.headers.get_content_type() != "audio/wav" or (shared and (
                self.headers.get_all("Content-Type") != ["audio/wav"] or
                self.headers.get_all("Transfer-Encoding") or self.headers.get_all("Content-Encoding") or
                len(self.headers.get_all("Content-Length", [])) != 1)):
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected microphone audio in WAV format."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        limit = MAX_PREVIEW_BYTES if preview else MAX_AUDIO_BYTES
        if shared and preview: limit = min(limit, 44 + 192000)
        if size > limit:
            seconds = (6 if shared else PREVIEW_SECONDS) if preview else MAX_SECONDS
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": f"Use at most {seconds} seconds of audio."})
            return
        try:
            if size <= 44:
                raise ValueError
            audio = self.rfile.read(size)
            if len(audio) != size:
                return
            signal = validate_audio(audio)
        except ConnectionError:
            return
        except (EOFError, ValueError, wave.Error):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "Invalid microphone WAV. Expected 16 kHz, 16-bit mono PCM."})
            return
        try:
            if signal["peak"] < MIN_SIGNAL_PEAK:
                payload = {"outcome": "no-signal", "audio": signal}
            else:
                cancelled = lambda: generation != self.chat.state.generation or self._client_disconnected()
                language = self.headers.get("X-Speech-Language", "")
                if shared:
                    with wave.open(io.BytesIO(audio), "rb") as recording:
                        pcm = recording.readframes(recording.getnframes())
                        if recording.readframes(1) or len(pcm) < 9600:
                            return self._send_transcription(400, {"error":"Recording is too short."})
                    status, payload = guest.dictation_for_workspace(pcm,self.client_address[0],
                        preview=preview,language=language,cancelled=cancelled)
                    if generation != self.chat.state.generation:
                        return self._send_transcription(409, {"error":"Assistant session changed."})
                    return self._send_transcription(status,payload)
                if cloud:
                    if preview:
                        return self._send_transcription(200, {"outcome":"preview-unavailable"})
                    text = providers.transcribe(self.personal, audio, language)
                else:
                    text = self.transcription.transcribe(audio, cancelled, preview=preview, language=language)
                payload = {
                    "outcome": "transcript" if text else "no-speech", "text": text, "audio": signal,
                }
        except PreviewUnavailable as exc:
            payload = {"outcome": str(exc)}
        except TranscriptionError as exc:
            self._send_transcription(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
            return
        except TranscriptionCancelled:
            if generation != self.chat.state.generation:
                self._send_transcription(HTTPStatus.CONFLICT, {"error": "Assistant session changed."})
            return
        if generation != self.chat.state.generation:
            self._send_transcription(HTTPStatus.CONFLICT, {"error": "Assistant session changed."})
            return
        self._send_transcription(HTTPStatus.OK, payload)

    def _send_transcription(self, status, payload):
        try:
            self._json(status, payload)
        except ConnectionError:
            pass

    def _client_disconnected(self):
        try:
            readable, _, _ = select([self.connection], [], [], 0)
            return bool(readable) and not self.connection.recv(1, socket.MSG_PEEK)
        except OSError:
            return True

    def _read_json_body(self, max_bytes=8192):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Expected a JSON request.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= max_bytes:
            raise ValueError("Invalid request size.")
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object.")
        return data

    def _update_conversations(self):
        try:
            data = self._read_json_body(1024 * 1024)
            action = data.get("action")
            if action in {"project-create", "project-rename", "project-delete", "project-instructions"}:
                return self._json(200, projects.mutate(self.chat.state, action, data))
            if action == "search":
                return self._json(200, {"results": conversations.search(self.chat.state, data.get("query"))})
            if action == "export-text":
                from backend.chat_export import text_snapshot
                return self._json(200, text_snapshot(self.chat.state, data))
            if action == "global-search":
                return self._json(200, content_search.search(self.chat.state, data.get("query"), data.get("category")))
            if action == "search-result":
                return self._json(200, content_search.resolve(self.chat.state, data.get("kind"), data.get("id"), data.get("source")))
            if action == "branch":
                cid = conversations.branch_at_reply(self.chat.state, data.get("id"), data.get("replyId"))
                return self._json(200, {"id": cid})
            if action == "save-temporary":
                cid = conversations.save_temporary(self.chat.state, data.get("messages"))
                return self._json(200, {"id": cid})
            if action == "create":
                created = self.chat.state.create_conversation(
                    title=data.get("title") or "New chat",
                    mode=data.get("mode") or "chat",
                    space=data.get("space") or "General", project_id=data.get("projectId"),
                )
                self._json(HTTPStatus.OK, {"created": created, "conversations": self.chat.state.list_conversations()})
            elif action == "rename":
                items = self.chat.state.rename_conversation(data.get("id"), data.get("title"))
                self._json(HTTPStatus.OK, {"conversations": items})
            elif action == "study":
                items = self.chat.state.set_study(data.get("id"), data.get("enabled"))
                self._json(HTTPStatus.OK, {"conversations": items})
            elif action == "pin":
                items = self.chat.state.update_conversation_meta(data.get("id"), pinned=data.get("pinned"))
                self._json(HTTPStatus.OK, {"conversations": items})
            elif action == "lock":
                items = self.chat.state.update_conversation_meta(data.get("id"), locked=data.get("locked"))
                self._json(HTTPStatus.OK, {"conversations": items})
            elif action == "archive":
                items = self.chat.state.update_conversation_meta(data.get("id"), archived=data.get("archived"))
                self._json(HTTPStatus.OK, {"conversations": items})
            elif action == "move":
                items = self.chat.state.update_conversation_meta(data.get("id"), space=data.get("space"), project_id=data.get("projectId"))
                self._json(HTTPStatus.OK, {"conversations": items})
            elif action == "delete":
                if not self.chat.turn_lock.acquire(blocking=False):
                    raise ValueError("Wait for the active chat response to finish before deleting.")
                try:
                    items = self.chat.state.delete_conversation(
                        data.get("id"), trash_origin_files=data.get("trashOriginFiles", False))
                finally:
                    self.chat.turn_lock.release()
                self._json(HTTPStatus.OK, {"conversations": items})
            else:
                raise ValueError("Choose create, rename, pin, lock, archive, move, or delete.")
        except (ValueError, RecursionError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except sqlite3.Error as exc:
            self._database_error(exc)

    def _update_settings(self):
        try:
            data = self._read_json_body(64000)
            if getattr(self.server, "accounts", None) or not self._allows_personal_keys():
                from backend.assistant_state import SECRET_KEYS
                restricted = SECRET_KEYS | {"provider", "openai_base_url",
                                            "gemini_model", "openai_model", "search_provider"}
                current = self.chat.state.get_config()
                if any(k in restricted and v not in (None, "", "__KEEP__", current.get(k))
                       for k, v in data.items()):
                    raise ValueError("The host manages AI providers and credentials.")
                data = {k: v for k, v in data.items() if k not in restricted}
            self.chat.state.update_config(data)
            raw_cfg = self.chat.state.get_config()
            tts = tts_capabilities(raw_cfg)
            self._json(HTTPStatus.OK, {
                "config": self.chat.state.public_config(),
                "tts": tts,
                "plugins": plugin_catalog(
                    raw_cfg,
                    scheduler_count=len(self.chat.scheduler.list_tasks()),
                    browser_active=self.chat.browser.status()["active"],
                    tts_caps=tts,
                ),
                "modelStatus": self._model_status(),
            })
        except (ValueError, RecursionError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except sqlite3.Error as exc:
            self._database_error(exc)

    def _update_tasks(self):
        try:
            data = self._read_json_body(4096)
            action = data.get("action")
            if action in ("add", "edit"):
                if data.get("kind") in ("research","monitor") and not self.chat.state.profile()["onlineResearch"]:
                    raise ValueError("Enable online research in Dot before scheduling public searches.")
            if action == "edit":
                tasks = self.chat.scheduler.edit_task(data.get("id"), data.get("revision"),
                    data.get("title"), data.get("prompt"), kind=data.get("kind"),
                    interval_minutes=data.get("intervalMinutes"), next_run_at=data.get("nextRunAt"),generation=data.get("generation"))
            elif action == "add":
                tasks = self.chat.scheduler.add_task(
                    data.get("title"),
                    data.get("prompt"),
                    kind=data.get("kind","reminder"),
                    delay_minutes=data.get("delayMinutes", 5),
                    interval_minutes=data.get("intervalMinutes", 0),generation=data.get("generation"),
                )
            elif action == "toggle":
                tasks = self.chat.scheduler.toggle_task(data.get("id"), data.get("enabled"),generation=data.get("generation"))
            elif action == "delete":
                tasks = self.chat.scheduler.delete_task(data.get("id"),generation=data.get("generation"))
            elif action == "run-due":
                self.chat.scheduler.run_due_once(generation=data.get("generation"))
                tasks = self.chat.scheduler.list_tasks()
            else:
                raise ValueError("Choose add, edit, toggle, delete, or run-due.")
            self._json(HTTPStatus.OK, {"tasks": tasks})
        except (ValueError, RecursionError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except sqlite3.Error as exc:
            self._database_error(exc)

    def _update_browser(self):
        try:
            data = self._read_json_body(4096)
            action = data.get("action")
            if action == "navigate":
                actor = "user" if data.get("manual") is True else "dot"
                st = self.chat.browser.navigate(data.get("url", ""), actor=actor)
            elif action == "search":
                actor = "user" if data.get("manual") is True else "dot"
                self.chat.browser.require_search(actor)
                query = data.get("query")
                if (not isinstance(query,str) or not query.strip() or len(query.strip())>160 or
                    any(ord(c)<32 or 127<=ord(c)<=159 for c in query)):
                    raise ValueError("Enter a search query of 1–160 characters without control characters.")
                accounts = getattr(self.server,"accounts",None)
                if accounts and not accounts.allow("browser-search:"+self.owner,6):
                    self._json(HTTPStatus.TOO_MANY_REQUESTS, {"error":"Search rate limit reached. Try again in a minute."})
                    return
                config = self.chat.state.get_config()
                unified = getattr(self.server, "oxygen_unified", None)
                guest = getattr(unified, "guest_api", None)
                if accounts and guest is not None and guest.search is not None and browser_search_provider(config) == "builtin":
                    # This is an explicit authenticated browser search only.
                    # Same exact origin/transport as guest search plus the
                    # original workspace document's non-credential context.
                    from backend.accounts import digest
                    if (set(data) - {"action", "query", "manual"}
                            or "manual" in data and type(data["manual"]) is not bool
                            or self.headers.get_all("Host") != [guest.host]
                            or self.headers.get_all("Origin") != [guest.origin]
                            or self.headers.get_all("Sec-Fetch-Site") not in (None, ["same-origin"])
                            or self.headers.get_all("X-Oxygen-Workspace-Context") != [
                                digest("oxygen-workspace-context-v1:" + self.session_id)]
                            or guest.scheme == "https" and not (
                                hasattr(self.request,"cipher") and callable(self.request.cipher)
                                or guest.trusted_https_proxy and self.headers.get_all("X-Forwarded-Proto") == ["https"])):
                        return self._json(HTTPStatus.FORBIDDEN, {"error": "Open the browser search from your current workspace."})
                    status, reply = guest.search_for_workspace(query, self.client_address[0])
                    if status != 200:
                        return self._json(status, reply)
                    results, source = reply["results"], "Tavily Web (shared free search)"
                else:
                    results, source = search_browser_web(query,config)
                self.chat.browser.require_search(actor)
                st = {**self.chat.browser.status(), "search":{"query":query.strip(),"results":visible_search_results(results),
                       "source":source}}
            elif action == "control":
                st = self.chat.browser.set_control(data.get("control"))
            elif action in ("click", "type", "key", "scroll", "back", "forward", "reload"):
                st = self.chat.browser.interact(action, data)
            elif action == "read":
                text = self.chat.browser.read_text(limit=100_000)
                st = {**self.chat.browser.status(), "text": text}
            elif action == "close":
                self.chat.browser.close()
                st = self.chat.browser.status()
            else:
                raise ValueError("Unsupported browser command.")
            if action in ("control", "navigate", "close"):
                event = {"control": "Browser control returned to assistant" if st["control"] == "dot" else "Browser control taken over",
                         "navigate": "Opened a browser page", "close": "Closed browser session"}[action]
                with self.chat.state.lock, closing(storage.connect(self.chat.database)) as db, db:
                    record_activity(db, event, datetime.now(timezone.utc).isoformat())
            self._json(HTTPStatus.OK, st)
        except ValueError as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})

    def _send_slack(self):
        try:
            data = self._read_json_body(4096)
            cfg = self.chat.state.get_config()
            send_slack_message(cfg.get("slack_webhook_url"), data.get("text", ""), title=data.get("title"))
            self._json(HTTPStatus.OK, {"ok": True})
        except ValueError as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})

    def _speak_tts(self):
        try:
            data = self._read_json_body(8192)
            text = data.get("text", "")
            cfg = self.chat.state.get_config()
            if self.personal and self.personal.speech:
                cfg = {"tts_mode":"openai", "openai_api_key":self.personal.key, "tts_voice":self.personal.speech}
            mime, audio_bytes, engine = synthesize_speech(text, config=cfg)
        except (ValueError, FileGenerationError) as exc:
            status = HTTPStatus.UNPROCESSABLE_ENTITY if isinstance(exc, FileGenerationBlocked) else HTTPStatus.BAD_REQUEST
            self._json(status, {"error": str(exc)})
        except Exception as exc:
            self._json(HTTPStatus.BAD_GATEWAY, {"error": "Unable to reach the speech service."})
        else:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(audio_bytes)))
            self.send_header("X-Voice-Engine", engine)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(audio_bytes)

    def _is_local(self):
        # The worker sandbox has an opaque origin. Only its public script is anonymous.
        if self.command == "GET" and self.path == "/runner.js":
            return True
        if getattr(self.server, "accounts", None):
            return self.server.accounts.handle(self)
        bound_host = getattr(self.server, "server_address", (HOST, 8000))[0]
        if bound_host not in ("127.0.0.1", "localhost"):
            if self.headers.get("Host"):
                return True
        port = self.server.server_port
        host = HOST if port == 80 else f"{HOST}:{port}"
        origin = self.headers.get("Origin")
        if self.headers.get_all("Host") == [host] and origin in (None, f"http://{host}"):
            return True
        self._json(HTTPStatus.FORBIDDEN, {"error": f"Open the app at http://{host}/."})
        return False

    def _database_error(self, exc):
        self.log_error("SQLite error: %s", exc)
        self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Could not access the local chat history."})

    def _json(self, status, payload):
        self._send(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

    def _send(self, status, body, content_type):
        self.send_response(status)
        if getattr(self, "session_cookie", None):
            self.send_header("Set-Cookie", self.session_cookie)
        if getattr(self, "workspace_sign_in", None):
            self.send_header("X-Oxygen-Sign-In", self.workspace_sign_in)
            self.workspace_sign_in = None
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Permissions-Policy", "microphone=(self)")
        # Manual connector tokens only exist on a locally launched workspace.
        workspace_connect = "'self'" + (" https://api.github.com https://www.googleapis.com https://graph.microsoft.com"
                                          if self._allows_personal_keys() else "")
        self.send_header(
            "Content-Security-Policy",
            ("default-src 'none'; frame-ancestors 'self'; worker-src blob:; script-src 'self'; connect-src 'none'"
             if self.path == "/runner.html" else
            f"default-src 'self'; style-src 'self' 'unsafe-inline'; worker-src 'self' blob:; connect-src {workspace_connect}; img-src 'self' blob: data:; media-src 'self' blob:; frame-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
        )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


def local_personal_keys_allowed(bind_host, env):
    # Local account installs (including loopback-published Compose) also set BOT_HOSTED.
    # Render/unified public entry always takes precedence over other environment settings.
    return (not env.get("RENDER") and not env.get("OXYGEN_UNIFIED_ENTRY")
            and visitor_workspace(bind_host, env.get("BOT_ORIGIN", "")))


def main():
    parser = argparse.ArgumentParser(description="Run the local browser assistant.")
    parser.add_argument("--mock", action="store_true", help="Use a simulated model.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Ollama model tag.")
    parser.add_argument("--host", default=os.environ.get("BOT_HOST") or HOST, help="Bind host (0.0.0.0 for LAN/online host).")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT") or 8000), help="HTTP port (0 for a free port).")
    parser.add_argument("--database", type=Path, help="Override the SQLite database path.")
    parser.add_argument("--mic-test", action="store_true", help="Return a simulated microphone transcript.")
    parser.add_argument("--whisper-exe", type=Path, help="Local whisper-cli.exe path.")
    parser.add_argument("--whisper-model", type=Path, help="Local multilingual whisper.cpp model path.")
    parser.add_argument("--accounts", action="store_true", help="Require login and isolate data by user.")
    parser.add_argument("--data-dir", type=Path, default=Path(os.getenv("BOT_DATA", ROOT / "data")))
    args = parser.parse_args()

    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    database_name = "assistant-mock.sqlite3" if args.mock else "assistant.sqlite3"
    db_path = args.database or ROOT / database_name
    hosted = args.accounts or args.host not in ("127.0.0.1", "localhost") or os.getenv("BOT_HOSTED") == "1"
    if hosted:
        os.environ["BOT_HOSTED"] = "1"
        if args.database or args.mock or args.mic_test:
            parser.error("Use a dedicated data directory and real providers with accounts.")

    def factory(path):
        adapter = MockAdapter() if args.mock else HybridRouterAdapter(args.model, AssistantState(path).get_config)
        workspace = Chat(path, adapter, local_visitor=hosted and visitor_workspace(args.host, os.getenv("BOT_ORIGIN", "")))
        workspace.start_recaps()
        workspace.scheduler.start()
        return workspace

    accounts = chat = None
    if hosted:
        from backend.accounts import Accounts
        storage.configure(args.data_dir)
        accounts = Accounts(args.data_dir, factory)
        accounts.resume()
        storage.verify_startup()
    else:
        chat = factory(db_path)
        Thread(target=chat.adapter.warmup, daemon=True, name="model-warmup").start()
    whisper_exe = args.whisper_exe or Path(shutil.which("whisper-cli") or ROOT / "whisper" / "whisper-cli.exe")
    whisper_model = args.whisper_model or ROOT / "models" / "ggml-base.bin"
    transcriber = (
        TestTranscriptionAdapter() if args.mic_test
        else WhisperAdapter(whisper_exe.resolve(), whisper_model.resolve())
    )
    handler = partial(Handler, chat=chat, transcriber=TranscriptionJobs(transcriber))
    with ThreadingHTTPServer((args.host, args.port), handler) as server:
        server.accounts = accounts
        server.local_personal_keys = local_personal_keys_allowed(args.host, os.environ)
        from backend.hosted_oauth import HostedOAuth
        server.hosted_oauth = HostedOAuth.from_env(os.environ)
        if os.getenv("OXYGEN_UNIFIED_ENTRY") == "pilot":
            from backend.unified_runtime import configured_entry
            server.oxygen_unified = configured_entry(ROOT, accounts)
        display_host = "127.0.0.1" if args.host == "0.0.0.0" else args.host
        print(f"Open http://{display_host}:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            for workspace in list(accounts.workspaces.values()) if accounts else [chat]:
                workspace.scheduler.stop()
                workspace.browser.close()


if __name__ == "__main__":
    main()
