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

Safety features (batch 5):
  - PAUSE FOR APPROVAL: tick "Pause before running" on a box, and the run stops in
    front of it, shows you exactly what it's about to send to the AI, and waits for
    Continue (or Stop).
  - LIMITS: a run stops after a maximum number of AI steps (one AI reply = one
    step) and a maximum running time. Time spent waiting for YOU doesn't count.
    Change both in Settings.
  - LOOP DETECTION: if a Code box's AI asks for the exact same change or command
    3 times in one run, or writes the exact same reply twice in a row, it's stuck
    in a loop, so the run stops.
  - DRY RUN: dry_run() shows the order, prompts, and pauses WITHOUT running anything.
  - Dangerous actions are never auto-approved here: Code boxes wait for your
    approval exactly like the Code Builder (and high-risk ones need the extra tick).

The run happens in the background on the server, so it keeps going while you
open boxes or switch sections. The browser checks on it a couple of times a second.
"""

import asyncio
import heapq
import json
import re
import time
from contextlib import aclosing  # makes sure a stream we stop early gets cleaned up

import activity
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


class GateDeclined(Exception):
    """You pressed Stop on a box that was paused for approval."""


DEFAULT_MAX_STEPS = 25
DEFAULT_MAX_MINUTES = 15
REPEAT_LIMIT = 3  # same AI request this many times in one run = a loop


def limits() -> dict:
    """The run limits from Settings (or the defaults)."""
    def num(key, default):
        try:
            return max(1, int(database.get_setting(key) or default))
        except ValueError:
            return default
    return {"max_steps": num("chain_max_steps", DEFAULT_MAX_STEPS), "max_minutes": num("chain_max_minutes", DEFAULT_MAX_MINUTES)}


def _count_step(run: dict):
    """Called for every AI reply. Stops the run when it goes over the step limit."""
    run["steps"] = run.get("steps", 0) + 1
    if run["steps"] > run["limits"]["max_steps"]:
        raise BoxError(
            f"Stopped: this run reached its limit of {run['limits']['max_steps']} AI step{'s' if run['limits']['max_steps'] != 1 else ''}. "
            "If that's expected, raise the limit in Settings → Assembly Line limits."
        )


def _active_seconds(run: dict) -> float:
    """How long the run has been WORKING: total time minus time spent waiting for you."""
    waited = run.get("_waited", 0.0)
    if run.get("_wait_started"):
        waited += time.time() - run["_wait_started"]
    return time.time() - run["started_at"] - waited


def _begin_wait(run: dict):
    run["_wait_started"] = time.time()


def _end_wait(run: dict):
    if run.get("_wait_started"):
        run["_waited"] = run.get("_waited", 0.0) + time.time() - run.pop("_wait_started")


async def _watchdog(run: dict):
    """Runs alongside a run and stops it if it works for longer than the time limit."""
    limit = run["limits"]["max_minutes"] * 60
    while run.get("task") and not run["task"].done():
        if _active_seconds(run) > limit:
            run["limit_hit"] = (
                f"Stopped: this run worked for more than {run['limits']['max_minutes']} minute{'s' if run['limits']['max_minutes'] != 1 else ''} "
                "(time waiting for you doesn't count). Raise the limit in Settings if that's expected."
            )
            run["task"].cancel()
            return
        await asyncio.sleep(1)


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
    _count_step(state["_run"])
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
                if event["type"] == "assistant_start":
                    _count_step(run)
                elif event["type"] == "delta":
                    _live(state, event["text"])
                elif event["type"] == "error":
                    raise BoxError(event["error"])
                elif event["type"] == "awaiting_approval":
                    needs_approval = True
                elif event["type"] == "assistant_done":
                    _check_for_loop(run, data, event)
        if not needs_approval:
            break

        # PAUSE until you've approved/rejected everything in this box.
        state["status"] = "waiting"
        run["status"] = "waiting"
        run["message"] = f'"{data.get("name")}" needs your approval. Open the box to review the changes.'
        _begin_wait(run)  # waiting for you doesn't count toward the time limit
        try:
            while any(a["status"] == "pending" for a in database.list_actions(conv_id)):
                await asyncio.sleep(0.7)
        finally:
            _end_wait(run)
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


def _check_for_loop(run: dict, data: dict, event: dict):
    """Stop if the AI keeps asking for the same thing (it's stuck)."""
    seen = run.setdefault("_seen", {})
    reply = (event.get("message") or {}).get("content", "").strip()
    last = run.setdefault("_last_reply", {})  # per box, so two boxes saying "Done." is fine
    box = data.get("conversation_id")
    if reply and reply == last.get(box):
        raise BoxError(f'Loop detected: the AI in "{data.get("name")}" wrote the exact same reply twice in a row, so the run was stopped.')
    last[box] = reply
    for a in event.get("actions", []):
        if a["type"] not in ("write_file", "run_command"):
            continue
        sig = (a["type"], a.get("path"), a.get("command"), hash(a.get("new_content") or ""))
        seen[sig] = seen.get(sig, 0) + 1
        if seen[sig] >= REPEAT_LIMIT:
            what = a.get("command") or a.get("path")
            raise BoxError(
                f'Loop detected: the AI in "{data.get("name")}" asked for the same {a["type"].replace("_", " ")} '
                f"({what}) {REPEAT_LIMIT} times, so the run was stopped."
            )


async def _gate(run: dict, state: dict, data: dict, prompt: str):
    """A box marked "Pause before running": wait for Continue or Stop."""
    event = asyncio.Event()
    run["_gate"] = {"node_id": state["_id"], "event": event, "approve": None}
    state["status"] = "gate"
    state["gate_prompt"] = prompt if len(prompt) < 6000 else prompt[:6000] + "\n[... cut off ...]"
    run["status"] = "waiting"
    run["message"] = f'"{data.get("name")}" is set to pause before running. Check what it will do, then Continue or Stop.'
    _begin_wait(run)
    try:
        await event.wait()
    finally:
        _end_wait(run)
    approved = run.pop("_gate")["approve"]
    state.pop("gate_prompt", None)
    run["status"] = "running"
    run["message"] = None
    activity.log("canvas", "Paused box " + ("continued" if approved else "declined"), data.get("name", ""))
    if not approved:
        raise GateDeclined(data.get("name", "box"))


def decide_gate(canvas_id: str, node_id: str, approve: bool):
    run = RUNS.get(canvas_id)
    gate = run and run.get("_gate")
    if not gate or gate["node_id"] != node_id:
        raise ValueError("That box isn't waiting for you.")
    gate["approve"] = approve
    gate["event"].set()


# ---------------------------------------------------------------------------
# Dry run: what WOULD happen (nothing is sent to the AI, nothing is changed)
# ---------------------------------------------------------------------------

def dry_run(canvas_id: str) -> dict:
    canvas = database.get_canvas(canvas_id)
    if not canvas:
        raise ValueError("Canvas not found.")
    nodes = canvas["data"].get("nodes", [])
    edges = canvas["data"].get("edges", [])
    if not nodes:
        raise ValueError("Add some boxes first.")
    by_id = {n["id"]: n for n in nodes}
    order = run_order(nodes, edges)
    import safety  # (here to avoid a circular import)

    steps, will_run = [], set()
    for node_id in order:
        data = by_id[node_id].get("data", {})
        incoming = [e for e in edges if e["target"] == node_id and e["source"] in will_run]
        inputs = [{
            "from": by_id[e["source"]]["data"].get("name", "box"),
            "message": f'[the output of "{by_id[e["source"]]["data"].get("name", "box")}" will go here]',
            "files": [],
            "send": (e.get("data") or {}).get("send", "both"),
        } for e in incoming]
        instruction = (data.get("instruction") or "").strip()
        skip = not instruction and not inputs
        notes = []
        if skip:
            notes.append("Will be SKIPPED: no instruction and nothing connected into it.")
        else:
            will_run.add(node_id)
            if data.get("pauseForApproval"):
                notes.append("Pauses first and waits for you to press Continue.")
            if data.get("kind") == "code":
                notes.append("Every file change and command will wait for your approval (high-risk ones need an extra tick).")
                if safety.safe_mode_on():
                    notes.append("Safe mode is on, so any command it asks for will be refused.")
        steps.append({
            "id": node_id, "name": data.get("name"), "kind": data.get("kind"),
            "project": data.get("project_name"), "skip": skip, "notes": notes,
            "inputs": [i["from"] for i in inputs],
            "prompt": "" if skip else build_prompt(instruction, inputs, data.get("kind")),
        })
    activity.log("canvas", "Dry run", canvas["name"])
    return {"steps": steps, "limits": limits()}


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
            state["_id"], state["_run"] = node_id, run  # (internal: lets helpers find the run)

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

            kind = data.get("kind")
            prompt = build_prompt(instruction, inputs, kind)
            if data.get("pauseForApproval"):
                await _gate(run, state, data, prompt)
            state["status"] = "running"
            state["started_at"] = time.time()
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
    except GateDeclined as e:
        run["nodes"][current]["status"] = "stopped"
        run["status"] = "stopped"
        run["message"] = f'You stopped the run at "{e}".'
    except BoxError as e:
        run["nodes"][current]["status"] = "error"
        run["nodes"][current]["error"] = str(e)
        run["status"] = "error"
        # Limits and loops explain themselves; other errors point at the box.
        run["message"] = str(e) if str(e).startswith(("Stopped:", "Loop detected")) else f'Stopped: "{by_id[current]["data"].get("name")}" failed.'
    except asyncio.CancelledError:
        if current and run["nodes"][current]["status"] in ("running", "waiting", "gate"):
            run["nodes"][current]["status"] = "stopped"
        run["status"] = "stopped"
        run["message"] = run.get("limit_hit") or "You stopped the run."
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
        run.pop("_gate", None)
        activity.log("canvas", "Assembly Line run ended", f"{run['status']}: {run.get('message') or ''} ({run.get('steps', 0)} AI steps)")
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
        # Automatic Assembly Lines (auto_line.py) carry their own limits, sized to the job.
        "limits": canvas["data"].get("limits") or limits(),
        "steps": 0,
    }
    RUNS[canvas_id] = run
    run["task"] = asyncio.create_task(run_canvas(canvas_id, run))
    asyncio.create_task(_watchdog(run))
    return public(run)


def stop_run(canvas_id: str):
    run = RUNS.get(canvas_id)
    if run and run.get("task"):
        run["task"].cancel()


def public(run: dict | None) -> dict | None:
    """The run's state without internal objects (which can't be sent as JSON).
    Keys starting with "_" are internal, both on the run and on each box's state."""
    if not run:
        return None
    out = {k: v for k, v in run.items() if k != "task" and not k.startswith("_")}
    out["nodes"] = {i: {k: v for k, v in st.items() if not k.startswith("_")} for i, st in run["nodes"].items()}
    out["gate_node"] = (run.get("_gate") or {}).get("node_id")
    return out
