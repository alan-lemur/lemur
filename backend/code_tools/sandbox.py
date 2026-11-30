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
   Commands also have time, memory, and CPU limits, can't wait for keyboard input,
   and can only reach the internet through the allowlist gatekeeper (net_proxy.py).
   Optional: run them in a Docker container instead (see "Command safety settings").
"""

import asyncio
import os
import re
import signal
from pathlib import Path

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
MAX_OUTPUT_CHARS = 200_000  # stop collecting output after this much (keeps memory sane)

# Folders that would be dangerous to hand to the AI as a "project".
APP_DIR = Path(__file__).resolve().parents[2]  # the ai-workspace folder itself
HOME = Path.home().resolve()
SHIMS_DIR = Path(__file__).resolve().parent / "shims"  # Lemur's safe replacements for risky commands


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

def _sandbox_profile(root: Path, network: str = "open") -> str:
    """The macOS sandbox rules: allow everything EXCEPT writing outside allowed folders,
    and (unless network mode is "open") any internet connection that doesn't go through
    Lemur's allowlist gatekeeper on this Mac (see net_proxy.py)."""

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
    rules = f"(version 1)(allow default)(deny file-write*)(allow file-write* {allowed})"
    if network != "open":
        rules += (
            "(deny network-outbound)"
            '(allow network-outbound (remote ip "localhost:*"))'  # this Mac only (incl. the gatekeeper)
            "(allow network-outbound (remote unix-socket))"       # local system services
        )
    return rules


# (The list of risky commands that need extra confirmation lives in risk.py.)


# ---------------------------------------------------------------------------
# Command safety settings (Settings → Command safety)
# ---------------------------------------------------------------------------
# LIMITS stop a runaway command (an endless loop, a memory hog) before it slows your Mac:
#   time    - total seconds a command may run (default 120)
#   memory  - MB of memory a command (and everything it starts) may use (default 2048)
#   cpu     - seconds of processor work each program in it may use (default 300)
# ISOLATION:
#   sandbox (default) - Lemur's macOS folder sandbox (writes only inside the project)
#   docker            - inside a throwaway Docker container that only sees the project
#                       folder. If Docker isn't installed/running, Lemur uses the sandbox
#                       instead and says so in the output.

LIMIT_RANGES = {  # setting: (default, smallest, largest)
    "cmd_timeout": (120, 10, 1800),
    "cmd_max_memory_mb": (2048, 256, 16384),
    "cmd_max_cpu_seconds": (300, 10, 3600),
}
DOCKER_DEFAULT_IMAGE = "python:3.12-slim"


def limits() -> dict:
    import database
    out = {}
    for key, (default, low, high) in LIMIT_RANGES.items():
        try:
            out[key] = min(high, max(low, int(database.get_setting(key) or default)))
        except ValueError:
            out[key] = default
    return out


def isolation() -> str:
    import database
    return "docker" if database.get_setting("cmd_isolation") == "docker" else "sandbox"


def docker_image() -> str:
    import database
    image = (database.get_setting("cmd_docker_image") or DOCKER_DEFAULT_IMAGE).strip()
    return image if re.fullmatch(r"[a-z0-9._/:@-]{1,200}", image) else DOCKER_DEFAULT_IMAGE


_docker_cache = {"checked": 0.0, "ready": False}


def docker_bin() -> str | None:
    import shutil
    found = shutil.which("docker")
    if found:
        return found
    for p in ("/usr/local/bin/docker", "/opt/homebrew/bin/docker", str(HOME / ".docker/bin/docker"), str(HOME / ".orbstack/bin/docker")):
        if Path(p).exists():
            return p
    return None


def docker_ready() -> bool:
    """Is Docker installed AND running? (Checked at most every 30 seconds.)"""
    import subprocess
    import time
    if time.time() - _docker_cache["checked"] < 30:
        return _docker_cache["ready"]
    ready = False
    exe = docker_bin()
    if exe:
        try:
            ready = subprocess.run([exe, "info", "--format", "{{.ServerVersion}}"], capture_output=True, timeout=8).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            ready = False
    _docker_cache.update(checked=time.time(), ready=ready)
    return ready


def docker_command(root: Path, command: str, name: str, lim: dict, network: str) -> list[str]:
    """The `docker run` line for one command. The container:
    - sees ONLY the project folder (as /work), plus Lemur's safe rm (read-only)
    - gets the memory/CPU limits, at most 256 programs, no extra Linux powers
    - has no network unless network mode is "open" (Docker can't use the allowlist gatekeeper)
    - is deleted as soon as the command ends (--rm)"""
    return [
        docker_bin() or "docker", "run", "--rm", "--name", name,
        "--network", "bridge" if network == "open" else "none",
        "--memory", f"{lim['cmd_max_memory_mb']}m", "--memory-swap", f"{lim['cmd_max_memory_mb']}m",
        "--cpus", "2", "--pids-limit", "256",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "-v", f"{root}:/work", "-v", f"{SHIMS_DIR}:/lemur-shims:ro", "-w", "/work",
        "-e", "PATH=/lemur-shims:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "-e", "LEMUR_PROJECT_ROOT=/work", "-e", "LEMUR_TRASH_DIR=/work/.lemur_trash", "-e", "HOME=/tmp",
        docker_image(), "bash", "-c", command,
    ]


