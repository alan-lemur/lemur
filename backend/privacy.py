"""
WHAT THIS FILE DOES:
Two privacy tools (both in Settings → Privacy):

1. AUTO-DELETE OLD CHATS
   Pick an age (e.g. 30 days). Chats in the Chat section that haven't been used
   for longer than that are deleted for good, along with their Context files.
   Lemur checks when it starts and then once an hour. Off by default.
   (Code Builder chats and Assembly Line boxes aren't touched: they belong to
   your projects and canvases.)

2. DELETE ALL DATA
   Wipes everything Lemur has stored about you, as if you'd just installed it:
   chats, canvases, the project list, approvals, training examples, trained
   model versions (also removed from Ollama), Context files, undo snapshots,
   the Activity log, cloud usage, settings, your password, and the Claude key in
   the Keychain. The database is overwritten and compacted, so deleted text
   doesn't linger inside the file.
   NOT deleted: your own project folders, the base AI models (like
   qwen2.5-coder), and your backups in ~/Lemur-backups (unless you tick
   "also delete my backups").
   It needs your password AND typing DELETE, because it can't be undone.
"""

import asyncio
import shutil
import time

import activity
import backup
import database
import file_store
import safety
import secrets_store
import security

AUTO_DELETE_CHOICES = [0, 7, 30, 90, 365]  # days; 0 = off


def auto_delete_days() -> int:
    try:
        days = int(database.get_setting("auto_delete_days") or 0)
    except ValueError:
        days = 0
    return days if days in AUTO_DELETE_CHOICES else 0


def run_auto_delete() -> int:
    """Delete Chat-section chats unused for longer than the setting. Returns how many.
    Pinned chats are never auto-deleted."""
    days = auto_delete_days()
    if not days:
        return 0
    cutoff = time.time() - days * 86400
    with database.get_connection() as conn:
        old = [r["id"] for r in conn.execute(
            "SELECT id FROM conversations WHERE kind = 'chat' AND pinned = 0 AND updated_at < ?", (cutoff,)
        ).fetchall()]
    for conv_id in old:
        database.delete_conversation(conv_id)
        file_store.delete_conversation_files(conv_id)
    if old:
        activity.log("data", "Auto-deleted old chats", f"{len(old)} chat(s) unused for over {days} days")
    return len(old)


async def auto_delete_loop():
    """Runs in the background while Lemur is open: check now, then every hour."""
    while True:
        try:
            run_auto_delete()
        except Exception as e:  # never let this crash the app
            activity.log("data", "Auto-delete failed", str(e), "error")
        await asyncio.sleep(3600)


async def delete_all(also_backups: bool) -> dict:
    from training import jobs  # (here to avoid a circular import)

    safety.emergency_stop(log=False)  # nothing may keep writing while we wipe

    # Trained versions also live inside Ollama: remove those copies too.
    removed_models = []
    for v in database.list_versions():
        if v.get("status") == "ready":
            await jobs.remove_from_ollama(v["name"])
            removed_models.append(v["name"])

    # Empty every table. secure_delete overwrites the old text instead of just
    # marking it free, and VACUUM rebuilds the file so nothing deleted remains.
    with database.get_connection() as conn:
        conn.execute("PRAGMA secure_delete = ON")
        tables = [r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        for t in tables:
            conn.execute(f'DELETE FROM "{t}"')
    with database.get_connection() as conn:
        conn.execute("VACUUM")

    for folder in ("files", "training", "snapshots"):
        shutil.rmtree(database.DATA_DIR / folder, ignore_errors=True)
    log_file = database.DATA_DIR / "logs" / "lemur.log"
    if log_file.exists():
        log_file.write_text("")
    secrets_store.set_api_key("")  # removes the Keychain entry (and any fallback file)

    deleted_backups = 0
    if also_backups and backup.BACKUP_DIR.exists():
        for z in backup.BACKUP_DIR.glob("lemur-backup-*.zip"):
            z.unlink(missing_ok=True)
            deleted_backups += 1

    security.end_all_sessions()  # everyone is logged out; next open asks for a new password
    activity.log("data", "All data deleted", f"{len(removed_models)} model version(s), {deleted_backups} backup(s)")
    return {"tables": len(tables), "models_removed": removed_models, "backups_deleted": deleted_backups}
