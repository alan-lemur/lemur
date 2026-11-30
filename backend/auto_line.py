"""
WHAT THIS FILE DOES:
Builds and runs an Assembly Line AUTOMATICALLY when a question needs a whole
document that's too big for the AI to read at once ("summarize this book",
"list every deadline in this contract").

Searching (doc_index.py) only gives the AI the most relevant passages, which
is great for "what does page 300 say about X" but misses things for questions
about EVERYTHING. So instead, Lemur splits the document into sections that each
fit the AI's memory and builds a canvas:

    [Read pages 1-20]  ─┐
    [Read pages 21-40] ─┼─> [Combine 1] ─┐
    [Read pages 41-60] ─┘                ├─> [Answer]
    [Read pages 61-80] ───> [Combine 2] ─┘

  - Each READER box gets one section (as a file in its Context panel) and writes
    short notes on what in that section helps answer the question, with pages.
  - COMBINE boxes merge the notes, when there are too many for one box to read.
  - The ANSWER box writes the final answer from the notes, citing pages.

Every box reads only what fits in its memory, so nothing is cut off. That's how a
small local model can work through a 2,000-page PDF without losing quality: it
takes more steps, not bigger bites. The canvas is a normal one: open it in
Assembly Line to watch, stop it, or run it again. When it finishes, the answer
is posted back into your chat.

Short jobs start right away. Long ones are offered with a time estimate first.
"""

import asyncio
import math
import re
import time

import activity
import chain
import confidence
import database
import doc_index
import file_store
import grounding
import providers

AUTO_RUN_MINUTES = 5  # estimated jobs up to this long start by themselves; longer ones ask first
NOTE_CHARS = 2000     # each reader's notes are kept under ~300 words
SECONDS_PER_BOX = 8   # rough time for a box to write its reply on a local 7B model (measured on an M5)...
SECONDS_PER_1K_CHARS = 0.25  # ...plus the time to read its input (~17 s for a full 36k-character section)

# Questions about the WHOLE document, not one spot in it.
_WHOLE = re.compile(
    r"\b(summari[sz]e|summary|summaries|overview|outline|gist|tl;?dr|main (points?|ideas?|themes?|arguments?|takeaways?)|"
    r"key (points?|ideas?|takeaways?|themes?|findings?|terms?)|chapter by chapter|each (chapter|section|part)|"
    r"every (chapter|section|mention|time|instance|deadline|date|name)|list (all|every)|all (the|of the) |"
    r"whole (document|book|pdf|file|report|paper)|entire (document|book|pdf|file|report|paper)|throughout|"
    r"from start to finish|timeline|how many times)\b",
    re.I,
)


def needs_whole_document(question: str) -> bool:
    return bool(_WHOLE.search(question or ""))


