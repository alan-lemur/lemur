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
  5. A lemur icon appears in the MENU BAR (top right of your screen).
     - Closing the window (red button) only HIDES it: Lemur keeps running in the
       menu bar, so Assembly Line runs, commands and training carry on. Click the
       icon -> Open Lemur to bring it back (or open Lemur.app again).
     - It also locks Lemur, so reopening asks for your password (Settings → Menu bar).
     - ⌘Q, or the icon's "Quit Lemur", really quits and stops everything.
     Turn off "Keep running in the menu bar" in Settings and closing the window quits, like before.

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


def native_arch() -> list[str]:
    """On Apple Silicon Macs, macOS sometimes opens Lemur.app in Intel mode (Rosetta),
    because the app is a script. Node then runs as Intel too and can't load the build
    tools installed for Apple Silicon ("Cannot find module ...darwin-x64.node").
    Prefixing `arch -arm64` makes it run natively. Returns [] on Intel Macs."""
    try:
        out = subprocess.run(["sysctl", "-n", "hw.optional.arm64"], capture_output=True, text=True).stdout.strip()
    except OSError:
        return []
    return ["/usr/bin/arch", "-arm64"] if out == "1" else []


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
    run_npm = native_arch() + [npm]
    if not (FRONTEND / "node_modules").exists():
        log("Installing website libraries (first time only)…")
        subprocess.run(run_npm + ["install"], cwd=FRONTEND, env=env, check=True)
    log("Building the website…")
    result = subprocess.run(run_npm + ["run", "build"], cwd=FRONTEND, env=env, capture_output=True, text=True)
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


# ---------------------------------------------------------------------------
# 5. The menu-bar icon, and "close the window = keep running"
# ---------------------------------------------------------------------------
# macOS calls these pieces through PyObjC, the bridge between Python and Apple's
# AppKit library (the toolkit every Mac app's windows and menus are made of).

QUITTING = False   # True once a real quit (⌘Q / "Quit Lemur") has started
STATE = {}         # the window, the server, and the menu-bar item, filled in by main()


def setting_on(key: str) -> bool:
    import database  # backend/database.py (the backend runs inside this app)
    return database.get_setting(key, "on") != "off"


def icon_showing() -> bool:
    """Is the menu-bar icon really on screen? macOS can accept it but hide it
    (System Settings → Menu Bar → "Allow in the Menu Bar" switched off for Lemur)."""
    item = STATE.get("status_item")
    win = item.button().window() if item else None
    return bool(win and win.frame().size.height > 0 and win.frame().origin.x > 0)


def on_window_closing():
    """The window is about to close. Return False to cancel the close (= hide instead)."""
    # No icon (it failed to appear)? Then hiding would leave no way back, so quit instead.
    if QUITTING or not icon_showing() or not setting_on("menu_bar_mode"):
        stop_everything(STATE["server"])
        return None  # let it close; the app quits
    hide_to_menu_bar()
    return False


def hide_to_menu_bar():
    from AppKit import NSApplication

    STATE["window"].hide()
    if setting_on("lock_on_close"):
        import security
        security.end_all_sessions()  # log out now: reopening asks for the password
        STATE["locked"] = True
    # "Accessory" = no Dock icon while hidden, like other menu-bar apps.
    NSApplication.sharedApplication().setActivationPolicy_(1)
    log("Window closed. Lemur keeps running in the menu bar.")


def open_window():
    from AppKit import NSApplication

    NSApplication.sharedApplication().setActivationPolicy_(0)  # "Regular": Dock icon back
    window = STATE["window"]

    def show():
        if STATE.pop("locked", False):
            # Tell the page it's been logged out, so it shows the password screen
            # before anything else. (On another thread: evaluate_js waits for an answer.)
            window.evaluate_js("window.dispatchEvent(new Event('lemur:logged-out'))")
        window.show()

    threading.Thread(target=show, daemon=True).start()


def menu_emergency_stop():
    """Same as the red Stop all button, but works even while the window is hidden or locked."""
    import asyncio
    import main as backend_main
    import safety

    def run():
        try:
            async def stop():
                return safety.emergency_stop()
            stopped = asyncio.run_coroutine_threadsafe(stop(), backend_main.app.state.loop).result(timeout=10)
            STATE["window"].evaluate_js("window.dispatchEvent(new Event('lemur:abort-requests'))")
            parts = [f"{stopped['commands']} command(s)" if stopped["commands"] else "",
                     f"{stopped['runs']} Assembly Line run(s)" if stopped["runs"] else "",
                     "training" if stopped["training"] else ""]
            text = "Stopped " + (", ".join(p for p in parts if p) or "everything") + "."
        except Exception as e:
            text = f"Emergency Stop problem: {e}"
        log(f"Menu bar Emergency Stop: {text}")
        notify(text)

    threading.Thread(target=run, daemon=True).start()


def notify(text: str):
    """A normal Mac notification (top right of the screen)."""
    safe = text.replace("\\", "\\\\").replace('"', '\\"')
    subprocess.run(["osascript", "-e", f'display notification "{safe}" with title "Lemur"'], capture_output=True)


