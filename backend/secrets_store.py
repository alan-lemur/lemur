"""
WHAT THIS FILE DOES:
Keeps your Claude API key in the macOS KEYCHAIN, the same locked vault where
your Mac keeps Wi-Fi passwords and Safari logins. (You can see it in the
"Keychain Access" app under the name "Lemur: Claude API key".)

Before, the key sat in Lemur's database file in plain text. Now:
  - it's encrypted by macOS and unlocked only for your Mac user account,
  - it's never in Lemur's database, backups, logs, or the Activity log,
  - the page never receives it (Settings only learns "a key is saved").

How: Lemur talks to the Keychain with Apple's built-in `security` program. We
type the key into it through its input (stdin) instead of putting it on the
command line, so other programs can't spot it in the list of running processes.

If the Keychain can't be used (not a Mac, or it's locked), Lemur falls back to
data/secrets.env, a file only your user can read, inside the data folder that
git ignores, so it can never be uploaded to GitHub by accident.
"""

import os
import re
from pathlib import Path

import database
import keychain

SERVICE = os.environ.get("LEMUR_KEYCHAIN_SERVICE", "Lemur: Claude API key")
FALLBACK_FILE = database.DATA_DIR / "secrets.env"

# Anthropic keys only use letters, digits, "-" and "_". Checking this also means a
# key can never smuggle extra commands into the Keychain program.
KEY_RE = re.compile(r"^[A-Za-z0-9_\-]{10,300}$")

_cache: dict = {}  # remembered after the first read, so we don't ask the Keychain every message


class SecretError(Exception):
    pass


def _keychain_available() -> bool:
    return keychain.available()


def _keychain_set(key: str) -> bool:
    return keychain.set_value(SERVICE, key)


def _keychain_get() -> str | None:
    return keychain.get_value(SERVICE)


def _keychain_delete():
    keychain.delete_value(SERVICE)


def _file_get() -> str | None:
    try:
        for line in FALLBACK_FILE.read_text().splitlines():
            if line.startswith("ANTHROPIC_API_KEY="):
                return line.split("=", 1)[1].strip() or None
    except OSError:
        pass
    return None


def _file_set(key: str):
    FALLBACK_FILE.parent.mkdir(parents=True, exist_ok=True)
    FALLBACK_FILE.touch(mode=0o600, exist_ok=True)
    os.chmod(FALLBACK_FILE, 0o600)  # only you can read it
    FALLBACK_FILE.write_text(f"ANTHROPIC_API_KEY={key}\n")


def get_api_key() -> str | None:
    if "key" not in _cache:
        key = _keychain_get() if _keychain_available() else None
        _cache["key"] = key or _file_get()
    return _cache["key"]


def set_api_key(key: str) -> str:
    """Save (or, with "", remove) the key. Returns where it's stored: 'keychain' or 'file'."""
    key = (key or "").strip()
    _cache.pop("key", None)
    if not key:
        if _keychain_available():
            _keychain_delete()
        FALLBACK_FILE.unlink(missing_ok=True)
        return "removed"
    if not KEY_RE.match(key):
        raise SecretError("That doesn't look like an API key (it should look like sk-ant-...).")
    if _keychain_available() and _keychain_set(key):
        FALLBACK_FILE.unlink(missing_ok=True)
        return "keychain"
    _file_set(key)
    return "file"


def where_stored() -> str | None:
    if _keychain_available() and _keychain_get():
        return "keychain"
    return "file" if _file_get() else None


def migrate_from_database():
    """Older Lemur versions kept the key in the database. Move it to the Keychain once."""
    old = database.get_setting("anthropic_api_key")
    if not old:
        return
    try:
        set_api_key(old)
    except SecretError:
        pass  # not a valid key anyway; just remove it below
    with database.get_connection() as conn:
        conn.execute("PRAGMA secure_delete = ON")  # overwrite the old text instead of just unlinking it
        conn.execute("DELETE FROM settings WHERE key = 'anthropic_api_key'")
    with database.get_connection() as conn:
        conn.execute("VACUUM")
