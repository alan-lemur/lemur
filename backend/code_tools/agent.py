"""
WHAT THIS FILE DOES:
The Code Builder's AI "agent". An agent is an AI that works in a loop:

    1. It reads your request and replies, asking for ACTIONS using tags like
       <read_file path="app.py"/>  or  <run_command>python app.py</run_command>
    2. We find those tags in its reply.
         - Reading/listing files is harmless, so it happens automatically.
         - Writing files and running commands become PENDING: you see a diff or
           the command, and nothing happens until you click Approve.
    3. Once every pending action is decided, the results go back to the AI
       ("you read X, the user approved Y, the command printed Z") and it continues.
    4. It stops when it replies with no action tags (it's done).

We use simple text tags instead of a model's built-in "tool calling" so this works
the same with any model: small local ones and Claude alike.
"""

import json
import re
from pathlib import Path

import activity
import database
import untrusted
import providers

from . import checks
from . import project as proj
from .risk import assess
from .sandbox import SafetyError

MAX_AUTO_STEPS = 6  # max times in a row the AI can read files and keep going on its own

# ---------------------------------------------------------------------------
# The instructions the AI gets
# ---------------------------------------------------------------------------

SYSTEM_TEMPLATE = """You are a coding assistant working inside the user's project folder "{name}".
The user is a beginner, so keep explanations short and clear.

You cannot touch files directly. Instead, write ACTION TAGS in your reply:

<list_files path="some/folder"/>
<read_file path="path/to/file.py"/>
<write_file path="path/to/file.py">
...the COMPLETE new contents of the file...
</write_file>
<run_command>python main.py</run_command>

RULES
- Paths are relative to the project folder. Never use absolute paths, "~", or "..".
- write_file must contain the WHOLE file, not just the changed lines, and no ``` fences.
- Before changing an existing file you haven't seen, read_file it and STOP. The contents come back in the next message.
- The user must approve every write_file and run_command. You'll get the results after they decide.
- Commands run in the project folder, have time and memory limits, and can't receive keyboard input. Don't start servers that run forever.
- Commands can only reach approved websites (package sites like pypi.org, registry.npmjs.org, github.com). Other sites are blocked.
- When the task is finished, reply with a short summary and NO action tags.
- {security_rule}

EXAMPLE
User: make a hello world script
You: I'll create a small Python script that prints a greeting.
<write_file path="hello.py">
print("Hello, world!")
</write_file>
<run_command>python3 hello.py</run_command>

PROJECT FILES
{files}
{open_file}"""


def build_system_prompt(project: dict, root: Path, open_file: str | None) -> str:
    files = proj.flat_list(root)
    file_text = "\n".join(files) if files else "(the folder is empty)"
    open_text = ""
    if open_file:
        try:
            content = proj.read_file(root, open_file)
            if len(content) > 12_000:
                content = content[:12_000] + "\n[... cut off ...]"
            open_text = "\nThe user currently has this file open in the editor:\n" + untrusted.wrap(
                f"file {open_file}", f'<file path="{open_file}">\n{content}\n</file>'
            )
        except (ValueError, SafetyError):
            pass
    return SYSTEM_TEMPLATE.format(
        name=project["name"], files=file_text, open_file=open_text,
        security_rule=untrusted.RULE,
    )


# ---------------------------------------------------------------------------
# Finding action tags in the AI's reply
# ---------------------------------------------------------------------------

def _path_attr(name: str) -> str:
    """Regex piece matching  path="..."  (or 'single quotes'), captured under `name`."""
    return rf"""path\s*=\s*["'](?P<{name}>[^"']*)["']"""


# One big pattern with five alternatives. Each captured piece has its own name.
ACTION_RE = re.compile(
    rf"""<write_file\s+{_path_attr('wpath')}\s*>\n?(?P<body>.*?)</write_file>"""
    rf"""|<read_file\s+{_path_attr('rpath')}\s*/?>(?:\s*</read_file>)?"""
    rf"""|<read_file>\s*(?P<rpath2>[^<]+?)\s*</read_file>"""
    rf"""|<list_files(?:\s+{_path_attr('lpath')})?\s*/?>(?:\s*</list_files>)?"""
    rf"""|<run_command>\s*(?P<cmd>.*?)\s*</run_command>""",
    re.DOTALL,
)


def _strip_fences(body: str) -> str:
    """Small models sometimes wrap file contents in ``` fences even when told not to. Remove them."""
    lines = body.strip("\n").split("\n")
    if lines and lines[0].strip().startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip().startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines) + "\n"


def parse_actions(reply: str) -> list[dict]:
    """Return the actions in a reply, in order, e.g. [{"type": "read_file", "path": "a.py"}, ...]."""
    actions = []
    for m in ACTION_RE.finditer(reply):
        g = m.groupdict()
        if g["body"] is not None:
            actions.append({"type": "write_file", "path": g["wpath"].strip(), "content": _strip_fences(g["body"])})
        elif g["rpath"] is not None or g["rpath2"] is not None:
            actions.append({"type": "read_file", "path": (g["rpath"] or g["rpath2"]).strip()})
        elif g["cmd"] is not None:
            actions.append({"type": "run_command", "command": g["cmd"].strip()})
        elif m.group(0).startswith("<list_files"):
            actions.append({"type": "list_files", "path": (g["lpath"] or ".").strip()})
    return actions


