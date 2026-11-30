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
  GET  /api/command-safety          -> limits, isolation (sandbox/Docker), network allowlist
  PUT  /api/command-safety          -> change them
  GET  /api/security-check          -> the last Security check result
  POST /api/security-check          -> run pip-audit + npm audit now
"""

import asyncio
import time

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

import activity
import encryption
import net_proxy
import privacy
import safety
import security
import security_check
from code_tools import sandbox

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


class CommandSafety(BaseModel):
    cmd_timeout: int | None = None
    cmd_max_memory_mb: int | None = None
    cmd_max_cpu_seconds: int | None = None
    isolation: str | None = None          # "sandbox" or "docker"
    docker_image: str | None = None
    network_mode: str | None = None       # "allowlist", "off", "open"
    allowlist: list[str] | None = None


def _command_safety():
    return {
        **sandbox.limits(),
        "isolation": sandbox.isolation(),
        "docker": {"installed": bool(sandbox.docker_bin()), "ready": sandbox.docker_ready()},
        "docker_image": sandbox.docker_image(),
        "network_mode": net_proxy.mode(),
        "allowlist": net_proxy.allowlist(),
    }


@router.get("/command-safety")
def get_command_safety():
    return _command_safety()


@router.put("/command-safety")
def set_command_safety(body: CommandSafety):
    import re
    import database
    for key, (default, low, high) in sandbox.LIMIT_RANGES.items():
        value = getattr(body, key)
        if value is not None:
            database.set_setting(key, str(min(high, max(low, value))))
    if body.isolation in ("sandbox", "docker"):
        database.set_setting("cmd_isolation", body.isolation)
    if body.docker_image is not None:
        database.set_setting("cmd_docker_image", body.docker_image.strip())
    if body.network_mode in net_proxy.MODES:
        database.set_setting("cmd_network_mode", body.network_mode)
    if body.allowlist is not None:
        hosts = [h.strip().lower() for h in body.allowlist if h.strip()]
        bad = [h for h in hosts if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", h)]
        if bad:
            raise HTTPException(400, f"These don't look like website names: {', '.join(bad)} (use e.g. pypi.org)")
        database.set_setting("cmd_network_allowlist", "\n".join(hosts))
    current = _command_safety()
    activity.log("safety", "Command safety changed",
                 f"isolation={current['isolation']}, network={current['network_mode']}, time={current['cmd_timeout']}s, "
                 f"memory={current['cmd_max_memory_mb']}MB, cpu={current['cmd_max_cpu_seconds']}s, sites={len(current['allowlist'])}")
    return current


@router.get("/security-check")
def last_security_check():
    return {"last": security_check.last()}


@router.post("/security-check")
async def run_security_check():
    try:
        safety.require_not_safe("the Security check can't go online")
    except safety.SafeModeError as e:
        raise HTTPException(403, str(e))
    return await asyncio.to_thread(security_check.run)  # takes up to a minute; don't freeze the app
