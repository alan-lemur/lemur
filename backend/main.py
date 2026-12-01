"""
WHAT THIS FILE DOES:
The starting point of Lemur's backend server.

The "backend" is the behind-the-scenes program. It talks to the AI model,
saves your chats, and edits files. The page you see (the "frontend") sends it
requests, and this server answers them.

There are two ways it gets started:
  - The Lemur app (desktop/launcher.py) runs it inside the app and opens a window.
    In that case this server ALSO serves the finished website (frontend/dist).
  - Developer mode (./start.sh) runs it with:  uvicorn main:app --port 8000
    and the website is served separately by Vite (with instant reloading).

A "port" is a numbered door on your computer that programs use to talk to each other.
"""

import asyncio
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

import database
import doc_index
import encryption
import net_proxy
import privacy
import secrets_store
import security
from routes import auth, backup, canvas, chat, chat_org, code, files, home, safety, scan, settings, train

# Make sure the database tables exist before anything else happens.
database.init_db()
doc_index.ensure_tables()  # search index for big documents (v0.4)
database.mark_interrupted_versions()  # clean up after a training run that was cut off
secrets_store.migrate_from_database()  # move an old Claude key out of the database, into the Keychain
if not encryption.needs_recovery_key():
    encryption.encrypt_everything()  # one-time: encrypt existing chats/files (backs up first)

app = FastAPI(title="Lemur", version="0.4.1")
@app.exception_handler(encryption.KeyMissing)
async def key_missing(request, exc):
    # The data is encrypted but this Mac doesn't have the key: explain instead of crashing.
    return JSONResponse({"detail": str(exc)}, status_code=423)


app.state.serving_network = False  # the launcher sets this to True only if network access is on

# The front door lock (see security.py): blocks other websites, and requires login for /api.
app.middleware("http")(security.guard)


# Plug in each section's endpoints.
app.include_router(auth.router)
app.include_router(backup.router)
app.include_router(safety.router)
app.include_router(chat.router)
app.include_router(chat_org.router)
app.include_router(home.router)
app.include_router(settings.router)
app.include_router(files.router)
app.include_router(scan.router)
app.include_router(code.router)
app.include_router(canvas.router)
app.include_router(train.router)


@app.on_event("startup")
async def start_background_jobs():
    """Things that run quietly while Lemur is open."""
    # Remember the server's event loop, so the menu-bar icon (desktop/launcher.py, a
    # different thread) can safely ask it to do things, like an Emergency Stop.
    app.state.loop = asyncio.get_running_loop()
    asyncio.create_task(privacy.auto_delete_loop())  # delete old chats, if you turned that on
    asyncio.create_task(doc_index.worker())  # reads and indexes big documents in the background
    await net_proxy.start()  # the network allowlist gatekeeper for Code Builder commands


@app.get("/api/health")
def health():
    """A tiny "are you alive?" check. The launcher uses it to know the server is ready."""
    return {"ok": True}


# Serve the built website (made by `npm run build`) at "/", so one server does everything.
# This comes LAST so the /api/... addresses above always win.
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


class WebsiteFiles(StaticFiles):
    """Serves the website. The page itself (index.html) is marked "no-cache", so the window
    always checks for a newer version instead of showing a saved old copy after an update.
    The rest (assets/index-<random>.js) gets a new name every build, so it can be saved."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.media_type == "text/html":
            response.headers["Cache-Control"] = "no-cache"
        return response


if FRONTEND_DIST.exists():
    app.mount("/", WebsiteFiles(directory=FRONTEND_DIST, html=True), name="frontend")
