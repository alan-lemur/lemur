#!/bin/bash
# =============================================================================
# WHAT THIS FILE DOES:
# Creates Lemur.app in your Applications folder, so Lemur opens like any other
# Mac app (from Launchpad, Spotlight, or the Dock) in its own window.
#
# Run it once from inside Lemur's folder:
#     ./desktop/make_app.sh
# Run it again only if you move Lemur's folder or change the icon.
#
# An ".app" on a Mac is really just a folder with a special layout:
#   Lemur.app/Contents/Info.plist        <- name, icon, and other details for macOS
#   Lemur.app/Contents/MacOS/Lemur       <- the program macOS runs when you open it
#   Lemur.app/Contents/Resources/Lemur.icns  <- the icon
# Our "program" is a tiny script that starts desktop/launcher.py with Lemur's Python.
# =============================================================================

set -e
cd "$(dirname "$0")/.."   # the ai-workspace folder
ROOT="$(pwd)"
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:$PATH"
say() { printf "\n\033[1;33m▸ %s\033[0m\n" "$1"; }   # prints an orange status line

# --- 1. Make sure everything Lemur needs is installed -------------------------
if ! command -v uv >/dev/null 2>&1; then
  say "Installing uv (a Python installer). One-time step…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
if [ ! -d backend/.venv ]; then
  say "Creating the Python environment (one-time)…"
  uv venv --python 3.12 backend/.venv
fi
say "Checking backend libraries…"
uv pip install --quiet --python backend/.venv -r backend/requirements.txt

if ! command -v npm >/dev/null 2>&1; then
  echo "Node.js isn't installed. Get the LTS version from https://nodejs.org, then run this again."
  exit 1
fi
if [ ! -d frontend/node_modules ]; then
  say "Installing website libraries (one-time)…"
  (cd frontend && npm install)
fi
say "Building the website…"
(cd frontend && npm run build >/dev/null)

# --- 2. The icon ------------------------------------------------------------------
say "Making the lemur icon…"
backend/.venv/bin/python desktop/make_icon.py

# --- 3. Build Lemur.app -------------------------------------------------------------
APP="$HOME/Applications/Lemur.app"
say "Creating $APP …"
mkdir -p "$HOME/Applications"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp desktop/icon/Lemur.icns "$APP/Contents/Resources/Lemur.icns"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>            <string>Lemur</string>
  <key>CFBundleDisplayName</key>     <string>Lemur</string>
  <key>CFBundleIdentifier</key>      <string>local.lemur.app</string>
  <key>CFBundleExecutable</key>      <string>Lemur</string>
  <key>CFBundleIconFile</key>        <string>Lemur</string>
  <key>CFBundlePackageType</key>     <string>APPL</string>
  <key>CFBundleShortVersionString</key> <string>0.4.1</string>
  <key>CFBundleVersion</key>         <string>0.4.1</string>
  <key>LSMinimumSystemVersion</key>  <string>13.0</string>
  <key>NSHighResolutionCapable</key> <true/>
</dict>
</plist>
PLIST

# The program inside the app: a tiny compiled launcher (desktop/lemur_launcher.c) that
# starts launcher.py. It must be a real program, not a script, or macOS 26 hides
# Lemur's menu-bar icon. Without a C compiler, fall back to a script (no menu-bar icon).
if command -v clang >/dev/null 2>&1 && clang -O2 \
     -DPYTHON="\"$ROOT/backend/.venv/bin/python\"" \
     -DLAUNCHER="\"$ROOT/desktop/launcher.py\"" \
     -o "$APP/Contents/MacOS/Lemur" desktop/lemur_launcher.c; then
  codesign --force -s - "$APP" >/dev/null 2>&1 || true  # a free local signature
else
  echo "   (No C compiler found, so Lemur's menu-bar icon may not show. Fix: xcode-select --install)"
  cat > "$APP/Contents/MacOS/Lemur" <<SCRIPT
#!/bin/bash
export PATH="\$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
exec "$ROOT/backend/.venv/bin/python" "$ROOT/desktop/launcher.py"
SCRIPT
  chmod +x "$APP/Contents/MacOS/Lemur"
fi

# Tell Finder and the Dock about the new app (and its icon) right away.
touch "$APP"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP" >/dev/null 2>&1 || true

say "Done! Lemur.app is in your Applications folder."
echo "   Open it from Launchpad or Spotlight (⌘ Space, type Lemur)."
echo "   To keep it in the Dock: while it's open, right-click its Dock icon → Options → Keep in Dock."
