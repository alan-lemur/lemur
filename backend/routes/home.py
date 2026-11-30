"""
WHAT THIS FILE DOES:
The data for the Home page (the first thing you see when Lemur opens):

  GET /api/home   -> your name, a summary of your chats, usage per week, and the
                     latest Assembly Line (automation) results
  PUT /api/home/name {name}  -> change the name in "Good morning, <name>"

Everything is counted from what's already in Lemur's database. Nothing is sent
anywhere, and no AI is used, so the page opens instantly.
"""

import time
from datetime import datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel

import cloud_guard
import database
import encryption

router = APIRouter(prefix="/api/home", tags=["home"])
WEEKS = 12  # how many weeks the usage chart shows


class Name(BaseModel):
    name: str


@router.put("/name")
def set_name(body: Name):
    name = body.name.strip()[:40]
    database.set_setting("user_name", encryption.enc(name) if name else "")
    return {"name": name}


def _week_start(ts: float) -> datetime:
    """Monday 00:00 (your Mac's local time) of the week a moment falls in."""
    d = datetime.fromtimestamp(ts)
    return (d - timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


@router.get("")
def home():
    now = time.time()
    this_week = _week_start(now)
    weeks = [this_week - timedelta(weeks=i) for i in range(WEEKS - 1, -1, -1)]
    first = weeks[0].timestamp()
    week_ago = now - 7 * 86400

    with database.get_connection() as conn:
        def one(sql, *args):
            return conn.execute(sql, args).fetchone()[0]

        # USAGE: messages YOU sent (in Chat, Code Builder and Assembly Line boxes), per week,
        # split by where they went. Older messages (from before Lemur recorded this) count as local.
        usage = {w: {"local": 0, "cloud": 0} for w in weeks}
        for r in conn.execute("SELECT created_at, provider FROM messages WHERE role = 'user' AND created_at >= ?", (first,)):
            w = _week_start(r["created_at"])
            if w in usage:
                usage[w]["cloud" if r["provider"] == "anthropic" else "local"] += 1
        cloud_cost = {w: 0.0 for w in weeks}
        try:
            for r in conn.execute("SELECT ts, cost FROM cloud_usage WHERE ts >= ?", (first,)):
                w = _week_start(r["ts"])
                if w in cloud_cost:
                    cloud_cost[w] += r["cost"]
        except Exception:
            pass  # no Claude use yet (the table doesn't exist)

        summary = {
            "chats": one("SELECT COUNT(*) FROM conversations WHERE kind = 'chat'"),
            "new_chats_this_week": one("SELECT COUNT(*) FROM conversations WHERE kind = 'chat' AND created_at >= ?", week_ago),
            "messages_this_week": one("SELECT COUNT(*) FROM messages WHERE role = 'user' AND created_at >= ?", week_ago),
            "projects": one("SELECT COUNT(*) FROM chat_projects"),
            "pinned": one("SELECT COUNT(*) FROM conversations WHERE kind = 'chat' AND pinned = 1"),
            "code_projects": one("SELECT COUNT(*) FROM projects"),
            "canvases": one("SELECT COUNT(*) FROM canvases"),
        }

        # Pick up where you left off: pinned first, then the most recently used chats.
        projects = {p["id"]: p["name"] for p in conn.execute("SELECT id, name FROM chat_projects")}
        recent = [
            {"id": r["id"], "title": r["title"], "updated_at": r["updated_at"], "pinned": bool(r["pinned"]),
             "project": projects.get(r["chat_project_id"])}
            for r in conn.execute(
                "SELECT id, title, updated_at, pinned, chat_project_id FROM conversations WHERE kind = 'chat' "
                "ORDER BY pinned DESC, updated_at DESC LIMIT 6"
            )
        ]

        # AUTOMATION: the latest Assembly Line results, from the Activity log.
        automation = [
            dict(r) for r in conn.execute(
                "SELECT ts, action, detail, status FROM activity WHERE category = 'canvas' AND "
                "(action LIKE 'Assembly Line run%' OR action = 'Dry run' OR action LIKE 'Paused box%') "
                "ORDER BY id DESC LIMIT 6"
            )
        ]

    return {
        "name": database.get_setting("user_name") or "",
        "summary": summary,
        "recent": recent,
        "usage": [
            {"week": w.strftime("%Y-%m-%d"), **usage[w], "cloud_cost": round(cloud_cost[w], 4)} for w in weeks
        ],
        "cloud_today": cloud_guard.status(),
        "automation": automation,
    }
