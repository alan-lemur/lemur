"""
WHAT THIS FILE DOES:
The Files API, used by the Context panel in Chat.

  GET    /api/conversations/{id}/files   -> list the files in a chat
  POST   /api/conversations/{id}/files   -> upload one or more files
  PATCH  /api/files/{file_id}            -> turn a file on/off for the AI ("in context")
  DELETE /api/files/{file_id}            -> remove a file from the chat
  GET    /api/files/{file_id}/raw        -> the file itself (used for previews and downloads)
  GET    /api/files/{file_id}/text       -> the file as plain text (PDFs get their text pulled out)

The /api/files/{file_id}... addresses work for a chat PROJECT's files too
(listed and uploaded through routes/chat_org.py).
"""

from urllib.parse import quote

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

import database
import doc_index
import file_store

router = APIRouter(prefix="/api", tags=["files"])


class FileUpdate(BaseModel):
    in_context: bool


def _get_or_404(file_id):
    f = database.get_file(file_id) or database.get_project_file(file_id)
    if not f:
        raise HTTPException(404, "File not found")
    return f


@router.get("/conversations/{conv_id}/files")
def list_files(conv_id: str):
    return doc_index.attach(database.list_files(conv_id))  # with each document's reading progress


@router.post("/conversations/{conv_id}/files")
async def upload(conv_id: str, files: list[UploadFile] = File(...)):
    # File(...) tells FastAPI "these come from an uploaded form", not from JSON.
    if not database.get_conversation(conv_id):
        raise HTTPException(404, "Conversation not found")
    saved = []
    for upload in files:
        data = await upload.read()
        too_big = file_store.check_size(upload.filename or "upload", len(data))
        if too_big:
            raise HTTPException(413, too_big)
        saved.append(file_store.add_file(conv_id, upload.filename or "upload", data, "uploaded"))
    return saved


@router.patch("/files/{file_id}")
def update(file_id: str, body: FileUpdate):
    f = _get_or_404(file_id)
    if f.get("project_id"):
        database.set_project_file_in_context(file_id, body.in_context)
        return database.get_project_file(file_id)
    database.update_file(file_id, in_context=body.in_context)
    return database.get_file(file_id)


@router.delete("/files/{file_id}")
def delete(file_id: str):
    file_store.delete_file(_get_or_404(file_id))
    return {"ok": True}


@router.get("/files/{file_id}/raw")
def raw(file_id: str, download: bool = False):
    f = _get_or_404(file_id)
    # Files are stored encrypted, so decrypt before sending to the page.
    # "inline" shows the file in the browser; "attachment" downloads it.
    name = quote(f["name"].split("/")[-1])
    return Response(
        file_store.read_bytes(f),
        media_type=f["mime"],
        headers={"Content-Disposition": f"{'attachment' if download else 'inline'}; filename*=UTF-8''{name}"},
    )


@router.get("/files/{file_id}/text")
def text(file_id: str):
    f = _get_or_404(file_id)
    return {"text": file_store.read_text(f)}
