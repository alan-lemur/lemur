"""
WHAT THIS FILE DOES:
Encrypts your private data on disk, so a COPY of Lemur's data folder (or a
backup zip) is unreadable without the key. FileVault already protects the whole
disk when your Mac is off or locked; this adds protection for copies (a zip you
send someone, a USB drive, cloud sync, ...).

WHAT'S ENCRYPTED
  - in the database: chat messages and titles, canvases, Code Builder
    approvals (file changes, commands, their output), training examples,
    and Activity log details
  - every Context-panel file in data/files
  Backups are copies of these, so they're encrypted too.
  NOT encrypted: names and dates needed to sort and search (file names,
  project paths, model names), and your own project folders (those are your
  normal files).

HOW
  - A random 256-bit KEY is made once and locked in your Mac's Keychain as
    "Lemur: data encryption key". It's not derived from your Lemur password,
    so forgetting that password (or resetting it) never loses your data.
  - Each piece of text is encrypted with AES-GCM, a standard method used by
    banks and browsers. "GCM" also detects tampering: a changed byte = error.
  - Encrypted text is stored as "enc1:" + scrambled letters. Anything without
    that prefix is old plain text, which the one-time conversion encrypts.

RECOVERY KEY
  To restore your data on ANOTHER Mac (or after erasing this one), you need the
  key. Settings → Privacy can show it as a "recovery key" (after your password).
  Write it down and keep it somewhere safe, like a password manager.
"""

import base64
import os
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import keychain

SERVICE = os.environ.get("LEMUR_DATAKEY_SERVICE", "Lemur: data encryption key")
TEXT_PREFIX = "enc1:"
BYTES_HEADER = b"LEMURENC1"

_cache: dict = {}


class KeyMissing(Exception):
    pass


def _fallback_file():
    import database  # (late import: database imports this file)
    return database.DATA_DIR / ".datakey"


def _load_key(create: bool) -> bytes | None:
    if "key" in _cache:
        return _cache["key"]
    raw = keychain.get_value(SERVICE) if keychain.available() else None
    if not raw and _fallback_file().exists():
        raw = _fallback_file().read_text().strip()
    if not raw and create:
        # Never make a NEW key if data was already encrypted with an old one (e.g. a
        # backup restored on another Mac): that would mix keys. Ask for the recovery key.
        import database
        if database.get_setting("encryption") == "on":
            return None
        raw = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
        if not (keychain.available() and keychain.set_value(SERVICE, raw)):
            f = _fallback_file()  # no Keychain: a file only your user can read
            f.touch(mode=0o600, exist_ok=True)
            os.chmod(f, 0o600)
            f.write_text(raw)
    if not raw:
        return None
    _cache["key"] = base64.urlsafe_b64decode(raw)
    return _cache["key"]


def has_key() -> bool:
    return _load_key(create=False) is not None


def needs_recovery_key() -> bool:
    """True when the data is encrypted but this Mac doesn't have the key."""
    import database
    return database.get_setting("encryption") == "on" and not has_key()


def _aes(create: bool = True) -> AESGCM:
    key = _load_key(create)
    if key is None:
        raise KeyMissing("Lemur's encryption key is missing. Enter your recovery key in Settings → Privacy.")
    return AESGCM(key)


# ---- text (database fields) ---------------------------------------------------

def enc(text):
    """Encrypt a string for the database. None stays None; already-encrypted stays as is."""
    if text is None or (isinstance(text, str) and text.startswith(TEXT_PREFIX)):
        return text
    nonce = secrets.token_bytes(12)  # a fresh random "number used once" for every value
    sealed = _aes().encrypt(nonce, str(text).encode("utf-8"), None)
    return TEXT_PREFIX + base64.urlsafe_b64encode(nonce + sealed).decode()


