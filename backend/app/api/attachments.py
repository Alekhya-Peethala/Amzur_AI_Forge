import uuid

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User
from app.schemas.attachments import AttachmentResponse
from app.services.attachments import create_attachment, get_message_attachments
from app.services.auth import get_current_user
from app.services.chat import ensure_thread, save_message
from app.storage import download_file

router = APIRouter(prefix="/attachments", tags=["attachments"])


@router.post("/upload", response_model=AttachmentResponse)
async def upload_attachment(
    file: UploadFile,
    thread_id: str | None = Form(default=None),
    message_text: str = Form(default=""),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload a file attachment linked to a new or existing thread/message."""
    tid = await ensure_thread(
        db, current_user.id, thread_id, message_text or file.filename or "Attachment",
    )

    content_text = message_text or f"[Attached: {file.filename}]"
    msg = await save_message(db, current_user.id, tid, "user", content_text)

    attachment = await create_attachment(db, current_user.id, tid, msg.id, file)

    return AttachmentResponse(
        id=str(attachment.id),
        thread_id=str(tid),
        attachment_type=attachment.attachment_type,
        file_name=attachment.file_name,
        mime_type=attachment.mime_type,
        file_size=attachment.file_size,
        url=f"/api/attachments/{attachment.id}/file",
        extracted_text=attachment.extracted_text,
        created_at=attachment.created_at,
    )


@router.get("/{attachment_id}/file")
async def serve_attachment_file(
    attachment_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve an attachment file. Only the owning user can access it."""
    try:
        aid = uuid.UUID(attachment_id)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_request", "message": "Invalid attachment ID"},
        )

    from sqlalchemy import select
    from app.models import Attachment

    result = await db.execute(
        select(Attachment).where(Attachment.id == aid, Attachment.user_id == current_user.id)
    )
    attachment = result.scalar_one_or_none()
    if not attachment:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "message": "Attachment not found"},
        )

    try:
        data, content_type = await download_file(attachment.storage_path)
    except Exception:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "message": "File not found in storage"},
        )

    return Response(
        content=data,
        media_type=attachment.mime_type,
        headers={"Content-Disposition": f'inline; filename="{attachment.file_name}"'},
    )
