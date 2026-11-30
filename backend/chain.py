"""
WHAT THIS FILE DOES:
Runs an Assembly Line canvas: the "automation" part.

When you press Run:
  1. We work out the ORDER. A box runs only after every box that feeds into it.
     (This is called a "topological sort". Ties go left-to-right on the canvas.)
     If the lines form a loop (A -> B -> A), there's no valid order, so we stop with an error.
  2. For each box in order we build its STARTING PROMPT:
         its instruction
       + the final message from each box connected into it
       + the files from those boxes (as Context-panel files for Chat boxes,
         or pasted into the prompt for Code boxes)
     Boxes with no instruction and no input are skipped.
  3. We run the box:
       - Chat box: one normal chat turn (exactly like typing it yourself).
       - Code box: the Code Builder AI. Whenever it wants to write a file or run a
         command, the run PAUSES until you approve or reject in that box. Your
         safety rules still apply during automation.
  4. The box's OUTPUT (its final message + the files it made) is passed along the lines.
  5. If a box fails, the run stops and the error is shown on that box.

The run happens in the background on the server, so it keeps going while you
open boxes or switch sections. The browser checks on it a couple of times a second.
"""

import asyncio
import heapq
import json
import re
import time
from contextlib import aclosing  # makes sure a stream we stop early gets cleaned up

import database
import untrusted
import file_store
from code_tools import agent
from code_tools import project as proj
from code_tools import sandbox

# Runs by canvas id (only one run per canvas at a time). Kept in memory: a run
# doesn't survive restarting the app, but everything it produced is saved.
RUNS: dict[str, dict] = {}

# Chats that a run is currently driving. While a chat is in here, typing in that box
# is paused, so you and the run don't talk over each other.
CONTROLLED: set[str] = set()

LIVE_PREVIEW_CHARS = 500


class BoxError(Exception):
    """A box failed. The message is shown on the box."""


class LoopError(Exception):
    """The lines form a loop, so there's no order to run the boxes in."""


# ---------------------------------------------------------------------------
# Working out the order
# ---------------------------------------------------------------------------

