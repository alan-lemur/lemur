"""
WHAT THIS FILE DOES:
Handles all saving and loading of data using SQLite.

SQLite is a tiny database that lives in a single file on your computer
(data/workspace.db). A "database" is just an organized place to store data in
tables, like spreadsheets. We have three tables so far:

  - conversations : one row per chat (its id and title)
  - messages      : one row per message (who said it, what they said, which chat)
  - settings      : simple key/value pairs (e.g. "active_model" -> "qwen2.5-coder:7b")

Every other file calls the small helper functions below instead of writing SQL itself.
"""

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path

import encryption  # scrambles private text before it is saved (see encryption.py)

# The data folder sits next to the backend folder: ai-workspace/data
# (Setting LEMUR_DATA_DIR uses a different folder instead, handy for a throwaway test copy.)
DATA_DIR = Path(os.environ.get("LEMUR_DATA_DIR") or Path(__file__).resolve().parent.parent / "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "workspace.db"


class Row(dict):
    """One database row. Works by name (row["title"]) AND by position (row[0]),
    and turns into a normal dict with dict(row)."""

    def __init__(self, columns, values):
        super().__init__(zip(columns, values))
        self._values = values

    def __getitem__(self, key):
        return self._values[key] if isinstance(key, int) else dict.__getitem__(self, key)


def _row_factory(cursor, row):
    # ENCRYPTION (encryption.py): private text is stored scrambled ("enc1:..."). Every
    # value read from the database is unscrambled here, so the rest of the app never
    # has to think about it. Writes are scrambled with encryption.enc() below.
    columns = [d[0] for d in cursor.description]
    return Row(columns, [encryption.dec(v) if isinstance(v, str) else v for v in row])


def get_connection():
    """Open a connection to the database file.

    The row factory lets us read columns by name (row["title"]) instead of by
    position (row[1]), which is easier to read, and decrypts private text.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = _row_factory
    # Turn on "foreign keys" so deleting a conversation also deletes its messages.
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create the tables if they don't exist yet. Runs once when the server starts."""
    with get_connection() as conn:
        conn.executescript(
            """
            -- The Activity log (activity.py): one row per thing that happened.
            CREATE TABLE IF NOT EXISTS activity (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                ts        REAL NOT NULL,
                category  TEXT NOT NULL,
                action    TEXT NOT NULL,
                detail    TEXT,
                status    TEXT
            );
            CREATE INDEX IF NOT EXISTS activity_ts ON activity (ts);

            CREATE TABLE IF NOT EXISTS conversations (
                id          TEXT PRIMARY KEY,
                title       TEXT NOT NULL,
                created_at  REAL NOT NULL,
                updated_at  REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id               TEXT PRIMARY KEY,
                conversation_id  TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role             TEXT NOT NULL,      -- 'user' or 'assistant'
                content          TEXT NOT NULL,
                created_at       REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key    TEXT PRIMARY KEY,
                value  TEXT
            );

            -- Files attached to a conversation (shown in the Context panel).
            -- The file's bytes live on disk in data/files/<conversation id>/<file id>;
            -- this table just remembers its name and details.
            CREATE TABLE IF NOT EXISTS files (
                id               TEXT PRIMARY KEY,
                conversation_id  TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                name             TEXT NOT NULL,      -- e.g. "notes.txt" or "src/app.py"
                source           TEXT NOT NULL,      -- 'uploaded', 'created' (by AI), or 'edited' (by AI)
                in_context       INTEGER NOT NULL DEFAULT 1,  -- 1 = the AI can see it, 0 = hidden from AI
                size             INTEGER NOT NULL,   -- in bytes
                mime             TEXT,               -- file type, e.g. "text/plain" or "image/png"
                created_at       REAL NOT NULL,
                updated_at       REAL NOT NULL
            );

            -- Code Builder projects: a folder on your Mac plus the AI chat about it.
            CREATE TABLE IF NOT EXISTS projects (
                id               TEXT PRIMARY KEY,
                path             TEXT NOT NULL UNIQUE,   -- full path of the project folder
                name             TEXT NOT NULL,          -- the folder's name
                conversation_id  TEXT,                   -- the current AI chat for this project
                created_at       REAL NOT NULL,
                last_opened_at   REAL NOT NULL
            );

            -- Things the Code Builder AI asked to do. Reads run automatically;
            -- writes and commands wait here as 'pending' until you approve or reject them.
            CREATE TABLE IF NOT EXISTS actions (
                id               TEXT PRIMARY KEY,
                conversation_id  TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                message_id       TEXT NOT NULL,       -- the AI message that asked for it
                seq              INTEGER NOT NULL,    -- 0, 1, 2... order within that message
                type             TEXT NOT NULL,       -- 'list_files', 'read_file', 'write_file', 'run_command'
                path             TEXT,                -- file or folder (for file actions)
                command          TEXT,                -- shell command (for run_command)
                old_content      TEXT,                -- file contents BEFORE (write_file; NULL = new file)
                new_content      TEXT,                -- file contents AFTER (write_file)
                status           TEXT NOT NULL,       -- 'pending', 'approved', 'rejected', 'done', 'error'
                output           TEXT,                -- what happened (command output, read result, error)
                exit_code        INTEGER,             -- for commands: 0 = success
                reported         INTEGER NOT NULL DEFAULT 0,  -- 1 = result already sent back to the AI
                created_at       REAL NOT NULL
            );
            """
        )
        # "Migrations": small upgrades to tables created by an earlier version of the app.
        # Phase 3 added a 'kind' column so Code Builder chats don't show up in the Chat list.
        columns = [r["name"] for r in conn.execute("PRAGMA table_info(conversations)")]
        if "kind" not in columns:
            conn.execute("ALTER TABLE conversations ADD COLUMN kind TEXT NOT NULL DEFAULT 'chat'")
        # Phase 4: remember which project a Code Builder chat belongs to (one project can have many chats).
        if "project_id" not in columns:
            conn.execute("ALTER TABLE conversations ADD COLUMN project_id TEXT")
        # Safety batch 6: remember where each message went (LOCAL Ollama or CLOUD Claude) and to which model.
        msg_columns = [r["name"] for r in conn.execute("PRAGMA table_info(messages)")]
        if "provider" not in msg_columns:
            conn.execute("ALTER TABLE messages ADD COLUMN provider TEXT")
            conn.execute("ALTER TABLE messages ADD COLUMN model TEXT")
        # v0.4: extra facts about an AI reply (its sources, confidence), as encrypted JSON.
        if "meta" not in msg_columns:
            conn.execute("ALTER TABLE messages ADD COLUMN meta TEXT")

        # Phase 6: your training examples, and each fine-tuned model version (v1, v2, ...).
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS train_examples (
                id          TEXT PRIMARY KEY,
                prompt      TEXT NOT NULL,
                response    TEXT NOT NULL,
                created_at  REAL NOT NULL,
                updated_at  REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS model_versions (
                id           TEXT PRIMARY KEY,
                number       INTEGER NOT NULL,     -- 1, 2, 3 ... (shown as v1, v2, v3)
                name         TEXT NOT NULL,        -- the Ollama model name, e.g. "lemur:v1"
                base_model   TEXT NOT NULL,        -- which model it was trained from
                examples     INTEGER NOT NULL,     -- how many examples it learned from
                iters        INTEGER NOT NULL,     -- how many training steps
                train_loss   REAL,                 -- final "loss" (lower = closer to your examples)
                val_loss     REAL,
                status       TEXT NOT NULL,        -- 'training', 'ready', 'failed', 'cancelled'
                error        TEXT,
                created_at   REAL NOT NULL,
                finished_at  REAL
            );
            """
        )

        # (Runs AFTER the tables above exist, so a brand-new install works too.)
        # Safety batch 8: training examples must be reviewed ("approved") before training,
        # and some can be set aside as a "test" set to check each new version.
        ex_columns = [r["name"] for r in conn.execute("PRAGMA table_info(train_examples)")]
        if "approved" not in ex_columns:
            conn.execute("ALTER TABLE train_examples ADD COLUMN approved INTEGER NOT NULL DEFAULT 0")
            conn.execute("ALTER TABLE train_examples ADD COLUMN role TEXT NOT NULL DEFAULT 'train'")
        v_columns = [r["name"] for r in conn.execute("PRAGMA table_info(model_versions)")]
        if "eval_status" not in v_columns:
            conn.execute("ALTER TABLE model_versions ADD COLUMN eval_status TEXT")   # running / done / skipped / failed
            conn.execute("ALTER TABLE model_versions ADD COLUMN eval_score REAL")    # 0-100, higher = closer to your answers
            conn.execute("ALTER TABLE model_versions ADD COLUMN eval_details TEXT")  # JSON per test example (encrypted)

        # Interface update: organize Chat-section chats. A chat can be PINNED (shown at the
        # top), and can live in a chat PROJECT (a group of chats that share context files)
        # and/or a FOLDER (a project can hold folders; folders can also stand on their own).
        # These are "chat projects", separate from Code Builder's `projects` table.
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS chat_projects (
                id          TEXT PRIMARY KEY,
                name        TEXT NOT NULL,        -- encrypted
                created_at  REAL NOT NULL,
                updated_at  REAL NOT NULL
            );
            -- Context files that belong to a chat PROJECT: every chat in the project can read them.
            -- Bytes live (encrypted) in data/files/project-<project id>/<file id>.
            CREATE TABLE IF NOT EXISTS project_files (
                id          TEXT PRIMARY KEY,
                project_id  TEXT NOT NULL,
                name        TEXT NOT NULL,
                in_context  INTEGER NOT NULL DEFAULT 1,  -- 1 = chats in the project can see it
                size        INTEGER NOT NULL,
                mime        TEXT,
                created_at  REAL NOT NULL,
                updated_at  REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chat_folders (
                id          TEXT PRIMARY KEY,
                name        TEXT NOT NULL,        -- encrypted
                project_id  TEXT,                 -- the chat project it's in, or NULL for a top-level folder
                created_at  REAL NOT NULL
            );
            """
        )
        columns = [r["name"] for r in conn.execute("PRAGMA table_info(conversations)")]
        if "pinned" not in columns:
            conn.execute("ALTER TABLE conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
            conn.execute("ALTER TABLE conversations ADD COLUMN chat_project_id TEXT")
            conn.execute("ALTER TABLE conversations ADD COLUMN folder_id TEXT")

        # Phase 4: Assembly Line canvases. `data` holds the boxes and their positions as JSON text.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS canvases (
                id          TEXT PRIMARY KEY,
                name        TEXT NOT NULL,
                data        TEXT NOT NULL,
                created_at  REAL NOT NULL,
                updated_at  REAL NOT NULL
            )"""
        )


def new_id():
    """Make a random unique id like '3f2a9c...' for a new row."""
    return uuid.uuid4().hex


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------

def list_conversations(kind="chat"):
    """Return all conversations of one kind ('chat' or 'code'), newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM conversations WHERE kind = ? ORDER BY updated_at DESC", (kind,)
        ).fetchall()
    return [dict(r) for r in rows]


