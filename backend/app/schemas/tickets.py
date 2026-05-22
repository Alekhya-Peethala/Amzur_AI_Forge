from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

VALID_TICKET_STATUSES = ("open", "in_progress", "resolved", "closed")


class TicketCreateRequest(BaseModel):
    message: str = Field(..., min_length=10, max_length=2000)
    thread_id: Optional[str] = None


class TicketCreateResponse(BaseModel):
    success: bool
    ticket_id: str
    category: str
    priority: str
    assigned_team: str
    status: str
    summary: str


class TicketStatusUpdateRequest(BaseModel):
    status: str = Field(..., min_length=1, max_length=50)


class TicketStatusUpdateResponse(BaseModel):
    success: bool
    ticket_id: str
    status: str
    message: str


class TicketListItem(BaseModel):
    id: str
    ticket_id: str
    user_email: str
    issue: str
    category: str
    priority: str
    status: str
    assigned_team: Optional[str] = None
    created_at: datetime
    updated_at: datetime
