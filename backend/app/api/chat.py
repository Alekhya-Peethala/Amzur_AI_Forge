import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.auth import get_current_user
from app.services.chat import (
    ensure_thread,
    get_chat_response,
    save_message,
    stream_chat_response,
)

router = APIRouter()


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not request.message.strip():
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_request", "message": "Message cannot be empty"},
        )

    thread_id = await ensure_thread(db, current_user.id, request.thread_id, request.message)

    await save_message(db, current_user.id, thread_id, "user", request.message)

    try:
        reply = await get_chat_response(
            db, current_user.id, thread_id, request.message, current_user.email,
        )
    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail={"error": "llm_error", "message": str(e)},
        )

    await save_message(db, current_user.id, thread_id, "assistant", reply)

    return ChatResponse(reply=reply, thread_id=str(thread_id))


@router.post("/chat/stream")
async def chat_stream(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not request.message.strip():
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_request", "message": "Message cannot be empty"},
        )

    thread_id = await ensure_thread(db, current_user.id, request.thread_id, request.message)

    await save_message(db, current_user.id, thread_id, "user", request.message)

    async def event_generator():
        full_response = ""
        try:
            async for chunk in stream_chat_response(
                db, current_user.id, thread_id, request.message, current_user.email,
            ):
                full_response += chunk
                yield f"data: {json.dumps(chunk)}\n\n"
            yield f"data: {json.dumps({'done': True, 'thread_id': str(thread_id)})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
        finally:
            if full_response:
                await save_message(db, current_user.id, thread_id, "assistant", full_response)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/chat/respond")
async def chat_respond(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generate an AI response for an existing thread without saving a new user message.

    Used after file upload (which already saves the user message) to trigger
    the AI analysis response.
    """
    if not request.thread_id:
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_request", "message": "thread_id is required"},
        )

    thread_id = await ensure_thread(db, current_user.id, request.thread_id, request.message)

    async def event_generator():
        full_response = ""
        try:
            async for chunk in stream_chat_response(
                db, current_user.id, thread_id, request.message, current_user.email,
            ):
                full_response += chunk
                yield f"data: {json.dumps(chunk)}\n\n"
            yield f"data: {json.dumps({'done': True, 'thread_id': str(thread_id)})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
        finally:
            if full_response:
                await save_message(db, current_user.id, thread_id, "assistant", full_response)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
