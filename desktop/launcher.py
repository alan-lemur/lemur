"""
WHAT THIS FILE DOES:
Starts Lemur as a DESKTOP APP: its own window, no web browser needed.
Lemur.app (made by desktop/make_app.sh) runs this file when you open it.

What happens when you open Lemur:
  1. If the website part changed since last time, rebuild it (`npm run build`, ~2 seconds).
  2. Make sure Ollama (the program that runs the AI models) is running.
  3. Start Lemur's backend INSIDE this app, on port 47800. It serves both the
     API and the website, so no separate web server is needed.
  4. Open a native Mac window showing Lemur. It uses WebKit, the same engine as
     Safari, through a library called pywebview.
  5. When you close the window (or press ⌘Q), shut everything down, including
     any command or training that was still running.

Everything Lemur prints goes to data/logs/lemur.log. Look there if it won't start.

Developer mode still exists: ./start.sh opens Lemur in your browser with instant
reloading while you edit the code. Both share the same data.
"""

import contextlib
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent  # the ai-workspace folder
BACKEND = APP_DIR / "backend"
FRONTEND = APP_DIR / "frontend"
ICON_PNG = APP_DIR / "desktop" / "icon" / "lemur-1024.png"
PORT = 47800  # different from developer mode (8000), so both can run at once
URL = f"http://127.0.0.1:{PORT}"

DATA_DIR = Path(os.environ.get("LEMUR_DATA_DIR") or APP_DIR / "data")
LOG_DIR = DATA_DIR / "logs"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def log(msg: str):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def alert(message: str):
    """Show a normal Mac pop-up (used for problems before the window exists)."""
    safe = message.replace("\\", "\\\\").replace('"', '\\"')
    subprocess.run(["osascript", "-e", f'display dialog "{safe}" with title "Lemur" buttons {{"OK"}} with icon caution'],
                   capture_output=True)


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def url_ok(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def find_program(name: str) -> str | None:
    """Apps opened from Finder don't get your Terminal's PATH, so we also check the usual places."""
    for candidate in (shutil.which(name), f"/usr/local/bin/{name}", f"/opt/homebrew/bin/{name}",
                      str(Path.home() / ".local" / "bin" / name)):
        if candidate and Path(candidate).exists():
            return candidate
    return None


# ---------------------------------------------------------------------------
# 1. Build the website if it changed
# ---------------------------------------------------------------------------

def newest_change(*paths: Path) -> float:
    newest = 0.0
    for p in paths:
        files = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file()]
        for f in files:
            newest = max(newest, f.stat().st_mtime)
    return newest


def build_frontend_if_needed():
    built = FRONTEND / "dist" / "index.html"
    sources = (FRONTEND / "src", FRONTEND / "public", FRONTEND / "index.html", FRONTEND / "vite.config.js")
    if built.exists() and built.stat().st_mtime >= newest_change(*sources):
        log("Website is up to date.")
        return
    npm = find_program("npm")
    if not npm:
        raise RuntimeError("Lemur needs Node.js to build its window contents. Install it from nodejs.org, then open Lemur again.")
    env = dict(os.environ, PATH=f"{Path(npm).parent}:{os.environ.get('PATH', '')}")
    if not (FRONTEND / "node_modules").exists():
        log("Installing website libraries (first time only)…")
        subprocess.run([npm, "install"], cwd=FRONTEND, env=env, check=True)
    log("Building the website…")
    result = subprocess.run([npm, "run", "build"], cwd=FRONTEND, env=env, capture_output=True, text=True)
    if result.returncode == 0:
        return
    # Write npm's own explanation into the log, so the reason isn't lost.
    details = "\n".join((result.stdout + result.stderr).strip().splitlines()[-25:])
    log(f"Website build failed (exit {result.returncode}). npm said:\n{details}")
    if built.exists():
        # An older working build is still there: open with that instead of refusing to start.
        log("Using the previous build of the website instead.")
        return
    raise RuntimeError(
        "Lemur couldn't build its window contents. The reason is at the end of data/logs/lemur.log "
        "(in Lemur's folder). Running ./desktop/make_app.sh in Terminal usually fixes it."
    )


# ---------------------------------------------------------------------------
# 2. Ollama
# ---------------------------------------------------------------------------

def ensure_ollama():
    if url_ok("http://127.0.0.1:11434/api/tags"):
        log("Ollama is running.")
        return
    if Path("/Applications/Ollama.app").exists():
        log("Starting Ollama…")
        subprocess.run(["open", "-g", "-a", "Ollama"])  # -g = start it in the background
    else:
        log("Ollama isn't installed. Local models won't work until it is (ollama.com/download).")


