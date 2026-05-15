"""Pydantic schemas for image generation."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class ImageGenRequest(BaseModel):
    prompt: str
    thread_id: Optional[str] = None


class ImageGenResponse(BaseModel):
    id: str
    thread_id: str
    message_id: str
    prompt: str
    model_name: str
    file_name: str
    mime_type: str
    file_size: int
    width: Optional[int] = None
    height: Optional[int] = None
    url: str
    created_at: datetime
