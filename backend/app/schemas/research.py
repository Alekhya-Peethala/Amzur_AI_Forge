from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class ResearchRequest(BaseModel):
    topic: str = Field(..., min_length=3, max_length=500)
    thread_id: Optional[str] = None


class ResearchDigestResponse(BaseModel):
    id: str
    topic: str
    search_queries_used: list[str]
    papers_found_count: int
    iteration_count: int
    digest_content: str
    status: str
    created_at: datetime


class ResearchDigestListItem(BaseModel):
    id: str
    topic: str
    papers_found_count: int
    status: str
    created_at: datetime
