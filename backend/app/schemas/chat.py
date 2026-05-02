import uuid
from typing import Optional

from pydantic import BaseModel


class ChatRequest(BaseModel):
    message: str
    history: list[dict[str, str]] = []
    thread_id: Optional[str] = None


class ChatResponse(BaseModel):
    reply: str
    thread_id: str


class ThreadResponse(BaseModel):
    thread_id: str
    messages: list[dict]
    last_active: str
