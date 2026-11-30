"""
WHAT THIS FILE DOES:
"Undo last AI change" for the Code Builder.

Right before Lemur applies ANY AI change you approved (a file edit or a command),
it takes a SNAPSHOT of the whole project folder. "Undo" puts the folder back the
way it was in the most recent snapshot. Click it again to go back one more step.

How: snapshots use git, the same tool programmers use to save versions of code.
But they live in a SEPARATE, hidden git storage inside Lemur's data folder
(data/snapshots/<project id>.git), NOT in your project. So:
  - your project doesn't need to use git,
  - if it DOES use git, your own history and commits are never touched.

Undo never permanently deletes anything. A file the AI created is moved to the
project's .lemur_trash folder (see trash.py), and the state right before the undo
is snapshotted too.

Not included in snapshots (too big, and re-creatable): node_modules, .venv,
build folders, and the other folders listed in EXCLUDE below.
"""

import json
import subprocess
import time
from pathlib import Path

import database

from . import trash

SNAP_DIR = database.DATA_DIR / "snapshots"

EXCLUDE = [
    ".lemur_trash/", "node_modules/", ".venv/", "venv/", "env/", "__pycache__/", "*.pyc", ".DS_Store",
    "dist/", "build/", ".next/", "target/", ".cache/", ".pytest_cache/", ".mypy_cache/", ".gradle/",
]


class SnapshotError(Exception):
    pass


def _git_dir(project_id: str) -> Path:
    return SNAP_DIR / f"{project_id}.git"


def _log_path(project_id: str) -> Path:
    return SNAP_DIR / f"{project_id}.json"


def _git(project_id: str, root: Path, *args: str) -> str:
    """Run git on the hidden snapshot storage, with the project folder as its working files."""
    cmd = [
        "git", f"--git-dir={_git_dir(project_id)}", f"--work-tree={root}",
        # Ignore any personal git settings that could run scripts or ask for signing.
        "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false",
        "-c", "user.name=Lemur", "-c", "user.email=lemur@localhost",
        *args,
    ]
    r = subprocess.run(cmd, cwd=root, capture_output=True, timeout=120)
    if r.returncode != 0:
        raise SnapshotError(r.stderr.decode(errors="replace").strip() or f"git {args[0]} failed")
    return r.stdout.decode(errors="replace")


def _ensure_repo(project_id: str, root: Path):
    gd = _git_dir(project_id)
    if (gd / "HEAD").exists():
        return
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    _git(project_id, root, "init", "-q")
    (gd / "info").mkdir(exist_ok=True)
    (gd / "info" / "exclude").write_text("\n".join(EXCLUDE) + "\n")


def _load(project_id: str) -> list[dict]:
    try:
        return json.loads(_log_path(project_id).read_text())
    except (OSError, ValueError):
        return []


def _save(project_id: str, entries: list[dict]):
    _log_path(project_id).write_text(json.dumps(entries[-200:], indent=1))  # keep the last 200


def _commit(project_id: str, root: Path, label: str) -> str:
    _git(project_id, root, "add", "-A")
    _git(project_id, root, "commit", "-q", "--allow-empty", "--no-verify", "-m", label)
    return _git(project_id, root, "rev-parse", "HEAD").strip()


def take(project_id: str, root: Path, label: str) -> dict:
    """Snapshot the project right before an AI change. `label` describes the change."""
    _ensure_repo(project_id, root)
    entry = {"commit": _commit(project_id, root, "Before: " + label), "label": label,
             "created_at": time.time(), "undone": False}
    entries = _load(project_id)
    entries.append(entry)
    _save(project_id, entries)
    return entry


def last_undoable(project_id: str) -> dict | None:
    return next((e for e in reversed(_load(project_id)) if not e["undone"]), None)


def undo_last(project_id: str, root: Path) -> dict:
    """Put the project back to the newest snapshot that hasn't been undone yet.

    Returns {"label": what was undone, "restored": [paths], "trashed": [paths]}.
    """
    entries = _load(project_id)
    target = next((e for e in reversed(entries) if not e["undone"]), None)
    if not target:
        raise SnapshotError("There's no AI change to undo.")
    _ensure_repo(project_id, root)
    # Snapshot "now" first, so even the undo can be recovered by hand if needed.
    now = _commit(project_id, root, "Before undo of: " + target["label"])

    # What differs between the snapshot and now? (-z: names separated safely, even with spaces)
    out = _git(project_id, root, "diff", "--name-status", "--no-renames", "-z", target["commit"], now)
    parts = [p for p in out.split("\0") if p]
    restored, trashed = [], []
    for status, path in zip(parts[0::2], parts[1::2]):
        if status == "A":
            # Created after the snapshot: move it to the trash instead of deleting it.
            if (root / path).exists():
                trash.move(root, path, reason="undo")
                trashed.append(path)
        else:
            # Changed (M) or deleted (D) after the snapshot: bring back the old version.
            _git(project_id, root, "checkout", target["commit"], "--", path)
            restored.append(path)

    target["undone"] = True
    target["undone_at"] = time.time()
    _save(project_id, entries)
    return {"label": target["label"], "restored": restored, "trashed": trashed}


def history(project_id: str) -> list[dict]:
    return list(reversed(_load(project_id)))
