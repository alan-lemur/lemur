"""
WHAT THIS FILE DOES:
The Code Builder API.

Projects
  POST   /api/code/pick-folder                 -> opens the macOS "Choose folder" window
  GET    /api/code/projects                    -> recent projects
  POST   /api/code/projects                    -> open (or add) a project folder
  DELETE /api/code/projects/{id}               -> forget a project (the folder is NOT deleted)

Files (these are YOUR actions in the editor, so they don't need approval)
  GET    /api/code/projects/{id}/tree          -> the file tree
  GET    /api/code/projects/{id}/file?path=..  -> one file's text
  PUT    /api/code/projects/{id}/file          -> save a file you edited

AI agent
  GET    /api/code/projects/{id}/session       -> the AI chat: messages + actions
  POST   /api/code/projects/{id}/new-chat      -> start a fresh AI chat
  POST   /api/code/projects/{id}/messages      -> send a message; the AI's work streams back
  POST   /api/code/actions/{action_id}/decide  -> Approve or Reject one pending action
  POST   /api/code/projects/{id}/continue      -> after deciding everything, let the AI continue

Terminal
  POST   /api/code/projects/{id}/terminal      -> run YOUR OWN command (still sandboxed)
  POST   /api/code/projects/{id}/stop          -> stop the running command
"""

import asyncio
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import chain
import activity
import database
import providers
import safety
from code_tools import agent
from code_tools import project as proj
from code_tools import sandbox, snapshots
from code_tools.risk import assess, assess_command
from code_tools.sandbox import SafetyError

router = APIRouter(prefix="/api/code", tags=["code"])


# ---- Shapes of the JSON the browser sends ---------------------------------
class OpenProject(BaseModel):
    path: str

class SaveFile(BaseModel):
    path: str
    content: str

class AgentMessage(BaseModel):
    content: str
    open_file: str | None = None        # the file showing in the editor, if any
    conversation_id: str | None = None  # which AI chat (default: the project's main chat)

class ContinueBody(BaseModel):
    open_file: str | None = None
    conversation_id: str | None = None

class Decision(BaseModel):
    approve: bool
    # High-risk actions (see code_tools/risk.py) also need this: it's set when you tick
    # "I understand" on the red card. Without it, the approval is refused.
    confirm_high_risk: bool = False

class TerminalCommand(BaseModel):
    command: str
    confirm_high_risk: bool = False  # your own commands get the same blocklist check


# ---- Helpers ----------------------------------------------------------------
def _ndjson(gen):
    return StreamingResponse(gen, media_type="application/x-ndjson")


def _event(**data):
    return json.dumps(data) + "\n"


def _chat_for(project: dict, conversation_id: str | None) -> str:
    """Pick which AI chat to use. Canvas Code boxes pass their own; otherwise use the project's main one.
    Refuses a chat that belongs to a different project."""
    if not conversation_id or conversation_id == project["conversation_id"]:
        return project["conversation_id"]
    conv = database.get_conversation(conversation_id)
    if not conv or conv.get("project_id") != project["id"]:
        raise HTTPException(400, "That AI chat doesn't belong to this project.")
    return conversation_id


