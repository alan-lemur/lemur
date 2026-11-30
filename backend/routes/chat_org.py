"""
WHAT THIS FILE DOES:
The API for organizing the Chat section into PROJECTS and FOLDERS.

  - A chat project groups related chats, and has its own context files that every
    chat in the project can read. It's separate from Code Builder's projects.
  - A folder is a smaller group. It can sit inside a project or on its own.
  - Pinning a chat is done on the chat itself (PATCH /api/conversations/{id}).

Deleting a project or folder never deletes chats: they move up a level.

  GET    /api/chat-org                  -> all projects and folders (for the chat list)
  POST   /api/chat-org/projects         -> new project      {name}
  PATCH  /api/chat-org/projects/{id}    -> rename project   {name}
  DELETE /api/chat-org/projects/{id}    -> delete project (its chats are kept)
  GET    /api/chat-org/projects/{id}/files  -> the project's context files
  POST   /api/chat-org/projects/{id}/files  -> upload files to the project
         (turning one on/off, previewing and removing use /api/files/{file id}, see routes/files.py)
  POST   /api/chat-org/folders          -> new folder       {name, project_id?}
  PATCH  /api/chat-org/folders/{id}     -> rename folder    {name}
  DELETE /api/chat-org/folders/{id}     -> delete folder (its chats are kept)
"""

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

import activity
import database
import doc_index
import file_store

router = APIRouter(prefix="/api/chat-org", tags=["chat-org"])


class Name(BaseModel):
    name: str


class NewFolder(BaseModel):
    name: str
    project_id: str | None = None


def _clean(name: str) -> str:
    name = name.strip()[:80]
    if not name:
        raise HTTPException(400, "Please give it a name.")
    return name


@router.get("")
def everything():
    return {"projects": database.list_chat_projects(), "folders": database.list_chat_folders()}


@router.post("/projects")
def new_project(body: Name):
    project = database.create_chat_project(_clean(body.name))
    activity.log("chat", "Created chat project", project["name"])
    return project


@router.patch("/projects/{project_id}")
def rename_project(project_id: str, body: Name):
    if not database.get_chat_project(project_id):
        raise HTTPException(404, "Project not found")
    database.rename_chat_project(project_id, _clean(body.name))
    return database.get_chat_project(project_id)


@router.delete("/projects/{project_id}")
def delete_project(project_id: str):
    project = database.get_chat_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    database.delete_chat_project(project_id)
    file_store.delete_project_files(project_id)
    activity.log("chat", "Deleted chat project (chats kept)", project["name"])
    return {"ok": True}


@router.get("/projects/{project_id}/files")
def project_files(project_id: str):
    return doc_index.attach(database.list_project_files(project_id))


@router.post("/projects/{project_id}/files")
async def upload_project_files(project_id: str, files: list[UploadFile] = File(...)):
    if not database.get_chat_project(project_id):
        raise HTTPException(404, "Project not found")
    saved = []
    for upload in files:
        data = await upload.read()
        too_big = file_store.check_size(upload.filename or "upload", len(data))
        if too_big:
            raise HTTPException(413, too_big)
        saved.append(file_store.add_project_file(project_id, upload.filename or "upload", data))
    return saved


@router.post("/folders")
def new_folder(body: NewFolder):
    try:
        return database.create_chat_folder(_clean(body.name), body.project_id)
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.patch("/folders/{folder_id}")
def rename_folder(folder_id: str, body: Name):
    if not database.get_chat_folder(folder_id):
        raise HTTPException(404, "Folder not found")
    database.rename_chat_folder(folder_id, _clean(body.name))
    return database.get_chat_folder(folder_id)


@router.delete("/folders/{folder_id}")
def delete_folder(folder_id: str):
    if not database.get_chat_folder(folder_id):
        raise HTTPException(404, "Folder not found")
    database.delete_chat_folder(folder_id)
    return {"ok": True}
