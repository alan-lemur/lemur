"""
WHAT THIS FILE DOES:
Forgot Lemur's password? Run this from Lemur's folder (while Lemur is closed):

    backend/.venv/bin/python backend/reset_password.py

It removes the saved password (and turns network access off). Next time you open
Lemur it asks you to create a new one. Your chats and other data are untouched.

This is safe because only someone already using your Mac account can run it,
and that person could read Lemur's files anyway.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import database  # noqa: E402

database.init_db()
with database.get_connection() as conn:
    conn.execute("DELETE FROM settings WHERE key IN ('login_password_hash', 'network_access')")
print("Lemur's password was removed. Open Lemur to create a new one.")
