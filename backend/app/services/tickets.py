"""Ticket automation service — n8n webhook integration and Supabase reads."""

import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings

logger = logging.getLogger(__name__)


async def check_ticket_rate_limit(db: AsyncSession, user_email: str) -> bool:
    """Return True if user is within the ticket creation rate limit."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
    result = await db.execute(
        text(
            "SELECT COUNT(*) FROM tickets "
            "WHERE user_email = :email AND created_at >= :cutoff"
        ),
        {"email": user_email, "cutoff": cutoff},
    )
    count = result.scalar_one()
    return count < settings.TICKET_RATE_LIMIT_PER_HOUR


async def forward_to_n8n(
    user_email: str, message: str, thread_id: str | None = None
) -> dict:
    """Forward ticket creation request to n8n webhook.

    Returns the parsed JSON response from n8n.
    Raises httpx.HTTPStatusError or httpx.TimeoutException on failure.
    """
    payload = {
        "user_email": user_email,
        "source": "ai_forge_chatbot",
        "message": message,
        "thread_id": thread_id,
    }

    headers = {
        "Content-Type": "application/json",
        "x-n8n-api-key": settings.N8N_API_KEY,
    }

    logger.info(
        "Forwarding ticket to n8n for user=%s thread_id=%s payload_keys=%s",
        user_email, thread_id, list(payload.keys()),
    )

    async with httpx.AsyncClient(timeout=settings.N8N_TIMEOUT_SECONDS) as client:
        response = await client.post(
            settings.N8N_WEBHOOK_URL,
            json=payload,
            headers=headers,
        )
        response.raise_for_status()

    data = response.json()
    logger.info("n8n response: ticket_id=%s", data.get("ticket_id"))
    return data


async def get_user_tickets(db: AsyncSession, user_email: str) -> list[dict]:
    """Fetch all tickets for a user from Supabase tickets table."""
    result = await db.execute(
        text(
            "SELECT id, ticket_id, user_email, issue, category, priority, "
            "status, assigned_team, created_at, updated_at "
            "FROM tickets WHERE user_email = :email "
            "ORDER BY created_at DESC LIMIT 100"
        ),
        {"email": user_email},
    )
    rows = result.mappings().all()
    return [dict(r) for r in rows]


async def get_ticket_by_id(
    db: AsyncSession, ticket_id: str, user_email: str
) -> dict | None:
    """Fetch a single ticket by ticket_id, scoped to user."""
    result = await db.execute(
        text(
            "SELECT id, ticket_id, user_email, issue, category, priority, "
            "status, assigned_team, next_action, created_at, updated_at "
            "FROM tickets WHERE ticket_id = :tid AND user_email = :email"
        ),
        {"tid": ticket_id, "email": user_email},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def get_ticket_unscoped(db: AsyncSession, ticket_id: str) -> dict | None:
    """Fetch a single ticket by ticket_id without user scope (for ownership check)."""
    result = await db.execute(
        text(
            "SELECT id, ticket_id, user_email, status, thread_id "
            "FROM tickets WHERE ticket_id = :tid"
        ),
        {"tid": ticket_id},
    )
    row = result.mappings().first()
    return dict(row) if row else None


async def forward_status_update_to_n8n(
    user_email: str,
    ticket_id: str,
    status: str,
    thread_id: str | None = None,
) -> dict:
    """Forward ticket status update to n8n status notifier webhook.

    Returns the parsed JSON response from n8n.
    Raises httpx.HTTPStatusError or httpx.TimeoutException on failure.
    """
    payload = {
        "user_email": user_email,
        "source": "ai_forge_chatbot",
        "status": status,
        "thread_id": thread_id,
        "ticket_id": ticket_id,
    }

    headers = {
        "Content-Type": "application/json",
        "x-n8n-api-key": settings.N8N_API_KEY,
    }

    logger.info(
        "Forwarding status update to n8n: ticket_id=%s status=%s user=%s thread_id=%s",
        ticket_id, status, user_email, thread_id,
    )

    async with httpx.AsyncClient(timeout=settings.N8N_TIMEOUT_SECONDS) as client:
        response = await client.post(
            settings.N8N_STATUS_WEBHOOK_URL,
            json=payload,
            headers=headers,
        )
        response.raise_for_status()

    data = response.json()
    logger.info("n8n status update response: %s", data)
    return data
