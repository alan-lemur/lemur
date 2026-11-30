"""
WHAT THIS FILE DOES:
The Chat API: the "menu" of requests the browser can make about conversations.

Each function below is an "endpoint": a web address the frontend can call.
For example, when you click "New chat", the browser sends
    POST /api/conversations
and the create() function below runs and replies with the new chat.

  GET    /api/conversations                 -> list all chats
  POST   /api/conversations                 -> make a new chat
  GET    /api/conversations/{id}            -> one chat plus all its messages
  PATCH  /api/conversations/{id}            -> rename, pin/unpin, or move a chat to a project/folder
  DELETE /api/conversations/{id}            -> delete a chat
  POST   /api/conversations/{id}/messages   -> send a message; reply streams back
"""

import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import ai_files
import auto_line
import doc_index
import chain
import confidence
import activity
import database
import untrusted
import file_store
import grounding
import providers
import quick

router = APIRouter(prefix="/api/conversations", tags=["chat"])

# Instructions the model gets at the start of every chat (it never shows in the UI).
SYSTEM_PROMPT = (
    "You are Lemur, a helpful AI assistant running locally on the user's Mac. "
    "The user is a beginner programmer, so explain things clearly. "
    "Format answers with Markdown, and put code in fenced code blocks with a language tag.\n\n"
    "When you write a COMPLETE file the user should keep, put the file name after the language "
    "on the opening fence, like this:\n"
    "```python hello.py\nprint('hi')\n```\n"
    "Files written that way are saved automatically. For short examples, leave the file name off.\n\n"
    + untrusted.RULE
)


# "BaseModel" classes describe the shape of JSON the browser sends us.
# FastAPI checks incoming data against them automatically.
class NewMessage(BaseModel):
    content: str


class NewChat(BaseModel):
    # Optional: start the chat inside a chat project and/or folder.
    chat_project_id: str | None = None
    folder_id: str | None = None


class ChatChange(BaseModel):
    # Every field is optional; only the ones sent are changed.
    title: str | None = None
    pinned: bool | None = None
    move: bool = False                 # True = apply chat_project_id + folder_id below (None = no project/folder)
    chat_project_id: str | None = None
    folder_id: str | None = None


@router.get("")
def list_all():
    return database.list_conversations()


@router.post("")
def create(body: NewChat | None = None):
    body = body or NewChat()
    project_id = body.chat_project_id
    if body.folder_id:
        folder = database.get_chat_folder(body.folder_id)
        if not folder:
            raise HTTPException(404, "That folder doesn't exist anymore.")
        project_id = folder["project_id"]
    if project_id and not database.get_chat_project(project_id):
        raise HTTPException(404, "That project doesn't exist anymore.")
    return database.create_conversation(chat_project_id=project_id, folder_id=body.folder_id)


@router.get("/{conv_id}")
def get_one(conv_id: str):
    conv = database.get_conversation(conv_id)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    conv["messages"] = database.list_messages(conv_id)
    return conv


@router.patch("/{conv_id}")
def change(conv_id: str, body: ChatChange):
    if not database.get_conversation(conv_id):
        raise HTTPException(404, "Conversation not found")
    if body.title is not None:
        database.rename_conversation(conv_id, body.title.strip() or "Untitled")
    if body.pinned is not None:
        database.set_pinned(conv_id, body.pinned)
    if body.move:
        try:
            database.move_conversation(conv_id, body.chat_project_id, body.folder_id)
        except ValueError as e:
            raise HTTPException(404, str(e))
    return database.get_conversation(conv_id)


@router.delete("/{conv_id}")
def delete(conv_id: str):
    database.delete_conversation(conv_id)
    file_store.delete_conversation_files(conv_id)  # also remove its files from disk
    return {"ok": True}