def _project_and_root(project_id: str) -> tuple[dict, Path]:
    """Look up a project and re-check its folder is still valid and safe."""
    p = database.get_project(project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    try:
        root = sandbox.check_project_folder(p["path"])
    except SafetyError as e:
        raise HTTPException(400, str(e))
    return p, root


# ---- Projects ---------------------------------------------------------------
@router.post("/pick-folder")
async def pick_folder():
    """Show the standard macOS folder chooser. Returns {"path": ...} or {"path": null} if cancelled."""
    script = 'activate\nPOSIX path of (choose folder with prompt "Choose a project folder for the Code Builder")'
    proc = await asyncio.create_subprocess_exec(
        "osascript", "-e", script, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, _ = await proc.communicate()
    if proc.returncode != 0:  # you clicked Cancel
        return {"path": None}
    return {"path": out.decode().strip().rstrip("/") or None}


@router.get("/projects")
def list_projects():
    return database.list_projects()


@router.post("/projects")
def open_project(body: OpenProject):
    try:
        root = sandbox.check_project_folder(body.path)
    except SafetyError as e:
        raise HTTPException(400, str(e))
    return database.open_project(str(root), root.name)


@router.delete("/projects/{project_id}")
def forget_project(project_id: str):
    database.forget_project(project_id)
    return {"ok": True}


# ---- Files ------------------------------------------------------------------
@router.get("/projects/{project_id}/tree")
def tree(project_id: str):
    _, root = _project_and_root(project_id)
    return proj.file_tree(root)


@router.get("/projects/{project_id}/file")
def read_file(project_id: str, path: str):
    _, root = _project_and_root(project_id)
    try:
        return {"path": path, "content": proj.read_file(root, path)}
    except (SafetyError, ValueError) as e:
        raise HTTPException(400, str(e))


@router.put("/projects/{project_id}/file")
def save_file(project_id: str, body: SaveFile):
    _, root = _project_and_root(project_id)
    try:
        proj.write_file(root, body.path, body.content)
    except (SafetyError, OSError) as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


# ---- AI agent ---------------------------------------------------------------
@router.get("/projects/{project_id}/session")
def session(project_id: str, conversation_id: str | None = None):
    p, _ = _project_and_root(project_id)
    conv_id = _chat_for(p, conversation_id)
    return {
        "conversation_id": conv_id,
        "messages": database.list_messages(conv_id),
        "actions": [agent.with_extras(a) for a in database.list_actions(conv_id)],
        # True while an Assembly Line run is driving this chat (the run continues the AI, not the browser).
        "run_active": conv_id in chain.CONTROLLED,
    }


@router.post("/projects/{project_id}/new-chat")
def new_chat(project_id: str):
    p, _ = _project_and_root(project_id)
    database.new_project_conversation(p["id"], p["name"])
    return database.get_project(project_id)


@router.post("/projects/{project_id}/extra-chat")
def extra_chat(project_id: str):
    """A separate AI chat for this project that doesn't replace its main one (used by canvas Code boxes)."""
    p, _ = _project_and_root(project_id)
    return {"conversation_id": database.new_project_conversation(p["id"], p["name"], make_default=False)}


@router.post("/projects/{project_id}/messages")
async def send_message(project_id: str, body: AgentMessage):
    p, root = _project_and_root(project_id)
    conv_id = _chat_for(p, body.conversation_id)
    text = body.content.strip()
    if not text:
        raise HTTPException(400, "Message is empty")
    if conv_id in chain.CONTROLLED:
        raise HTTPException(409, "This box is being run by the Assembly Line right now. Wait for the run to finish (or stop it).")

    # If you send a new message while changes are still waiting, they're treated as rejected.
    for a in database.list_actions(conv_id):
        if a["status"] == "pending":
            database.update_action(a["id"], status="rejected", output="Skipped: the user sent a new message instead.")
    # Tell the AI how earlier actions turned out, then add your message.
    agent.save_results_message(conv_id)
    active, model = providers.get_active()
    database.add_message(conv_id, "user", text, provider=active.name, model=model)  # for the LOCAL/CLOUD badge

    return _ndjson(agent.run_turns(p, root, body.open_file, conv_id))


@router.post("/projects/{project_id}/continue")
async def continue_agent(project_id: str, body: ContinueBody):
    p, root = _project_and_root(project_id)
    conv_id = _chat_for(p, body.conversation_id)
    if conv_id in chain.CONTROLLED:
        # An Assembly Line run is driving this chat; IT will let the AI continue. Tell the browser.
        async def note():
            yield _event(type="run_controlled")
        return _ndjson(note())
    if any(a["status"] == "pending" for a in database.list_actions(conv_id)):
        raise HTTPException(400, "Some changes are still waiting for Approve/Reject.")
    tool_msg = agent.save_results_message(conv_id)

    async def stream():
        if tool_msg:
            yield _event(type="tool_message", message=tool_msg)
        async for line in agent.run_turns(p, root, body.open_file, conv_id):
            yield line

    return _ndjson(stream())


@router.post("/actions/{action_id}/decide")
async def decide(action_id: str, body: Decision):
    """Approve or reject one pending action. Approving a command runs it and streams its output."""
    a = database.get_action(action_id)
    if not a:
        raise HTTPException(404, "Action not found")
    if a["status"] != "pending":
        raise HTTPException(400, f"This action was already {a['status']}.")
    # Find which project this action belongs to (through its chat).
    conv = database.get_conversation(a["conversation_id"]) or {}
    project = database.get_project(conv.get("project_id")) if conv.get("project_id") else None
    if not project:  # chats made before Phase 4 don't record their project; look it up the old way
        project = next((p for p in database.list_projects() if p["conversation_id"] == a["conversation_id"]), None)
    if not project:
        raise HTTPException(400, "This action's project is no longer open.")
    _, root = _project_and_root(project["id"])

    # The blocklist: high-risk actions are never approved by a plain click (or "Approve all").
    risk = assess(a)
    what = a["command"] or a["path"]
    if body.approve and a["type"] == "run_command":
        try:
            safety.require_not_safe("commands are turned off")
        except safety.SafeModeError as e:
            raise HTTPException(403, str(e))
    if body.approve and risk["level"] == "high" and not body.confirm_high_risk:
        activity.log("safety", "Blocked unconfirmed high-risk approval", f"{project['name']}: {what}", "blocked")
        raise HTTPException(
            409, "This is a high-risk action (" + ", ".join(risk["reasons"]) + "). Tick \"I understand\" on its card to approve it."
        )

    # Safety net: snapshot the whole project right before an approved AI change,
    # so "Undo last AI change" can put it back (code_tools/snapshots.py).
    snapshot_note = None
    if body.approve:
        label = f'AI edit of {a["path"]}' if a["type"] == "write_file" else f'AI command: {a["command"]}'
        try:
            snapshots.take(project["id"], root, label[:200])
        except Exception as e:  # e.g. git missing: still let you decide, but say so
            snapshot_note = f"Couldn't take an undo snapshot ({e}). This change can't be undone with the Undo button."

    activity.log("code", "Approved" if body.approve else "Rejected", f"{project['name']}: {a['type']} {what}",
                 f"{risk['level']} risk" + (", confirmed" if body.confirm_high_risk else ""))

    async def stream():
        if snapshot_note:
            yield _event(type="output", text=f"\n[{snapshot_note}]\n")
        if not body.approve:
            database.update_action(a["id"], status="rejected")
        elif a["type"] == "write_file":
            try:
                # Safety check: don't overwrite changes made since the AI looked at the file.
                current = proj.read_file_or_none(root, a["path"])
                if current != a["old_content"]:
                    raise ValueError("The file changed after the AI proposed this edit, so it was NOT applied. Ask the AI to try again.")
                proj.write_file(root, a["path"], a["new_content"])
                database.update_action(a["id"], status="approved")
            except (SafetyError, ValueError, OSError) as e:
                database.update_action(a["id"], status="error", output=str(e))
        elif a["type"] == "run_command":
            yield _event(type="command_start", command=a["command"], source="ai")
            output, result = "", {"exit_code": -1}
            try:
                async for piece in sandbox.run_command(project["id"], root, a["command"]):
                    if isinstance(piece, dict):
                        result = piece
                    else:
                        output += piece
                        yield _event(type="output", text=piece)
            except Exception as e:  # e.g. the command couldn't start
                output += f"\n[Could not run the command: {e}]"
                yield _event(type="output", text=f"\n[Could not run the command: {e}]")
            database.update_action(
                a["id"], status="approved", output=output, exit_code=result["exit_code"],
            )
            activity.log("code", "AI command finished", f"{project['name']}: {a['command']}", f"exit {result['exit_code']}")
            yield _event(type="command_end", exit_code=result["exit_code"])
        yield _event(type="action", action=agent.with_extras(database.get_action(a["id"])))

    return _ndjson(stream())


# ---- Undo last AI change -------------------------------------------------------
@router.get("/projects/{project_id}/undo")
def undo_info(project_id: str):
    """What the Undo button would undo (or null if nothing)."""
    _project_and_root(project_id)
    return {"next": snapshots.last_undoable(project_id)}


@router.post("/projects/{project_id}/undo")
def undo(project_id: str):
    p, root = _project_and_root(project_id)
    if sandbox.RUNNING.get(p["id"]):
        raise HTTPException(400, "A command is still running. Stop it first, then undo.")
    try:
        result = snapshots.undo_last(p["id"], root)
    except snapshots.SnapshotError as e:
        raise HTTPException(400, str(e))
    activity.log("code", "Undo last AI change", f"{p['name']}: {result['label']} (restored {len(result['restored'])}, trashed {len(result['trashed'])})")
    return {**result, "next": snapshots.last_undoable(p["id"])}


# ---- Terminal (your own commands) -------------------------------------------
@router.post("/projects/{project_id}/terminal")
async def terminal(project_id: str, body: TerminalCommand):
    p, root = _project_and_root(project_id)
    try:
        safety.require_not_safe("the terminal is turned off")
    except safety.SafeModeError as e:
        raise HTTPException(403, str(e))
    risk = assess_command(body.command)
    activity.log("code", "Your terminal command", f"{p['name']}: {body.command}", f"{risk['level']} risk" + (", confirmed" if body.confirm_high_risk else ""))
    if risk["level"] == "high" and not body.confirm_high_risk:
        # 409 = "conflict": the page asks you to confirm, then sends it again.
        raise HTTPException(409, {"needs_confirmation": True, "reasons": risk["reasons"], "summary": risk["summary"]})

    async def stream():
        yield _event(type="command_start", command=body.command, source="you")
        code = -1
        async for piece in sandbox.run_command(p["id"], root, body.command):
            if isinstance(piece, dict):
                code = piece["exit_code"]
            else:
                yield _event(type="output", text=piece)
        yield _event(type="command_end", exit_code=code)

    return _ndjson(stream())


@router.post("/projects/{project_id}/stop")
def stop(project_id: str):
    return {"stopped": sandbox.stop_command(project_id)}
