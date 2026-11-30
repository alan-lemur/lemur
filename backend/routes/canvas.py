"""
WHAT THIS FILE DOES:
The Assembly Line API: saving/loading canvases and creating the boxes on them.

A "canvas" is one workflow: a set of boxes and their positions on the board.
Each box is either:
  - a Chat box -> it owns its own chat conversation (with its own Context panel files)
  - a Code box -> it points at a project folder and owns its own Code Builder AI chat

  GET    /api/canvases                    -> list your canvases
  POST   /api/canvases                    -> make a new canvas
  GET    /api/canvases/{id}               -> one canvas, with all its boxes
  PUT    /api/canvases/{id}               -> save the name and/or boxes
  DELETE /api/canvases/{id}               -> delete it (and the chats inside its boxes)
  POST   /api/canvases/boxes              -> set up a new box's chat (and project, for Code boxes)
  POST   /api/canvases/summaries          -> short "what's inside" text for each box
"""

import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import chain
import activity
import database
import file_store
from code_tools import sandbox
from code_tools.sandbox import SafetyError

router = APIRouter(prefix="/api/canvases", tags=["canvas"])


class NewCanvas(BaseModel):
    name: str = "Untitled workflow"

class SaveCanvas(BaseModel):
    name: str | None = None
    data: dict | None = None  # {"nodes": [...], "edges": [...], "viewport": {...}}

class NewBox(BaseModel):
    kind: str                       # "chat" or "code"
    name: str
    project_path: str | None = None  # Code boxes only: the folder to work in

class BoxRef(BaseModel):
    id: str
    kind: str
    conversation_id: str | None = None

class SummaryRequest(BaseModel):
    boxes: list[BoxRef]


@router.get("")
def list_all():
    return database.list_canvases()


@router.post("")
def create(body: NewCanvas):
    return database.create_canvas(body.name.strip() or "Untitled workflow")


@router.get("/{canvas_id}")
def get_one(canvas_id: str):
    c = database.get_canvas(canvas_id)
    if not c:
        raise HTTPException(404, "Canvas not found")
    return c


@router.put("/{canvas_id}")
def save(canvas_id: str, body: SaveCanvas):
    existing = database.get_canvas(canvas_id)
    if not existing:
        raise HTTPException(404, "Canvas not found")
    data = dict(body.data or {})
    # An automatic Assembly Line (auto_line.py) keeps its own run limits and job details
    # when you move its boxes around (the page only sends boxes and lines).
    for key in ("limits", "auto"):
        if key in (existing["data"] or {}) and key not in data:
            data[key] = existing["data"][key]
    database.update_canvas(canvas_id, name=body.name, data=data)
    return {"ok": True}


@router.delete("/{canvas_id}")
def delete(canvas_id: str):
    c = database.get_canvas(canvas_id)
    if not c:
        return {"ok": True}
    # Delete each box's chat too (project FOLDERS are never touched).
    for node in c["data"].get("nodes", []):
        conv_id = node.get("data", {}).get("conversation_id")
        if conv_id:
            database.delete_conversation(conv_id)
            file_store.delete_conversation_files(conv_id)
    database.delete_canvas(canvas_id)
    return {"ok": True}


@router.post("/boxes")
def new_box(body: NewBox):
    """Prepare everything a new box needs and return its data (the browser places it on the canvas)."""
    name = body.name.strip() or ("Chat" if body.kind == "chat" else "Code")
    if body.kind == "chat":
        conv = database.create_conversation(title=name, kind="canvas")  # 'canvas' = hidden from the Chat list
        return {"kind": "chat", "name": name, "conversation_id": conv["id"]}
    if body.kind == "code":
        if not body.project_path:
            raise HTTPException(400, "Pick a project folder for this Code box.")
        try:
            root = sandbox.check_project_folder(body.project_path)
        except SafetyError as e:
            raise HTTPException(400, str(e))
        project = database.open_project(str(root), root.name)
        conv_id = database.new_project_conversation(project["id"], project["name"], make_default=False)
        return {
            "kind": "code", "name": name, "conversation_id": conv_id,
            "project_id": project["id"], "project_name": project["name"], "project_path": project["path"],
        }
    raise HTTPException(400, "A box must be 'chat' or 'code'.")


