"""Durable account-local project catalog and atomic conversation membership changes."""
from contextlib import closing
from datetime import datetime, timezone
from uuid import uuid4

from backend import storage

PROJECT_ICONS = ("space", "newchat", "bulb", "images", "site", "scheduled")
PROJECT_COLORS = ("neutral", "blue", "green", "purple", "amber", "rose")


def project_appearance(data, *, icon="space", color="neutral"):
    icon = data.get("icon", icon)
    color = data.get("color", color)
    if icon not in PROJECT_ICONS or color not in PROJECT_COLORS:
        raise ValueError("Choose a supported project icon and color.")
    return icon, color


def project_name(value, *, general=False):
    if not isinstance(value, str) or len(value) > 200:
        raise ValueError("Enter a project name.")
    name = " ".join(value.split())
    if not name or len(name) > 40 or any(ord(c) < 32 for c in name):
        raise ValueError("Project names must contain 1–40 characters.")
    if name.casefold() == "general":
        if general:
            return "General"
        raise ValueError("General is reserved for unassigned chats.")
    return name


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS chat_projects (
        id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL,
        instructions TEXT NOT NULL DEFAULT '',
        icon TEXT NOT NULL DEFAULT 'space', color TEXT NOT NULL DEFAULT 'neutral'
    )""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(chat_projects)")}
    if "instructions" not in columns:
        db.execute("ALTER TABLE chat_projects ADD COLUMN instructions TEXT NOT NULL DEFAULT ''")
    if "icon" not in columns:
        db.execute("ALTER TABLE chat_projects ADD COLUMN icon TEXT NOT NULL DEFAULT 'space'")
    if "color" not in columns:
        db.execute("ALTER TABLE chat_projects ADD COLUMN color TEXT NOT NULL DEFAULT 'neutral'")
    db.execute("""CREATE TABLE IF NOT EXISTS chat_project_files (
        project_id TEXT NOT NULL REFERENCES chat_projects(id) ON DELETE CASCADE,
        source TEXT NOT NULL CHECK(source IN ('generated','uploaded')),
        file_id TEXT NOT NULL, added_at TEXT NOT NULL,
        PRIMARY KEY(project_id,source,file_id)
    )""")
    # Preserve existing memberships, including archived/locked chats, once per
    # state initialization. Existing project names were already normalized.
    for name, in db.execute("SELECT DISTINCT space FROM conversations WHERE space != 'General' AND space != ''"):
        db.execute("INSERT OR IGNORE INTO chat_projects(id,name,created_at) VALUES(?,?,?)",
                   (str(uuid4()), name, datetime.now(timezone.utc).isoformat()))


def ensure(db, name):
    if name != "General":
        db.execute("INSERT OR IGNORE INTO chat_projects(id,name,created_at) VALUES(?,?,?)",
                   (str(uuid4()), name, datetime.now(timezone.utc).isoformat()))
    return name


def require(db, name, project_id=None):
    if project_id is not None:
        row = db.execute("SELECT name FROM chat_projects WHERE id=?", (str(project_id),)).fetchone()
        if not row:
            raise ValueError("Project no longer exists. Choose another project.")
        return row[0]
    if name != "General" and not db.execute("SELECT 1 FROM chat_projects WHERE name=?", (name,)).fetchone():
        raise ValueError("Project no longer exists. Choose another project.")
    return name


def instruction_context(db, thread_id, *, draft_project="General"):
    """Return the exact project identity and its current guidance within one owner DB."""
    if thread_id in ("dot", "__temp__"):
        return None, ""
    if thread_id == "__draft__":
        row = db.execute("SELECT id,instructions FROM chat_projects WHERE name=?", (draft_project,)).fetchone()
    else:
        row = db.execute("""SELECT p.id,p.instructions FROM conversations c
                            JOIN chat_projects p ON p.name=c.space WHERE c.id=?""",
                         (thread_id,)).fetchone()
    return (row[0], row[1]) if row else (None, "")


def list_projects(state):
    with state.lock, closing(storage.connect(state.database)) as db:
        return [dict(id=pid, name=name, createdAt=created, instructions=instructions,
                     icon=icon if icon in PROJECT_ICONS else "space",
                     color=color if color in PROJECT_COLORS else "neutral")
                for pid, name, created, instructions, icon, color in
                db.execute("SELECT id,name,created_at,instructions,icon,color FROM chat_projects ORDER BY name")]


def mutate(state, action, data):
    """One account DB transaction; deletion unassigns chats, never deletes them."""
    with state.lock, closing(storage.connect(state.database)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if action == "project-create":
            name = project_name(data.get("name"))
            if db.execute("SELECT 1 FROM chat_projects WHERE name=?", (name,)).fetchone():
                raise ValueError("A project with that name already exists.")
            icon, color = project_appearance(data)
            db.execute("INSERT INTO chat_projects(id,name,created_at,icon,color) VALUES(?,?,?,?,?)",
                       (str(uuid4()), name, datetime.now(timezone.utc).isoformat(), icon, color))
        else:
            row = db.execute("SELECT name,instructions,icon,color FROM chat_projects WHERE id=?", (str(data.get("id", "")),)).fetchone()
            if not row:
                raise ValueError("Project not found.")
            old = row[0]
            if action == "project-delete":
                if data.get("confirm") is not True:
                    raise ValueError("Confirm that chats will move to General.")
                db.execute("UPDATE conversations SET space='General' WHERE space=? AND id!='dot'", (old,))
                db.execute("DELETE FROM chat_project_files WHERE project_id=?", (data["id"],))
                db.execute("DELETE FROM chat_projects WHERE id=?", (data["id"],))
            elif action == "project-instructions":
                if "expectedInstructions" in data and data["expectedInstructions"] != row[1]:
                    raise ValueError("Project instructions changed. Reopen the editor before saving.")
                instructions = data.get("instructions")
                if (not isinstance(instructions, str) or len(instructions) > 4000
                        or "\0" in instructions):
                    raise ValueError("Project instructions must be text up to 4,000 characters.")
                db.execute("UPDATE chat_projects SET instructions=? WHERE id=?",
                           (instructions.strip(), data["id"]))
            elif action == "project-rename":
                new = project_name(data.get("name"))
                if new != old and db.execute("SELECT 1 FROM chat_projects WHERE name=?", (new,)).fetchone():
                    raise ValueError("A project with that name already exists.")
                icon, color = project_appearance(data, icon=row[2], color=row[3])
                db.execute("UPDATE chat_projects SET name=?,icon=?,color=? WHERE id=?", (new, icon, color, data["id"]))
                if new != old:
                    db.execute("UPDATE conversations SET space=? WHERE space=? AND id!='dot'", (new, old))
            else:
                raise ValueError("Unknown project operation.")
    return {"projects": list_projects(state), "conversations": state.list_conversations()}