def _sizes(provider) -> tuple[int, int]:
    """(characters of document per reader box, notes per combine box) for the current model."""
    per_reader = max(6000, provider.context_chars - 3000)
    per_combine = max(2, (provider.context_chars - 3000) // NOTE_CHARS)
    return per_reader, per_combine


def _layers(readers: int, per_combine: int) -> list[int]:
    """How many boxes in each layer after the readers, ending with the 1 Answer box."""
    layers, n = [], readers
    while n > per_combine:
        n = math.ceil(n / per_combine)
        layers.append(n)
    return layers + [1]


def estimate(file: dict) -> dict:
    """How big the job is for this document, without doing it yet."""
    provider, _ = providers.get_active()
    idx = doc_index.status(file["id"]) or {}
    per_reader, per_combine = _sizes(provider)
    chars = idx.get("chars") or file.get("size", 0)
    readers = max(1, math.ceil(chars / per_reader))
    layers = _layers(readers, per_combine)
    boxes = readers + sum(layers)
    seconds = boxes * SECONDS_PER_BOX + (chars + readers * NOTE_CHARS) / 1000 * SECONDS_PER_1K_CHARS
    return {"file_id": file["id"], "name": file["name"], "pages": idx.get("pages"), "readers": readers,
            "boxes": boxes, "minutes": max(1, round(seconds / 60))}


READER = (
    'You are one of {n} readers taking notes on the document "{name}". You have part {i} of {n}: '
    "pages {first} to {last}, in your Context panel as \"{section}\".\n\n"
    'The notes are for this question about the WHOLE document:\n"{question}"\n\n'
    "Write short bullet notes of what YOUR part says that matters for the question: facts, names, numbers, "
    "dates, claims, events, steps. Put the page after each point, like (p. 12). Use only your part. "
    "Under 300 words. For a summary or overview question, EVERY substantial point in your part matters, so always "
    "take notes. Only if your part has truly nothing related to the question, write \"No useful content in this part.\" "
    "and say in a few words what it contains."
)
COMBINE = (
    'These are notes from readers who each read part of "{name}". '
    'Merge them into one set of notes for this question:\n"{question}"\n\n'
    "Keep every page number, like (p. 12). Drop duplicates and parts with no useful content. "
    "Under 300 words. Don't comment on how the notes are formatted or marked."
)
ANSWER = (
    'Readers went through ALL of "{name}" ({pages}) and took the notes below. '
    'Using only these notes, answer the user\'s question:\n"{question}"\n\n'
    "Cite pages like [source: {name}, p. 12]. If the notes don't cover something, say so instead of guessing. "
    "Don't comment on how the notes are formatted or marked; just answer."
)


async def _sections(file: dict, per_reader: int) -> list[dict]:
    """Cut the document into consecutive page ranges that each fit one reader."""
    data = file_store.read_bytes(file)
    if file.get("mime") == "application/pdf":
        pages = await asyncio.to_thread(doc_index._pdf_pages, None, data)
    else:
        text = data.decode("utf-8", errors="replace")
        pages = [(None, text[i:i + per_reader]) for i in range(0, len(text), per_reader)]
    sections, current = [], []
    size = 0
    for page, text in pages:
        if current and size + len(text) > per_reader:
            sections.append(current)
            current, size = [], 0
        current.append((page, text[:per_reader]))
        size += len(text[:per_reader])
    if current:
        sections.append(current)
    out = []
    for n, sec in enumerate(sections, start=1):
        first, last = sec[0][0], sec[-1][0]
        body = "\n\n".join(f"--- page {p} ---\n{t}" if p else t for p, t in sec)
        out.append({"first": first or n, "last": last or n, "text": body, "is_pdf": first is not None})
    return out


async def start(chat_id: str, file: dict, question: str) -> dict:
    """Build the canvas for this question and start running it. Returns what was built."""
    provider, model = providers.get_active()
    per_reader, per_combine = _sizes(provider)
    sections = await _sections(file, per_reader)
    base = re.sub(r"\.[A-Za-z0-9]+$", "", file["name"])
    pages = doc_index.status(file["id"]) or {}
    pages_text = f"{pages['pages']} pages" if pages.get("pages") else f"{len(sections)} parts"
    fmt = {"name": file["name"], "question": question.strip()[:1000], "n": len(sections), "pages": pages_text}

    canvas = database.create_canvas(f"Read: {file['name']}")
    nodes, edges = [], []

    def box(node_id, name, instruction, x, y):
        conv = database.create_conversation(title=name, kind="canvas")  # hidden from the Chat list
        nodes.append({"id": node_id, "type": "box", "position": {"x": x, "y": y},
                      "data": {"kind": "chat", "name": name, "instruction": instruction, "conversation_id": conv["id"]}})
        return conv["id"]

    def line(source, target):
        edges.append({"id": f"line-{source}-{target}", "source": source, "target": target,
                      "type": "flow", "data": {"send": "message"}})

    # Readers, in columns of 10.
    layer = []
    for i, sec in enumerate(sections, start=1):
        unit = "pages" if sec["is_pdf"] else "part"
        label = f"{sec['first']}-{sec['last']}" if sec["first"] != sec["last"] else f"{sec['first']}"
        section_name = f"{base} {unit} {label}.txt"
        conv_id = box(f"reader-{i}", f"Read {unit} {label}",
                      READER.format(i=i, first=sec["first"], last=sec["last"], section=section_name, **fmt),
                      ((i - 1) // 10) * 280, ((i - 1) % 10) * 150)
        file_store.add_file(conv_id, section_name, sec["text"].encode("utf-8"), "input")
        layer.append(f"reader-{i}")

    # Combine layers, then the Answer box.
    x = (math.ceil(len(sections) / 10) + 0.5) * 280
    for depth, count in enumerate(_layers(len(layer), per_combine), start=1):
        size = math.ceil(len(layer) / count)  # consecutive boxes per group, so pages stay in order
        groups = [layer[k * size:(k + 1) * size] for k in range(count)]
        groups = [g for g in groups if g]
        next_layer = []
        for g, members in enumerate(groups, start=1):
            if count == 1:
                node_id = "answer"
                box(node_id, "Answer", ANSWER.format(**fmt), x, 600)
            else:
                node_id = f"combine-{depth}-{g}"
                box(node_id, f"Combine {depth}.{g}", COMBINE.format(**fmt), x, (g - 1) * 150)
            for m in members:
                line(m, node_id)
            next_layer.append(node_id)
        layer = next_layer
        x += 320

    est = estimate(file)
    data = {
        "nodes": nodes,
        "edges": edges,
        # Limits sized to this job (each box is one AI step), with room to spare.
        "limits": {"max_steps": len(nodes) + 5, "max_minutes": max(15, est["minutes"] * 3)},
        "auto": {"chat_id": chat_id, "file_id": file["id"], "question": question, "model": model},
    }
    database.update_canvas(canvas["id"], data=data)
    activity.log("canvas", "Automatic Assembly Line built",
                 f"{file['name']}: {len(sections)} reader(s), {len(nodes)} box(es) in all, about {est['minutes']} min")
    activity.log("canvas", "Assembly Line run started", f"canvas Read: {file['name']}")
    chain.start_run(canvas["id"])
    asyncio.create_task(_deliver(chat_id, canvas["id"], provider.name, model))
    return {"canvas_id": canvas["id"], "readers": len(sections), "boxes": len(nodes),
            "minutes": est["minutes"], "name": file["name"], "pages": pages.get("pages")}


async def _deliver(chat_id: str, canvas_id: str, provider_name: str, model: str):
    """Wait for the run to finish, then post its answer (or what went wrong) into the chat."""
    while True:
        run = chain.RUNS.get(canvas_id)
        if not run or run["status"] not in ("running", "waiting"):
            break
        await asyncio.sleep(2)
    if not database.get_conversation(chat_id):
        return  # the chat was deleted meanwhile
    meta = {"auto_line": {"canvas_id": canvas_id, "status": run["status"] if run else "error"}}
    answer = run and run["status"] == "done" and (run["nodes"].get("answer") or {}).get("output")
    if answer:
        content = answer
        # Page-level Sources: match the answer's sentences to the readers' notes, which
        # carry page numbers like "(p. 27)" (grounding.py), so chips work even when the
        # Answer box didn't cite pages itself.
        canvas = database.get_canvas(canvas_id) or {}
        auto = (canvas.get("data") or {}).get("auto") or {}
        doc = database.get_file(auto.get("file_id", "")) or database.get_project_file(auto.get("file_id", ""))
        if doc:
            notes = []
            for node_id, state in run["nodes"].items():
                if node_id.startswith("reader-") and state.get("output"):
                    for line in state["output"].splitlines():
                        m = re.search(r"\(p(?:ages?|p?\.)?\s*(\d+)", line)
                        if m:
                            notes.append({"file_id": doc["id"], "name": doc["name"], "page": int(m.group(1)), "text": line})
            sources = grounding.find_sources(answer, notes, min_overlap=0.5)
            if sources:
                meta["sources"] = sources
            # Confidence: the Answer box's own word-certainty, plus how much of the answer
            # matches the readers' notes.
            answer_box = next((n for n in canvas["data"]["nodes"] if n["id"] == "answer"), None)
            box_msgs = database.list_messages(answer_box["data"]["conversation_id"]) if answer_box else []
            box_conf = ((box_msgs[-1].get("meta") or {}).get("confidence") or {}) if box_msgs else {}
            sup = confidence.support(answer, notes)
            parts = [x for x in (box_conf.get("certainty"), sup) if x is not None]
            if parts:
                meta["confidence"] = {"score": round(sum(parts) / len(parts)), "certainty": box_conf.get("certainty"),
                                      "support": sup, "least_sure": box_conf.get("least_sure", []), "notes_based": True}
    else:
        content = ("Reading the whole document didn't finish: " + ((run or {}).get("message") or "the run ended early.") +
                   " Open the Assembly Line to see which box stopped, and run it again from there.")
    database.add_message(chat_id, "assistant", content, provider=provider_name, model=model, meta=meta)
