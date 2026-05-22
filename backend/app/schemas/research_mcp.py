from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class ResearchMCPRequest(BaseModel):
    topic: str = Field(..., min_length=3, max_length=500)
    thread_id: Optional[str] = None


class ResearchMCPDigestResponse(BaseModel):
    id: str
    topic: str
    search_queries_used: list[str]
    papers_found_count: int
    iteration_count: int
    digest_content: str
    status: str
    source: str
    created_at: datetime


class ResearchMCPDigestListItem(BaseModel):
    id: str
    topic: str
    papers_found_count: int
    status: str
    source: str
    created_at: datetime
