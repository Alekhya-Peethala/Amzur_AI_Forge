import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User
from app.schemas.tickets import (
    VALID_TICKET_STATUSES,
    TicketCreateRequest,
    TicketCreateResponse,
    TicketListItem,
    TicketStatusUpdateRequest,
    TicketStatusUpdateResponse,
)
from app.services.auth import get_current_user
from app.services.tickets import (
    check_ticket_rate_limit,
    forward_status_update_to_n8n,
    forward_to_n8n,
    get_ticket_by_id,
    get_ticket_unscoped,
    get_user_tickets,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/tickets/create", response_model=TicketCreateResponse)
async def create_ticket(
    request: TicketCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a support ticket via n8n automation."""
    if not await check_ticket_rate_limit(db, current_user.email):
        raise HTTPException(
            status_code=429,
            detail={
                "error": "rate_limit",
                "message": "Too many tickets created. Max 10 per hour.",
            },
        )

    try:
        data = await forward_to_n8n(
            user_email=current_user.email,
            message=request.message,
            thread_id=request.thread_id,
        )
    except httpx.TimeoutException:
        logger.error("n8n webhook timed out for user=%s", current_user.email)
        raise HTTPException(
            status_code=504,
            detail={
                "error": "timeout",
                "message": "Request timed out. Your ticket may still be processing.",
            },
        )
    except httpx.HTTPStatusError as e:
        logger.error("n8n returned %s for user=%s", e.response.status_code, current_user.email)
        raise HTTPException(
            status_code=502,
            detail={
                "error": "n8n_error",
                "message": "Ticket creation failed. Please try again.",
            },
        )
    except Exception as e:
        logger.error("n8n call failed for user=%s: %s", current_user.email, e)
        raise HTTPException(
            status_code=502,
            detail={
                "error": "service_unavailable",
                "message": "Automation service is temporarily unavailable. Please try again later.",
            },
        )

    # Validate n8n response
    if not data.get("success") or not data.get("ticket_id"):
        raise HTTPException(
            status_code=502,
            detail={
                "error": "invalid_response",
                "message": "Ticket creation failed. Please try again.",
            },
        )

    return TicketCreateResponse(
        success=data["success"],
        ticket_id=data["ticket_id"],
        category=data.get("category", "General"),
        priority=data.get("priority", "medium"),
        assigned_team=data.get("assigned_team", "Unassigned"),
        status=data.get("status", "open"),
        summary=data.get("summary", f"Created {data['ticket_id']}"),
    )


@router.get("/tickets", response_model=list[TicketListItem])
async def list_tickets(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all tickets for the authenticated user."""
    rows = await get_user_tickets(db, current_user.email)
    return [
        TicketListItem(
            id=str(r["id"]),
            ticket_id=r["ticket_id"],
            user_email=r["user_email"],
            issue=r["issue"],
            category=r["category"],
            priority=r["priority"],
            status=r["status"],
            assigned_team=r.get("assigned_team"),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
        for r in rows
    ]


@router.get("/tickets/{ticket_id}", response_model=TicketListItem)
async def get_ticket(
    ticket_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a single ticket by its ticket_id."""
    row = await get_ticket_by_id(db, ticket_id, current_user.email)
    if not row:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "message": "Ticket not found"},
        )
    return TicketListItem(
        id=str(row["id"]),
        ticket_id=row["ticket_id"],
        user_email=row["user_email"],
        issue=row["issue"],
        category=row["category"],
        priority=row["priority"],
        status=row["status"],
        assigned_team=row.get("assigned_team"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.patch("/tickets/{ticket_id}/status", response_model=TicketStatusUpdateResponse)
async def update_ticket_status(
    ticket_id: str,
    request: TicketStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a ticket's status via n8n status notifier webhook."""
    # Validate status value
    if request.status not in VALID_TICKET_STATUSES:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "invalid_status",
                "message": f"Invalid status. Allowed values: {', '.join(VALID_TICKET_STATUSES)}",
            },
        )

    # Fetch ticket to verify existence and ownership
    ticket = await get_ticket_unscoped(db, ticket_id)
    if not ticket:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "message": "Ticket not found"},
        )

    if ticket["user_email"] != current_user.email:
        raise HTTPException(
            status_code=403,
            detail={"error": "forbidden", "message": "You can only update your own tickets"},
        )

    # Prevent no-op updates
    if ticket["status"] == request.status:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "no_change",
                "message": f"Ticket is already in '{request.status}' status.",
            },
        )

    logger.info(
        "Status update request: ticket_id=%s from=%s to=%s user=%s",
        ticket_id, ticket["status"], request.status, current_user.email,
    )

    try:
        data = await forward_status_update_to_n8n(
            user_email=current_user.email,
            ticket_id=ticket_id,
            status=request.status,
            thread_id=ticket.get("thread_id"),
        )
    except httpx.TimeoutException:
        logger.error("n8n status webhook timed out for ticket=%s", ticket_id)
        raise HTTPException(
            status_code=504,
            detail={
                "error": "timeout",
                "message": "Status update service temporarily unavailable.",
            },
        )
    except httpx.HTTPStatusError as e:
        logger.error("n8n status webhook returned %s for ticket=%s", e.response.status_code, ticket_id)
        raise HTTPException(
            status_code=502,
            detail={
                "error": "n8n_error",
                "message": "Failed to update ticket status. Please try again.",
            },
        )
    except Exception as e:
        logger.error("n8n status call failed for ticket=%s: %s", ticket_id, e)
        raise HTTPException(
            status_code=502,
            detail={
                "error": "service_unavailable",
                "message": "Status update service temporarily unavailable.",
            },
        )

    return TicketStatusUpdateResponse(
        success=data.get("success", True),
        ticket_id=ticket_id,
        status=request.status,
        message=data.get("message", "Ticket status updated successfully"),
    )
