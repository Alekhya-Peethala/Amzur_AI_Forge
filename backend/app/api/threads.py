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
            {"role": m.role, "content": m.content, "created_at": m.created_at.isoformat()}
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
