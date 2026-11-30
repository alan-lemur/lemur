"""
WHAT THIS FILE DOES:
Small helpers for the macOS Keychain (the locked vault where your Mac keeps
passwords). Used for the Claude API key (secrets_store.py) and Lemur's data
encryption key (encryption.py).

We talk to Apple's built-in `security` program and send values through its
input (stdin), never on the command line, so other programs can't see them in
the list of running processes. Values are checked to contain only safe
characters, so nothing can sneak extra commands into it.
"""

import re
import subprocess
from pathlib import Path

SECURITY = "/usr/bin/security"
ACCOUNT = "lemur"
SAFE_VALUE = re.compile(r"^[A-Za-z0-9_\-+/=]{8,500}$")


def available() -> bool:
    return Path(SECURITY).exists()


def set_value(service: str, value: str) -> bool:
    if not SAFE_VALUE.match(value) or '"' in service:
        raise ValueError("Unsafe value for the Keychain.")
    cmd = f'add-generic-password -U -a "{ACCOUNT}" -s "{service}" -w "{value}"\n'
    r = subprocess.run([SECURITY, "-i"], input=cmd, capture_output=True, text=True, timeout=20)
    return r.returncode == 0 and "error" not in (r.stderr or "").lower()


def get_value(service: str) -> str | None:
    r = subprocess.run([SECURITY, "find-generic-password", "-a", ACCOUNT, "-s", service, "-w"],
                       capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        return None
    return r.stdout.strip() or None


def delete_value(service: str):
    subprocess.run([SECURITY, "delete-generic-password", "-a", ACCOUNT, "-s", service], capture_output=True, timeout=20)
