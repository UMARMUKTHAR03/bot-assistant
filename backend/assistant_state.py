"""Persist the single local assistant's profile and activity."""

import json
import sqlite3
from backend import storage, projects, file_privacy, file_trash, space_drafts, space_pages
from bisect import bisect_right
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from threading import Lock
from uuid import UUID

from backend.avatar import clean_thumbnail
from backend.vault import reveal, seal
from backend.research import terms


DEFAULT_NAME = "TOD"
AVATARS = {
    "cloud", "moon", "sprout", "kite", "pebble", "lantern", "star", "raindrop",
    "bot-yellow", "bot-tri", "bot-heart", "bot-sun", "bot-frog", "bot-bunny", "bot-cap",
    "bot-blue", "bot-drop", "bot-fire", "bot-owl", "bot-hood", "bot-leaf", "bot-rack", "bot-tv", "bot-null",
}
MAX_RECAP_TURNS = 1000
MAX_INSTRUCTIONS = 35_000
CONFIG_KEYS = {
    "ui_prefs",
    "provider",          # "ollama" | "gemini" | "openai"
    "ollama_model",
    "reasoning",
    "gemini_api_key",
    "gemini_model",
    "openai_api_key",
    "openai_base_url",
    "openai_model",
    "tts_mode",          # "auto" | "local" | "openai"
    "tts_voice",
    "search_provider",   # "builtin" | "brave" | "tavily" | "serper"
    "search_api_key",
    "auto_memory",       # "1" | "0"
    "slack_webhook_url",
}
SECRET_KEYS = {"gemini_api_key", "openai_api_key", "search_api_key", "slack_webhook_url"}


class AssistantUnavailable(Exception):
    pass


def call_uuid(value):
    if not isinstance(value, str) or len(value) != 36:
        raise ValueError("Invalid call identifier.")
    return str(UUID(value))


def record_activity(connection, event, now):
    connection.execute("INSERT INTO assistant_activity (event, occurred_at) VALUES (?, ?)", (event, now))
    connection.execute(
        "DELETE FROM assistant_activity WHERE id <= (SELECT MAX(id) - 30 FROM assistant_activity)"
    )