def run_order(nodes: list[dict], edges: list[dict]) -> list[str]:
    """Return node ids so each box comes after all the boxes feeding into it."""
    ids = {n["id"] for n in nodes}
    pos = {n["id"]: (n["position"]["x"], n["position"]["y"]) for n in nodes}
    edges = [e for e in edges if e["source"] in ids and e["target"] in ids]

    waiting_on = {i: 0 for i in ids}  # how many inputs each box still waits for
    for e in edges:
        waiting_on[e["target"]] += 1

    # Boxes with nothing left to wait for are "ready". The heap picks the left-most first.
    ready = [(pos[i], i) for i, count in waiting_on.items() if count == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        _, node_id = heapq.heappop(ready)
        order.append(node_id)
        for e in edges:
            if e["source"] == node_id:
                waiting_on[e["target"]] -= 1
                if waiting_on[e["target"]] == 0:
                    heapq.heappush(ready, (pos[e["target"]], e["target"]))

    if len(order) != len(ids):
        raise LoopError("Your connections form a loop (a box eventually feeds back into itself), so there's no order to run them in. Remove one of the lines in the loop.")
    return order


# ---------------------------------------------------------------------------
# Building a box's starting prompt
# ---------------------------------------------------------------------------

def build_prompt(instruction: str, inputs: list[dict], kind: str) -> str:
    """inputs: [{"from": box name, "message": str, "files": [{"name","content"}], "send": "both"|"message"|"files"}]"""
    parts = [instruction.strip() or "Continue the work using the input below."]
    for inp in inputs:
        send_msg = inp["send"] in ("both", "message")
        send_files = inp["send"] in ("both", "files")
        if send_msg and inp["message"]:
            # Another AI's answer counts as outside content too (it may have read a bad file).
            parts.append(f'--- Result from the box "{inp["from"]}" ---\n' + untrusted.wrap(f'box {inp["from"]}', inp["message"].strip()))
        if send_files and inp["files"]:
            names = ", ".join(f["name"] for f in inp["files"])
            if kind == "chat":
                parts.append(f'(The files from "{inp["from"]}" were added to your Context panel: {names})')
            else:
                blocks = "\n".join(
                    untrusted.wrap(f'file {f["name"]}', f'<file path="{f["name"]}">\n{f["content"]}\n</file>') for f in inp["files"]
                )
                parts.append(
                    f'--- Files from the box "{inp["from"]}" ---\n'
                    "These files are NOT in the project yet. Use write_file if they should be saved.\n" + blocks
                )
    return "\n\n".join(parts)


def _strip_tags(text: str) -> str:
    """The Code AI's message without its action tags, for passing along as plain output."""
    text = re.sub(r"<write_file[^>]*>.*?</write_file>", "", text, flags=re.DOTALL)
    text = re.sub(r"<run_command>.*?</run_command>", "", text, flags=re.DOTALL)
    text = re.sub(r"<(read_file|list_files)[^>]*/?>(.*?</\1>)?", "", text, flags=re.DOTALL)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# ---------------------------------------------------------------------------
# Running one box
# ---------------------------------------------------------------------------

def _live(state: dict, text: str):
    state["live"] = (state.get("live", "") + text)[-LIVE_PREVIEW_CHARS:]


async def run_chat_box(data: dict, prompt: str, input_files: list[dict], state: dict) -> dict:
    from routes.chat import chat_turn  # imported here to avoid a circular import

    conv_id = data.get("conversation_id")
    if not conv_id or not database.get_conversation(conv_id):
        raise BoxError("This box's chat is missing. Delete the box and make a new one.")

    # Files coming in along the lines go into this chat's Context panel.
    for f in input_files:
        existing = database.find_file_by_name(conv_id, f["name"])
        if existing:
            file_store.save_bytes(conv_id, existing["id"], f["content"].encode())
            database.update_file(existing["id"], size=len(f["content"].encode()), in_context=True)
        else:
            file_store.add_file(conv_id, f["name"], f["content"].encode(), "input")

    done = None
    async with aclosing(chat_turn(conv_id, prompt)) as events:
        async for event in events:
            if event["type"] == "delta":
                _live(state, event["text"])
            elif event["type"] == "error":
                raise BoxError(event["error"])
            elif event["type"] == "done":
                done = event
    if not done:
        raise BoxError("The AI didn't reply.")

    files = []
    for f in done["files"]:
        text = file_store.read_text(f)
        if text is not None:
            files.append({"name": f["name"], "content": text})
    return {"message": done["message"]["content"], "files": files}


async def run_code_box(data: dict, prompt: str, state: dict, run: dict) -> dict:
    project = database.get_project(data.get("project_id") or "")
    if not project:
        raise BoxError("This box's project is missing. Delete the box and make a new one.")
    try:
        root = sandbox.check_project_folder(project["path"])
    except sandbox.SafetyError as e:
        raise BoxError(str(e))
    conv_id = data.get("conversation_id")
    if not conv_id or not database.get_conversation(conv_id):
        raise BoxError("This box's AI chat is missing. Delete the box and make a new one.")

    started = time.time()
    # Same steps as typing a message in the Code Builder.
    for a in database.list_actions(conv_id):
        if a["status"] == "pending":
            database.update_action(a["id"], status="rejected", output="Skipped: an Assembly Line run started.")
    agent.save_results_message(conv_id)
    database.add_message(conv_id, "user", prompt)

    while True:
        # Let the AI work until it finishes or needs approval.
        needs_approval = False
        async with aclosing(agent.run_turns(project, root, None, conv_id)) as lines:
            async for line in lines:
                event = json.loads(line)
                if event["type"] == "delta":
                    _live(state, event["text"])
                elif event["type"] == "error":
                    raise BoxError(event["error"])
                elif event["type"] == "awaiting_approval":
                    needs_approval = True
        if not needs_approval:
            break

        # PAUSE until you've approved/rejected everything in this box.
        state["status"] = "waiting"
        run["status"] = "waiting"
        run["message"] = f'"{data.get("name")}" needs your approval. Open the box to review the changes.'
        while any(a["status"] == "pending" for a in database.list_actions(conv_id)):
            await asyncio.sleep(0.7)
        state["status"] = "running"
        run["status"] = "running"
        run["message"] = None
        agent.save_results_message(conv_id)  # tell the AI what you decided, then loop to let it continue

    # Output: the AI's last message (without tags) + every file it changed during this run.
    last = next((m for m in reversed(database.list_messages(conv_id)) if m["role"] == "assistant"), None)
    changed = []
    for a in database.list_actions(conv_id):
        if a["type"] == "write_file" and a["status"] == "approved" and a["created_at"] >= started and a["path"] not in changed:
            changed.append(a["path"])
    files = []
    for path in changed:
        try:
            files.append({"name": path, "content": proj.read_file(root, path)})
        except (ValueError, sandbox.SafetyError):
            pass
    return {"message": _strip_tags(last["content"]) if last else "", "files": files}


# ---------------------------------------------------------------------------
# Running the whole canvas
# ---------------------------------------------------------------------------

async def run_canvas(canvas_id: str, run: dict):
    canvas = database.get_canvas(canvas_id)
    nodes = canvas["data"].get("nodes", [])
    edges = canvas["data"].get("edges", [])
    by_id = {n["id"]: n for n in nodes}
    outputs: dict[str, dict] = {}
    current = None

    try:
        for node_id in run["order"]:
            current = node_id
            node = by_id[node_id]
            data = node.get("data", {})
            state = run["nodes"][node_id]

            # Gather what flows in along the lines (from boxes that produced something).
            inputs = []
            for e in edges:
                if e["target"] == node_id and e["source"] in outputs:
                    src = by_id[e["source"]]["data"]
                    inputs.append({
                        "from": src.get("name", "box"),
                        "message": outputs[e["source"]]["message"],
                        "files": outputs[e["source"]]["files"],
                        "send": (e.get("data") or {}).get("send", "both"),
                    })
            instruction = (data.get("instruction") or "").strip()
            if not instruction and not inputs:
                state["status"] = "skipped"
                state["error"] = "Skipped: no instruction and nothing connected into it."
                continue

            state["status"] = "running"
            state["started_at"] = time.time()
            kind = data.get("kind")
            prompt = build_prompt(instruction, inputs, kind)
            conv_id = data.get("conversation_id")
            if conv_id:
                CONTROLLED.add(conv_id)
            try:
                if kind == "chat":
                    files_in = [f for i in inputs if i["send"] in ("both", "files") for f in i["files"]]
                    out = await run_chat_box(data, prompt, files_in, state)
                else:
                    out = await run_code_box(data, prompt, state, run)
            finally:
                CONTROLLED.discard(conv_id)

            outputs[node_id] = out
            state["status"] = "done"
            state["live"] = ""  # the full output replaces the live preview
            state["output"] = out["message"]
            state["files"] = [f["name"] for f in out["files"]]

        run["status"] = "done"
        run["message"] = "Run finished."
    except BoxError as e:
        run["nodes"][current]["status"] = "error"
        run["nodes"][current]["error"] = str(e)
        run["status"] = "error"
        run["message"] = f'Stopped: "{by_id[current]["data"].get("name")}" failed.'
    except asyncio.CancelledError:
        if current and run["nodes"][current]["status"] in ("running", "waiting"):
            run["nodes"][current]["status"] = "stopped"
        run["status"] = "stopped"
        run["message"] = "You stopped the run."
    except Exception as e:  # a bug: report it on the box instead of failing silently
        if current:
            run["nodes"][current]["status"] = "error"
            run["nodes"][current]["error"] = f"Unexpected error: {e}"
        run["status"] = "error"
        run["message"] = "The run hit an unexpected error."
    finally:
        # Boxes that never got their turn (because the run stopped early) are marked "not run".
        for state in run["nodes"].values():
            if state["status"] == "queued":
                state["status"] = "not_run"
        run["finished_at"] = time.time()
        run.pop("task", None)


def start_run(canvas_id: str) -> dict:
    """Begin running a canvas in the background. Raises LoopError / ValueError on problems."""
    existing = RUNS.get(canvas_id)
    if existing and existing["status"] in ("running", "waiting"):
        raise ValueError("This canvas is already running.")
    canvas = database.get_canvas(canvas_id)
    if not canvas:
        raise ValueError("Canvas not found.")
    nodes = canvas["data"].get("nodes", [])
    if not nodes:
        raise ValueError("Add some boxes first.")
    order = run_order(nodes, canvas["data"].get("edges", []))

    run = {
        "id": database.new_id(),
        "canvas_id": canvas_id,
        "status": "running",
        "message": None,
        "order": order,
        "started_at": time.time(),
        "nodes": {i: {"status": "queued", "output": None, "files": [], "error": None, "live": ""} for i in order},
    }
    RUNS[canvas_id] = run
    run["task"] = asyncio.create_task(run_canvas(canvas_id, run))
    return public(run)


def stop_run(canvas_id: str):
    run = RUNS.get(canvas_id)
    if run and run.get("task"):
        run["task"].cancel()


def public(run: dict | None) -> dict | None:
    """The run's state without the internal task object (which can't be sent as JSON)."""
    if not run:
        return None
    return {k: v for k, v in run.items() if k != "task"}
