"""
WHAT THIS FILE DOES:
The API for the Activity log, Safe mode, and Emergency Stop:

  GET  /api/activity                -> log entries (newest first); ?q=search&category=code
  GET  /api/activity/export         -> the same, as a CSV file download
  GET  /api/safe-mode               -> {"on": true/false}
  POST /api/safe-mode               -> turn it on (anyone) or off (needs your password)
  POST /api/emergency-stop          -> stop everything that's running, right now
  GET  /api/privacy                 -> the auto-delete setting
  PUT  /api/privacy                 -> change it (and run it once right away)
  POST /api/delete-all              -> erase all of Lemur's data (password + typing DELETE)
"""

import time

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

import activity
import encryption
import privacy
import safety
import security

router = APIRouter(prefix="/api", tags=["safety"])


class SafeModeBody(BaseModel):
    on: bool
    password: str = ""


@router.get("/activity")
def list_activity(q: str = "", category: str = "", limit: int = 300, before_id: int | None = None):
    return {"categories": activity.CATEGORIES, "entries": activity.search(q, category, limit, before_id)}


@router.get("/activity/export")
def export_activity(q: str = "", category: str = ""):
    name = f"lemur-activity-{time.strftime('%Y-%m-%d_%H-%M')}.csv"
    return Response(
        activity.export_csv(q, category), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/safe-mode")
def get_safe_mode():
    return {"on": safety.safe_mode_on()}


@router.post("/safe-mode")
def set_safe_mode(body: SafeModeBody):
    if not body.on and safety.safe_mode_on() and not security.check_password(body.password):
        raise HTTPException(400, "Enter your Lemur password to turn Safe mode off.")
    safety.set_safe_mode(body.on)
    return {"on": body.on}


@router.post("/emergency-stop")
def emergency_stop():
    return {"stopped": safety.emergency_stop()}


class PrivacyBody(BaseModel):
    auto_delete_days: int


class DeleteAllBody(BaseModel):
    password: str
    confirm: str          # must be exactly "DELETE"
    also_backups: bool = False


@router.get("/privacy")
def get_privacy():
    import database
    return {
        "auto_delete_days": privacy.auto_delete_days(), "choices": privacy.AUTO_DELETE_CHOICES,
        "encryption": database.get_setting("encryption") == "on",
        "needs_recovery_key": encryption.needs_recovery_key(),
    }


class PasswordOnly(BaseModel):
    password: str


class RecoveryKeyBody(BaseModel):
    recovery_key: str


@router.post("/encryption/recovery-key")
def show_recovery_key(body: PasswordOnly):
    """Your data key, written out so you can restore on another Mac. Needs your password."""
    if not security.check_password(body.password):
        raise HTTPException(400, "Wrong password.")
    activity.log("security", "Recovery key shown")
    return {"recovery_key": encryption.recovery_key()}


@router.post("/encryption/import")
def import_recovery_key(body: RecoveryKeyBody):
    try:
        encryption.import_recovery_key(body.recovery_key)
    except ValueError as e:
        raise HTTPException(400, str(e))
    activity.log("security", "Recovery key entered")
    return {"ok": True, "needs_recovery_key": encryption.needs_recovery_key()}


@router.put("/privacy")
def set_privacy(body: PrivacyBody):
    if body.auto_delete_days not in privacy.AUTO_DELETE_CHOICES:
        raise HTTPException(400, "Pick one of the listed options.")
    import database
    database.set_setting("auto_delete_days", str(body.auto_delete_days))
    activity.log("data", "Auto-delete set", f"{body.auto_delete_days} days" if body.auto_delete_days else "off")
    deleted = privacy.run_auto_delete()  # apply it right away
    return {"auto_delete_days": body.auto_delete_days, "deleted_now": deleted}


@router.post("/delete-all")
async def delete_all(body: DeleteAllBody):
    if body.confirm.strip() != "DELETE":
        raise HTTPException(400, 'Type DELETE (in capitals) to confirm.')
    if not security.check_password(body.password):
        activity.log("security", "Delete-all refused: wrong password", "", "failed")
        raise HTTPException(400, "Wrong password.")
    return await privacy.delete_all(body.also_backups)