def create_conversation(title="New chat", kind="chat", chat_project_id=None, folder_id=None):
    """Make a new empty conversation and return it. Chat-section chats can start
    inside a chat project and/or folder."""
    now = time.time()
    conv = {"id": new_id(), "title": title, "kind": kind, "created_at": now, "updated_at": now,
            "pinned": 0, "chat_project_id": chat_project_id, "folder_id": folder_id}
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO conversations (id, title, kind, created_at, updated_at, chat_project_id, folder_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (conv["id"], encryption.enc(conv["title"]), kind, conv["created_at"], conv["updated_at"],
             chat_project_id, folder_id),
        )
    return conv


def get_conversation(conv_id):
    """Return one conversation (or None if it doesn't exist)."""
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    return dict(row) if row else None


def rename_conversation(conv_id, title):
    with get_connection() as conn:
        conn.execute("UPDATE conversations SET title = ? WHERE id = ?", (encryption.enc(title), conv_id))


def set_pinned(conv_id, pinned: bool):
    with get_connection() as conn:
        conn.execute("UPDATE conversations SET pinned = ? WHERE id = ?", (1 if pinned else 0, conv_id))


def move_conversation(conv_id, chat_project_id=None, folder_id=None):
    """Put a chat into a chat project and/or folder (None, None = back to the plain list).
    A folder that belongs to a project decides the project too, so they never disagree."""
    if folder_id:
        folder = get_chat_folder(folder_id)
        if not folder:
            raise ValueError("That folder doesn't exist anymore.")
        chat_project_id = folder["project_id"]
    if chat_project_id and not get_chat_project(chat_project_id):
        raise ValueError("That project doesn't exist anymore.")
    with get_connection() as conn:
        conn.execute("UPDATE conversations SET chat_project_id = ?, folder_id = ? WHERE id = ?",
                     (chat_project_id, folder_id, conv_id))


