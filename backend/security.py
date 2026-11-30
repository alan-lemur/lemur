"""
WHAT THIS FILE DOES:
Lemur's "front door lock." Every request to the backend passes through here first.

Lemur's backend is a small web server on your Mac. Without a lock, two kinds of
strangers could knock on it:

  1. A WEBSITE you visit. A web page can quietly try to send requests to
     http://127.0.0.1:47800 (your own computer). Two checks stop this:
       - the HOST check: a request must be addressed to "localhost" or "127.0.0.1".
         This blocks a trick called "DNS rebinding," where a site points its own
         name at your computer to sneak in.
       - the ORIGIN check: browsers label every request with the site it came from.
         If that label isn't Lemur itself, the request is refused.

  2. ANOTHER PROGRAM or person (and other computers, if you ever turn on network
     access). For them there's the LOGIN: every /api request needs a "session
     cookie," a random ticket you only get by typing Lemur's password.

The password itself is never stored. We store a "hash": a scrambled fingerprint
made with scrypt, a method designed to be slow to guess. When you log in, we
scramble what you typed the same way and compare fingerprints.
"""

import hashlib
import hmac
import secrets
import time

from fastapi import Request
from fastapi.responses import JSONResponse

import activity
import database

COOKIE_NAME = "lemur_session"
SESSION_HOURS = 12              # you're asked to log in again after this long
MIN_PASSWORD_LENGTH = 8
MAX_FAILED_TRIES = 5            # after this many wrong passwords in a row...
LOCKOUT_SECONDS = 60            # ...logins pause for this long

# Requests that work WITHOUT logging in: the "are you alive?" check and the login itself.
OPEN_PATHS = {"/api/health", "/api/auth/status", "/api/auth/setup", "/api/auth/login", "/api/auth/logout"}

LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}

# Active logins: random ticket -> time it expires. Kept only in memory, so
# quitting Lemur logs everyone out.
SESSIONS: dict[str, float] = {}

_failed = {"count": 0, "locked_until": 0.0}


# ---------------------------------------------------------------------------
# Password storage
# ---------------------------------------------------------------------------

def _hash(password: str, salt: bytes) -> bytes:
    # n/r/p are scrypt's "how much work" knobs. These take ~50 ms per guess on a Mac.
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def has_password() -> bool:
    return bool(database.get_setting("login_password_hash"))


def set_password(password: str):
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    salt = secrets.token_bytes(16)  # a random "salt" makes every stored hash unique
    database.set_setting("login_password_hash", salt.hex() + ":" + _hash(password, salt).hex())


def check_password(password: str) -> bool:
    stored = database.get_setting("login_password_hash")
    if not stored:
        return False
    salt_hex, hash_hex = stored.split(":")
    # compare_digest compares in constant time, so timing can't leak how close a guess was.
    return hmac.compare_digest(_hash(password, bytes.fromhex(salt_hex)).hex(), hash_hex)


def try_login(password: str) -> str:
    """Check a password. Returns a new session ticket, or raises ValueError with a friendly reason."""
    now = time.time()
    if now < _failed["locked_until"]:
        wait = int(_failed["locked_until"] - now) + 1
        raise ValueError(f"Too many wrong passwords. Try again in {wait} seconds.")
    if not check_password(password):
        _failed["count"] += 1
        if _failed["count"] >= MAX_FAILED_TRIES:
            _failed["count"] = 0
            _failed["locked_until"] = now + LOCKOUT_SECONDS
            raise ValueError(f"Too many wrong passwords. Logins are paused for {LOCKOUT_SECONDS} seconds.")
        raise ValueError("Wrong password.")
    _failed["count"] = 0
    return new_session()


# ---------------------------------------------------------------------------
# Sessions (the "ticket" your app holds after logging in)
# ---------------------------------------------------------------------------

def new_session() -> str:
    token = secrets.token_urlsafe(32)  # 256 random bits: impossible to guess
    SESSIONS[token] = time.time() + SESSION_HOURS * 3600
    return token


def is_logged_in(request: Request) -> bool:
    token = request.cookies.get(COOKIE_NAME)
    expires = SESSIONS.get(token or "")
    if not expires:
        return False
    if time.time() > expires:
        SESSIONS.pop(token, None)
        return False
    return True


def end_session(request: Request):
    SESSIONS.pop(request.cookies.get(COOKIE_NAME) or "", None)


def end_all_sessions():
    SESSIONS.clear()


# ---------------------------------------------------------------------------
# Network access setting (off unless you turn it on in Settings)
# ---------------------------------------------------------------------------

def network_access_on() -> bool:
    return database.get_setting("network_access") == "on"


# ---------------------------------------------------------------------------
# The checks, run on every request
# ---------------------------------------------------------------------------

def _host_name(value: str) -> str:
    """'127.0.0.1:47800' -> '127.0.0.1'; '[::1]:8000' -> '[::1]'."""
    value = (value or "").strip().lower()
    if value.startswith("["):
        return value.split("]")[0] + "]"
    return value.split(":")[0]


def _refuse(status: int, message: str) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status)


async def guard(request: Request, call_next):
    """FastAPI "middleware": a function that sees every request before the app does."""
    host = _host_name(request.headers.get("host", ""))
    # Network access ON means other computers may use your Mac's network address, so any
    # host is allowed (the login still protects everything). OFF: localhost names only.
    # The launcher tells us whether the server was actually started on the network.
    serving_network = getattr(request.app.state, "serving_network", False)
    if host not in LOCAL_HOSTS and not serving_network:
        activity.log("security", "Blocked request: wrong address", f"Host: {host} {request.method} {request.url.path}", "blocked")
        return _refuse(403, "Blocked: this request wasn't addressed to Lemur on this computer.")

    # The ORIGIN check. Browsers add an "Origin" header saying which site sent the request.
    # Lemur's own page has exactly the same address (name AND port) as the server, so
    # anything else, even another program's page on localhost, is refused.
    origin = request.headers.get("origin")
    if origin is not None:
        origin_address = origin.split("://", 1)[-1].strip().lower().rstrip("/")
        if origin_address != request.headers.get("host", "").strip().lower():
            activity.log("security", "Blocked request from another website", f"Origin: {origin} {request.method} {request.url.path}", "blocked")
            return _refuse(403, "Blocked: another website tried to talk to Lemur.")

    path = request.url.path
    if path.startswith("/api/") and path not in OPEN_PATHS and not is_logged_in(request):
        return _refuse(401, "Please log in to Lemur.")

    return await call_next(request)
