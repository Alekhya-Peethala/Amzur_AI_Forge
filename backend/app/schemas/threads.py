import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class ThreadCreateRequest(BaseModel):
    title: Optional[str] = None


class ThreadRenameRequest(BaseModel):
    title: str


class ThreadResponse(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ThreadWithMessagesResponse(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[dict]

    class Config:
        from_attributes = True