def touch_conversation(conv_id):
    """Update the 'last changed' time so this chat moves to the top of the list."""
    with get_connection() as conn:
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (time.time(), conv_id))


def delete_conversation(conv_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))


# ---------------------------------------------------------------------------
# Chat projects and folders (organizing the Chat section)
# ---------------------------------------------------------------------------

def list_chat_projects():
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM chat_projects ORDER BY created_at").fetchall()
    return sorted((dict(r) for r in rows), key=lambda p: p["name"].lower())


def get_chat_project(project_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM chat_projects WHERE id = ?", (project_id,)).fetchone()
    return dict(row) if row else None


def create_chat_project(name):
    now = time.time()
    project = {"id": new_id(), "name": name, "created_at": now, "updated_at": now}
    with get_connection() as conn:
        conn.execute("INSERT INTO chat_projects (id, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
                     (project["id"], encryption.enc(name), now, now))
    return project


def rename_chat_project(project_id, name):
    with get_connection() as conn:
        conn.execute("UPDATE chat_projects SET name = ?, updated_at = ? WHERE id = ?",
                     (encryption.enc(name), time.time(), project_id))


def delete_chat_project(project_id):
    """Remove a project, its folders and its project files. Its chats are KEPT: they move
    back to the plain list. (The caller also deletes the files' bytes from disk.)"""
    with get_connection() as conn:
        conn.execute("UPDATE conversations SET chat_project_id = NULL, folder_id = NULL WHERE chat_project_id = ?",
                     (project_id,))
        conn.execute("DELETE FROM chat_folders WHERE project_id = ?", (project_id,))
        conn.execute("DELETE FROM project_files WHERE project_id = ?", (project_id,))
        conn.execute("DELETE FROM chat_projects WHERE id = ?", (project_id,))


def list_chat_folders():
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM chat_folders ORDER BY created_at").fetchall()
    return sorted((dict(r) for r in rows), key=lambda f: f["name"].lower())


def get_chat_folder(folder_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM chat_folders WHERE id = ?", (folder_id,)).fetchone()
    return dict(row) if row else None


def create_chat_folder(name, project_id=None):
    if project_id and not get_chat_project(project_id):
        raise ValueError("That project doesn't exist anymore.")
    folder = {"id": new_id(), "name": name, "project_id": project_id, "created_at": time.time()}
    with get_connection() as conn:
        conn.execute("INSERT INTO chat_folders (id, name, project_id, created_at) VALUES (?, ?, ?, ?)",
                     (folder["id"], encryption.enc(name), project_id, folder["created_at"]))
    return folder


def rename_chat_folder(folder_id, name):
    with get_connection() as conn:
        conn.execute("UPDATE chat_folders SET name = ? WHERE id = ?", (encryption.enc(name), folder_id))


def delete_chat_folder(folder_id):
    """Remove a folder. Its chats are KEPT: they move up into the folder's project (or the plain list)."""
    with get_connection() as conn:
        conn.execute("UPDATE conversations SET folder_id = NULL WHERE folder_id = ?", (folder_id,))
        conn.execute("DELETE FROM chat_folders WHERE id = ?", (folder_id,))


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------

def list_messages(conv_id):
    """Return every message in a conversation, oldest first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at ASC",
            (conv_id,),
        ).fetchall()
    return [_message_row(r) for r in rows]


def _message_row(row):
    d = dict(row)
    try:
        d["meta"] = json.loads(d["meta"]) if d.get("meta") else None
    except (ValueError, TypeError):
        d["meta"] = None
    return d


def add_message(conv_id, role, content, provider=None, model=None, meta=None):
    """Save one message and return it. provider/model say where it was sent ("ollama" = LOCAL,
    "anthropic" = CLOUD), for the badge on each message."""
    msg = {
        "id": new_id(),
        "conversation_id": conv_id,
        "role": role,
        "content": content,
        "created_at": time.time(),
        "provider": provider,
        "model": model,
        "meta": meta,  # e.g. {"sources": [...]} for AI replies that used documents
    }
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO messages (id, conversation_id, role, content, created_at, provider, model, meta) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (msg["id"], conv_id, role, encryption.enc(content), msg["created_at"], provider, model,
             encryption.enc(json.dumps(meta)) if meta else None),
        )
    touch_conversation(conv_id)
    return msg


# ---------------------------------------------------------------------------
# Settings (simple key/value storage)
# ---------------------------------------------------------------------------

def get_setting(key, default=None):
    with get_connection() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row and row["value"] is not None else default


def set_setting(key, value):
    with get_connection() as conn:
        # "UPSERT": insert the row, or update it if the key already exists.
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


# ---------------------------------------------------------------------------
# Files (the Context panel)
# ---------------------------------------------------------------------------

def list_files(conv_id):
    """Every file in a conversation, oldest first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM files WHERE conversation_id = ? ORDER BY created_at ASC", (conv_id,)
        ).fetchall()
    return [_file_row(r) for r in rows]


def get_file(file_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    return _file_row(row) if row else None


def find_file_by_name(conv_id, name):
    """Look up a file in this conversation by its name (used when the AI edits a file)."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM files WHERE conversation_id = ? AND name = ?", (conv_id, name)
        ).fetchone()
    return _file_row(row) if row else None


def add_file(conv_id, name, source, size, mime):
    now = time.time()
    f = {
        "id": new_id(), "conversation_id": conv_id, "name": name, "source": source,
        "in_context": True, "size": size, "mime": mime, "created_at": now, "updated_at": now,
    }
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO files (id, conversation_id, name, source, in_context, size, mime, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)",
            (f["id"], conv_id, name, source, size, mime, now, now),
        )
    return f


def update_file(file_id, **changes):
    """Change some columns of a file row, e.g. update_file(id, in_context=False)."""
    allowed = {"name", "source", "in_context", "size", "mime"}
    changes = {k: v for k, v in changes.items() if k in allowed}
    if not changes:
        return
    changes["updated_at"] = time.time()
    columns = ", ".join(f"{k} = ?" for k in changes)
    with get_connection() as conn:
        conn.execute(f"UPDATE files SET {columns} WHERE id = ?", (*changes.values(), file_id))


def delete_file(file_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM files WHERE id = ?", (file_id,))


# Project files: like the above, but owned by a chat project instead of one chat.
# Their dicts carry "project_id" (and "source": "project"), which is how the rest of
# the app tells them apart from a chat's own files.

def list_project_files(project_id):
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM project_files WHERE project_id = ? ORDER BY created_at ASC", (project_id,)
        ).fetchall()
    return [_project_file_row(r) for r in rows]


def get_project_file(file_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM project_files WHERE id = ?", (file_id,)).fetchone()
    return _project_file_row(row) if row else None


def add_project_file(project_id, name, size, mime):
    now = time.time()
    with get_connection() as conn:
        file_id = new_id()
        conn.execute(
            "INSERT INTO project_files (id, project_id, name, in_context, size, mime, created_at, updated_at) "
            "VALUES (?, ?, ?, 1, ?, ?, ?, ?)",
            (file_id, project_id, name, size, mime, now, now),
        )
    return get_project_file(file_id)


def set_project_file_in_context(file_id, in_context: bool):
    with get_connection() as conn:
        conn.execute("UPDATE project_files SET in_context = ?, updated_at = ? WHERE id = ?",
                     (1 if in_context else 0, time.time(), file_id))


def delete_project_file(file_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM project_files WHERE id = ?", (file_id,))


def _project_file_row(row):
    d = dict(row)
    d["in_context"] = bool(d["in_context"])
    d["source"] = "project"
    return d


def _file_row(row):
    """Convert a database row to a dict, turning the 0/1 in_context column into True/False."""
    d = dict(row)
    d["in_context"] = bool(d["in_context"])
    return d


# ---------------------------------------------------------------------------
# Code Builder: projects
# ---------------------------------------------------------------------------

def list_projects():
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY last_opened_at DESC").fetchall()
    return [dict(r) for r in rows]


def get_project(project_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return dict(row) if row else None


def open_project(path, name):
    """Return the project for this folder, creating it (and its AI chat) the first time."""
    now = time.time()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM projects WHERE path = ?", (path,)).fetchone()
        if row:
            conn.execute("UPDATE projects SET last_opened_at = ? WHERE id = ?", (now, row["id"]))
            project = dict(row)
            project["last_opened_at"] = now
    if row:
        if not project["conversation_id"] or not get_conversation(project["conversation_id"]):
            project["conversation_id"] = new_project_conversation(project["id"], name)
        return project
    project = {"id": new_id(), "path": path, "name": name, "conversation_id": None,
               "created_at": now, "last_opened_at": now}
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, path, name, conversation_id, created_at, last_opened_at) VALUES (?, ?, ?, ?, ?, ?)",
            (project["id"], path, name, None, now, now),
        )
    project["conversation_id"] = new_project_conversation(project["id"], name)
    return project


def new_project_conversation(project_id, name, make_default=True):
    """Start a fresh AI chat for a project.

    make_default=True  -> it becomes the chat shown in the Code Builder section
    make_default=False -> a separate chat (used by Code boxes on the Assembly Line)
    """
    conv = create_conversation(title=f"Code: {name}", kind="code")
    with get_connection() as conn:
        conn.execute("UPDATE conversations SET project_id = ? WHERE id = ?", (project_id, conv["id"]))
        if make_default:
            conn.execute("UPDATE projects SET conversation_id = ? WHERE id = ?", (conv["id"], project_id))
    return conv["id"]


def forget_project(project_id):
    """Remove a project from the recent list. (Its folder on disk is NOT touched.)"""
    with get_connection() as conn:
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))


# ---------------------------------------------------------------------------
# Code Builder: actions the AI asked for
# ---------------------------------------------------------------------------

def add_action(conv_id, message_id, seq, type, path=None, command=None,
               old_content=None, new_content=None, status="pending", output=None, exit_code=None):
    a = {
        "id": new_id(), "conversation_id": conv_id, "message_id": message_id, "seq": seq, "type": type,
        "path": path, "command": command, "old_content": old_content, "new_content": new_content,
        "status": status, "output": output, "exit_code": exit_code, "reported": False,
        "created_at": time.time(),
    }
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO actions (id, conversation_id, message_id, seq, type, path, command, old_content, "
            "new_content, status, output, exit_code, reported, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0,?)",
            (a["id"], conv_id, message_id, seq, type, path, encryption.enc(command), encryption.enc(old_content),
             encryption.enc(new_content), status, encryption.enc(output), exit_code, a["created_at"]),
        )
    return a


def get_action(action_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM actions WHERE id = ?", (action_id,)).fetchone()
    return _action_row(row) if row else None


def list_actions(conv_id):
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM actions WHERE conversation_id = ? ORDER BY created_at ASC, seq ASC", (conv_id,)
        ).fetchall()
    return [_action_row(r) for r in rows]


def update_action(action_id, **changes):
    allowed = {"status", "output", "exit_code", "reported", "old_content"}
    changes = {k: v for k, v in changes.items() if k in allowed}
    if not changes:
        return
    for k in ("output", "old_content"):  # private text: store it encrypted
        if k in changes:
            changes[k] = encryption.enc(changes[k])
    columns = ", ".join(f"{k} = ?" for k in changes)
    with get_connection() as conn:
        conn.execute(f"UPDATE actions SET {columns} WHERE id = ?", (*changes.values(), action_id))


def _action_row(row):
    d = dict(row)
    d["reported"] = bool(d["reported"])
    return d


# ---------------------------------------------------------------------------
# Assembly Line canvases
# ---------------------------------------------------------------------------

EMPTY_CANVAS = {"nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1}}


def list_canvases():
    with get_connection() as conn:
        rows = conn.execute("SELECT id, name, created_at, updated_at FROM canvases ORDER BY updated_at DESC").fetchall()
    return [dict(r) for r in rows]


def get_canvas(canvas_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM canvases WHERE id = ?", (canvas_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["data"] = json.loads(d["data"])
    return d


def create_canvas(name):
    now = time.time()
    c = {"id": new_id(), "name": name, "data": EMPTY_CANVAS, "created_at": now, "updated_at": now}
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO canvases (id, name, data, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (c["id"], name, encryption.enc(json.dumps(EMPTY_CANVAS)), now, now),
        )
    return c


def update_canvas(canvas_id, name=None, data=None):
    with get_connection() as conn:
        if name is not None:
            conn.execute("UPDATE canvases SET name = ? WHERE id = ?", (name, canvas_id))
        if data is not None:
            conn.execute("UPDATE canvases SET data = ? WHERE id = ?", (encryption.enc(json.dumps(data)), canvas_id))
        conn.execute("UPDATE canvases SET updated_at = ? WHERE id = ?", (time.time(), canvas_id))


def delete_canvas(canvas_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM canvases WHERE id = ?", (canvas_id,))


# ---------------------------------------------------------------------------
# Training examples and model versions (Phase 6)
# ---------------------------------------------------------------------------

def list_examples():
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM train_examples ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]


def add_example(prompt, response, approved=False):
    """approved=False means "needs your review" (e.g. saved from a chat, or imported)."""
    now = time.time()
    ex = {"id": new_id(), "prompt": prompt, "response": response, "created_at": now, "updated_at": now,
          "approved": int(approved), "role": "train"}
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO train_examples (id, prompt, response, created_at, updated_at, approved, role) VALUES (?, ?, ?, ?, ?, ?, 'train')",
            (ex["id"], encryption.enc(prompt), encryption.enc(response), now, now, int(approved)),
        )
    return ex


def set_example_flags(example_id, approved=None, role=None):
    with get_connection() as conn:
        if approved is not None:
            conn.execute("UPDATE train_examples SET approved = ? WHERE id = ?", (int(approved), example_id))
        if role in ("train", "test"):
            conn.execute("UPDATE train_examples SET role = ? WHERE id = ?", (role, example_id))


def approve_all_examples() -> int:
    with get_connection() as conn:
        return conn.execute("UPDATE train_examples SET approved = 1 WHERE approved = 0").rowcount


def update_example(example_id, prompt, response):
    with get_connection() as conn:
        conn.execute(
            # Editing it yourself counts as reviewing it.
            "UPDATE train_examples SET prompt = ?, response = ?, updated_at = ?, approved = 1 WHERE id = ?",
            (encryption.enc(prompt), encryption.enc(response), time.time(), example_id),
        )


def delete_example(example_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM train_examples WHERE id = ?", (example_id,))


def list_versions():
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM model_versions ORDER BY number DESC").fetchall()
    return [dict(r) for r in rows]


def get_version(version_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM model_versions WHERE id = ?", (version_id,)).fetchone()
    return dict(row) if row else None


def next_version_number():
    with get_connection() as conn:
        row = conn.execute("SELECT MAX(number) AS n FROM model_versions").fetchone()
    return (row["n"] or 0) + 1


def add_version(number, name, base_model, examples, iters):
    v = {"id": new_id(), "number": number, "name": name, "base_model": base_model, "examples": examples,
         "iters": iters, "train_loss": None, "val_loss": None, "status": "training", "error": None,
         "created_at": time.time(), "finished_at": None}
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO model_versions (id, number, name, base_model, examples, iters, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'training', ?)",
            (v["id"], number, name, base_model, examples, iters, v["created_at"]),
        )
    return v


def update_version(version_id, **changes):
    allowed = {"status", "error", "train_loss", "val_loss", "finished_at", "eval_status", "eval_score", "eval_details"}
    changes = {k: v for k, v in changes.items() if k in allowed}
    if not changes:
        return
    if "eval_details" in changes:  # the model's test answers are private text
        changes["eval_details"] = encryption.enc(changes["eval_details"])
    columns = ", ".join(f"{k} = ?" for k in changes)
    with get_connection() as conn:
        conn.execute(f"UPDATE model_versions SET {columns} WHERE id = ?", (*changes.values(), version_id))


def delete_version(version_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM model_versions WHERE id = ?", (version_id,))


def mark_interrupted_versions():
    """If the app was closed while training, that version never finished. Say so (runs at startup)."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE model_versions SET status = 'failed', error = ?, finished_at = ? WHERE status = 'training'",
            ("The app was closed (or restarted) while this was training. Train again to make a new version.", time.time()),
        )
