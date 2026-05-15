import os
import re
import uuid
from io import BytesIO
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Attachment
from app.storage import upload_file

# Allowed MIME types by attachment category
ALLOWED_MIME_TYPES: dict[str, set[str]] = {
    "image": {
        "image/jpeg", "image/png", "image/gif", "image/webp", "image/svg+xml",
    },
    "video": {
        "video/mp4", "video/webm", "video/quicktime", "video/x-msvideo",
    },
    "table": {
        "text/csv",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-excel",
    },
    "code": {
        "text/plain", "text/x-python", "text/javascript", "text/html",
        "text/css", "text/x-java-source", "text/x-c", "text/x-csrc",
        "text/x-c++src", "text/x-csharp", "text/x-go", "text/x-rust",
        "text/x-typescript", "text/x-yaml", "text/x-toml",
        "application/json", "application/xml", "application/x-sh",
    },
    "document": {
        "application/pdf",
    },
}

# Build a flat set of all allowed MIME types
ALL_ALLOWED_MIMES: set[str] = set()
for mimes in ALLOWED_MIME_TYPES.values():
    ALL_ALLOWED_MIMES |= mimes

# File extension fallback for MIME detection
EXT_TO_TYPE: dict[str, str] = {
    ".py": "code", ".js": "code", ".ts": "code", ".jsx": "code", ".tsx": "code",
    ".java": "code", ".c": "code", ".cpp": "code", ".cs": "code", ".go": "code",
    ".rs": "code", ".rb": "code", ".php": "code", ".sh": "code", ".yaml": "code",
    ".yml": "code", ".toml": "code", ".json": "code", ".xml": "code", ".html": "code",
    ".css": "code", ".sql": "code", ".md": "code", ".txt": "code",
    ".csv": "table", ".xlsx": "table", ".xls": "table",
    ".jpg": "image", ".jpeg": "image", ".png": "image", ".gif": "image",
    ".webp": "image", ".svg": "image",
    ".mp4": "video", ".webm": "video", ".mov": "video", ".avi": "video",
    ".pdf": "document",
    ".tex": "code", ".latex": "code",
}

_SAFE_FILENAME_RE = re.compile(r"[^\w\-.]")


def _sanitize_filename(name: str) -> str:
    """Remove or replace unsafe characters from file names."""
    name = name.strip()
    name = _SAFE_FILENAME_RE.sub("_", name)
    return name[:200] if name else "attachment"


def classify_attachment(mime_type: str, filename: str) -> str:
    """Determine attachment_type from MIME type, falling back to extension."""
    for category, mimes in ALLOWED_MIME_TYPES.items():
        if mime_type in mimes:
            return category
    ext = Path(filename).suffix.lower()
    return EXT_TO_TYPE.get(ext, "code")


def validate_upload(file: UploadFile, file_size: int) -> None:
    """Validate file MIME type and size. Raises HTTPException on failure."""
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if file_size > max_bytes:
        raise HTTPException(
            status_code=413,
            detail={
                "error": "file_too_large",
                "message": f"File exceeds {settings.MAX_UPLOAD_MB}MB limit",
            },
        )

    content_type = file.content_type or "application/octet-stream"
    ext = Path(file.filename or "").suffix.lower()

    if content_type not in ALL_ALLOWED_MIMES and ext not in EXT_TO_TYPE:
        raise HTTPException(
            status_code=415,
            detail={
                "error": "unsupported_type",
                "message": f"File type '{content_type}' is not supported",
            },
        )


async def save_upload(
    file: UploadFile,
    user_id: uuid.UUID,
    thread_id: uuid.UUID,
) -> tuple[str, int, bytes]:
    """Upload file to Supabase Storage under <user_id>/<thread_id>/<uuid>_<filename>.

    Returns (storage_path, file_size, raw_bytes).
    """
    safe_name = _sanitize_filename(file.filename or "attachment")
    unique_name = f"{uuid.uuid4().hex[:8]}_{safe_name}"
    rel_path = f"{user_id}/{thread_id}/{unique_name}"

    content = await file.read()
    file_size = len(content)

    validate_upload(file, file_size)

    content_type = file.content_type or "application/octet-stream"
    await upload_file(rel_path, content, content_type)

    return rel_path, file_size, content


def extract_text_from_bytes(
    data: bytes, mime_type: str, attachment_type: str,
) -> str | None:
    """Best-effort text extraction from in-memory bytes for LLM context.

    Returns extracted text or None. Handles errors gracefully.
    """
    try:
        if attachment_type == "code" or mime_type.startswith("text/"):
            return data[:50_000].decode("utf-8", errors="replace")

        if attachment_type == "table" and mime_type == "text/csv":
            return data[:50_000].decode("utf-8", errors="replace")

        if attachment_type == "table" and mime_type in (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/vnd.ms-excel",
        ):
            try:
                import openpyxl
                from io import BytesIO
                wb = openpyxl.load_workbook(BytesIO(data), read_only=True, data_only=True)
                parts = []
                for sheet_name in wb.sheetnames:
                    ws = wb[sheet_name]
                    parts.append(f"--- Sheet: {sheet_name} ---")
                    for row in ws.iter_rows(values_only=True):
                        cells = [str(c) if c is not None else "" for c in row]
                        parts.append(",".join(cells))
                wb.close()
                full = "\n".join(parts)
                return full[:50_000] if full.strip() else None
            except Exception:
                return None

        if attachment_type == "document" and mime_type == "application/pdf":
            try:
                import pymupdf
                doc = pymupdf.open(stream=data, filetype="pdf")
                text_parts = []
                for page in doc:
                    text_parts.append(page.get_text())
                doc.close()
                full = "\n".join(text_parts)
                return full[:50_000] if full.strip() else None
            except Exception:
                return None

        # For images, video — no text extraction.
        return None
    except Exception:
        return None


async def create_attachment(
    db: AsyncSession,
    user_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    file: UploadFile,
) -> Attachment:
    """Upload file to Supabase Storage and persist attachment metadata."""
    storage_path, file_size, raw_bytes = await save_upload(file, user_id, thread_id)
    content_type = file.content_type or "application/octet-stream"
    safe_name = _sanitize_filename(file.filename or "attachment")
    attachment_type = classify_attachment(content_type, safe_name)
    extracted_text = extract_text_from_bytes(raw_bytes, content_type, attachment_type)

    attachment = Attachment(
        user_id=user_id,
        thread_id=thread_id,
        message_id=message_id,
        attachment_type=attachment_type,
        file_name=safe_name,
        mime_type=content_type,
        file_size=file_size,
        storage_path=storage_path,
        extracted_text=extracted_text,
        upload_status="completed",
    )
    db.add(attachment)
    await db.commit()
    await db.refresh(attachment)
    return attachment


async def get_message_attachments(
    db: AsyncSession, message_id: uuid.UUID, user_id: uuid.UUID,
) -> list[Attachment]:
    """Return all attachments for a message owned by user."""
    result = await db.execute(
        select(Attachment).where(
            Attachment.message_id == message_id,
            Attachment.user_id == user_id,
        )
    )
    return list(result.scalars().all())
