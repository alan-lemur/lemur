"""
WHAT THIS FILE DOES:
Everything about the files in a chat's Context panel:
  - saving a file's bytes to disk, and deleting them
  - reading a file as text (including pulling the text out of PDFs)
  - building the "here are the files in context" text that gets sent to the AI

Chat PROJECTS have files too (shared by every chat in the project). Those live in
data/files/project-<project id>/<file id> and are added to the AI's context after
the chat's own files.

SAFETY NOTE: files are saved on disk under a random id
(data/files/<conversation id>/<file id>), never under the name you gave them.
So a file called "../../something" can't escape the data folder.
Uploaded files are COPIES. Your originals are never touched.
"""

import mimetypes
import shutil
import io
from pathlib import Path

import database
import doc_index
import encryption
import untrusted

FILES_DIR = database.DATA_DIR / "files"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB per file...
MAX_PDF_BYTES = doc_index.MAX_PDF_BYTES  # ...except PDFs: up to 250 MB (they're searched, not read whole)


def check_size(name: str, size: int) -> str | None:
    """An error message if a file is too big to upload, else None."""
    if guess_mime(name) == "application/pdf":
        return f"'{name}' is bigger than 250 MB." if size > MAX_PDF_BYTES else None
    return f"'{name}' is bigger than 20 MB (PDFs can be up to 250 MB)." if size > MAX_UPLOAD_BYTES else None


def disk_path(conv_id: str, file_id: str) -> Path:
    """Where a file's bytes live on disk."""
    return FILES_DIR / conv_id / file_id


def project_folder(project_id: str) -> str:
    return f"project-{project_id}"


def file_path(file: dict) -> Path:
    """Where any file's bytes live: a chat's file, or a project's (it has "project_id")."""
    if file.get("project_id"):
        return disk_path(project_folder(file["project_id"]), file["id"])
    return disk_path(file["conversation_id"], file["id"])


def guess_mime(name: str) -> str:
    """Guess a file's type from its name, e.g. 'photo.png' -> 'image/png'."""
    mime, _ = mimetypes.guess_type(name)
    return mime or "application/octet-stream"


def save_bytes(conv_id: str, file_id: str, data: bytes):
    path = disk_path(conv_id, file_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encryption.enc_bytes(data))  # stored encrypted (see encryption.py)


def add_file(conv_id: str, name: str, data: bytes, source: str) -> dict:
    """Create a new file record and save its bytes. Returns the file's info."""
    name = clean_name(name)
    f = database.add_file(conv_id, name, source, len(data), guess_mime(name))
    save_bytes(conv_id, f["id"], data)
    if doc_index.should_index(f):
        doc_index.enqueue(f)  # big documents get read and indexed in the background
    return f


def write_file(conv_id: str, name: str, text: str, source_if_new: str) -> dict:
    """Create a file, or overwrite it if this chat already has one with the same name.

    Used when the AI writes a file. Overwriting marks it 'edited'.
    """
    data = text.encode("utf-8")
    existing = database.find_file_by_name(conv_id, name)
    if existing:
        save_bytes(conv_id, existing["id"], data)
        database.update_file(existing["id"], source="edited", size=len(data), in_context=True)
        updated = database.get_file(existing["id"])
        if doc_index.should_index(updated):
            doc_index.enqueue(updated)
        else:
            doc_index.forget(existing["id"])
        return updated
    return add_file(conv_id, name, data, source_if_new)


def clean_name(name: str) -> str:
    # Keep only sensible characters in the display name, and drop leading slashes.
    return name.replace("\\", "/").lstrip("/").strip() or "untitled.txt"


def add_project_file(project_id: str, name: str, data: bytes) -> dict:
    name = clean_name(name)
    f = database.add_project_file(project_id, name, len(data), guess_mime(name))
    save_bytes(project_folder(project_id), f["id"], data)
    if doc_index.should_index(f):
        doc_index.enqueue(f)
    return f


def delete_file(file: dict):
    doc_index.forget(file["id"])
    file_path(file).unlink(missing_ok=True)
    if file.get("project_id"):
        database.delete_project_file(file["id"])
    else:
        database.delete_file(file["id"])


def delete_project_files(project_id: str):
    """Remove a project's whole folder of files (when the project is deleted)."""
    shutil.rmtree(FILES_DIR / project_folder(project_id), ignore_errors=True)
    doc_index.cleanup_orphans()


def delete_conversation_files(conv_id: str):
    """Remove the whole folder of files for a conversation (when the chat is deleted)."""
    shutil.rmtree(FILES_DIR / conv_id, ignore_errors=True)
    doc_index.cleanup_orphans()  # and the search index of its documents


def read_bytes(file: dict) -> bytes:
    """A stored file's real contents (decrypted)."""
    return encryption.dec_bytes(file_path(file).read_bytes())


def read_text(file: dict) -> str | None:
    """Return a file's contents as text, or None if it isn't a text-like file (e.g. an image)."""
    path = file_path(file)
    if not path.exists():
        return None

    # PDFs: pull out the text from every page.
    if file["mime"] == "application/pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(read_bytes(file)))
            return "\n\n".join((page.extract_text() or "") for page in reader.pages).strip()
        except Exception as e:
            return f"[Could not read this PDF: {e}]"

    data = read_bytes(file)
    # A quick test for "is this a binary file?": binary files almost always contain zero bytes.
    if b"\x00" in data[:8000]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")  # older text encodings; better than nothing


