"""Image generation API endpoint."""

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from openai import OpenAIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User
from app.schemas.image_gen import ImageGenRequest, ImageGenResponse
from app.services.auth import get_current_user
from app.services.chat import ensure_thread, save_message
from app.services.image_gen import (
    extract_image_prompt,
    generate_image,
    save_generated_image,
)

router = APIRouter(prefix="/images", tags=["images"])


@router.post("/generate", response_model=ImageGenResponse)
async def generate(
    request: ImageGenRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generate an image from a text prompt using Gemini Imagen."""
    if not request.prompt.strip():
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_request", "message": "Prompt cannot be empty"},
        )

    # Ensure thread exists (create if needed)
    thread_id = await ensure_thread(
        db, current_user.id, request.thread_id, request.prompt,
    )

    # Save user message
    user_msg = await save_message(
        db, current_user.id, thread_id, "user", request.prompt,
    )

    # Generate image
    image_prompt = extract_image_prompt(request.prompt)
    try:
        image_bytes = await generate_image(image_prompt, current_user.email)
    except OpenAIError as e:
        # Save error as assistant message
        await save_message(
            db, current_user.id, thread_id, "assistant",
            f"I couldn't generate that image. Error: {str(e)}",
        )
        raise HTTPException(
            status_code=502,
            detail={"error": "image_gen_error", "message": str(e)},
        )
    except Exception as e:
        await save_message(
            db, current_user.id, thread_id, "assistant",
            f"Image generation failed unexpectedly: {str(e)}",
        )
        raise HTTPException(
            status_code=500,
            detail={"error": "unexpected", "message": str(e)},
        )

    # Save assistant message first so we can link the image to it
    assistant_msg = await save_message(
        db, current_user.id, thread_id, "assistant",
        f'Here\'s the image I generated based on your prompt: "{image_prompt}"',
    )

    # Save to disk and DB — link image to the assistant message
    record = await save_generated_image(
        db, current_user.id, thread_id, assistant_msg.id, image_prompt, image_bytes,
    )

    return ImageGenResponse(
        id=str(record.id),
        thread_id=str(thread_id),
        message_id=str(user_msg.id),
        prompt=record.prompt,
        model_name=record.model_name,
        file_name=record.file_name,
        mime_type=record.mime_type,
        file_size=record.file_size,
        width=record.width,
        height=record.height,
        url=f"/api/images/{record.id}/file",
        created_at=record.created_at,
    )


@router.get("/{image_id}/file")
async def serve_generated_image(
    image_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve a generated image file. Only the owning user can access it."""
    import uuid as uuid_mod

    from fastapi.responses import Response
    from sqlalchemy import select
    from app.models import GeneratedImage
    from app.storage import download_file

    try:
        gid = uuid_mod.UUID(image_id)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_request", "message": "Invalid image ID"},
        )

    result = await db.execute(
        select(GeneratedImage).where(
            GeneratedImage.id == gid,
            GeneratedImage.user_id == current_user.id,
        )
    )
    image = result.scalar_one_or_none()
    if not image:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "message": "Image not found"},
        )

    try:
        data, content_type = await download_file(image.storage_path)
    except Exception:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "message": "Image file not found in storage"},
        )

    return Response(
        content=data,
        media_type=image.mime_type,
        headers={"Content-Disposition": f'inline; filename="{image.file_name}"'},
    )
