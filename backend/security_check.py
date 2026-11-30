"""
WHAT THIS FILE DOES:
The "Security check" button in Settings.

Lemur is built from many open-source libraries ("dependencies"). Sometimes a
security hole is found in one of them and fixed in a newer version. This check
asks two official databases whether any version Lemur uses has a KNOWN problem:

  - pip-audit  -> the Python libraries in backend/.venv (database: PyPI / OSV)
  - npm audit  -> the website libraries in frontend/node_modules (database: npm)

It sends only library NAMES and VERSION numbers, never your data. It needs the
internet, so it's unavailable in Safe mode. It changes nothing: it only reports,
and tells you the command to update anything that needs it.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

import activity
import database

BACKEND = Path(__file__).resolve().parent
FRONTEND = BACKEND.parent / "frontend"
NPM_PATHS = ["/opt/homebrew/bin/npm", "/usr/local/bin/npm"]


def _python_audit() -> dict:
    try:
        r = subprocess.run(
            [sys.executable, "-m", "pip_audit", "-f", "json", "--progress-spinner", "off"],
            capture_output=True, text=True, timeout=180,
        )
        data = json.loads(r.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as e:
        return {"ok": False, "error": f"pip-audit couldn't run: {e}", "issues": []}
    issues = []
    for dep in data.get("dependencies", []):
        for v in dep.get("vulns", []):
            issues.append({
                "package": dep["name"], "version": dep.get("version"), "id": v.get("id"),
                "fix": ", ".join(v.get("fix_versions") or []) or "no fix yet",
                "summary": (v.get("description") or "")[:240],
            })
    return {"ok": True, "checked": len(data.get("dependencies", [])), "issues": issues,
            "how_to_fix": "backend/.venv/bin/python -m pip install -U <package name>"}


def _npm_audit() -> dict:
    npm = next((p for p in NPM_PATHS if Path(p).exists()), "npm")
    try:
        r = subprocess.run([npm, "audit", "--json"], cwd=FRONTEND, capture_output=True, text=True, timeout=180)
        data = json.loads(r.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as e:
        return {"ok": False, "error": f"npm audit couldn't run: {e}", "issues": []}
    if "error" in data:
        return {"ok": False, "error": str(data["error"].get("summary") or data["error"])[:300], "issues": []}
    issues = []
    for name, v in (data.get("vulnerabilities") or {}).items():
        via = [x.get("title") for x in v.get("via", []) if isinstance(x, dict) and x.get("title")]
        issues.append({
            "package": name, "version": v.get("range"), "severity": v.get("severity"),
            "fix": "available (npm audit fix)" if v.get("fixAvailable") else "no fix yet",
            "summary": "; ".join(via)[:240] or "depends on an affected package",
        })
    total = (data.get("metadata") or {}).get("dependencies", {}).get("total")
    return {"ok": True, "checked": total, "issues": issues, "how_to_fix": "cd frontend && npm audit fix"}


def run() -> dict:
    result = {"ran_at": time.time(), "python": _python_audit(), "javascript": _npm_audit()}
    found = len(result["python"]["issues"]) + len(result["javascript"]["issues"])
    activity.log("security", "Security check", f"{found} known issue(s) found", "found issues" if found else "clean")
    database.set_setting("last_security_check", json.dumps(result))
    return result


def last() -> dict | None:
    raw = database.get_setting("last_security_check")
    return json.loads(raw) if raw else None