@router.post("/{conv_id}/messages")
async def send_message(conv_id: str, body: NewMessage):
    """Save your message, then stream the AI's reply back piece by piece.

    The reply is sent as "NDJSON": one small JSON object per line, like
        {"type": "delta", "text": "Hel"}
        {"type": "delta", "text": "lo!"}
        {"type": "done", "message": {...the saved reply...}}
    The browser reads these lines as they arrive and adds each piece to the screen.
    """
    if not database.get_conversation(conv_id):
        raise HTTPException(404, "Conversation not found")
    if not body.content.strip():
        raise HTTPException(400, "Message is empty")
    if conv_id in chain.CONTROLLED:
        raise HTTPException(409, "This box is being run by the Assembly Line right now. Wait for the run to finish (or stop it).")

    async def event_stream():
        async for event in chat_turn(conv_id, body.content):
            yield json.dumps(event) + "\n"

    return StreamingResponse(event_stream(), media_type="application/x-ndjson")


class ReadWhole(BaseModel):
    file_id: str
    question: str


@router.post("/{conv_id}/read-whole")
async def read_whole(conv_id: str, body: ReadWhole):
    """The "Read the whole document" button: build and run an automatic Assembly Line."""
    if not database.get_conversation(conv_id):
        raise HTTPException(404, "Conversation not found")
    doc = database.get_file(body.file_id) or database.get_project_file(body.file_id)
    if not doc or (doc_index.status(doc["id"]) or {}).get("status") != "ready":
        raise HTTPException(400, "That document isn't ready yet (or was removed).")
    events = [e async for e in _start_whole_document(conv_id, doc, body.question)]
    return events[-1]["message"]


async def _start_whole_document(conv_id: str, doc: dict, question: str):
    """Build + start the automatic Assembly Line, and post a message that shows its progress."""
    try:
        started = await auto_line.start(conv_id, doc, question)
    except Exception as e:
        yield {"type": "error", "error": f"Couldn't build the Assembly Line: {e}"}
        return
    pages = f"{started['pages']} pages" if started.get("pages") else "the whole document"
    note = (
        f"This question needs all of **{started['name']}** ({pages}), more than I can read at once. "
        f"So Lemur built an Assembly Line: {started['readers']} reader box{'es' if started['readers'] != 1 else ''} "
        f"each read one part and take notes, then {'they are' if started['readers'] == 1 else 'their notes are'} combined into one answer. "
        f"It should take about {started['minutes']} minute{'s' if started['minutes'] != 1 else ''}. "
        "The answer will appear here when it's done."
    )
    msg = database.add_message(conv_id, "assistant", note, meta={"auto_line": {"canvas_id": started["canvas_id"], "status": "running", **started}})
    yield {"type": "delta", "text": note}
    yield {"type": "done", "message": msg, "files": []}


