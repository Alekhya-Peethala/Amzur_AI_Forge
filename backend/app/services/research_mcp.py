"""Persistence helpers for MCP-based research digests.

Reuses the research_digests table, filtering by source='mcp'.
"""

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import ResearchDigest


async def check_rate_limit(db: AsyncSession, user_id: uuid.UUID) -> bool:
    """Return True if the user is within the rate limit, False if exceeded."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
    result = await db.execute(
        select(func.count(ResearchDigest.id)).where(
            ResearchDigest.user_id == user_id,
            ResearchDigest.source == "mcp",
            ResearchDigest.created_at >= cutoff,
        )
    )
    count = result.scalar_one()
    return count < settings.RESEARCH_RATE_LIMIT_PER_HOUR


async def save_digest(
    db: AsyncSession,
    user_id: uuid.UUID,
    topic: str,
    search_queries: list[str],
    papers_found_count: int,
    iteration_count: int,
    digest_content: str,
    thread_id: Optional[uuid.UUID] = None,
) -> ResearchDigest:
    digest = ResearchDigest(
        user_id=user_id,
        thread_id=thread_id,
        topic=topic,
        search_queries_used=json.dumps(search_queries),
        papers_found_count=papers_found_count,
        iteration_count=iteration_count,
        digest_content=digest_content,
        status="completed",
        source="mcp",
    )
    db.add(digest)
    await db.commit()
    await db.refresh(digest)
    return digest


async def get_user_digests(db: AsyncSession, user_id: uuid.UUID) -> list[ResearchDigest]:
    result = await db.execute(
        select(ResearchDigest)
        .where(
            ResearchDigest.user_id == user_id,
            ResearchDigest.source == "mcp",
        )
        .order_by(ResearchDigest.created_at.desc())
        .limit(50)
    )
    return list(result.scalars().all())


async def get_digest_by_id(
    db: AsyncSession, digest_id: uuid.UUID, user_id: uuid.UUID
) -> Optional[ResearchDigest]:
    result = await db.execute(
        select(ResearchDigest).where(
            ResearchDigest.id == digest_id,
            ResearchDigest.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()
