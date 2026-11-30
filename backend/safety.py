"""
WHAT THIS FILE DOES:
Two "big red switches":

SAFE MODE (a setting you turn on/off in Settings or the sidebar):
  While it's ON, Lemur:
    - runs NO commands: the Code Builder terminal is off, and approving an AI
      command is refused (file edits still work, with your approval),
    - uses NO internet: cloud models (Claude) are off, and training can't
      download anything (it only uses base models already on your Mac),
    - runs NO plugins (Lemur has none today; any added later must obey this).
  Chat with local models still works. Turning Safe mode OFF needs your password,
  so someone (or something) can't quietly switch it off.

EMERGENCY STOP (button in the sidebar, or press ⌘ + . ):
  Immediately stops EVERYTHING that's running: every Code Builder command, every
  Assembly Line run, and training. The page also cancels any AI reply that's
  still being written.
"""

import activity
import chain
import database
from code_tools import sandbox
from training import jobs


class SafeModeError(Exception):
    pass


def safe_mode_on() -> bool:
    return database.get_setting("safe_mode") == "on"


def require_not_safe(what: str):
    """Raise SafeModeError if Safe mode is on. `what` finishes the sentence "Safe mode is on, so ..."."""
    if safe_mode_on():
        activity.log("safety", "Blocked by Safe mode", what, "blocked")
        raise SafeModeError(f"Safe mode is on, so {what}. Turn it off in Settings to allow this.")


def set_safe_mode(on: bool):
    database.set_setting("safe_mode", "on" if on else "off")
    detail = ""
    if on:
        s = emergency_stop(log=False)  # stop anything already running
        detail = f"also stopped {s['commands']} command(s), {s['runs']} Assembly Line run(s)" + (", and training" if s["training"] else "")
    activity.log("safety", "Safe mode turned " + ("ON" if on else "off"), detail)


def emergency_stop(log: bool = True) -> dict:
    stopped = {"commands": 0, "runs": 0, "training": False}
    for project_id in list(sandbox.RUNNING):
        if sandbox.stop_command(project_id):
            stopped["commands"] += 1
    for canvas_id, run in list(chain.RUNS.items()):
        if run.get("status") in ("running", "waiting"):
            chain.stop_run(canvas_id)
            stopped["runs"] += 1
    if jobs.JOB and jobs.JOB.get("status") == "running":
        jobs.cancel()
        stopped["training"] = True
    if log:
        activity.log(
            "safety", "Emergency Stop",
            f"stopped {stopped['commands']} command(s), {stopped['runs']} Assembly Line run(s)"
            + (", and training" if stopped["training"] else ""),
        )
    return stopped
