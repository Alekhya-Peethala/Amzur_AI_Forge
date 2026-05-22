"""Chat-based ticket intent detection and handling.

Detects when a user wants to create or update a ticket from the chat input,
and routes to the existing ticket service functions.
"""

import json
import logging
import re

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import llm
from app.config import settings
from app.services.tickets import (
    check_ticket_rate_limit,
    forward_status_update_to_n8n,
    forward_to_n8n,
    get_ticket_by_id,
    get_ticket_unscoped,
)

logger = logging.getLogger(__name__)

# Intent classification prompt
_INTENT_PROMPT = ChatPromptTemplate.from_template(
    """You are an intent classifier. Analyze the user message and determine if it is related to support ticket operations.

Respond with ONLY a JSON object (no markdown, no explanation):
{{"intent": "<intent>", "ticket_id": "<ticket_id_or_null>", "status": "<status_or_null>", "issue": "<issue_description_or_null>"}}

Possible intents:
- "create_ticket": User wants to create/raise/submit a support ticket or report an issue
- "update_ticket": User wants to update/change/close/resolve a ticket status
- "none": Message is NOT about ticket operations (general chat, questions, greetings, etc.)

For "update_ticket", extract:
- ticket_id: The ticket ID mentioned (e.g. TKT-1779441285214)
- status: One of "in_progress", "resolved", "closed"

For "create_ticket", extract:
- issue: The issue description from the message

IMPORTANT: Only classify as ticket-related if the user CLEARLY intends to create or update a ticket. General questions or conversations should be "none".

User message: {message}"""
)

_intent_chain = _INTENT_PROMPT | llm | StrOutputParser()

# Regex to quickly pre-filter messages that might be ticket-related
_TICKET_KEYWORDS = re.compile(
    r"\b(ticket|raise\s+a?\s*ticket|create\s+a?\s*ticket|submit\s+a?\s*ticket|"
    r"report\s+(?:an?\s+)?issue|close\s+ticket|resolve\s+ticket|"
    r"mark\s+(?:ticket\s+)?(?:as\s+)?(?:resolved|closed|in.progress)|"
    r"update\s+ticket|TKT-\d+)\b",
    re.IGNORECASE,
)


def _might_be_ticket_related(message: str) -> bool:
    """Quick regex check to avoid calling LLM for obviously non-ticket messages."""
    return bool(_TICKET_KEYWORDS.search(message))


def _parse_intent(raw: str) -> dict:
    """Parse the LLM intent response, handling markdown fences."""
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        cleaned = "\n".join(lines).strip()
    try:
        return json.loads(cleaned)
    except (json.JSONDecodeError, ValueError):
        return {"intent": "none"}


async def detect_and_handle_ticket(
    db: AsyncSession, user_email: str, message: str, thread_id: str | None = None
) -> str | None:
    """Detect ticket intent in a chat message and handle it.

    Returns:
        A formatted response string if ticket action was taken, or None if the
        message is not ticket-related (so normal chat flow should proceed).
    """
    # Quick pre-filter: skip LLM call if no ticket keywords present
    if not _might_be_ticket_related(message):
        return None

    # Classify intent via LLM
    try:
        raw = await _intent_chain.ainvoke(
            {"message": message},
            config={"metadata": {"user_email": user_email}},
        )
        intent_data = _parse_intent(raw)
    except Exception as e:
        logger.warning("Ticket intent detection failed: %s", e)
        return None

    intent = intent_data.get("intent", "none")
    logger.info("Ticket intent detected: %s for user=%s", intent, user_email)

    if intent == "create_ticket":
        return await _handle_create_ticket(db, user_email, message, intent_data, thread_id)
    elif intent == "update_ticket":
        return await _handle_update_ticket(db, user_email, intent_data, thread_id)

    return None


async def _handle_create_ticket(
    db: AsyncSession, user_email: str, message: str, intent_data: dict, thread_id: str | None
) -> str:
    """Create a ticket via n8n from chat."""
    # Rate limit check
    within_limit = await check_ticket_rate_limit(db, user_email)
    if not within_limit:
        return (
            "Sorry, you've reached the ticket creation limit "
            f"({settings.TICKET_RATE_LIMIT_PER_HOUR} tickets per hour). "
            "Please try again later."
        )

    issue = intent_data.get("issue") or message

    try:
        data = await forward_to_n8n(
            user_email=user_email,
            message=issue,
            thread_id=thread_id,
        )
    except Exception as e:
        logger.error("Ticket creation from chat failed: %s", e)
        return (
            "I tried to create a support ticket for you, but the service is "
            "temporarily unavailable. Please try again or use the Support Tickets panel."
        )

    if not data.get("success") or not data.get("ticket_id"):
        return "Ticket creation failed. Please try again or use the Support Tickets panel."

    ticket_id = data["ticket_id"]
    category = data.get("category", "General")
    priority = data.get("priority", "medium")
    assigned_team = data.get("assigned_team", "Unassigned")

    return (
        f"I've created a support ticket for you:\n\n"
        f"**Ticket ID:** {ticket_id}\n"
        f"**Category:** {category}\n"
        f"**Priority:** {priority}\n"
        f"**Assigned to:** {assigned_team}\n"
        f"**Status:** Open\n\n"
        f"You can track it in the **Support Tickets** panel."
    )


async def _handle_update_ticket(
    db: AsyncSession, user_email: str, intent_data: dict, thread_id: str | None
) -> str:
    """Update a ticket status via n8n from chat."""
    ticket_id = intent_data.get("ticket_id")
    status = intent_data.get("status")

    if not ticket_id:
        return (
            "I couldn't determine which ticket to update. "
            "Please specify the ticket ID (e.g., 'resolve ticket TKT-1779441285214')."
        )

    valid_statuses = ("in_progress", "resolved", "closed")
    if not status or status not in valid_statuses:
        return (
            f"I couldn't determine the new status for ticket **{ticket_id}**. "
            f"Please specify one of: mark as in progress, resolve, or close."
        )

    # Verify ticket exists and belongs to user
    ticket = await get_ticket_unscoped(db, ticket_id)
    if not ticket:
        return f"Ticket **{ticket_id}** was not found."

    if ticket["user_email"] != user_email:
        return "You can only update your own tickets."

    if ticket["status"] == status:
        return f"Ticket **{ticket_id}** is already in '{status}' status."

    try:
        data = await forward_status_update_to_n8n(
            user_email=user_email,
            ticket_id=ticket_id,
            status=status,
            thread_id=thread_id,
        )
    except Exception as e:
        logger.error("Ticket status update from chat failed: %s", e)
        return (
            f"I tried to update ticket **{ticket_id}**, but the service is "
            "temporarily unavailable. Please try again or use the Support Tickets panel."
        )

    status_display = status.replace("_", " ").title()
    return (
        f"Done! Ticket **{ticket_id}** has been updated to **{status_display}**."
    )