async def build_context(conv_id: str, max_chars: int, query: str = "") -> tuple[str, list[str], list[dict]]:
    """Build the text block describing every file that's switched ON in the Context panel.

    max_chars is how much text the current model can comfortably read. Files that fit
    are given whole. BIG documents (indexed by doc_index.py) are SEARCHED instead: only
    the passages most relevant to `query` (your message) are included, with page numbers.
    Returns (text, list of warnings shown above the reply, the passages given), so
    grounding.py can check the answer against those passages afterwards.
    """
    files = [f for f in database.list_files(conv_id) if f["in_context"]]
    # Then the files of the chat's PROJECT (if it's in one), after its own, so the
    # chat's own files get first claim on the model's limited memory.
    conv = database.get_conversation(conv_id)
    if conv and conv.get("chat_project_id"):
        files += [f for f in database.list_project_files(conv["chat_project_id"]) if f["in_context"]]
    if not files:
        return "", [], []

    parts, warnings, given = {}, [], []
    remaining = max_chars
    big = []  # indexed documents too large to include whole: searched after the small files

    def wrap(f, body, extra=""):
        tag = (' project="yes"' if f.get("project_id") else "") + extra
        # Wrapped as untrusted: a file can contain sneaky instructions (see untrusted.py).
        return untrusted.wrap(f"file {f['name']}", f'<file name="{f["name"]}"{tag}>\n{body}\n</file>')

    for f in files:
        idx = doc_index.status(f["id"]) if doc_index.should_index(f) else None
        if idx and idx["status"] in ("queued", "reading", "understanding"):
            parts[f["id"]] = wrap(f, f"[Lemur is still reading this document ({idx['progress']:.0%} done). Its contents aren't available yet.]")
            warnings.append(f"'{f['name']}' is still being read ({idx['progress']:.0%}), so the AI can't see it yet.")
            continue
        if idx and idx["status"] in ("scanned", "failed"):
            parts[f["id"]] = wrap(f, f"[{idx.get('error') or 'This document could not be read.'}]")
            continue
        # Read from pictures (photos, scans): their text lives only in the index, so always use it.
        if idx and idx["status"] == "ready" and ((idx["chars"] or 0) > remaining or idx.get("ocr")):
            big.append((f, idx))
            parts[f["id"]] = None  # filled in below, keeping the files in their order
            continue
        text = read_text(f)
        if text is None:
            parts[f["id"]] = f'<file name="{f["name"]}">\n[{f["mime"]} file. This model can\'t read this kind of file.]\n</file>'
            continue
        if len(text) > remaining:
            text = text[: max(remaining, 0)] + "\n[... file cut off here: too long for the model's memory ...]"
            warnings.append(f"'{f['name']}' was too long, so the AI only sees the beginning of it.")
        remaining -= len(text)
        parts[f["id"]] = wrap(f, text)

    # Big documents share whatever room is left; each gets its most relevant passages.
    for n, (f, idx) in enumerate(big):
        share = max(2000, remaining // (len(big) - n))
        chunks, how = await doc_index.search(f["id"], query or f["name"], share)
        remaining -= sum(len(c["text"]) for c in chunks)
        given += [{"file_id": f["id"], "name": f["name"], "page": c["page"], "text": c["text"]} for c in chunks]
        body = "\n".join(
            f'<excerpt page="{c["page"]}">\n{c["text"]}\n</excerpt>' if c["page"] else f"<excerpt>\n{c['text']}\n</excerpt>"
            for c in chunks
        )
        pages = f' pages="{idx["pages"]}"' if idx.get("pages") else ""
        whole = len(chunks) >= (idx.get("chunks") or 0)  # small enough that every passage fit
        scan = ' read_from="a picture, with text recognition: may contain small misreadings"' if idx.get("ocr") else ""
        parts[f["id"]] = wrap(f, body, pages + scan + ("" if whole else ' excerpts="only the passages most relevant to the question"'))
        if not whole:
            size = f"{idx['pages']} pages" if idx.get("pages") else f"{idx['chars']:,} characters"
            warnings.append(
                f"'{f['name']}' is big ({size}), so the AI read the {len(chunks)} most relevant passages ({how} search), not the whole document."
            )

    header = (
        "The user has shared these files with you. They are shown in the Context panel "
        "(files marked project=\"yes\" are shared by every chat in the user's project). "
        "Use them to answer. When you rewrite one, use the exact same file name.\n"
        # CITATIONS: so you can check where each fact came from (the page shows them as "Sources").
        "When your answer uses information from one of these files, cite it right after that sentence "
        "like this: [source: exact-file-name]. For an <excerpt> with a page number, add the page: "
        "[source: exact-file-name, p. 12]. Files marked excerpts=... show only some passages of a long "
        "document: if they don't contain the answer, say the passages you were given don't cover it. "
        "If the files don't contain the answer, say so plainly instead of guessing.\n\n"
    )
    footer = ""
    if big:
        # Small models forget instructions that come before a long list of excerpts,
        # so repeat the citation rule right after them.
        footer = ("\n\nREMINDER: after every fact you take from an excerpt, cite it with its page, "
                  "like [source: " + big[0][0]["name"] + ", p. 12].")
    return header + "\n\n".join(p for p in parts.values() if p) + footer, warnings, given
