"""
WHAT THIS FILE DOES:
The Train API (Phase 6).

Examples (your prompt/response pairs)
  GET    /api/train/examples           -> list them
  POST   /api/train/examples           -> add one
  PUT    /api/train/examples/{id}      -> edit one
  DELETE /api/train/examples/{id}      -> delete one
  POST   /api/train/examples/import    -> add many from a .jsonl file
  GET    /api/train/examples/export    -> download them all as a .jsonl file

Training and versions
  GET    /api/train/status             -> what this computer can do + the current job
  POST   /api/train/start              -> start training a new version
  POST   /api/train/cancel             -> stop training
  GET    /api/train/versions           -> v1, v2, ...
  POST   /api/train/versions/{id}/use  -> make a version the active model
  DELETE /api/train/versions/{id}      -> delete a version (also from Ollama)

JSONL = "JSON Lines": a text file with one JSON object per line, like
  {"prompt": "What is a variable?", "response": "A named box that holds a value."}
"""

import asyncio
import json
import shutil

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

import activity
import database
import providers
from training import jobs

router = APIRouter(prefix="/api/train", tags=["train"])


class Example(BaseModel):
    prompt: str
    response: str
    source: str = "manual"  # "chat" = saved from a chat reply, which you should review first


class ExampleFlags(BaseModel):
    approved: bool | None = None
    role: str | None = None  # "train" or "test"

class StartTraining(BaseModel):
    base_model: str = "qwen2.5-coder-3b"
    preset: str = "quick"


# ---- Examples -------------------------------------------------------------------

@router.get("/examples")
def list_examples():
    return database.list_examples()


@router.post("/examples")
def add_example(body: Example):
    if not body.prompt.strip() or not body.response.strip():
        raise HTTPException(400, "Both the prompt and the response need some text.")
    # Typed by you on the Train page = already reviewed. Saved from a chat = needs a look.
    return database.add_example(body.prompt.strip(), body.response.strip(), approved=body.source != "chat")


@router.patch("/examples/{example_id}")
def flag_example(example_id: str, body: ExampleFlags):
    """Approve / un-approve an example, or move it between the training and test sets."""
    database.set_example_flags(example_id, approved=body.approved, role=body.role)
    return {"ok": True}


@router.post("/examples/approve-all")
def approve_all():
    n = database.approve_all_examples()
    activity.log("training", "Approved training examples", f"{n} example(s)")
    return {"approved": n}


@router.post("/versions/{version_id}/evaluate")
async def evaluate(version_id: str):
    """Run the test set against an existing version again (in the background)."""
    v = database.get_version(version_id)
    if not v or v["status"] != "ready":
        raise HTTPException(400, "Only finished versions can be tested.")
    if jobs.JOB and jobs.JOB.get("status") == "running":
        raise HTTPException(400, "Wait for training to finish first.")
    asyncio.create_task(jobs.evaluate_version(v))
    return {"ok": True}


@router.put("/examples/{example_id}")
def edit_example(example_id: str, body: Example):
    if not body.prompt.strip() or not body.response.strip():
        raise HTTPException(400, "Both the prompt and the response need some text.")
    database.update_example(example_id, body.prompt.strip(), body.response.strip())
    return {"ok": True}


@router.delete("/examples/{example_id}")
def delete_example(example_id: str):
    database.delete_example(example_id)
    return {"ok": True}


def _pair_from(obj: dict) -> tuple[str, str] | None:
    """Accept the common JSONL shapes people use for training data."""
    if isinstance(obj.get("messages"), list):
        user = next((m.get("content") for m in obj["messages"] if m.get("role") == "user"), None)
        bot = next((m.get("content") for m in obj["messages"] if m.get("role") == "assistant"), None)
        return (user, bot) if user and bot else None
    prompt = next((obj[k] for k in ("prompt", "instruction", "question", "input") if obj.get(k)), None)
    answer = next((obj[k] for k in ("response", "completion", "output", "answer") if obj.get(k)), None)
    if prompt and obj.get("instruction") and obj.get("input"):  # Alpaca style: instruction + input
        prompt = f'{obj["instruction"]}\n\n{obj["input"]}'
    return (str(prompt), str(answer)) if prompt and answer else None


@router.post("/examples/import")
async def import_examples(file: UploadFile = File(...)):
    text = (await file.read()).decode("utf-8", errors="replace")
    added, skipped = 0, []
    for n, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            pair = _pair_from(json.loads(line))
        except (json.JSONDecodeError, AttributeError):
            pair = None
        if pair:
            database.add_example(pair[0].strip(), pair[1].strip())
            added += 1
        else:
            skipped.append(n)
    return {"added": added, "skipped_lines": skipped[:20], "skipped": len(skipped)}


@router.get("/examples/export")
def export_examples():
    lines = [json.dumps({"prompt": e["prompt"], "response": e["response"]}) for e in reversed(database.list_examples())]
    return Response("\n".join(lines) + "\n", media_type="application/jsonl",
                    headers={"Content-Disposition": 'attachment; filename="training-examples.jsonl"'})


# ---- Training & versions ------------------------------------------------------------

@router.get("/status")
def status():
    return jobs.status()


@router.post("/start")
async def start(body: StartTraining):
    # "async" matters here: it runs this on the server's main loop, which is the
    # only place a background job (the training) can be started from.
    activity.log("training", "Training started", f"{body.base_model}, {body.preset}")
    try:
        return jobs.start(body.base_model, body.preset)
    except jobs.JobError as e:
        raise HTTPException(400, str(e))


@router.post("/cancel")
def cancel():
    jobs.cancel()
    activity.log("training", "Training cancelled")
    return {"ok": True}


@router.get("/versions")
def versions():
    active = database.get_setting("active_model")
    return [dict(v, active=(v["name"] == active)) for v in database.list_versions()]


@router.post("/versions/{version_id}/use")
def use(version_id: str):
    v = database.get_version(version_id)
    if not v or v["status"] != "ready":
        raise HTTPException(400, "That version isn't ready to use.")
    database.set_setting("active_provider", "ollama")
    database.set_setting("active_model", v["name"])
    return {"ok": True}


@router.delete("/versions/{version_id}")
async def delete_version(version_id: str):
    v = database.get_version(version_id)
    if not v:
        return {"ok": True}
    if jobs.JOB and jobs.JOB["status"] == "running" and jobs.JOB["version_id"] == version_id:
        raise HTTPException(400, "Cancel the training first.")
    note = await jobs.remove_from_ollama(v["name"]) if v["status"] == "ready" else ""
    shutil.rmtree(jobs.TRAIN_DIR / f"v{v['number']}", ignore_errors=True)
    database.delete_version(version_id)
    # If you were using it, switch back to the default model.
    if database.get_setting("active_model") == v["name"]:
        database.set_setting("active_provider", providers.DEFAULT_PROVIDER)
        database.set_setting("active_model", providers.DEFAULT_MODEL)
    return {"ok": True, "note": note}