# ---------------------------------------------------------------------------
# Turning stored messages into what the model sees
# ---------------------------------------------------------------------------

def _shrink(text: str, keep: int = 600) -> str:
    """Shorten old, long messages so the conversation fits in the model's memory."""
    text = re.sub(
        r"(<write_file\s+[^>]*>)(.*?)(</write_file>)",
        lambda m: m.group(1) + ("\n[...file contents omitted to save space...]\n" if len(m.group(2)) > 300 else m.group(2)) + m.group(3),
        text,
        flags=re.DOTALL,
    )
    if len(text) > keep * 2:
        text = text[:keep] + "\n[...shortened...]\n" + text[-keep:]
    return text


def model_history(conv_id: str) -> list[dict]:
    """The conversation as the model sees it. 'tool' messages (action results) are sent
    as user messages, and everything except the last few messages is shortened."""
    msgs = database.list_messages(conv_id)
    out = []
    for i, m in enumerate(msgs):
        recent = i >= len(msgs) - 4
        content = m["content"] if recent else _shrink(m["content"])
        role = "user" if m["role"] in ("user", "tool") else "assistant"
        # Merge back-to-back messages with the same role (some models require alternating roles).
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n\n" + content
        else:
            out.append({"role": role, "content": content})
    return out


# ---------------------------------------------------------------------------
# Results that go back to the AI
# ---------------------------------------------------------------------------

def _tail(text: str, limit: int = 4000) -> str:
    text = text or ""
    return text if len(text) <= limit else "[...earlier output cut...]\n" + text[-limit:]


def describe_result(a: dict) -> str:
    if a["type"] == "read_file":
        if a["status"] == "error":
            return f'[read_file {a["path"]}] ERROR: {a["output"]}'
        return f'[read_file {a["path"]}]\n' + untrusted.wrap(f'file {a["path"]}', f'<file path="{a["path"]}">\n{a["output"]}\n</file>')
    if a["type"] == "list_files":
        return f'[list_files {a["path"]}]\n' + untrusted.wrap("folder listing", a["output"])
    if a["type"] == "write_file":
        if a["status"] == "approved":
            return f'[write_file {a["path"]}] The user APPROVED. File saved.'
        if a["status"] == "rejected":
            return f'[write_file {a["path"]}] The user REJECTED this change. The file was NOT changed.'
        return f'[write_file {a["path"]}] ERROR: {a["output"]}'
    if a["type"] == "run_command":
        if a["status"] == "rejected":
            return f'[run_command `{a["command"]}`] The user REJECTED this command. It did NOT run.'
        if a["status"] == "error" and a["exit_code"] is None:
            return f'[run_command `{a["command"]}`] ERROR: {a["output"]}'
        return f'[run_command `{a["command"]}`] exit code {a["exit_code"]}\n' + untrusted.wrap("command output", _tail(a["output"]))
    return ""


def unreported_results(conv_id: str) -> list[dict]:
    return [a for a in database.list_actions(conv_id) if not a["reported"] and a["status"] != "pending"]


def save_results_message(conv_id: str) -> dict | None:
    """Bundle every finished-but-not-yet-reported action into one 'tool' message for the AI."""
    done = unreported_results(conv_id)
    if not done:
        return None
    text = "Results of your actions:\n\n" + "\n\n".join(describe_result(a) for a in done)
    for a in done:
        database.update_action(a["id"], reported=1)
    return database.add_message(conv_id, "tool", text)


# ---------------------------------------------------------------------------
# Running a "turn": the AI replies, and we handle its actions
# ---------------------------------------------------------------------------

def _event(**data) -> str:
    return json.dumps(data) + "\n"


def _list_text(root: Path, path: str) -> str:
    folder = proj.safe_path(root, path)
    if not folder.is_dir():
        raise ValueError(f"'{path}' is not a folder.")
    items = proj.file_tree(folder)
    lines = []

    def walk(items, depth):
        for it in items:
            if len(lines) > 300:
                return
            lines.append("  " * depth + it["name"] + ("/" if it["type"] == "dir" else ""))
            if it["type"] == "dir" and depth < 3:
                walk(it["children"], depth + 1)

    walk(items, 0)
    return "\n".join(lines) or "(empty folder)"


