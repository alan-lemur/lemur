"""
WHAT THIS FILE DOES:
The Activity log: a diary of everything important Lemur does, so you can always
look back and see WHAT happened and WHEN. For example:
  - the AI asked to run a command / edit a file, and whether you approved it
  - a command ran, and its exit code
  - a message was sent to a model (and whether it stayed LOCAL or went to the CLOUD)
  - logins, wrong passwords, and requests blocked from other websites
  - Undo, backups, restores, Safe mode, Emergency Stop, training runs

It never records secrets: anything that looks like an API key, token, or
password is replaced with [hidden] before saving (see _scrub).

Rows live in the "activity" table of data/workspace.db. Only the newest
MAX_ROWS are kept, so the log can't grow forever.
"""

import csv
import io
import re
import time

import database
import encryption

MAX_ROWS = 20_000

CATEGORIES = ["security", "code", "chat", "canvas", "training", "data", "safety"]

# Things that look like secrets. Kept deliberately broad.
_SECRET_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),                       # Anthropic keys
    re.compile(r"sk-[A-Za-z0-9]{20,}"),                             # other "sk-" style keys
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),                      # GitHub tokens
    re.compile(r"AKIA[0-9A-Z]{16}"),                                # AWS access keys
    re.compile(r"(?i)(password|passwd|pwd|secret|token|api[_-]?key)(\s*[=:]\s*)\S+"),
]


def _scrub(text: str) -> str:
    text = text or ""
    for pat in _SECRET_PATTERNS:
        text = pat.sub(lambda m: (m.group(1) + m.group(2) + "[hidden]") if m.lastindex and m.lastindex >= 2 else "[hidden]", text)
    return text[:4000]


def log(category: str, action: str, detail: str = "", status: str = "") -> None:
    """Add one entry. Never raises: logging must not break the thing being logged."""
    try:
        with database.get_connection() as conn:
            conn.execute(
                "INSERT INTO activity (ts, category, action, detail, status) VALUES (?, ?, ?, ?, ?)",
                (time.time(), category, action, encryption.enc(_scrub(detail)), status),  # details are encrypted
            )
            # Trim old rows now and then (every ~500 inserts) to stay under MAX_ROWS.
            if conn.execute("SELECT last_insert_rowid() % 500").fetchone()[0] == 0:
                conn.execute(
                    "DELETE FROM activity WHERE id <= (SELECT MAX(id) FROM activity) - ?", (MAX_ROWS,)
                )
    except Exception:
        pass


def search(q: str = "", category: str = "", limit: int = 300, before_id: int | None = None) -> list[dict]:
    sql, args = "SELECT * FROM activity WHERE 1=1", []
    if category:
        sql += " AND category = ?"
        args.append(category)
    if before_id:
        sql += " AND id < ?"
        args.append(before_id)
    sql += " ORDER BY id DESC"
    limit = max(1, min(limit, 2000))
    if not q:
        sql += f" LIMIT {limit}"
    with database.get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
    if q:
        # Details are encrypted in the database, so the database can't search them.
        # Instead we search here, after they've been decrypted.
        needle = q.lower()
        rows = [r for r in rows if needle in f"{r['action']} {r['detail'] or ''} {r['status'] or ''}".lower()][:limit]
    return rows


def export_csv(q: str = "", category: str = "") -> str:
    """The (filtered) log as CSV text, which opens in Numbers, Excel, or Google Sheets."""
    rows = search(q, category, limit=2000)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["time", "category", "action", "detail", "status"])
    for r in reversed(rows):
        w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["ts"])), r["category"], r["action"], r["detail"], r["status"]])
    return out.getvalue()