class AssistantState:
    def __init__(self, database):
        self.database = database
        self.lock = Lock()
        self.generation = 0
        with closing(storage.connect(database)) as connection, connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS assistant_profile (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    name TEXT NOT NULL,
                    name_default_version INTEGER NOT NULL DEFAULT 1,
                    avatar TEXT NOT NULL,
                    instructions TEXT NOT NULL DEFAULT '',
                    paused INTEGER NOT NULL DEFAULT 0,
                    online_research INTEGER NOT NULL DEFAULT 0,
                    context_after INTEGER NOT NULL DEFAULT 0,
                    last_active TEXT
                );
                CREATE TABLE IF NOT EXISTS assistant_activity (
                    id INTEGER PRIMARY KEY,
                    event TEXT NOT NULL,
                    occurred_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS assistant_avatar (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    image BLOB NOT NULL,
                    version TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS assistant_memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    note TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS call_ends (
                    id INTEGER PRIMARY KEY,
                    session TEXT NOT NULL UNIQUE,
                    after_messages INTEGER NOT NULL,
                    duration INTEGER NOT NULL,
                    voice_turns INTEGER NOT NULL,
                    typed_turns INTEGER NOT NULL,
                    recap TEXT,
                    recap_turns TEXT,
                    thread_id TEXT NOT NULL DEFAULT 'dot'
                );
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'chat',
                    pinned INTEGER NOT NULL DEFAULT 0,
                    locked INTEGER NOT NULL DEFAULT 0,
                    archived INTEGER NOT NULL DEFAULT 0,
                    space TEXT NOT NULL DEFAULT 'General',
                    study INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS space_recent (
                    source TEXT NOT NULL, id TEXT NOT NULL, opened TEXT NOT NULL,
                    PRIMARY KEY(source,id)
                );
                CREATE TABLE IF NOT EXISTS space_favorites (
                    source TEXT NOT NULL CHECK(source IN ('generated','uploaded')), id TEXT NOT NULL,
                    PRIMARY KEY(source,id)
                );
                CREATE TABLE IF NOT EXISTS assistant_config (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            conv_cols = {row[1] for row in connection.execute("PRAGMA table_info(conversations)")}
            if "locked" not in conv_cols:
                connection.execute("ALTER TABLE conversations ADD COLUMN locked INTEGER NOT NULL DEFAULT 0")
            if "archived" not in conv_cols:
                connection.execute("ALTER TABLE conversations ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
            if "space" not in conv_cols:
                connection.execute("ALTER TABLE conversations ADD COLUMN space TEXT NOT NULL DEFAULT 'General'")
            if "study" not in conv_cols:
                connection.execute("ALTER TABLE conversations ADD COLUMN study INTEGER NOT NULL DEFAULT 0")
            projects.initialize(connection)
            file_privacy.initialize(connection)
            space_drafts.initialize(connection)
            space_pages.initialize(connection)
            file_trash.initialize(connection)
            columns = {row[1] for row in connection.execute("PRAGMA table_info(call_ends)")}
            if "interrupted" not in columns:
                connection.execute("ALTER TABLE call_ends ADD COLUMN interrupted TEXT")
            if "recap" not in columns:
                connection.execute("ALTER TABLE call_ends ADD COLUMN recap TEXT")
            if "recap_turns" not in columns:
                connection.execute("ALTER TABLE call_ends ADD COLUMN recap_turns TEXT")
            if "thread_id" not in columns:
                connection.execute("ALTER TABLE call_ends ADD COLUMN thread_id TEXT NOT NULL DEFAULT 'dot'")
            if "online_research" not in {row[1] for row in connection.execute("PRAGMA table_info(assistant_profile)")}:
                connection.execute("ALTER TABLE assistant_profile ADD COLUMN online_research INTEGER NOT NULL DEFAULT 0")
            if "name_default_version" not in {row[1] for row in connection.execute("PRAGMA table_info(assistant_profile)")}:
                # One-time legacy-default migration. Preserve a customized name
                # (including an explicitly renamed Dot) and its saved history.
                connection.execute("ALTER TABLE assistant_profile ADD COLUMN name_default_version INTEGER NOT NULL DEFAULT 1")
                connection.execute(
                    """UPDATE assistant_profile SET name = ?
                       WHERE id = 1 AND name IN ('Dot','DOD')
                       AND NOT EXISTS (SELECT 1 FROM assistant_activity WHERE event = 'Assistant renamed')""",
                    (DEFAULT_NAME,),
                )
            # Version 2 updates the superseded default label once; preserve
            # explicit choices (including a user who deliberately chose DOD).
            connection.execute(
                """UPDATE assistant_profile SET name = ?
                   WHERE id = 1 AND name_default_version < 2
                   AND name IN ('Dot','DOD')
                   AND NOT EXISTS (SELECT 1 FROM assistant_activity WHERE event = 'Assistant renamed')""",
                (DEFAULT_NAME,),
            )
            connection.execute("UPDATE assistant_profile SET name_default_version=2 WHERE id=1")
            connection.execute(
                "INSERT OR IGNORE INTO assistant_profile (id, name, avatar, name_default_version) VALUES (1, ?, 'cloud', 2)",
                (DEFAULT_NAME,),
            )
            connection.execute(
                "UPDATE assistant_profile SET name = ? WHERE id = 1 AND name = 'Local Assistant'",
                (DEFAULT_NAME,),
            )
            now = datetime.now(timezone.utc).isoformat()
            connection.execute(
                """INSERT OR IGNORE INTO conversations (id, title, mode, pinned, created_at, updated_at)
                   VALUES ('dot', ?, 'dot', 1, ?, ?)""",
                (DEFAULT_NAME, now, now),
            )
            connection.execute(
                """UPDATE conversations SET title = ? WHERE id = 'dot' AND title IN ('Dot', 'DOD', 'Local Assistant')
                   AND (SELECT name FROM assistant_profile WHERE id=1) = ?""",
                (DEFAULT_NAME, DEFAULT_NAME),
            )

            for key, raw in connection.execute("SELECT key, value FROM assistant_config").fetchall():
                if key in SECRET_KEYS and raw and not raw.startswith("fernet:"):
                    connection.execute("UPDATE assistant_config SET value=? WHERE key=?", (seal(database, raw), key))

    def snapshot(self, connection):
        return connection.execute(
            "SELECT name, avatar, instructions, paused, context_after, last_active FROM assistant_profile WHERE id = 1"
        ).fetchone()

    def profile(self):
        with self.lock, closing(storage.connect(self.database)) as connection:
            name, avatar, instructions, paused, _, last_active = self.snapshot(connection)
            activity = [
                {"label": label, "at": at}
                for label, at in connection.execute(
                    "SELECT event, occurred_at FROM assistant_activity ORDER BY id DESC LIMIT 8"
                )
            ]
            image = connection.execute("SELECT version FROM assistant_avatar WHERE id = 1").fetchone()
            return {
                "name": name, "avatar": avatar, "instructions": instructions,
                "paused": bool(paused), "lastActive": last_active, "activity": activity,
                "generation": self.generation,
                "customAvatar": image[0] if image else None,
                "onlineResearch": self.online_research(connection),
            }

    def avatar_image(self):
        with self.lock, closing(storage.connect(self.database)) as connection:
            row = connection.execute("SELECT image FROM assistant_avatar WHERE id = 1").fetchone()
            return row[0] if row else None

    @staticmethod
    def online_research(connection):
        return bool(connection.execute("SELECT online_research FROM assistant_profile WHERE id = 1").fetchone()[0])

    @staticmethod
    def _memories(connection):
        return [
            {"id": key, "note": note, "updatedAt": updated}
            for key, note, updated in connection.execute(
                "SELECT id, note, updated_at FROM assistant_memories ORDER BY updated_at DESC, id DESC"
            )
        ]

    def memories(self):
        with self.lock, closing(storage.connect(self.database)) as connection:
            return self._memories(connection)

    def relevant_memories(self, connection, content):
        keywords = terms(content) - {"few", "some", "sentence", "sentences", "briefly", "doing", "examples", "list"}
        if not keywords:
            return []
        ranked = [
            (len(keywords & terms(item["note"])), item["note"]) for item in self._memories(connection)
        ]
        return [note for score, note in sorted(ranked, key=lambda pair: -pair[0]) if score][:3]

    def change_memory(self, data):
        action, key = data.get("action"), data.get("id")
        if key is not None and (type(key) is not int or not 0 < key <= 2**63 - 1):
            raise ValueError("Invalid memory.")
        with self.lock, closing(storage.connect(self.database)) as connection, connection:
            if action == "forget" and key is not None:
                connection.execute("DELETE FROM assistant_memories WHERE id = ?", (key,))
            elif action == "save":
                note = data.get("note")
                if not isinstance(note, str) or not 1 <= len(note.strip()) <= 600 or "\x00" in note:
                    raise ValueError("Enter a memory between 1 and 600 characters.")
                note = note.strip()
                note.encode("utf-8")
                now = datetime.now(timezone.utc).isoformat()
                if key is None:
                    if connection.execute("SELECT COUNT(*) FROM assistant_memories").fetchone()[0] >= 100:
                        raise ValueError("Forget an existing memory before adding another.")
                    connection.execute("INSERT INTO assistant_memories (note, updated_at) VALUES (?, ?)", (note, now))
                elif not connection.execute(
                    "UPDATE assistant_memories SET note = ?, updated_at = ? WHERE id = ?", (note, now, key)
                ).rowcount:
                    raise ValueError("This memory was already forgotten.")
            else:
                raise ValueError("Choose Save or Forget.")
            return self._memories(connection)

    def get_config(self):
        defaults = {
            "ui_prefs": "{}",
            "provider": "ollama",
            "ollama_model": "qwen3:1.7b",
            "reasoning": "fast",
            "gemini_api_key": "",
            "gemini_model": "gemini-2.5-flash",
            "openai_api_key": "",
            "openai_base_url": "https://api.openai.com/v1",
            "openai_model": "gpt-4o-mini",
            "tts_mode": "auto",
            "tts_voice": "auto",
            "search_provider": "builtin",
            "search_api_key": "",
            "auto_memory": "1",
            "slack_webhook_url": "",
        }
        with self.lock, closing(storage.connect(self.database)) as connection:
            for key, value in connection.execute("SELECT key, value FROM assistant_config"):
                if key in defaults:
                    defaults[key] = reveal(self.database, value) if key in SECRET_KEYS else value
        return defaults

    @staticmethod
    def preference_prompt(cfg):
        prefs = json.loads(cfg.get("ui_prefs") or "{}")
        instructions = []
        for key in ("personality", "communication", "replyLanguage"):
            if prefs.get(key) and prefs[key] not in ("Default", "Auto detect"):
                instructions.append(f"{key}: {str(prefs[key])[:80]}")
        styles = {"warmth": ("Keep tone more neutral.", "Use a warmer, more considerate tone."),
                  "enthusiasm": ("Keep enthusiasm understated.", "Express more enthusiasm when appropriate."),
                  "structure": ("Prefer fewer headings and lists when practical.", "Use headings and lists when helpful."),
                  "emojis": ("Prefer fewer emojis.", "Use more emojis when appropriate.")}
        for key, (less, more) in styles.items():
            if prefs.get(key) == "Less":
                instructions.append(less)
            elif prefs.get(key) == "More":
                instructions.append(more)
        for skill in prefs.get("skills", []):
            if skill.get("enabled") is True:
                instructions.append(skill["instructions"])
        return "\n".join(instructions)[:10000]

    def public_config(self):
        cfg = self.get_config()
        out = {}
        for key, value in cfg.items():
            if key in SECRET_KEYS:
                out[key + "_configured"] = bool(value)
                out[key + "_preview"] = ("••••" + value[-4:]) if len(value) >= 4 else ("••••" if value else "")
            else:
                out[key] = value
        return out

    def update_config(self, payload):
        if not isinstance(payload, dict):
            raise ValueError("Invalid configuration payload.")
        with self.lock, closing(storage.connect(self.database)) as connection, connection:
            if "ui_prefs_patch" in payload:
                delta = payload["ui_prefs_patch"]
                if not isinstance(delta, dict) or "ui_prefs" in payload:
                    raise ValueError("Choose a valid preference update.")
                # Merge independent preference edits atomically so a second device cannot
                # overwrite a newly chosen privacy setting with an old full snapshot.
                connection.execute("BEGIN IMMEDIATE")
                saved = connection.execute("SELECT value FROM assistant_config WHERE key='ui_prefs'").fetchone()
                current = json.loads(saved[0] if saved else "{}")
                if not isinstance(current, dict):
                    raise ValueError("Invalid saved preferences.")
                # Prior versions used one browser voice for both surfaces. Preserve
                # the last shared selection before changing Chat's voice alone.
                if "voice" in delta and "dotVoice" not in current and "dotVoice" not in delta:
                    legacy = current.get("voice", "")
                    current["dotVoice"] = legacy if isinstance(legacy, str) and len(legacy)<=512 and "\x00" not in legacy else ""
                payload = {k:v for k,v in payload.items() if k != "ui_prefs_patch"}
                payload["ui_prefs"] = json.dumps({**current, **delta}, ensure_ascii=False)
            for key, raw in payload.items():
                if key not in CONFIG_KEYS:
                    continue
                if raw is None:
                    continue
                val = str(raw).strip()
                if len(val) > (24000 if key == "ui_prefs" else 512) or "\x00" in val:
                    raise ValueError(f"Invalid setting length for {key}.")
                if key == "ui_prefs":
                    prefs = json.loads(val)
                    if not isinstance(prefs, dict) or not isinstance(prefs.get("skills", []), list):
                        raise ValueError("Invalid user preferences.")
                    if "temporaryPersonalized" in prefs and type(prefs["temporaryPersonalized"]) is not bool:
                        raise ValueError("Invalid Temporary chat personalization preference.")
                    if "customInstructionsEnabled" in prefs and type(prefs["customInstructionsEnabled"]) is not bool:
                        raise ValueError("Invalid custom instructions preference.")
                    for size_key in ("messageSize", "codeSize"):
                        if size_key in prefs and prefs[size_key] not in ("Small", "Default", "Large"):
                            raise ValueError(f"Invalid {size_key} preference.")
                    for style_key in ("warmth", "enthusiasm", "structure", "emojis"):
                        if style_key in prefs and prefs[style_key] not in ("Default", "Less", "More"):
                            raise ValueError(f"Invalid {style_key} preference.")
                    if "activityOrder" in prefs and prefs["activityOrder"] not in ("status", "recency"):
                        raise ValueError("Choose status or recency for activity order.")
                    if "workspace" in prefs and prefs["workspace"] not in ("Chat", "Work", "Dot", "Space"):
                        raise ValueError("Choose a supported start screen.")
                    if "nickname" in prefs and (not isinstance(prefs["nickname"], str) or
                            len(prefs["nickname"]) > 40 or any(ord(ch)<32 or ord(ch)==127 for ch in prefs["nickname"])):
                        raise ValueError("Use a nickname of up to 40 characters, without control characters.")
                    if "dotVoice" in prefs and (not isinstance(prefs["dotVoice"], str) or
                            len(prefs["dotVoice"]) > 512 or "\x00" in prefs["dotVoice"]):
                        raise ValueError("Choose a valid browser voice.")
                    for nav_key in ("compactMobileTabs", "hideProjectRecents"):
                        if nav_key in prefs and type(prefs[nav_key]) is not bool:
                            raise ValueError(f"Choose on or off for {nav_key}.")
                    tabs = prefs.get("mobileTabs")
                    mobile_tools = {"Space", "Projects", "Images", "Scheduled", "Codex", "Plugins", "Customize", "Sites",
                                    "Memory", "Slides", "Sheets", "Voice", "Search", "Skydive", "Diagnostics", "Model & API", "Install"}
                    if tabs is not None and (not isinstance(tabs,list) or len(tabs)>2 or
                            any(not isinstance(t,str) or t not in mobile_tools for t in tabs) or len(set(tabs))!=len(tabs)):
                        raise ValueError("Choose up to two valid mobile favorites.")
                    for skill in prefs.get("skills", []):
                        if not isinstance(skill, dict) or not isinstance(skill.get("instructions"), str):
                            raise ValueError("Invalid skill instructions.")
                if key in SECRET_KEYS and val == "__KEEP__":
                    continue
                if key == "reasoning" and val not in ("fast", "medium", "high", "thinking"):
                    raise ValueError("Choose fast, medium, high, or thinking.")
                if key == "provider" and val not in ("ollama", "gemini", "openai"):
                    raise ValueError("Choose ollama, gemini, or openai.")
                if key == "tts_mode" and val not in ("auto", "local", "openai"):
                    raise ValueError("Choose auto, local, or openai.")
                if key == "search_provider" and val not in ("builtin", "brave", "tavily", "serper"):
                    raise ValueError("Choose builtin, brave, tavily, or serper.")
                connection.execute(
                    """INSERT INTO assistant_config (key, value) VALUES (?, ?)
                       ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                    (key, seal(self.database, val) if key in SECRET_KEYS else val),
                )
        return self.public_config()

    def list_conversations(self):
        with self.lock, closing(storage.connect(self.database)) as connection:
            rows = connection.execute(
                """SELECT id, title, mode, pinned, locked, archived, space, created_at, updated_at, study
                   FROM conversations ORDER BY CASE WHEN id='dot' THEN 0 ELSE 1 END, pinned DESC, updated_at DESC"""
            ).fetchall()
            return [
                {
                    "id": cid, "title": title, "mode": mode, "pinned": bool(pinned),
                    "locked": bool(locked), "archived": bool(archived), "space": space,
                    "createdAt": created, "updatedAt": updated, "studyMode": bool(study),
                }
                for cid, title, mode, pinned, locked, archived, space, created, updated, study in rows
            ]

    def create_conversation(self, title="New chat", mode="chat", space="General", project_id=None):
        from uuid import uuid4
        cid = str(uuid4())
        clean_title = " ".join(str(title or "New chat").split())[:80] or "New chat"
        clean_mode = "dot" if mode == "dot" else "chat"
        clean_space = projects.project_name(space or "General", general=True)
        now = datetime.now(timezone.utc).isoformat()
        with self.lock, closing(storage.connect(self.database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            clean_space = (projects.require(connection, clean_space, project_id) if project_id is not None
                           else projects.ensure(connection, clean_space))
            connection.execute(
                """INSERT INTO conversations (id, title, mode, pinned, locked, archived, space, created_at, updated_at)
                   VALUES (?, ?, ?, 0, 0, 0, ?, ?, ?)""",
                (cid, clean_title, clean_mode, clean_space, now, now),
            )
        return {
            "id": cid, "title": clean_title, "mode": clean_mode, "pinned": False,
            "locked": False, "archived": False, "space": clean_space, "createdAt": now, "updatedAt": now,
        }

    def set_study(self, thread_id, enabled):
        if type(enabled) is not bool:
            raise ValueError("Choose Study on or off.")
        with self.lock, closing(storage.connect(self.database)) as db, db:
            changed = db.execute("""UPDATE conversations SET study=? WHERE id=? AND mode='chat'
                                    AND space='General' AND locked=0 AND archived=0""",
                                 (int(enabled), str(thread_id)))
            if changed.rowcount != 1:
                raise ValueError("Study is available in an unlocked ordinary chat.")
        return self.list_conversations()

    def update_conversation_meta(self, thread_id, *, pinned=None, locked=None, archived=None, space=None, project_id=None):
        tid = str(thread_id)
        if tid == "dot":
            raise ValueError("Pinned primary workspace cannot be locked or archived.")
        now = datetime.now(timezone.utc).isoformat()
        with self.lock, closing(storage.connect(self.database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if not connection.execute("SELECT 1 FROM conversations WHERE id = ?", (tid,)).fetchone():
                raise ValueError("Conversation not found.")
            if pinned is not None:
                connection.execute("UPDATE conversations SET pinned = ?, updated_at = ? WHERE id = ?", (int(bool(pinned)), now, tid))
            if locked is not None:
                connection.execute("UPDATE conversations SET locked = ?, updated_at = ? WHERE id = ?", (int(bool(locked)), now, tid))
            if archived is not None:
                connection.execute("UPDATE conversations SET archived = ?, updated_at = ? WHERE id = ?", (int(bool(archived)), now, tid))
            if space is not None:
                clean = projects.project_name(space or "General", general=True)
                clean = (projects.require(connection, clean, project_id) if project_id is not None
                         else projects.ensure(connection, clean))
                connection.execute("UPDATE conversations SET space = ?, updated_at = ?, study = CASE WHEN ? = 'General' THEN study ELSE 0 END WHERE id = ?", (clean, now, clean, tid))
        return self.list_conversations()

    def is_locked(self, thread_id):
        with self.lock, closing(storage.connect(self.database)) as connection:
            row = connection.execute("SELECT locked FROM conversations WHERE id = ?", (str(thread_id or "dot"),)).fetchone()
            return bool(row and row[0])

    def rename_conversation(self, thread_id, title):
        clean_title = " ".join(str(title or "").split())[:80]
        if not clean_title:
            raise ValueError("Enter a conversation title.")
        now = datetime.now(timezone.utc).isoformat()
        with self.lock, closing(storage.connect(self.database)) as connection, connection:
            if not connection.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (clean_title, now, str(thread_id)),
            ).rowcount:
                raise ValueError("Conversation not found.")
        return self.list_conversations()

    def delete_conversation(self, thread_id, *, trash_origin_files=False):
        if not isinstance(thread_id, str) or not thread_id or len(thread_id) > 64:
            raise ValueError("Conversation not found.")
        if type(trash_origin_files) is not bool:
            raise ValueError("Choose whether to move eligible files to Trash.")
        tid = thread_id
        if tid == "dot":
            raise ValueError("The pinned Slash conversation cannot be deleted directly; clear messages via Delete action.")
        with self.lock, closing(storage.connect(self.database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT locked FROM conversations WHERE id = ?", (tid,)).fetchone()
            if row is None:
                raise ValueError("Conversation not found.")
            if row[0]:
                raise ValueError("This conversation is locked. Unlock it before deleting.")
            if trash_origin_files:
                file_trash.move_exclusive_chat_origins(connection, tid)
            has_messages = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages'"
            ).fetchone()
            if has_messages:
                connection.execute("DELETE FROM messages WHERE thread_id = ?", (tid,))
            if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='message_versions'").fetchone():
                connection.execute("DELETE FROM message_versions WHERE thread_id = ?", (tid,))
            connection.execute("DELETE FROM call_ends WHERE thread_id = ?", (tid,))
            connection.execute("DELETE FROM conversations WHERE id = ?", (tid,))
        return self.list_conversations()

    @staticmethod
    def touch_conversation(connection, thread_id, fallback_title=None):
        now = datetime.now(timezone.utc).isoformat()
        tid = str(thread_id or "dot")
        row = connection.execute("SELECT title, pinned FROM conversations WHERE id = ?", (tid,)).fetchone()
        if row is None:
            title = " ".join(str(fallback_title or "New chat").split())[:60] or "New chat"
            connection.execute(
                "INSERT INTO conversations (id, title, mode, pinned, created_at, updated_at) VALUES (?, ?, 'chat', 0, ?, ?)",
                (tid, title, now, now),
            )
        else:
            title, pinned = row
            if not pinned and title == "New chat" and fallback_title:
                next_title = " ".join(str(fallback_title).split())[:52] or "New chat"
                connection.execute("UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?", (next_title, now, tid))
            else:
                connection.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, tid))

    def ensure_available(self, generation=None):
        with self.lock, closing(storage.connect(self.database)) as connection:
            self.check_generation(generation)
            if self.snapshot(connection)[3]:
                raise AssistantUnavailable("Assistant is paused. Choose Resume in Assistant actions.")
            return self.generation

    @staticmethod
    def _call_cards(connection, thread_id="dot"):
        rows = connection.execute(
            """SELECT id, session, after_messages, duration, voice_turns, typed_turns,
               recap, recap_turns IS NOT NULL FROM call_ends WHERE thread_id = ? ORDER BY id""",
            (thread_id,),
        ).fetchall()
        if not rows:
            return []
        # Existing card positions count all stored messages, including former voice bubbles.
        visible_positions = [
            position for position, (session,) in enumerate(
                connection.execute("SELECT voice_session FROM messages WHERE thread_id = ? ORDER BY id", (thread_id,)), 1
            ) if session is None
        ]
        return [
            {
                "order": order, "session": session, "after": bisect_right(visible_positions, after), "duration": duration,
                "voice": voice, "typed": typed, "recap": recap, "recapPending": bool(pending),
            }
            for order, session, after, duration, voice, typed, recap, pending in rows
        ]

    def call_cards(self, thread_id="dot"):
        with self.lock, closing(storage.connect(self.database)) as connection:
            return self._call_cards(connection, thread_id=thread_id)

    def call_transcript(self, session):
        sid = call_uuid(session)
        with self.lock, closing(storage.connect(self.database)) as connection:
            row = connection.execute(
                "SELECT duration, recap, interrupted FROM call_ends WHERE session = ?", (sid,)
            ).fetchone()
            turns = [
                {"id": mid, "role": role, "content": content, "createdAt": stamp,
                 **({"sources":json.loads(sources)} if sources and sources != "[]" else {})}
                for mid, role, content, stamp, sources in connection.execute(
                    "SELECT id, role, content, created_at, sources FROM messages WHERE voice_session = ? ORDER BY id", (sid,)
                )
            ]
            if row and row[2]:
                pending = json.loads(row[2])
                if not connection.execute("SELECT 1 FROM messages WHERE voice_session=? AND voice_turn=?",
                                          (sid, pending["turn"])).fetchone():
                    for role in ("user", "assistant"):
                        if pending.get(role):
                            turns.append({"role":role, "content":pending[role], "createdAt":pending["started"],
                                          "interrupted":True})
            return {
                "session": sid,
                "duration": row[0] if row else 0,
                "recap": row[1] if row else None,
                "messages": turns,
            }

    def record_call_end(self, data):
        session = call_uuid(data.get("session"))
        thread_id = str(data.get("threadId") or "dot")[:64]
        numbers = [data.get(key) for key in ("generation", "duration", "voice", "typed")]
        if any(type(value) is not int or not 0 <= value <= 315_360_000 for value in numbers):
            raise ValueError("Invalid call duration or turn count.")
        generation, duration, voice, typed = numbers
        completed = data.get("completedVoiceTurns", [])
        if not isinstance(completed, list) or len(completed) > min(voice, MAX_RECAP_TURNS):
            raise ValueError("Invalid completed voice turns.")
        turns = list(dict.fromkeys(call_uuid(turn) for turn in completed))
        pending = data.get("interrupted")
        if pending is not None:
            if not isinstance(pending, dict) or any(not isinstance(pending.get(k, ""), str)
                    or len(pending.get(k, "")) > 20000 for k in ("user", "assistant")):
                raise ValueError("Invalid interrupted speech.")
            pending = json.dumps(dict(turn=call_uuid(pending.get("turn")),user=pending.get("user",""),
                                      assistant=pending.get("assistant",""),started=datetime.now(timezone.utc).isoformat()))
        with self.lock, closing(storage.connect(self.database)) as connection, connection:
            self.check_generation(generation)
            connection.execute(
                """INSERT OR IGNORE INTO call_ends
                   (session, after_messages, duration, voice_turns, typed_turns, recap_turns, thread_id, interrupted)
                   VALUES (?, (SELECT COUNT(*) FROM messages WHERE thread_id = ?), ?, ?, ?, ?, ?, ?)""",
                (session, thread_id, duration, voice, typed, json.dumps(turns) if turns else None, thread_id, pending),
            )
            self.touch_conversation(connection, thread_id)
            return self._call_cards(connection, thread_id=thread_id)

    def next_call_recap(self):
        with self.lock, closing(storage.connect(self.database)) as connection:
            if self.snapshot(connection)[3]:
                return None
            row = connection.execute(
                "SELECT session, recap_turns FROM call_ends WHERE recap_turns IS NOT NULL ORDER BY id LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            session, encoded = row
            turns = {turn: {} for turn in json.loads(encoded)}
            for turn, role, content in connection.execute(
                "SELECT voice_turn, role, content FROM messages WHERE voice_session = ? ORDER BY id",
                (session,),
            ):
                if turn in turns:
                    turns[turn][role] = content
            exchanges = [
                exchange for exchange in turns.values()
                if exchange.get("user") and exchange.get("assistant")
            ]
            return session, encoded, exchanges

    def finish_call_recap(self, session, turns, recap):
        with self.lock, closing(storage.connect(self.database)) as connection, connection:
            connection.execute(
                "UPDATE call_ends SET recap = ?, recap_turns = NULL WHERE session = ? AND recap_turns = ?",
                (recap, session, turns),
            )

    def check_generation(self, generation):
        if generation is not None and generation != self.generation:
            raise AssistantUnavailable("Assistant session changed. Submit the turn again when ready.")

    def change(self, payload):
        action = payload.get("action")
        now = datetime.now(timezone.utc).isoformat()
        with self.lock, closing(storage.connect(self.database)) as connection:
            with connection:
                current = self.snapshot(connection)
                reset = self._apply(connection, action, payload, current, now)
            if reset:
                self.generation += 1
        return self.profile()

    def _apply(self, connection, action, payload, current, now):
        if action == "delete":
            if payload.get("confirmation") != "DELETE":
                raise ValueError("Type DELETE to confirm.")
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute("DELETE FROM messages")
            connection.execute("DELETE FROM call_ends")
            connection.execute("DELETE FROM assistant_activity")
            connection.execute("DELETE FROM assistant_avatar")
            connection.execute("DELETE FROM assistant_memories")
            connection.execute("DELETE FROM conversations WHERE id != 'dot'")
            connection.execute("UPDATE conversations SET title = ? WHERE id = 'dot'", (DEFAULT_NAME,))
            for extra_table in ("attachment_blobs", "generated_files", "message_versions",
                                "space_page_links", "space_meta", "space_folders", "space_recent", "space_favorites", "space_trash", "space_draft_versions", "space_draft_notes", "scheduled_tasks", "chat_project_files", "chat_file_origins", "chat_projects"):
                if connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (extra_table,)
                ).fetchone():
                    connection.execute(f"DELETE FROM {extra_table}")
            connection.execute(
                """UPDATE assistant_profile SET name = ?, avatar = 'cloud', instructions = '',
                   paused = 0, online_research = 0, context_after = 0, last_active = NULL WHERE id = 1""",
                (DEFAULT_NAME,),
            )
            return True
        if action == "reboot":
            connection.execute(
                """UPDATE assistant_profile SET context_after =
                   (SELECT COALESCE(MAX(id), 0) FROM messages) WHERE id = 1"""
            )
            record_activity(connection, "Assistant session rebooted", now)
            return True
        if action == "online-research":
            enabled = payload.get("enabled")
            if type(enabled) is not bool:
                raise ValueError("Choose whether to allow online research.")
            if enabled != self.online_research(connection):
                connection.execute("UPDATE assistant_profile SET online_research = ? WHERE id = 1", (int(enabled),))
                record_activity(connection, "Online research enabled" if enabled else "Online research disabled", now)
            return False

        if action == "identity":
            name_val = payload.get("name")
            if not isinstance(name_val, str) or not name_val.strip() or len(name_val.strip()) > 40:
                raise ValueError("Enter a name between 1 and 40 characters.")
            name_val = name_val.strip()
            if not name_val.isprintable():
                raise ValueError("Enter a name using printable characters.")
            avatar_val = payload.get("avatar")
            if not isinstance(avatar_val, str) or (avatar_val not in AVATARS and avatar_val != "custom"):
                raise ValueError("Choose a built-in avatar.")
            avatar_changed = avatar_val != current[1]
            if avatar_val == "custom":
                encoded = payload.get("image")
                stored = connection.execute("SELECT version FROM assistant_avatar WHERE id = 1").fetchone()
                if encoded is not None:
                    image = clean_thumbnail(encoded)
                    version = sha256(image).hexdigest()
                    if not stored or stored[0] != version:
                        connection.execute(
                            """INSERT INTO assistant_avatar (id, image, version) VALUES (1, ?, ?)
                               ON CONFLICT(id) DO UPDATE SET image = excluded.image, version = excluded.version""",
                            (image, version),
                        )
                        avatar_changed = True
                elif not stored:
                    raise ValueError("Choose an image first.")
            name_val.encode("utf-8")
            if name_val != current[0]:
                connection.execute("UPDATE assistant_profile SET name = ? WHERE id = 1", (name_val,))
                connection.execute("UPDATE conversations SET title = ? WHERE id = 'dot'", (name_val,))
                record_activity(connection, "Assistant renamed", now)
            if avatar_val != current[1]:
                connection.execute("UPDATE assistant_profile SET avatar = ? WHERE id = 1", (avatar_val,))
            if avatar_changed:
                record_activity(connection, "Avatar changed", now)
            return False

        if action == "rename":
            value = payload.get("name")
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > 40:
                raise ValueError("Enter a name between 1 and 40 characters.")
            value = value.strip()
            if not value.isprintable():
                raise ValueError("Enter a name using printable characters.")
            field, label, old = "name", "Assistant renamed", current[0]
        elif action == "avatar":
            value = payload.get("avatar")
            if not isinstance(value, str) or (value not in AVATARS and value != "custom"):
                raise ValueError("Choose a built-in avatar.")
            if value == "custom":
                encoded = payload.get("image")
                stored = connection.execute("SELECT version FROM assistant_avatar WHERE id = 1").fetchone()
                if encoded is not None:
                    image = clean_thumbnail(encoded)
                    version = sha256(image).hexdigest()
                    if not stored or stored[0] != version:
                        connection.execute(
                            """INSERT INTO assistant_avatar (id, image, version) VALUES (1, ?, ?)
                               ON CONFLICT(id) DO UPDATE SET image = excluded.image, version = excluded.version""",
                            (image, version),
                        )
                        if value == current[1]:
                            record_activity(connection, "Avatar changed", now)
                elif not stored:
                    raise ValueError("Choose an image first.")
            field, label, old = "avatar", "Avatar changed", current[1]
        elif action == "instructions":
            value = payload.get("instructions")
            if not isinstance(value, str) or len(value) > MAX_INSTRUCTIONS or "\x00" in value:
                raise ValueError(f"Enter up to {MAX_INSTRUCTIONS:,} characters of instructions.")
            field, label, old = "instructions", "Custom instructions updated", current[2]
        elif action in ("pause", "resume"):
            value = int(action == "pause")
            field = "paused"
            label = "Assistant paused" if value else "Assistant resumed"
            old = current[3]
        else:
            raise ValueError("Unknown assistant action.")

        if value != old:
            if isinstance(value, str):
                value.encode("utf-8")
            connection.execute(f"UPDATE assistant_profile SET {field} = ? WHERE id = 1", (value,))
            if action == "rename":
                connection.execute("UPDATE conversations SET title = ? WHERE id = 'dot'", (value,))
            record_activity(connection, label, now)
            return action == "pause"
        return False

    def record_reply(self, connection):
        now = datetime.now(timezone.utc).isoformat()
        connection.execute("UPDATE assistant_profile SET last_active = ? WHERE id = 1", (now,))
        record_activity(connection, "Reply completed", now)