async def chat_turn(conv_id: str, text: str):
    """One full chat turn: save your message, stream the AI's reply, save it, and
    save any files it wrote. Yields events (Python dicts):
        {"type": "warning", ...}, {"type": "delta", "text": ...},
        {"type": "error", "error": ...}, {"type": "done", "message": ..., "files": [...]}

    It's a separate function (not inside the endpoint) so the Assembly Line can run
    Chat boxes with exactly the same logic.
    """
    conv = database.get_conversation(conv_id)
    text = text.strip()

    # 1. Save the user's message (tagged with where it's going: LOCAL or CLOUD).
    provider, model = providers.get_active()
    database.add_message(conv_id, "user", text, provider=provider.name, model=model)

    # 2. Give the chat a title from its first message (like Claude.ai does).
    if conv["title"] == "New chat":
        database.rename_conversation(conv_id, text[:50] + ("…" if len(text) > 50 else ""))

    # 3. Build the full history to send to the model (it has no memory of its own,
    #    so every turn we resend the whole conversation).
    history = [{"role": m["role"], "content": m["content"]} for m in database.list_messages(conv_id)]
    if getattr(provider, "blocked", False):
        activity.log("safety", "Cloud message blocked by Safe mode", f"{model} · chat {conv_id}", "blocked")
    else:
        activity.log("chat", "Message sent to model", f"{'CLOUD' if provider.name == 'anthropic' else 'LOCAL'} · {model} · chat {conv_id}")

    # 3b. Add every file that's switched on in the Context panel to the instructions.
    #     The model can only read so much at once, so big files get cut short.
    context_text, context_warnings, excerpts = await file_store.build_context(conv_id, provider.context_chars, text)
    system = SYSTEM_PROMPT + ("\n\n" + context_text if context_text else "")

    # 3c. A question about a WHOLE big document ("summarize this book")? Searching only finds
    #     some passages, so an automatic Assembly Line reads all of it (auto_line.py).
    #     Short jobs start right away; long ones are offered below the normal answer.
    offer = None
    if conv.get("kind") == "chat" and excerpts and auto_line.needs_whole_document(text):
        doc = max({e["file_id"] for e in excerpts}, key=lambda fid: (doc_index.status(fid) or {}).get("chars") or 0)
        doc_file = database.get_file(doc) or database.get_project_file(doc)
        plan = auto_line.estimate(doc_file)
        if plan["minutes"] <= auto_line.AUTO_RUN_MINUTES:
            async for event in _start_whole_document(conv_id, doc_file, text):
                yield event
            return
        offer = {**plan, "question": text}

    # 3d. A SIMPLE question ("is 17 prime?")? Then a short answer without code (quick.py).
    #     Not inside Assembly Line boxes, and not when you turned it off in Settings.
    quick_mode = (
        conv.get("kind") == "chat" and not offer
        and database.get_setting("quick_answers", "on") != "off" and quick.is_simple(text)
    )
    if quick_mode:
        system += quick.INSTRUCTION
        provider.max_reply_tokens = 300  # a safety cap: a quick answer never needs more

    reply = ""
    saved = False
    try:
        for w in context_warnings:
            yield {"type": "warning", "warning": w}
        try:
            async for piece in provider.stream_chat(model, history, system=system):
                reply += piece
                yield {"type": "delta", "text": piece}
        except providers.ProviderError as e:
            yield {"type": "error", "error": str(e)}
        except Exception as e:  # any surprise bug: report it instead of hanging
            yield {"type": "error", "error": f"Unexpected error: {e}"}
        # Cloud notes: what was hidden before sending, spending-limit warnings (cloud_guard.py).
        for note in getattr(provider, "notices", []):
            yield {"type": "warning", "warning": note}

        # 4. Save whatever the AI said (even a partial reply if it errored midway).
        if reply:
            # Which document passages back up this answer (shown as Sources, with pages).
            meta = None
            sources = grounding.find_sources(reply, excerpts)
            if sources:
                meta = {"sources": sources}
            # Confidence % for longer answers (confidence.py): how sure the model was of
            # its words, and how much of the answer matches the document passages.
            conf = confidence.score(reply, getattr(provider, "token_logprobs", None), excerpts)
            if conf:
                meta = {**(meta or {}), "confidence": conf}
            if quick_mode:  # shows the "Quick answer" tag with a "More detail" button
                meta = {**(meta or {}), "quick": True}
            if offer:  # "Read the whole document (about 25 min)" button under this answer
                meta = {**(meta or {}), "whole_doc_offer": offer}
            msg = database.add_message(conv_id, "assistant", reply, provider=provider.name, model=model, meta=meta)
            saved = True

            # 5. If the AI wrote any named files, save them to the Context panel.
            changed = [
                file_store.write_file(conv_id, name, content, source_if_new="created")
                for name, content in ai_files.extract_files(reply)
            ]
            yield {"type": "done", "message": msg, "files": changed}
    finally:
        # If you pressed Stop, the browser hangs up early and we land here.
        # Still save the part of the reply that arrived.
        if reply and not saved:
            database.add_message(conv_id, "assistant", reply)
