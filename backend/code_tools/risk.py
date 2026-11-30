"""
WHAT THIS FILE DOES:
Decides how RISKY each Code Builder action is, and describes in plain English
what it will do, so the approval card can say "This deletes the build folder"
instead of only showing a command you might not understand.

Three levels:
  low    -> normal work (create/edit a file, run your program). Can be approved in
            a batch with "Approve all".
  medium -> worth a look (downloads from the internet, git commit). Shown with an
            amber note. Still approvable in a batch.
  high   -> the BLOCKLIST: deleting things, sudo, changing permissions, touching
            secrets or system folders, sending data off your Mac, or hiding what a
            command does. Shown in red, never included in "Approve all", and the
            backend refuses to run it unless you ticked "I understand" first.

IMPORTANT, honestly: pattern-matching like this can be fooled by a cleverly
written command. It's a speed bump that makes you look twice, NOT the real lock.
The real lock is the macOS sandbox in sandbox.py, which blocks writing outside the
project folder no matter how a command is written.
"""

import re

# Each rule: (regex, level, plain-English reason). Checked against the whole command.
COMMAND_RULES = [
    # --- Deleting -------------------------------------------------------------------
    (r"(^|[;&|(\s])(rm|rmdir|unlink|shred|srm)\s", "high", "deletes files or folders"),
    (r"\bfind\b.*\s-(delete|exec\s+rm)\b", "high", "deletes files it finds"),
    (r"\bgit\s+clean\b", "high", "deletes files git isn't tracking"),
    (r"\bgit\s+(reset\s+--hard|checkout\s+--\s|restore\s)", "high", "throws away unsaved changes to files"),
    (r">\s*/dev/null\s*;?\s*$|\btruncate\b", "medium", "may empty or discard file contents"),
    # --- Admin powers, permissions -------------------------------------------------
    (r"(^|[;&|(\s])(sudo|su|doas)\b", "high", "uses administrator powers (sudo)"),
    (r"(^|[;&|(\s])(chmod|chown|chgrp|chflags|xattr)\s", "high", "changes file permissions or ownership"),
    # --- Secrets and system folders -------------------------------------------------
    (r"\.ssh\b|id_rsa|id_ed25519|\.aws\b|\.gnupg\b|\.netrc|keychain|(^|\s)security\s", "high", "touches passwords, keys, or other secrets"),
    (r"(^|[\s'\"=:])/(etc|usr|bin|sbin|var|private|System|Library|Applications|opt|Volumes)(/|\s|$)", "high", "touches system folders"),
    (r"(^|[\s'\"=:])~|\$HOME|\$\{HOME\}|/Users/", "high", "touches your home folder (outside the project)"),
    (r"\.\./", "high", "reaches outside the project folder (../)"),
    # --- Downloading and running code -------------------------------------------------
    (r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+)?(ba|z|da|k)?sh\b|\b(curl|wget)\b[^|]*\|\s*python", "high", "downloads a script from the internet and runs it immediately"),
    (r"(ba|z)?sh\s+<\(\s*(curl|wget)", "high", "downloads a script from the internet and runs it immediately"),
    # --- Sending data off your Mac --------------------------------------------------
    (r"\bgit\s+push\b", "high", "uploads code to the internet (git push)"),
    (r"\b(curl|wget)\b.*(\s-d\b|--data|\s-F\b|--form|--upload-file|-T\s|-X\s*(POST|PUT|PATCH))", "high", "sends data to a website"),
    (r"(^|[;&|(\s])(scp|sftp|ftp|rsync|ssh|nc|ncat|netcat|telnet)\s", "high", "connects to or copies files to another computer"),
    (r"\b(npm|yarn|pnpm)\s+publish\b|\btwine\s+upload\b|\bgh\s+(pr|issue|release|repo|gist)\b", "high", "publishes something to the internet"),
    # --- Hidden or obfuscated code --------------------------------------------------
    (r"\beval\b|base64\s+(-d|-D|--decode)|\\x[0-9a-fA-F]{2}|\$'\\", "high", "hides what it really does (encoded or eval'd code)"),
    # --- Disks, system services, other programs ---------------------------------------
    (r"\b(dd|mkfs|diskutil|fdisk|launchctl|crontab|osascript|defaults\s+write|killall|pkill)\b", "high", "changes your Mac's system, disks, or other programs"),
    # --- Medium: fine, but worth a look -------------------------------------------------
    (r"\b(pip3?|uv\s+pip|npm|yarn|pnpm|brew|cargo|gem|go)\s+(install|add|i)\b", "medium", "downloads and installs packages from the internet"),
    (r"\b(curl|wget)\b", "medium", "downloads something from the internet"),
    (r"\bgit\s+(commit|merge|rebase|pull|fetch|clone)\b", "medium", "changes the project's git history or downloads from the internet"),
]