def create_actions(conv_id: str, message_id: str, root: Path, parsed: list[dict]) -> list[dict]:
    """Store the AI's requested actions. Reads run now; writes and commands wait for approval."""
    created = []
    for seq, act in enumerate(parsed):
        t = act["type"]
        try:
            if t == "read_file":
                text = proj.read_file(root, act["path"])
                created.append(database.add_action(conv_id, message_id, seq, t, path=act["path"], status="done", output=text))
            elif t == "list_files":
                text = _list_text(root, act["path"])
                created.append(database.add_action(conv_id, message_id, seq, t, path=act["path"], status="done", output=text))
            elif t == "write_file":
                proj.safe_path(root, act["path"])  # refuse outside paths right away
                before = proj.read_file_or_none(root, act["path"])
                created.append(database.add_action(
                    conv_id, message_id, seq, t, path=act["path"], old_content=before, new_content=act["content"],
                ))
            elif t == "run_command":
                created.append(database.add_action(conv_id, message_id, seq, t, command=act["command"]))
        except (SafetyError, ValueError, OSError) as e:
            created.append(database.add_action(
                conv_id, message_id, seq, t, path=act.get("path"), command=act.get("command"),
                new_content=act.get("content"), status="error", output=str(e),
            ))
    return [with_extras(a) for a in created]


def with_extras(a: dict) -> dict:
    """Add display-only info before sending to the browser: how risky the action is
    (low / medium / high), why, and a plain-English summary of what it will do (risk.py)."""
    a = dict(a)
    a["risk"] = assess(a)
    a["warnings"] = a["risk"]["reasons"]
    return a


CHECK_PREFIX = "Automatic syntax check"


def _syntax_check(conv_id: str, root: Path) -> dict | None:
    """Check files the AI wrote (and you approved) since your last message.
    Returns None if nothing to check, else {"results", "retry", "message"}."""
    msgs = database.list_messages(conv_id)
    last_user = next((m for m in reversed(msgs) if m["role"] == "user"), None)
    since = last_user["created_at"] if last_user else 0
    changed = []
    for a in database.list_actions(conv_id):
        if a["type"] == "write_file" and a["status"] == "approved" and a["created_at"] >= since and a["path"] not in changed:
            changed.append(a["path"])
    results = checks.check_files(root, changed)
    if not results:
        return None
    bad = [r for r in results if not r["ok"]]
    already_asked = any(m["role"] == "tool" and m["content"].startswith(CHECK_PREFIX) and m["created_at"] >= since for m in msgs)
    message = CHECK_PREFIX + " found problems in files you wrote:\n\n" + "\n\n".join(
        f"{r['path']} ({r['language']}):\n{r['error']}" for r in bad
    ) + "\n\nFix them with write_file (the WHOLE file), or explain why they're fine."
    return {"results": results, "retry": bool(bad) and not already_asked, "message": message}


async def run_turns(project: dict, root: Path, open_file: str | None, conv_id: str):
    """Let the AI work until it needs your approval, finishes, or hits MAX_AUTO_STEPS.

    conv_id is which AI chat to use (a project can have several, e.g. one per canvas box).

    This is an async generator: it yields NDJSON lines for the browser as things happen:
      assistant_start, delta, assistant_done, tool_message, awaiting_approval, done, error
    """
    provider, model = providers.get_active()
    if not getattr(provider, "blocked", False):
        activity.log("code", "Code AI working", f"{'CLOUD' if provider.name == 'anthropic' else 'LOCAL'} · {model} · project {project['name']}")

    for _step in range(MAX_AUTO_STEPS):
        system = build_system_prompt(project, root, open_file)
        history = model_history(conv_id)

        yield _event(type="assistant_start")
        reply = ""
        try:
            async for piece in provider.stream_chat(model, history, system=system):
                reply += piece
                yield _event(type="delta", text=piece)
        except providers.ProviderError as e:
            yield _event(type="error", error=str(e))
        except Exception as e:
            yield _event(type="error", error=f"Unexpected error: {e}")

        if not reply:
            yield _event(type="done")
            return

        notices = getattr(provider, "notices", None)
        if notices:  # cloud notes (what was hidden, spending-limit warnings)
            for note in notices:
                yield _event(type="warning", warning=note)
            notices.clear()
        msg = database.add_message(conv_id, "assistant", reply, provider=provider.name, model=model)
        actions = create_actions(conv_id, msg["id"], root, parse_actions(reply))
        for a in actions:  # log what the AI asked to do (reads included)
            what = a.get("command") or a.get("path") or ""
            activity.log("code", f"AI requested {a['type']}", f"{project['name']}: {what}", a["risk"]["level"] if a.get("risk") else a["status"])
        yield _event(type="assistant_done", message=msg, actions=actions)

        if any(a["status"] == "pending" for a in actions):
            yield _event(type="awaiting_approval")
            return
        if not actions:
            # The AI says it's finished. First, syntax-check the files it changed this round.
            problem = _syntax_check(conv_id, root)
            if problem:
                yield _event(type="check", results=problem["results"])
            if problem and problem["retry"]:
                # Tell the AI what's broken and let it continue (its fix still needs approval).
                tool_msg = database.add_message(conv_id, "tool", problem["message"])
                yield _event(type="tool_message", message=tool_msg)
                continue
            yield _event(type="done")  # no actions = the AI is finished
            return

        # Only automatic actions (reads, or ones that failed): send results back and keep going.
        tool_msg = save_results_message(conv_id)
        if tool_msg:
            yield _event(type="tool_message", message=tool_msg)

    yield _event(type="error", error=f"The AI took {MAX_AUTO_STEPS} steps in a row without finishing, so it was paused. Send a message to continue.")
