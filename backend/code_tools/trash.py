"""
WHAT THIS FILE DOES:
The project's recoverable trash: <project folder>/.lemur_trash/

Instead of deleting files for real, Lemur MOVES them here, inside a folder named
with the date and time, keeping their original sub-folders. For example:
    .lemur_trash/2026-11-29_19-40-12/src/old_file.py
To get a file back, drag it out of .lemur_trash (in Finder or the file tree).
To free up space, delete .lemur_trash in Finder when you're sure.

Two things put files here:
  1. "Undo last AI change" (snapshots.py), for files the AI had created.
  2. The "rm" command, when the AI (or you) runs it in the Code Builder terminal.
     Lemur puts its own safe version of rm (shims/rm) first in line, so plain
     `rm file` moves the file here instead of erasing it.
     (A command that calls /bin/rm directly, or deletes some other way, skips this,
     which is why snapshots exist as a second safety net.)
"""

import shutil
import time
from pathlib import Path

from .sandbox import safe_path

TRASH_NAME = ".lemur_trash"


def trash_dir(root: Path) -> Path:
    return root / TRASH_NAME


def move(root: Path, relative: str, reason: str = "") -> Path:
    """Move one file/folder (inside the project) into the trash. Returns its new location."""
    src = safe_path(root, relative)
    if src == root or trash_dir(root) in [src, *src.parents]:
        raise ValueError("That can't be moved to the trash.")
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    dest = trash_dir(root) / stamp / src.relative_to(root)
    n = 1
    while dest.exists():  # two deletes in the same second
        dest = dest.with_name(f"{dest.name}.{n}")
        n += 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dest))
    return dest

