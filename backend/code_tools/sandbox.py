"""
WHAT THIS FILE DOES:
The SAFETY LOCK for the Code Builder. Two jobs:

1. safe_path(): turns a path like "src/app.py" into a full path, and REFUSES
   anything that would land outside the project folder, such as "../secret.txt",
   "/etc/passwd", or a shortcut (symlink) that points outside.

2. run_command(): runs a terminal command inside the project folder, wrapped in
   a macOS "sandbox". The sandbox is an operating-system lock: the command can
   read your computer normally (it needs Python, Node, etc.), but any attempt to
   WRITE outside the project folder is blocked by macOS itself. The only
   exceptions are temporary folders and download caches that tools like npm/pip need.
   Commands also stop after a time limit and can't wait for keyboard input.
"""

import asyncio
import os
import re
import signal
from pathlib import Path

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
COMMAND_TIMEOUT_SECONDS = 120
MAX_OUTPUT_CHARS = 200_000  # stop collecting output after this much (keeps memory sane)

# Folders that would be dangerous to hand to the AI as a "project".
APP_DIR = Path(__file__).resolve().parents[2]  # the ai-workspace folder itself
HOME = Path.home().resolve()


class SafetyError(Exception):
    """Raised when something tries to reach outside the project folder."""


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

def check_project_folder(path_text: str) -> Path:
    """Make sure a folder is a sensible, safe choice for a project. Returns its real path."""
    p = Path(path_text).expanduser()
    if not p.is_absolute():
        raise SafetyError("Please give the full path to the folder (starting with /).")
    p = p.resolve()
    if not p.is_dir():
        raise SafetyError(f"That folder doesn't exist: {p}")
    too_broad = {Path("/"), HOME, Path("/Users"), Path("/Applications"), Path("/System"), Path("/Library")}
    if p in too_broad or p == HOME / "Desktop" or p == HOME / "Documents" or p == HOME / "Downloads":
        raise SafetyError("That folder is too big to hand to the AI. Pick (or create) a folder just for this project.")
    if p == APP_DIR or p in APP_DIR.parents and p != Path("/"):
        raise SafetyError(
            "That folder contains Lemur itself, so the AI could edit Lemur. "
            "Pick a project folder that's separate (e.g. a subfolder like DesktopBuddy)."
        )
    if APP_DIR in p.parents:
        raise SafetyError("That folder is inside Lemur's own files. Pick a separate project folder.")
    return p


def safe_path(root: Path, relative: str) -> Path:
    """Resolve `relative` inside `root`, or raise SafetyError if it would escape."""
    relative = (relative or ".").strip()
    if relative.startswith("~"):
        raise SafetyError(f"'{relative}' points outside the project folder.")
    candidate = Path(relative)
    if candidate.is_absolute():
        # Allow absolute paths only if they're already inside the project.
        full = candidate.resolve()
    else:
        full = (root / candidate).resolve()  # resolve() also follows symlinks
    if full != root and root not in full.parents:
        raise SafetyError(f"'{relative}' is outside the project folder, so it's not allowed.")
    return full


def relative_to_root(root: Path, full: Path) -> str:
    return full.relative_to(root).as_posix() or "."


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def _sandbox_profile(root: Path) -> str:
    """The macOS sandbox rules: allow everything EXCEPT writing outside allowed folders."""

    def q(p) -> str:  # quote a path for the sandbox rule language
        return '"' + str(p).replace("\\", "\\\\").replace('"', '\\"') + '"'

    writable = [
        root,
        "/private/tmp",
        "/private/var/folders",  # macOS per-user temp folders
        "/dev",                  # /dev/null etc.
        HOME / ".npm",           # npm's download cache
        HOME / "Library/Caches", # pip, uv, etc. caches
        HOME / ".cache",
    ]
    allowed = " ".join(f"(subpath {q(p)})" for p in writable)
    return f"(version 1)(allow default)(deny file-write*)(allow file-write* {allowed})"


# Words that deserve a warning badge on the approval card (we still let YOU decide).
RISKY_PATTERNS = [
    (r"\bsudo\b", "uses sudo (administrator powers)"),
    (r"\brm\s+-[a-z]*r", "deletes folders (rm -r)"),
    (r"(^|\s)~|\$HOME", "mentions your home folder"),
    (r"\.\./", "mentions a parent folder (../)"),
    (r"\bcurl\b.*\|\s*(ba|z)?sh", "downloads and runs a script"),
    (r"\bgit\s+push\b", "pushes code to the internet"),
]


def command_warnings(command: str) -> list[str]:
    return [why for pattern, why in RISKY_PATTERNS if re.search(pattern, command)]


# Commands currently running, by project id, so the Stop button can end them.
RUNNING: dict[str, asyncio.subprocess.Process] = {}


async def run_command(project_id: str, root: Path, command: str):
    """Run a shell command in the sandbox. Yields output text as it appears.

    The last thing yielded is a dict: {"exit_code": int, "timed_out": bool}.
    """
    env = dict(os.environ)
    env.update({"NO_COLOR": "1", "FORCE_COLOR": "0", "TERM": "dumb", "CI": "1", "PAGER": "cat", "GIT_PAGER": "cat"})

    proc = await asyncio.create_subprocess_exec(
        SANDBOX_EXEC, "-p", _sandbox_profile(root), "/bin/bash", "-c", command,
        cwd=str(root),
        stdin=asyncio.subprocess.DEVNULL,     # no keyboard input: input() gets "end of file" instead of hanging
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,     # mix errors into the same output, like a real terminal
        env=env,
        start_new_session=True,               # its own process group, so we can stop it AND its children
    )
    RUNNING[project_id] = proc
    timed_out = False
    total = 0
    loop = asyncio.get_running_loop()
    deadline = loop.time() + COMMAND_TIMEOUT_SECONDS
    try:
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                timed_out = True
                _kill(proc)
                break
            try:
                chunk = await asyncio.wait_for(proc.stdout.read(4096), timeout=remaining)
            except asyncio.TimeoutError:
                continue  # loop around; the deadline check above will stop it
            if not chunk:
                break
            text = chunk.decode("utf-8", errors="replace")
            total += len(text)
            if total <= MAX_OUTPUT_CHARS:
                yield text
        await proc.wait()
    finally:
        if proc.returncode is None:
            _kill(proc)  # e.g. the browser disconnected
        RUNNING.pop(project_id, None)

    if timed_out:
        yield f"\n[Stopped: commands can run for at most {COMMAND_TIMEOUT_SECONDS} seconds.]\n"
    if total > MAX_OUTPUT_CHARS:
        yield "\n[Output was very long; the rest was cut off.]\n"
    yield {"exit_code": proc.returncode if proc.returncode is not None else -1, "timed_out": timed_out}


def _kill(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def stop_command(project_id: str) -> bool:
    proc = RUNNING.get(project_id)
    if proc and proc.returncode is None:
        _kill(proc)
        return True
    return False
