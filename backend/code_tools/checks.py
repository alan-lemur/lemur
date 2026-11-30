"""
WHAT THIS FILE DOES:
The automatic SYNTAX CHECK for code the Code Builder AI wrote.

"Syntax" is the grammar of a programming language: a missing bracket or a
typo in a keyword means the file can't even start. When the AI says it's
finished, Lemur checks every file it changed (that you approved) in this round:

    Python (.py)            compiled by Python's own parser
    JavaScript (.js .mjs .cjs)  node --check
    JSON (.json)            parsed as JSON
    Shell scripts (.sh)     bash -n

These checks only READ the code to see if it's well-formed. They never run it,
so they're safe even on code you haven't looked at. (Running your tests is
different: that executes code, so it stays something the AI asks for and you
approve, like any other command.)

If a check fails, the errors go back to the AI once so it can fix them; the fix
still needs your approval.
"""

import json
import shutil
import subprocess
from pathlib import Path

from .sandbox import SafetyError, safe_path

TIMEOUT = 15


def _check_python(path: Path, text: str) -> str | None:
    try:
        compile(text, str(path.name), "exec")  # parse only: nothing is executed
    except SyntaxError as e:
        return f"line {e.lineno}: {e.msg}"
    return None


def _check_json(path: Path, text: str) -> str | None:
    try:
        json.loads(text)
    except json.JSONDecodeError as e:
        return f"line {e.lineno}: {e.msg}"
    return None


def _run_checker(cmd: list[str]) -> str | None:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"couldn't run the checker ({e})"
    if r.returncode == 0:
        return None
    out = (r.stderr or r.stdout).replace(cmd[-1], Path(cmd[-1]).name)  # short file name, not the full path
    lines = [ln for ln in out.strip().splitlines() if ln.strip() and not ln.lstrip().startswith("at ")]  # skip internal lines
    return "\n".join(lines[:6]) or "has a syntax error"


def _check_js(path: Path, text: str) -> str | None:
    node = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(p).exists()), None)
    if not node:
        return None  # Node isn't installed: can't check, so don't complain
    return _run_checker([node, "--check", str(path)])


def _check_shell(path: Path, text: str) -> str | None:
    return _run_checker(["/bin/bash", "-n", str(path)])


CHECKERS = {
    ".py": ("Python", _check_python),
    ".json": ("JSON", _check_json),
    ".js": ("JavaScript", _check_js), ".mjs": ("JavaScript", _check_js), ".cjs": ("JavaScript", _check_js),
    ".sh": ("shell", _check_shell),
}


def check_files(root: Path, paths: list[str]) -> list[dict]:
    """[{"path", "language", "ok", "error"}] for each checkable file (others are skipped)."""
    results = []
    for rel in paths:
        try:
            full = safe_path(root, rel)
        except SafetyError:
            continue
        checker = CHECKERS.get(full.suffix.lower())
        if not checker or not full.is_file():
            continue
        language, fn = checker
        try:
            text = full.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        error = fn(full, text)
        results.append({"path": rel, "language": language, "ok": error is None, "error": error})
    return results
