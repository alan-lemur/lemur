"""
WHAT THIS FILE DOES:
Reads and writes files inside a Code Builder project folder.
Every function here goes through sandbox.safe_path(), so nothing can reach
outside the project folder.

  file_tree()   - the nested list of files/folders for the left-side tree
  flat_list()   - a simple list of file paths (handed to the AI so it knows what exists)
  read_file()   - a file's text
  write_file()  - save text to a file (creating folders as needed)
"""

import os
from pathlib import Path

from .sandbox import SafetyError, relative_to_root, safe_path

# Folders that are huge or auto-generated. We hide them from the tree and the AI.
IGNORED = {
    ".git", "node_modules", ".venv", "venv", "env", "__pycache__", ".DS_Store", "dist", "build",
    ".next", ".idea", ".vscode", ".pytest_cache", ".mypy_cache", ".gradle", "target", ".cache",
}
MAX_TREE_ENTRIES = 3000
MAX_READ_BYTES = 400_000  # bigger files are treated as "too big to open here"


def file_tree(root: Path) -> list[dict]:
    """Return the folder's contents as nested dicts:
    [{"name": "src", "path": "src", "type": "dir", "children": [...]}, {"name": "a.py", "type": "file", ...}]
    """
    count = 0

    def walk(folder: Path) -> list[dict]:
        nonlocal count
        try:
            entries = sorted(os.scandir(folder), key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))
        except PermissionError:
            return []
        items = []
        for e in entries:
            if e.name in IGNORED or count >= MAX_TREE_ENTRIES:
                continue
            count += 1
            rel = relative_to_root(root, Path(e.path))
            if e.is_dir(follow_symlinks=False):
                items.append({"name": e.name, "path": rel, "type": "dir", "children": walk(Path(e.path))})
            else:
                items.append({"name": e.name, "path": rel, "type": "file"})
        return items

    return walk(root)


def flat_list(root: Path, limit: int = 400) -> list[str]:
    """Every file path in the project (up to `limit`), for the AI's overview."""
    out = []

    def collect(items):
        for it in items:
            if len(out) >= limit:
                return
            if it["path"] == ".lemur_trash":
                continue  # the AI doesn't need to see deleted files
            if it["type"] == "file":
                out.append(it["path"])
            else:
                collect(it["children"])

    collect(file_tree(root))
    return out


def read_file(root: Path, relative: str) -> str:
    """Return a file's text. Raises SafetyError/ValueError with a friendly message on problems."""
    path = safe_path(root, relative)
    if not path.exists():
        raise ValueError(f"'{relative}' doesn't exist.")
    if path.is_dir():
        raise ValueError(f"'{relative}' is a folder, not a file.")
    if path.stat().st_size > MAX_READ_BYTES:
        raise ValueError(f"'{relative}' is too big to open here ({path.stat().st_size // 1024} KB).")
    data = path.read_bytes()
    if b"\x00" in data[:8000]:
        raise ValueError(f"'{relative}' isn't a text file (it looks like an image or other binary file).")
    return data.decode("utf-8", errors="replace")


def read_file_or_none(root: Path, relative: str) -> str | None:
    """Like read_file, but returns None if the file doesn't exist yet (used for 'before' in diffs)."""
    path = safe_path(root, relative)
    if not path.exists():
        return None
    return read_file(root, relative)


def write_file(root: Path, relative: str, text: str):
    path = safe_path(root, relative)
    if path == root or path.is_dir():
        raise SafetyError(f"'{relative}' is a folder, not a file.")
    path.parent.mkdir(parents=True, exist_ok=True)  # create missing folders (still inside the project)
    path.write_text(text, encoding="utf-8")
