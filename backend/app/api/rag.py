"""RAG API endpoints: PDF upload + indexing, document status."""

import os
import uuid

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import Attachment, User
from app.schemas.rag import DocumentStatusResponse, PDFUploadResponse
from app.services.attachments import _sanitize_filename
from app.services.auth import get_current_user
from app.services.chat import ensure_thread, save_message
from app.services.rag import index_pdf

router = APIRouter(prefix="/rag", tags=["rag"])


@router.post("/upload", response_model=PDFUploadResponse)
async def upload_pdf(
    file: UploadFile,
    thread_id: str | None = Form(default=None),
    message_text: str = Form(default=""),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload a PDF file, index it for RAG, and link to thread."""
    content_type = file.content_type or ""
    if content_type != "application/pdf":
        raise HTTPException(
            status_code=415,
            detail={"error": "unsupported_type", "message": "Only PDF files are supported for RAG upload."},
        )

    raw_bytes = await file.read()
    file_size = len(raw_bytes)

    max_bytes = 20 * 1024 * 1024
    if file_size > max_bytes:
        raise HTTPException(
            status_code=413,
            detail={"error": "file_too_large", "message": "File exceeds 20MB limit."},
        )

    if file_size == 0:
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_request", "message": "File is empty."},
        )

    # Ensure thread
    tid = await ensure_thread(
        db, current_user.id, thread_id,
        message_text or file.filename or "PDF Upload",
    )

    # Save user message
    content_text = message_text or f"[Uploaded PDF: {file.filename}]"
    msg = await save_message(db, current_user.id, tid, "user", content_text)

    # Save PDF to local disk (always works) and try Supabase as secondary
    safe_name = _sanitize_filename(file.filename or "document.pdf")
    unique_name = f"{uuid.uuid4().hex[:8]}_{safe_name}"
    rel_path = f"{current_user.id}/{tid}/{unique_name}"

    # Save locally
    local_dir = os.path.join(settings.UPLOAD_DIR, str(current_user.id), str(tid))
    os.makedirs(local_dir, exist_ok=True)
    local_path = os.path.join(local_dir, unique_name)
    with open(local_path, "wb") as f:
        f.write(raw_bytes)

    # Try Supabase upload (non-blocking for indexing)
    try:
        from app.storage import upload_file
        await upload_file(rel_path, raw_bytes, "application/pdf")
    except Exception:
        pass  # Local copy is sufficient; indexing proceeds regardless

    # Create attachment record with indexing_status = processing
    attachment = Attachment(
        user_id=current_user.id,
        thread_id=tid,
        message_id=msg.id,
        attachment_type="document",
        file_name=safe_name,
        mime_type="application/pdf",
        file_size=file_size,
        storage_path=rel_path,
        upload_status="completed",
        indexing_status="processing",
    )
    db.add(attachment)
    await db.commit()
    await db.refresh(attachment)

    # Index the PDF
    try:
        chunk_count = await index_pdf(
            raw_bytes, safe_name, str(attachment.id),
            current_user.id, tid,
        )
        attachment.indexing_status = "ready"
        attachment.chunk_count = chunk_count
        await db.commit()

        # Save assistant confirmation
        await save_message(
            db, current_user.id, tid, "assistant",
            f"I've processed **{safe_name}** ({chunk_count} text chunks indexed). "
            f"You can now ask me questions about this document.",
        )

    except ValueError as e:
        attachment.indexing_status = "failed"
        await db.commit()
        await save_message(
            db, current_user.id, tid, "assistant",
            f"Failed to process **{safe_name}**: {e}",
        )
        raise HTTPException(
            status_code=422,
            detail={"error": "pdf_processing_error", "message": str(e)},
        )
    except Exception as e:
        attachment.indexing_status = "failed"
        await db.commit()
        await save_message(
            db, current_user.id, tid, "assistant",
            f"Failed to index **{safe_name}**: {e}",
        )
        raise HTTPException(
            status_code=500,
            detail={"error": "indexing_error", "message": str(e)},
        )

    return PDFUploadResponse(
        id=str(attachment.id),
        thread_id=str(tid),
        file_name=safe_name,
        file_size=file_size,
        indexing_status=attachment.indexing_status,
        chunk_count=attachment.chunk_count,
        created_at=attachment.created_at,
    )


@router.get("/documents/{thread_id}", response_model=list[DocumentStatusResponse])
async def list_thread_documents(
    thread_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all indexed PDF documents for a thread."""
    try:
        tid = uuid.UUID(thread_id)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_request", "message": "Invalid thread ID"},
        )

    result = await db.execute(
        select(Attachment).where(
            Attachment.thread_id == tid,
            Attachment.user_id == current_user.id,
            Attachment.mime_type == "application/pdf",
            Attachment.indexing_status.isnot(None),
        )
    )
    attachments = result.scalars().all()

    return [
        DocumentStatusResponse(
            attachment_id=str(a.id),
            file_name=a.file_name,
            indexing_status=a.indexing_status or "unknown",
            chunk_count=a.chunk_count,
        )
        for a in attachments
    ]