async def _group_memory_mb(pgid: int) -> float:
    """Total memory (MB) used by every program in a command's process group."""
    try:
        p = await asyncio.create_subprocess_exec("/bin/ps", "-A", "-o", "pgid=,rss=",
                                                 stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        out, _ = await p.communicate()
    except OSError:
        return 0.0
    kb = 0
    for line in out.decode().splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == str(pgid):
            kb += int(parts[1])
    return kb / 1024


# Commands currently running, by project id, so the Stop button can end them.
RUNNING: dict[str, asyncio.subprocess.Process] = {}
CONTAINERS: dict[str, str] = {}  # project id -> Docker container name (Docker mode only)


async def run_command(project_id: str, root: Path, command: str):
    """Run a shell command safely. Yields output text as it appears.

    The last thing yielded is a dict: {"exit_code": int, "timed_out": bool}.
    """
    import net_proxy

    lim = limits()
    network = net_proxy.mode()
    env = dict(os.environ)
    env.update({"NO_COLOR": "1", "FORCE_COLOR": "0", "TERM": "dumb", "CI": "1", "PAGER": "cat", "GIT_PAGER": "cat"})
    # Put Lemur's safe "rm" (shims/rm) first in line, so deleting moves files to
    # the project's .lemur_trash folder instead of erasing them (see trash.py).
    env["PATH"] = str(SHIMS_DIR) + os.pathsep + env.get("PATH", "/usr/bin:/bin")
    env["LEMUR_PROJECT_ROOT"] = str(root)
    env["LEMUR_TRASH_DIR"] = str(root / ".lemur_trash")
    env.update(net_proxy.env_for_commands())  # internet only through the allowlist gatekeeper

    use_docker = isolation() == "docker" and docker_ready()
    if isolation() == "docker" and not use_docker:
        yield "[Docker isn't installed or isn't running, so this command ran in Lemur's folder sandbox instead.]\n"
    if use_docker:
        name = f"lemur-{os.urandom(4).hex()}"
        CONTAINERS[project_id] = name
        argv = docker_command(root, command, name, lim, network)
    else:
        argv = [SANDBOX_EXEC, "-p", _sandbox_profile(root, network), "/bin/bash", "-c", command]

    def lower_priority_and_cap_cpu():
        # Runs inside the new process just before the command starts.
        import resource
        os.nice(10)  # be polite: your Mac stays responsive while this runs
        cpu = lim["cmd_max_cpu_seconds"]
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 5))  # each program: at most this much CPU time

    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=str(root),
        stdin=asyncio.subprocess.DEVNULL,     # no keyboard input: input() gets "end of file" instead of hanging
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,     # mix errors into the same output, like a real terminal
        env=env,
        start_new_session=True,               # its own process group, so we can stop it AND its children
        preexec_fn=None if use_docker else lower_priority_and_cap_cpu,
    )
    RUNNING[project_id] = proc
    timed_out, over_memory = False, False
    total = 0
    loop = asyncio.get_running_loop()
    deadline = loop.time() + lim["cmd_timeout"]
    next_memory_check = loop.time() + 1
    try:
        while True:
            now = loop.time()
            if now >= deadline:
                timed_out = True
                _kill(proc, project_id)
                break
            if not use_docker and now >= next_memory_check:  # (Docker enforces memory itself)
                next_memory_check = now + 1
                if await _group_memory_mb(proc.pid) > lim["cmd_max_memory_mb"]:
                    over_memory = True
                    _kill(proc, project_id)
                    break
            try:
                chunk = await asyncio.wait_for(proc.stdout.read(4096), timeout=min(1.0, deadline - now))
            except asyncio.TimeoutError:
                continue  # loop around: check the time and memory limits again
            if not chunk:
                break
            text = chunk.decode("utf-8", errors="replace")
            total += len(text)
            if total <= MAX_OUTPUT_CHARS:
                yield text
        await proc.wait()
    finally:
        if proc.returncode is None:
            _kill(proc, project_id)  # e.g. the browser disconnected
        RUNNING.pop(project_id, None)
        CONTAINERS.pop(project_id, None)

    if timed_out:
        yield f"\n[Stopped: commands can run for at most {lim['cmd_timeout']} seconds (Settings → Command safety).]\n"
    if over_memory:
        yield f"\n[Stopped: it used more than {lim['cmd_max_memory_mb']} MB of memory (Settings → Command safety).]\n"
    if proc.returncode in (-24, 152, 158):  # SIGXCPU: went over the CPU-time limit
        yield f"\n[Stopped: a program used more than {lim['cmd_max_cpu_seconds']} seconds of CPU time (Settings → Command safety).]\n"
    if total > MAX_OUTPUT_CHARS:
        yield "\n[Output was very long; the rest was cut off.]\n"
    yield {"exit_code": proc.returncode if proc.returncode is not None else -1, "timed_out": timed_out}


def _kill(proc, project_id: str | None = None):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    name = CONTAINERS.get(project_id or "")
    if name:  # Docker: stopping the docker program doesn't stop the container itself
        import subprocess
        exe = docker_bin()
        if exe:
            subprocess.Popen([exe, "kill", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def stop_command(project_id: str) -> bool:
    proc = RUNNING.get(project_id)
    if proc and proc.returncode is None:
        _kill(proc, project_id)
        return True
    return False