# Files where a change matters more than usual.
SENSITIVE_FILES = re.compile(r"(^|/)(\.env[^/]*|\.git/.*|\.ssh/.*|.*\.(pem|key)|id_rsa.*|\.npmrc|\.pypirc|\.netrc)$")


def _describe_command(cmd: str) -> str:
    """A short plain-English sentence for what a command does (best guess)."""
    whole = cmd.strip()
    # Describe only the first command if several are chained with && ; || or |.
    c = re.split(r"\s*(?:&&|\|\||;|\|)\s*", whole)[0]
    first = c.split()[0] if c.split() else ""
    guesses = [
        (r"^(python3?|uv\s+run\s+python)\s+(\S+\.py)", lambda m: f"Runs the Python program {m.group(2)}."),
        (r"^node\s+(\S+)", lambda m: f"Runs the JavaScript program {m.group(1)}."),
        (r"^(pip3?|uv\s+pip)\s+install\s+(.+)", lambda m: f"Downloads and installs these Python packages: {m.group(2)}."),
        (r"^npm\s+(install|i)\s*$", lambda m: "Downloads and installs this project's JavaScript packages."),
        (r"^npm\s+(install|i)\s+(.+)", lambda m: f"Downloads and installs these JavaScript packages: {m.group(2)}."),
        (r"^npm\s+(run\s+)?(test|build|start|dev)\b", lambda m: f"Runs the project's \"{m.group(2)}\" script."),
        (r"^(pytest|python3?\s+-m\s+pytest)", lambda m: "Runs the project's tests."),
        (r"^mkdir\s+(-p\s+)?(.+)", lambda m: f"Creates the folder(s): {m.group(2)}."),
        (r"^(ls|tree)\b", lambda m: "Lists files (read-only)."),
        (r"^(cat|head|tail|less|wc)\s+(.+)", lambda m: f"Shows the contents of {m.group(2)} (read-only)."),
        (r"^rm\s+(-\w+\s+)*(.+)", lambda m: f"Deletes: {m.group(2)}. (Lemur moves them to the project's .lemur_trash folder, so they can be recovered.)"),
        (r"^git\s+init\b", lambda m: "Starts tracking this folder's history with git."),
        (r"^git\s+status\b", lambda m: "Shows which files changed (read-only)."),
        (r"^git\s+push\b", lambda m: "Uploads your commits to an online repository like GitHub."),
        (r"^echo\b", lambda m: "Prints text (or writes it to a file, if it uses > )."),
        (r"^sudo\s+(.+)", lambda m: f"Runs \"{m.group(1)}\" with administrator powers (would ask for your Mac password)."),
        (r"^(curl|wget)\b", lambda m: "Contacts a website: downloads from it or sends data to it."),
        (r"^chmod\s+(.+)", lambda m: f"Changes who may read, write, or run: {m.group(1)}."),
        (r"^python3?\s+-m\s+(\S+)", lambda m: f"Runs the Python module \"{m.group(1)}\"."),
    ]
    for pattern, make in guesses:
        m = re.match(pattern, c)
        if m:
            text = make(m)
            break
    else:
        text = f"Runs the \"{first}\" program inside the project folder."
    if c != whole:
        text += " It's several commands chained together. Read each part."
    return text


def assess_command(cmd: str) -> dict:
    rank = {"low": 0, "medium": 1, "high": 2}
    reasons, level = [], "low"
    for pattern, lvl, why in COMMAND_RULES:
        if re.search(pattern, cmd or "") and why not in reasons:
            reasons.append(why)
            if rank[lvl] > rank[level]:
                level = lvl
    return {"level": level, "reasons": reasons, "summary": _describe_command(cmd or "")}


def _lines(n: int) -> str:
    return f"{n} line" + ("" if n == 1 else "s")


def assess_write(path: str, old: str | None, new: str | None) -> dict:
    new = new or ""
    reasons, level = [], "low"
    if old is None:
        summary = f"Creates a new file {path} ({_lines(len(new.splitlines()))})."
    else:
        old_lines, new_lines = old.splitlines(), new.splitlines()
        if old.strip() and not new.strip():
            summary = f"Empties {path}: all {_lines(len(old_lines))} are removed."
            reasons.append("erases everything in an existing file")
            level = "high"
        else:
            summary = f"Rewrites {path} (was {_lines(len(old_lines))}, will be {len(new_lines)})."
            if len(old_lines) > 20 and len(new_lines) < len(old_lines) * 0.4:
                reasons.append("removes most of an existing file")
                level = "medium"
    if SENSITIVE_FILES.search(path or ""):
        reasons.append("changes a secrets or git-internals file")
        level = "high"
    return {"level": level, "reasons": reasons, "summary": summary}


def assess(action: dict) -> dict:
    """Risk info for any action dict from the database."""
    if action["type"] == "run_command":
        return assess_command(action.get("command") or "")
    if action["type"] == "write_file":
        return assess_write(action.get("path") or "", action.get("old_content"), action.get("new_content"))
    return {"level": "low", "reasons": [], "summary": ""}
