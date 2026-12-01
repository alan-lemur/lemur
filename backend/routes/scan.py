"""
WHAT THIS FILE DOES:
The scanner's API: send photos of pages, get back one straightened PDF saved in
the chat (or project), which Lemur then reads with Live Text so the AI can use it.

  POST /api/conversations/{id}/scan          -> photos -> PDF in this chat
  POST /api/chat-org/projects/{id}/scan      -> photos -> PDF in this project

Form fields: files (the photos, in page order), name (optional PDF name),
straighten ("true"/"false", default true).
"""

import asyncio
import time

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

import activity
import database
import doc_index
import file_store
import ocr
import scanner

router = APIRouter(prefix="/api", tags=["scan"])

MAX_PHOTOS = 100


async def _make_pdf(files: list[UploadFile], name: str, straighten: bool) -> tuple[str, bytes, list[dict]]:
    if not ocr.available():
        raise HTTPException(501, "The scanner needs macOS's Vision framework (pyobjc-framework-Vision). Run ./desktop/make_app.sh to install it.")
    if not files:
        raise HTTPException(400, "Add at least one photo.")
    if len(files) > MAX_PHOTOS:
        raise HTTPException(400, f"Up to {MAX_PHOTOS} photos per scan.")
    photos = []
    for upload in files:
        data = await upload.read()
        too_big = file_store.check_size(upload.filename or "photo.jpg", len(data))
        if too_big:
            raise HTTPException(413, too_big)
        if not ocr.is_image(file_store.guess_mime(upload.filename or "")):
            raise HTTPException(400, f"'{upload.filename}' isn't a photo (JPEG, PNG, HEIC...).")
        photos.append(data)
    try:
        pdf, report = await asyncio.to_thread(scanner.scan_to_pdf, photos, straighten)
    except ValueError as e:
        raise HTTPException(400, str(e))
    name = file_store.clean_name((name or "").strip() or time.strftime("Scan %Y-%m-%d %H.%M"))
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    straightened = sum(r["straightened"] for r in report)
    activity.log("data", "Scanned pages", f"{name}: {len(photos)} photo(s), {straightened} straightened, {len(pdf) // 1024} KB")
    return name, pdf, report


@router.post("/conversations/{conv_id}/scan")
async def scan_into_chat(conv_id: str, files: list[UploadFile] = File(...), name: str = Form(""), straighten: bool = Form(True)):
    if not database.get_conversation(conv_id):
        raise HTTPException(404, "Conversation not found")
    name, pdf, report = await _make_pdf(files, name, straighten)
    saved = file_store.add_file(conv_id, name, pdf, "uploaded")
    return {"file": doc_index.attach([saved])[0], "pages": report}


@router.post("/chat-org/projects/{project_id}/scan")
async def scan_into_project(project_id: str, files: list[UploadFile] = File(...), name: str = Form(""), straighten: bool = Form(True)):
    if not database.get_chat_project(project_id):
        raise HTTPException(404, "Project not found")
    name, pdf, report = await _make_pdf(files, name, straighten)
    saved = file_store.add_project_file(project_id, name, pdf)
    return {"file": doc_index.attach([saved])[0], "pages": report}
