import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User
from app.schemas.threads import ThreadCreateRequest, ThreadRenameRequest, ThreadResponse, ThreadWithMessagesResponse
from app.services.auth import get_current_user
from app.services.threads import (
    create_thread,
    delete_thread,
    get_thread_with_messages,
    get_user_threads,
    rename_thread,
)

router = APIRouter(prefix="/threads", tags=["threads"])


@router.get("", response_model=list[ThreadResponse])
async def list_threads(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    threads = await get_user_threads(db, current_user.id)
    return [
        ThreadResponse(
            id=str(t.id),
            title=t.title,
            created_at=t.created_at,
            updated_at=t.updated_at,
        )
        for t in threads
    ]


@router.post("", response_model=ThreadResponse)
async def create(
    request: ThreadCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    title = request.title or "New Chat"
    thread = await create_thread(db, current_user.id, title)
    return ThreadResponse(
        id=str(thread.id),
        title=thread.title,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


@router.get("/{thread_id}", response_model=ThreadWithMessagesResponse)
async def get_thread(
    thread_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        tid = uuid.UUID(thread_id)
    except ValueError:
        raise HTTPException(status_code=400, detail={"error": "invalid_request", "message": "Invalid thread ID"})

    thread = await get_thread_with_messages(db, current_user.id, tid)
    if not thread:
        raise HTTPException(status_code=404, detail={"error": "not_found", "message": "Thread not found"})

    messages = sorted(thread.messages, key=lambda m: m.created_at)
    return ThreadWithMessagesResponse(
        id=str(thread.id),
        title=thread.title,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
        messages=[
            {
                "role": m.role,
                "content": m.content,
                "created_at": m.created_at.isoformat(),
                "attachments": [
                    {
                        "id": str(a.id),
                        "attachment_type": a.attachment_type,
                        "file_name": a.file_name,
                        "mime_type": a.mime_type,
                        "file_size": a.file_size,
                        "url": f"/api/attachments/{a.id}/file",
                        "indexing_status": a.indexing_status,
                    }
                    for a in (m.attachments if hasattr(m, "attachments") and m.attachments else [])
                ],
                "generated_images": [
                    {
                        "id": str(g.id),
                        "prompt": g.prompt,
                        "file_name": g.file_name,
                        "mime_type": g.mime_type,
                        "width": g.width,
                        "height": g.height,
                        "url": f"/api/images/{g.id}/file",
                    }
                    for g in (m.generated_images if hasattr(m, "generated_images") and m.generated_images else [])
                ],
            }
            for m in messages
        ],
    )


@router.patch("/{thread_id}", response_model=ThreadResponse)
async def update_thread(
    thread_id: str,
    request: ThreadRenameRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        tid = uuid.UUID(thread_id)
    except ValueError:
        raise HTTPException(status_code=400, detail={"error": "invalid_request", "message": "Invalid thread ID"})

    if not request.title.strip():
        raise HTTPException(status_code=400, detail={"error": "invalid_request", "message": "Title cannot be empty"})

    thread = await rename_thread(db, current_user.id, tid, request.title.strip())
    if not thread:
        raise HTTPException(status_code=404, detail={"error": "not_found", "message": "Thread not found"})

    return ThreadResponse(
        id=str(thread.id),
        title=thread.title,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


@router.delete("/{thread_id}")
async def remove_thread(
    thread_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        tid = uuid.UUID(thread_id)
    except ValueError:
        raise HTTPException(status_code=400, detail={"error": "invalid_request", "message": "Invalid thread ID"})

    deleted = await delete_thread(db, current_user.id, tid)
    if not deleted:
        raise HTTPException(status_code=404, detail={"error": "not_found", "message": "Thread not found"})

    return {"message": "Thread deleted"}