def dec(value):
    """Decrypt a database value. Plain (old) text is returned unchanged."""
    if not isinstance(value, str) or not value.startswith(TEXT_PREFIX):
        return value
    try:
        blob = base64.urlsafe_b64decode(value[len(TEXT_PREFIX):])
        return _aes(create=False).decrypt(blob[:12], blob[12:], None).decode("utf-8")
    except KeyMissing:
        return "[Encrypted. Enter your recovery key in Settings → Privacy to read this.]"
    except (InvalidTag, ValueError):
        return "[This text couldn't be decrypted: it was made with a different key, or damaged.]"


# ---- bytes (files on disk) ---------------------------------------------------------

def enc_bytes(data: bytes) -> bytes:
    if data.startswith(BYTES_HEADER):
        return data
    nonce = secrets.token_bytes(12)
    return BYTES_HEADER + nonce + _aes().encrypt(nonce, data, None)


def dec_bytes(data: bytes) -> bytes:
    if not data.startswith(BYTES_HEADER):
        return data  # an old, not-yet-encrypted file
    body = data[len(BYTES_HEADER):]
    return _aes(create=False).decrypt(body[:12], body[12:], None)


# ---- recovery key ---------------------------------------------------------------

def recovery_key() -> str:
    key = _load_key(create=True)
    return base64.urlsafe_b64encode(key).decode()


def import_recovery_key(text: str):
    text = "".join(text.split())  # ignore spaces/new lines from copying
    try:
        key = base64.urlsafe_b64decode(text)
    except ValueError:
        key = b""
    if len(key) != 32:
        raise ValueError("That isn't a Lemur recovery key (it should be 44 characters).")
    raw = base64.urlsafe_b64encode(key).decode()
    if not (keychain.available() and keychain.set_value(SERVICE, raw)):
        _fallback_file().write_text(raw)
        os.chmod(_fallback_file(), 0o600)
    _cache.clear()


# ---- the one-time conversion -------------------------------------------------------

# Which database columns hold private text.
ENCRYPTED_COLUMNS = {
    "conversations": ["title"],
    "chat_projects": ["name"],
    "chat_folders": ["name"],
    "doc_chunks": ["text"],
    "messages": ["content", "meta"],
    "actions": ["command", "old_content", "new_content", "output"],
    "canvases": ["data"],
    "train_examples": ["prompt", "response"],
    "activity": ["detail"],
    "model_versions": ["eval_details"],
}


def encrypt_everything(make_backup: bool = True) -> dict:
    """Encrypt any plain text left in the database and data/files. Safe to run again:
    already-encrypted values are skipped. Returns counts."""
    import backup
    import database

    counts = {"values": 0, "files": 0}
    with database.get_connection() as conn:
        conn.row_factory = None  # see the RAW stored values, not auto-decrypted ones
        todo = []
        for table, cols in ENCRYPTED_COLUMNS.items():
            for col in cols:
                n = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {col} IS NOT NULL AND {col} NOT LIKE 'enc1:%'").fetchone()[0]
                if n:
                    todo.append((table, col))
    files_dir = database.DATA_DIR / "files"
    plain_files = [p for p in files_dir.rglob("*") if p.is_file() and not p.read_bytes().startswith(BYTES_HEADER)] if files_dir.exists() else []
    if not todo and not plain_files:
        return counts

    if make_backup:
        backup.create("before-encryption")  # a plain copy, just in case (delete it once you're happy)

    _load_key(create=True)
    with database.get_connection() as conn:
        conn.row_factory = None
        conn.execute("PRAGMA secure_delete = ON")  # overwrite the old plain text, don't just mark it free
        for table, col in todo:
            rows = conn.execute(f"SELECT rowid, {col} FROM {table} WHERE {col} IS NOT NULL AND {col} NOT LIKE 'enc1:%'").fetchall()
            for rowid, value in rows:
                conn.execute(f"UPDATE {table} SET {col} = ? WHERE rowid = ?", (enc(value), rowid))
                counts["values"] += 1
    with database.get_connection() as conn:
        conn.execute("VACUUM")  # rebuild the file so no plain-text leftovers remain inside it
    for p in plain_files:
        p.write_bytes(enc_bytes(p.read_bytes()))
        counts["files"] += 1
    database.set_setting("encryption", "on")
    return counts
