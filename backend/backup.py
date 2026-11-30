"""
WHAT THIS FILE DOES:
Backup and Restore for everything Lemur itself stores:
  - chats and their messages, Code Builder chat history, Assembly Line canvases,
    training examples, model version records, and settings (the database)
  - files in the Context panel (data/files)
  - your trained LoRA add-ons (data/training/v*/adapters)

Backups are .zip files in a "Lemur-backups" folder in your home folder
(~/Lemur-backups), OUTSIDE Lemur's folder, so they survive even if Lemur's folder
is deleted. To move Lemur to another Mac, copy a backup zip into that Mac's
~/Lemur-backups folder and restore it there.

NOT included, on purpose:
  - your login password and Claude API key (backups shouldn't contain secrets;
    restoring keeps whatever password/key you have now)
  - your Code Builder project folders (they're your own files; "Undo last AI
    change" and .lemur_trash protect those)
  - the big model files inside Ollama (re-creatable; the small LoRA add-ons ARE saved)

Restoring first makes an automatic "before-restore" backup, so a restore can be undone too.
"""

import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path

import database

BACKUP_DIR = Path(os.environ.get("LEMUR_BACKUP_DIR") or Path.home() / "Lemur-backups")
NAME_RE = re.compile(r"^lemur-backup-[\w.-]+\.zip$")
SECRET_KEYS = ("login_password_hash", "anthropic_api_key", "network_access")
MANIFEST = "lemur-backup.json"


class BackupError(Exception):
    pass


def _counts(db_path: Path) -> dict:
    with sqlite3.connect(db_path) as conn:
        def n(sql):
            try:
                return conn.execute(sql).fetchone()[0]
            except sqlite3.Error:
                return 0
        return {
            "chats": n("SELECT COUNT(*) FROM conversations WHERE kind = 'chat' OR kind IS NULL"),
            "messages": n("SELECT COUNT(*) FROM messages"),
            "canvases": n("SELECT COUNT(*) FROM canvases"),
            "training_examples": n("SELECT COUNT(*) FROM train_examples"),
            "model_versions": n("SELECT COUNT(*) FROM model_versions"),
            "files": n("SELECT COUNT(*) FROM files"),
        }


def create(kind: str = "manual") -> dict:
    """Make a new backup zip. Returns its info."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    name = f"lemur-backup-{time.strftime('%Y-%m-%d_%H-%M-%S')}-{kind}.zip"
    target = BACKUP_DIR / name
    with tempfile.TemporaryDirectory() as tmp:
        # Copy the database with SQLite's own "backup" feature: a consistent copy even
        # if Lemur is writing to it at the same moment.
        db_copy = Path(tmp) / "workspace.db"
        with database.get_connection() as src, sqlite3.connect(db_copy) as dst:
            src.backup(dst)
        with sqlite3.connect(db_copy) as conn:  # remove secrets from the COPY
            conn.execute(f"DELETE FROM settings WHERE key IN ({','.join('?' * len(SECRET_KEYS))})", SECRET_KEYS)
        with sqlite3.connect(db_copy) as conn:
            conn.execute("VACUUM")  # make sure the deleted secrets are really gone from the file
        manifest = {"lemur_backup": 1, "created_at": time.time(), "kind": kind, "counts": _counts(db_copy)}

        partial = target.with_suffix(".partial")
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(MANIFEST, json.dumps(manifest, indent=1))
            z.write(db_copy, "workspace.db")
            files_dir = database.DATA_DIR / "files"
            for p in sorted(files_dir.rglob("*")) if files_dir.exists() else []:
                if p.is_file():
                    z.write(p, "files/" + p.relative_to(files_dir).as_posix())
            train_dir = database.DATA_DIR / "training"
            for p in sorted(train_dir.glob("v*/adapters/*")) if train_dir.exists() else []:
                if p.is_file():
                    z.write(p, "training/" + p.relative_to(train_dir).as_posix())
        partial.rename(target)  # only appears under its real name once complete
    os.chmod(target, 0o600)  # readable by you only
    return _info(target)


def _info(path: Path) -> dict:
    info = {"name": path.name, "path": str(path), "size": path.stat().st_size, "created_at": path.stat().st_mtime}
    try:
        with zipfile.ZipFile(path) as z:
            m = json.loads(z.read(MANIFEST))
            info.update(created_at=m.get("created_at", info["created_at"]), kind=m.get("kind"), counts=m.get("counts"))
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):
        info["broken"] = True
    return info


def list_backups() -> list[dict]:
    if not BACKUP_DIR.exists():
        return []
    items = [_info(p) for p in BACKUP_DIR.glob("lemur-backup-*.zip") if p.is_file()]
    return sorted(items, key=lambda i: i["created_at"], reverse=True)


def _safe_members(z: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """Refuse zips with tricky paths (like ../../something) that could write outside the data folder."""
    allowed = re.compile(r"^(lemur-backup\.json|workspace\.db|files/[\w-]+/[\w.-]+|training/v\d+/adapters/[\w.-]+)$")
    members = []
    for m in z.infolist():
        if m.is_dir():
            continue
        if not allowed.match(m.filename) or ".." in m.filename:
            raise BackupError(f"This backup contains an unexpected file ({m.filename!r}), so it wasn't restored.")
        members.append(m)
    return members


def restore(name: str) -> dict:
    """Replace Lemur's data with a backup's. Makes a 'before-restore' backup first."""
    if not NAME_RE.match(name or ""):
        raise BackupError("That isn't a Lemur backup name.")
    path = BACKUP_DIR / name
    if not path.is_file():
        raise BackupError("That backup doesn't exist anymore.")

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        try:
            with zipfile.ZipFile(path) as z:
                members = _safe_members(z)
                if MANIFEST not in z.namelist() or "workspace.db" not in z.namelist():
                    raise BackupError("This zip isn't a complete Lemur backup.")
                for m in members:
                    z.extract(m, tmp)
        except zipfile.BadZipFile:
            raise BackupError("This backup file is damaged.")
        with sqlite3.connect(tmp / "workspace.db") as conn:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BackupError("The database inside this backup is damaged.")

        safety = create("before-restore")  # so this restore can be undone

        # Keep today's password, API key, and network setting (backups don't contain them).
        kept = {k: database.get_setting(k) for k in SECRET_KEYS}

        # Copy the backup's database INTO the live one (SQLite's backup works in place).
        with sqlite3.connect(tmp / "workspace.db") as src, database.get_connection() as dst:
            src.backup(dst)
        database.init_db()  # upgrade an older backup to today's table layout
        for k, v in kept.items():
            if v is not None:
                database.set_setting(k, v)

        # Context-panel files: swap in the backup's copy.
        files_dir = database.DATA_DIR / "files"
        if files_dir.exists():
            shutil.rmtree(files_dir)  # (they're inside the before-restore backup made above)
        if (tmp / "files").exists():
            shutil.copytree(tmp / "files", files_dir)
        # LoRA add-ons: copy back in (existing ones are left alone).
        if (tmp / "training").exists():
            shutil.copytree(tmp / "training", database.DATA_DIR / "training", dirs_exist_ok=True)
        database.mark_interrupted_versions()
        # An older (pre-encryption) backup brings back plain text: encrypt it now.
        import encryption
        if not encryption.needs_recovery_key():
            encryption.encrypt_everything(make_backup=False)

    return {"restored": _info(path), "safety_backup": safety}
