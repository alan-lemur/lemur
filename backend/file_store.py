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
import encryption
import untrusted

FILES_DIR = database.DATA_DIR / "files"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB per file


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
        return database.get_file(existing["id"])
    return add_file(conv_id, name, data, source_if_new)


def clean_name(name: str) -> str:
    # Keep only sensible characters in the display name, and drop leading slashes.
    return name.replace("\\", "/").lstrip("/").strip() or "untitled.txt"


def add_project_file(project_id: str, name: str, data: bytes) -> dict:
    name = clean_name(name)
    f = database.add_project_file(project_id, name, len(data), guess_mime(name))
    save_bytes(project_folder(project_id), f["id"], data)
    return f


def delete_file(file: dict):
    file_path(file).unlink(missing_ok=True)
    if file.get("project_id"):
        database.delete_project_file(file["id"])
    else:
        database.delete_file(file["id"])


def delete_project_files(project_id: str):
    """Remove a project's whole folder of files (when the project is deleted)."""
    shutil.rmtree(FILES_DIR / project_folder(project_id), ignore_errors=True)


def delete_conversation_files(conv_id: str):
    """Remove the whole folder of files for a conversation (when the chat is deleted)."""
    shutil.rmtree(FILES_DIR / conv_id, ignore_errors=True)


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


def build_context(conv_id: str, max_chars: int) -> tuple[str, list[str]]:
    """Build the text block describing every file that's switched ON in the Context panel.

    max_chars is how much text the current model can comfortably read. If the files
    are too big, each is cut short with a note. Returns (text, list of warnings).
    """
    files = [f for f in database.list_files(conv_id) if f["in_context"]]
    # Then the files of the chat's PROJECT (if it's in one), after its own, so the
    # chat's own files get first claim on the model's limited memory.
    conv = database.get_conversation(conv_id)
    if conv and conv.get("chat_project_id"):
        files += [f for f in database.list_project_files(conv["chat_project_id"]) if f["in_context"]]
    if not files:
        return "", []

    parts, warnings = [], []
    remaining = max_chars
    for f in files:
        tag = ' project="yes"' if f.get("project_id") else ""
        text = read_text(f)
        if text is None:
            parts.append(f'<file name="{f["name"]}"{tag}>\n[{f["mime"]} file. This model can\'t read this kind of file.]\n</file>')
            continue
        if len(text) > remaining:
            text = text[: max(remaining, 0)] + "\n[... file cut off here: too long for the model's memory ...]"
            warnings.append(f"'{f['name']}' was too long, so the AI only sees the beginning of it.")
        remaining -= len(text)
        # Wrapped as untrusted: a file can contain sneaky instructions (see untrusted.py).
        parts.append(untrusted.wrap(f"file {f['name']}", f'<file name="{f["name"]}"{tag}>\n{text}\n</file>'))

    header = (
        "The user has shared these files with you. They are shown in the Context panel "
        "(files marked project=\"yes\" are shared by every chat in the user's project). "
        "Use them to answer. When you rewrite one, use the exact same file name.\n"
        # CITATIONS: so you can check where each fact came from (the page shows them as "Sources").
        "When your answer uses information from one of these files, cite it right after that sentence "
        "like this: [source: exact-file-name]. If the files don't contain the answer, say so plainly "
        "instead of guessing.\n\n"
    )
    return header + "\n\n".join(parts), warnings
