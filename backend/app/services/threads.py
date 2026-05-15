import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Attachment, GeneratedImage, Message, Thread


async def create_thread(db: AsyncSession, user_id: uuid.UUID, title: str = "New Chat") -> Thread:
    thread = Thread(id=uuid.uuid4(), user_id=user_id, title=title)
    db.add(thread)
    await db.commit()
    await db.refresh(thread)
    return thread


async def get_user_threads(db: AsyncSession, user_id: uuid.UUID) -> list[Thread]:
    result = await db.execute(
        select(Thread)
        .where(Thread.user_id == user_id)
        .order_by(Thread.updated_at.desc())
    )
    return list(result.scalars().all())


async def get_thread_with_messages(db: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID) -> Thread | None:
    result = await db.execute(
        select(Thread)
        .where(Thread.id == thread_id, Thread.user_id == user_id)
        .options(
            selectinload(Thread.messages).selectinload(Message.attachments),
            selectinload(Thread.messages).selectinload(Message.generated_images),
        )
    )
    return result.scalar_one_or_none()


async def rename_thread(db: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID, title: str) -> Thread | None:
    result = await db.execute(
        select(Thread).where(Thread.id == thread_id, Thread.user_id == user_id)
    )
    thread = result.scalar_one_or_none()
    if not thread:
        return None
    thread.title = title
    thread.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(thread)
    return thread


async def delete_thread(db: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID) -> bool:
    result = await db.execute(
        select(Thread).where(Thread.id == thread_id, Thread.user_id == user_id)
    )
    thread = result.scalar_one_or_none()
    if not thread:
        return False

    await db.execute(delete(Message).where(Message.thread_id == thread_id))
    await db.delete(thread)
    await db.commit()
    return True


async def update_thread_timestamp(db: AsyncSession, thread_id: uuid.UUID) -> None:
    await db.execute(
        update(Thread).where(Thread.id == thread_id).values(updated_at=datetime.now(timezone.utc))
    )
    await db.commit()


def generate_thread_title(first_message: str) -> str:
    """Generate a short thread title from the first user message."""
    title = first_message.strip()[:50]
    if len(first_message.strip()) > 50:
        title += "..."
    return title or "New Chat"
