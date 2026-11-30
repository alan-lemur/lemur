"""
WHAT THIS FILE DOES:
The API for the Activity log, Safe mode, and Emergency Stop:

  GET  /api/activity                -> log entries (newest first); ?q=search&category=code
  GET  /api/activity/export         -> the same, as a CSV file download
  GET  /api/safe-mode               -> {"on": true/false}
  POST /api/safe-mode               -> turn it on (anyone) or off (needs your password)
  POST /api/emergency-stop          -> stop everything that's running, right now
"""

import time

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

import activity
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
