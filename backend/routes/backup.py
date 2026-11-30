"""
WHAT THIS FILE DOES:
The Backup & Restore API (the real work is in backup.py):

  GET  /api/backups          -> your backups, newest first
  POST /api/backups          -> make a backup now
  POST /api/backups/restore  -> restore one (makes a "before-restore" backup first)
  POST /api/backups/reveal   -> show the backups folder in Finder
"""

import subprocess

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import activity
import backup
import chain
from code_tools import sandbox
from training import jobs

router = APIRouter(prefix="/api/backups", tags=["backup"])


class RestoreBody(BaseModel):
    name: str


@router.get("")
def list_all():
    return {"folder": str(backup.BACKUP_DIR), "backups": backup.list_backups()}


@router.post("")
def make():
    try:
        b = backup.create("manual")
        activity.log("data", "Backup made", b["name"])
        return b
    except OSError as e:
        raise HTTPException(500, f"Couldn't write the backup: {e}")


@router.post("/restore")
def restore(body: RestoreBody):
    # Don't swap the data out from under something that's running.
    if jobs.JOB and jobs.JOB.get("status") == "running":
        raise HTTPException(400, "Training is running. Cancel it or wait, then restore.")
    if any(r.get("status") in ("running", "waiting") for r in chain.RUNS.values()):
        raise HTTPException(400, "An Assembly Line run is in progress. Stop it first, then restore.")
    if sandbox.RUNNING:
        raise HTTPException(400, "A Code Builder command is running. Stop it first, then restore.")
    try:
        r = backup.restore(body.name)
    except backup.BackupError as e:
        activity.log("data", "Restore failed", f"{body.name}: {e}", "error")
        raise HTTPException(400, str(e))
    activity.log("data", "Backup restored", body.name)
    return r


@router.post("/reveal")
def reveal():
    backup.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run(["open", str(backup.BACKUP_DIR)], check=False)
    return {"ok": True}
