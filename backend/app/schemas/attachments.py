from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class AttachmentResponse(BaseModel):
    id: str
    thread_id: str
    attachment_type: str
    file_name: str
    mime_type: str
    file_size: int
    url: str
    extracted_text: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True