# ---------------------------------------------------------------------------
# 3. The backend, running inside this app
# ---------------------------------------------------------------------------

def start_backend():
    """Run Lemur's FastAPI backend on a background thread. Returns the server object."""
    sys.path.insert(0, str(BACKEND))
    os.chdir(BACKEND)
    import uvicorn
    import main  # backend/main.py

    class BackgroundServer(uvicorn.Server):
        # Only the main thread may handle Ctrl+C-style signals, and the window needs the
        # main thread, so the server must not try to.
        def install_signal_handlers(self):
            pass

        @contextlib.contextmanager
        def capture_signals(self):
            yield

    # Lemur only listens on 127.0.0.1 ("this computer only"). The one exception: if you
    # turned on "Network access" in Settings, it listens on 0.0.0.0 ("any computer on
    # your Wi-Fi") and still requires the login password.
    import security
    host = "127.0.0.1"
    if security.network_access_on() and security.has_password():
        host = "0.0.0.0"
        main.app.state.serving_network = True
        log("WARNING: network access is ON. Other devices on your network can reach Lemur's login page.")
    server = BackgroundServer(uvicorn.Config(main.app, host=host, port=PORT, log_level="warning"))
    threading.Thread(target=server.run, name="lemur-backend", daemon=True).start()

    for _ in range(150):  # wait up to ~15 seconds for it to answer
        if url_ok(f"{URL}/api/health"):
            log(f"Backend ready at {URL}")
            return server
        time.sleep(0.1)
    raise RuntimeError("Lemur's backend didn't start. See data/logs/lemur.log for details.")


def stop_everything(server):
    """Called when the window closes: stop running commands and training, then the server."""
    if server.should_exit:
        return  # already done
    log("Shutting down…")
    try:
        from code_tools import sandbox
        from training import jobs

        for proc in list(sandbox.RUNNING.values()):
            sandbox._kill(proc)
        if jobs.JOB and jobs.JOB.get("proc"):
            jobs._kill(jobs.JOB["proc"])
    except Exception as e:  # never let cleanup stop the app from quitting
        log(f"Cleanup problem (ignored): {e}")
    server.should_exit = True


# ---------------------------------------------------------------------------
# 4. The window
# ---------------------------------------------------------------------------

def brand_the_app():
    """Show "Lemur" and the lemur icon in the Dock and menu bar, instead of "Python"."""
    try:
        from AppKit import NSApplication, NSImage
        from Foundation import NSBundle

        info = NSBundle.mainBundle().localizedInfoDictionary() or NSBundle.mainBundle().infoDictionary()
        if info is not None:
            info["CFBundleName"] = "Lemur"
        if ICON_PNG.exists():
            NSApplication.sharedApplication().setApplicationIconImage_(NSImage.alloc().initWithContentsOfFile_(str(ICON_PNG)))
    except Exception as e:
        log(f"Couldn't set the Dock icon (ignored): {e}")


def main():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_file = open(LOG_DIR / "lemur.log", "a", buffering=1)
    sys.stdout = sys.stderr = log_file  # everything printed goes to the log
    log("──── Lemur starting ────")

    if port_in_use(PORT):
        if url_ok(f"{URL}/api/health"):
            alert("Lemur is already open. Look for its window (or its icon in the Dock).")
        else:
            alert(f"Another program is using port {PORT}, which Lemur needs. Quit it and try again.")
        return

    try:
        build_frontend_if_needed()
        ensure_ollama()
        server = start_backend()
    except Exception as e:
        log(f"Startup failed: {e}")
        alert(f"Lemur couldn't start:\n\n{e}")
        return

    import webview  # pywebview: a native window that shows a web page

    webview.settings["ALLOW_DOWNLOADS"] = True  # so "Export" and file downloads work
    window = webview.create_window(
        "Lemur",
        URL,
        width=1440,
        height=920,
        min_size=(1000, 660),
        background_color="#E9E9EB",
        text_select=True,  # let you select and copy text (off by default in pywebview)
    )
    # Quitting (⌘Q) ends the app before webview.start() below returns, so clean up in the
    # window's "closing" event instead. It fires for ⌘Q and for clicking the red close button.
    window.events.closing += lambda: stop_everything(server)

    brand_the_app()
    # private_mode=False + storage_path: remember things like the last open chat between launches.
    webview.start(private_mode=False, storage_path=str(DATA_DIR / "webview"))
    log("Bye.")


if __name__ == "__main__":
    main()