# ---- Box summaries ------------------------------------------------------------

def _plain(text: str, limit: int = 140) -> str:
    """Turn a message into a short plain-text snippet (no code, tags, or Markdown symbols)."""
    text = re.sub(r"```.*?(```|$)", " [code] ", text, flags=re.DOTALL)
    text = re.sub(r"<write_file[^>]*>.*?(</write_file>|$)", " [file change] ", text, flags=re.DOTALL)
    text = re.sub(r"<run_command>.*?(</run_command>|$)", " [command] ", text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[#*_`>|-]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def summarize(box: BoxRef) -> dict:
    if not box.conversation_id or not database.get_conversation(box.conversation_id):
        return {"summary": "This box's chat is missing.", "stats": "", "empty": True}
    msgs = [m for m in database.list_messages(box.conversation_id) if m["role"] in ("user", "assistant")]
    if not msgs:
        return {"summary": "Empty. Open it to start.", "stats": "", "empty": True}

    last_ai = next((m["content"] for m in reversed(msgs) if m["role"] == "assistant"), None)
    last_you = next((m["content"] for m in reversed(msgs) if m["role"] == "user"), "")
    summary = _plain(last_ai) if last_ai else f"You asked: {_plain(last_you)}"
    turns = sum(1 for m in msgs if m["role"] == "user")
    parts = [f"{turns} message{'s' if turns != 1 else ''}"]

    if box.kind == "chat":
        files = database.list_files(box.conversation_id)
        if files:
            parts.append(f"{len(files)} file{'s' if len(files) != 1 else ''}")
    else:
        actions = database.list_actions(box.conversation_id)
        changed = {a["path"] for a in actions if a["type"] == "write_file" and a["status"] == "approved"}
        waiting = sum(1 for a in actions if a["status"] == "pending")
        if changed:
            parts.append(f"{len(changed)} file{'s' if len(changed) != 1 else ''} changed")
        if waiting:
            parts.append(f"{waiting} waiting for approval")
    return {"summary": summary, "stats": " · ".join(parts), "empty": False}


@router.post("/summaries")
def summaries(body: SummaryRequest):
    return {box.id: summarize(box) for box in body.boxes}


# ---- Running a canvas (Phase 5) -------------------------------------------------
#   POST /api/canvases/{id}/run       -> start running the boxes in order
#   GET  /api/canvases/{id}/run       -> how the current/last run is going (the browser checks often)
#   POST /api/canvases/{id}/run/stop  -> stop the run

@router.post("/{canvas_id}/run")
async def run(canvas_id: str):
    activity.log("canvas", "Assembly Line run started", f"canvas {(database.get_canvas(canvas_id) or {}).get('name', canvas_id)}")
    try:
        return chain.start_run(canvas_id)
    except (chain.LoopError, ValueError) as e:
        raise HTTPException(400, str(e))


class GateDecision(BaseModel):
    node_id: str
    approve: bool


@router.post("/{canvas_id}/run/gate")
def gate(canvas_id: str, body: GateDecision):
    """Continue (or stop at) a box that's paused for your approval."""
    try:
        chain.decide_gate(canvas_id, body.node_id, body.approve)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.get("/{canvas_id}/dry-run")
def dry_run(canvas_id: str):
    """What a run WOULD do, without running anything."""
    try:
        return chain.dry_run(canvas_id)
    except (chain.LoopError, ValueError) as e:
        raise HTTPException(400, str(e))


@router.get("/{canvas_id}/run")
def run_status(canvas_id: str):
    return chain.public(chain.RUNS.get(canvas_id))


@router.post("/{canvas_id}/run/stop")
def stop(canvas_id: str):
    chain.stop_run(canvas_id)
    activity.log("canvas", "Assembly Line run stopped", f"canvas {canvas_id}")
    return {"ok": True}
