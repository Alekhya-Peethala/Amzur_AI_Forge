from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class PDFUploadResponse(BaseModel):
    id: str
    thread_id: str
    file_name: str
    file_size: int
    indexing_status: str
    chunk_count: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True


class DocumentStatusResponse(BaseModel):
    attachment_id: str
    file_name: str
    indexing_status: str
    chunk_count: Optional[int] = None