def menu_bar_icon():
    """The menu-bar version of the logo: a simplified atom whose three orbits are
    tails tapering to a point, around a round nucleus. It's drawn as vector shapes
    (sharp at any size) in one color. As a "template" image, macOS colors it
    black or white to match the menu bar, like Apple's own icons."""
    import math
    from AppKit import NSBezierPath, NSColor, NSImage
    from Foundation import NSMakeRect

    W, H = 20.0, 18.0  # points

    def draw(rect):
        NSColor.blackColor().set()
        cx, cy = W / 2, H / 2
        rx, ry = 7.8, 2.8                 # each orbit's ellipse (fits inside 18 points, tail ends included)
        thick, thin, sweep = 2.1, 0.35, 330  # tail: width at the base and the tip, and how far it goes around
        for turn in (90, 210, 330):       # three orbits, a third of a turn apart
            a = math.radians(turn)
            outer, inner = [], []
            for i in range(121):
                t = i / 120
                th = math.radians(sweep) * t
                x, y = rx * math.cos(th), ry * math.sin(th)
                dx, dy = -rx * math.sin(th), ry * math.cos(th)
                n = math.hypot(dx, dy)
                nx, ny = dy / n, -dx / n
                w = (thick + (thin - thick) * t) / 2
                for side, sign in ((outer, 1), (inner, -1)):
                    px, py = x + sign * nx * w, y + sign * ny * w
                    side.append((cx + px * math.cos(a) - py * math.sin(a), cy + px * math.sin(a) + py * math.cos(a)))
            path = NSBezierPath.bezierPath()
            path.moveToPoint_(outer[0])
            for point in outer[1:] + inner[::-1]:
                path.lineToPoint_(point)
            path.closePath()
            path.fill()
        r = 1.8  # nucleus
        NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(cx - r, cy - r, 2 * r, 2 * r)).fill()
        return True

    image = NSImage.imageWithSize_flipped_drawingHandler_((W, H), False, draw)
    image.setTemplate_(True)
    return image


def install_menu_bar():
    """Set up the menu-bar icon and teach the app the difference between
    "close the window" (hide) and "quit" (really stop). Call before webview.start()."""
    import objc
    from AppKit import NSApplication, NSImage, NSMenu, NSMenuItem, NSObject, NSStatusBar
    from PyObjCTools import AppHelper
    from webview.platforms.cocoa import BrowserView

    class LemurAppDelegate(BrowserView.AppDelegate):
        def applicationShouldTerminate_(self, app):
            # A real quit (⌘Q, the Dock's Quit, or our menu's Quit Lemur). Mark it, so the
            # window's closing handler lets it close instead of hiding it.
            global QUITTING
            QUITTING = True
            answer = objc.super(LemurAppDelegate, self).applicationShouldTerminate_(app)
            if not answer:
                QUITTING = False
            return answer

        def applicationShouldHandleReopen_hasVisibleWindows_(self, app, has_visible):
            open_window()  # you opened Lemur.app (or clicked its Dock icon) while it was hidden
            return True

    # pywebview uses this delegate for the app if one is already there.
    BrowserView._shared_app_delegate = LemurAppDelegate.alloc().init()

    class MenuTarget(NSObject):
        def openLemur_(self, sender):
            open_window()

        def emergencyStop_(self, sender):
            menu_emergency_stop()

        def quitLemur_(self, sender):
            global QUITTING
            QUITTING = True
            NSApplication.sharedApplication().terminate_(None)

    def create_status_item():
        target = MenuTarget.alloc().init()
        item = NSStatusBar.systemStatusBar().statusItemWithLength_(-1)  # -1 = as wide as needed
        # Remember where you ⌘-drag the icon, so it comes back in the same spot next launch
        # (otherwise macOS puts it at the far left, which on a notched Mac is behind the notch).
        item.setAutosaveName_("LemurMenuBarIcon")
        try:
            item.button().setImage_(menu_bar_icon())
        except Exception as e:
            log(f"Couldn't draw the menu-bar icon, showing the name instead: {e}")
            item.button().setTitle_("Lemur")
        item.button().setToolTip_("Lemur")

        menu = NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        header = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Lemur is running", None, "")
        header.setEnabled_(False)
        menu.addItem_(header)
        menu.addItem_(NSMenuItem.separatorItem())
        for title, action in (("Open Lemur", "openLemur:"), ("Emergency Stop", "emergencyStop:")):
            entry = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
            entry.setTarget_(target)
            menu.addItem_(entry)
        menu.addItem_(NSMenuItem.separatorItem())
        quit_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Quit Lemur", "quitLemur:", "")
        quit_item.setTarget_(target)
        menu.addItem_(quit_item)
        item.setMenu_(menu)
        # Keep Python references, or the icon disappears when they're garbage-collected.
        STATE["status_item"], STATE["menu_target"] = item, target

        def report():  # a line in the log saying where macOS put the icon (helps when it seems missing)
            win = item.button().window()
            if icon_showing():
                log(f"Menu-bar icon is showing (x={win.frame().origin.x:.0f}).")
            else:
                log("Menu-bar icon is hidden by macOS (System Settings → Menu Bar). The red button will quit.")

        AppHelper.callLater(2, report)

    AppHelper.callAfter(create_status_item)  # runs on the main thread once the app is up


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
    # The window's "closing" event fires for ⌘Q AND for the red close button. With
    # menu-bar mode on, the red button only hides the window (see on_window_closing).
    # Quitting ends the app before webview.start() returns, so cleanup happens there too.
    STATE["window"], STATE["server"] = window, server
    window.events.closing += on_window_closing

    try:
        install_menu_bar()
    except Exception as e:  # never let the menu-bar icon stop Lemur from opening
        log(f"Couldn't add the menu-bar icon (ignored): {e}")
    brand_the_app()
    # private_mode=False + storage_path: remember things like the last open chat between launches.
    webview.start(private_mode=False, storage_path=str(DATA_DIR / "webview"))
    log("Bye.")


if __name__ == "__main__":
    main()
