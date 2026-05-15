"""Supabase Storage helpers for uploading and downloading files."""

import httpx

from app.config import settings

STORAGE_BASE = f"{settings.SUPABASE_URL}/storage/v1"


def _headers(content_type: str | None = None) -> dict[str, str]:
    h = {
        "Authorization": f"Bearer {settings.SUPABASE_KEY}",
        "apikey": settings.SUPABASE_KEY,
    }
    if content_type:
        h["Content-Type"] = content_type
    return h


async def upload_file(path: str, data: bytes, content_type: str) -> str:
    """Upload file to Supabase Storage bucket. Returns the storage path."""
    url = f"{STORAGE_BASE}/object/{settings.SUPABASE_BUCKET}/{path}"
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(
            url,
            content=data,
            headers=_headers(content_type),
        )
        resp.raise_for_status()
    return path


async def download_file(path: str) -> tuple[bytes, str]:
    """Download file from Supabase Storage. Returns (bytes, content_type)."""
    url = f"{STORAGE_BASE}/object/{settings.SUPABASE_BUCKET}/{path}"
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.get(url, headers=_headers())
        resp.raise_for_status()
    return resp.content, resp.headers.get("content-type", "application/octet-stream")
