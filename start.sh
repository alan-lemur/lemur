#!/bin/bash
# =============================================================================
# WHAT THIS FILE DOES:
# Starts Lemur in DEVELOPER MODE: in your web browser, with instant reloading
# while you edit the code. (For everyday use, open the Lemur app instead;
# make it once with ./desktop/make_app.sh.)
#
# From the ai-workspace folder, run:
#     ./start.sh
#
# It will:
#   1. Set up Python and install backend libraries (first run only)
#   2. Install frontend libraries (first run only)
#   3. Make sure Ollama is running
#   4. Start the backend (Python, port 8000) and frontend (website, port 5173)
#   5. Open Lemur in your browser
# Press Ctrl+C in this Terminal window to stop everything.
# =============================================================================

set -e  # stop immediately if any step fails

# Always work from the folder this script lives in, wherever you run it from.
cd "$(dirname "$0")"
ROOT="$(pwd)"

# uv installs itself into ~/.local/bin. Make sure that folder is searchable.
export PATH="$HOME/.local/bin:$PATH"

say() { printf "\n\033[1;33m▸ %s\033[0m\n" "$1"; }   # prints an orange status line

# --- 1. Backend (Python) ------------------------------------------------------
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

# --- 2. Frontend (website) ---------------------------------------------------
if [ ! -d frontend/node_modules ]; then
  say "Installing frontend libraries (one-time, about a minute)…"
  (cd frontend && npm install)
fi

# --- 3. Ollama ---------------------------------------------------------------
if curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
  say "Ollama is running."
elif [ -d "/Applications/Ollama.app" ]; then
  say "Starting Ollama…"
  open -a Ollama
  sleep 3
else
  say "Ollama isn't installed yet. The app will open, but local models won't work."
  echo "   Download it from https://ollama.com/download, then run ./start.sh again."
fi

# --- 4. Start both servers ---------------------------------------------------
# Each server starts helper processes of its own (its "children"). This stops a
# process AND all of its children, so nothing is left running in the background.
kill_tree() {
  local child
  for child in $(pgrep -P "$1" 2>/dev/null); do kill_tree "$child"; done
  kill "$1" 2>/dev/null || true
}

# When you press Ctrl+C, stop both servers instead of leaving them running.
cleanup() {
  trap - INT TERM   # don't run cleanup twice
  say "Shutting down…"
  kill_tree "$BACKEND_PID"
  kill_tree "$FRONTEND_PID"
  exit 0
}
trap cleanup INT TERM

# Stop early with a clear message if something else is already using our ports
# (usually: the app is already running in another Terminal window).
for port in 8000 5173; do
  if lsof -iTCP:$port -sTCP:LISTEN >/dev/null 2>&1; then
    say "Port $port is already in use. Is the app already running in another Terminal window?"
    echo "   Close that window (or press Ctrl+C in it), then run ./start.sh again."
    exit 1
  fi
done

say "Starting backend on http://localhost:8000 …"
(cd backend && exec .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000 --reload) &
BACKEND_PID=$!

say "Starting frontend on http://localhost:5173 …"
(cd frontend && exec npm run dev -- --host 127.0.0.1) &
FRONTEND_PID=$!

# Wait until the backend answers before opening the browser.
for i in $(seq 1 30); do
  curl -s http://127.0.0.1:8000/api/health >/dev/null 2>&1 && break
  sleep 1
done
sleep 1

# --- 5. Open the app ---------------------------------------------------------
say "Opening Lemur (developer mode) at http://localhost:5173. Press Ctrl+C here to stop."
open "http://localhost:5173"

# Keep this script running until you press Ctrl+C.
wait
