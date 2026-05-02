import uuid
from collections.abc import AsyncGenerator

from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.chains.chat import chat_chain
from app.config import settings
from app.models import Message, Thread, User
from app.services.threads import create_thread, generate_thread_title, update_thread_timestamp


def _build_history(raw_history: list[dict[str, str]]) -> list[HumanMessage | AIMessage]:
    messages: list[HumanMessage | AIMessage] = []
    for msg in raw_history:
        if msg.get("role") == "user":
            messages.append(HumanMessage(content=msg["content"]))
        elif msg.get("role") == "assistant":
            messages.append(AIMessage(content=msg["content"]))
    return messages


async def ensure_thread(db: AsyncSession, user_id: uuid.UUID, thread_id: str | None, first_message: str) -> uuid.UUID:
    """Get or create a thread. Auto-names new threads from first message."""
    if thread_id:
        tid = uuid.UUID(thread_id)
        # Verify thread belongs to user
        result = await db.execute(select(Thread).where(Thread.id == tid, Thread.user_id == user_id))
        thread = result.scalar_one_or_none()
        if thread:
            return tid
        # Thread not found — create new one
    title = generate_thread_title(first_message)
    thread = await create_thread(db, user_id, title)
    return thread.id


async def save_message(
    db: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID, role: str, content: str
) -> Message:
    msg = Message(user_id=user_id, thread_id=thread_id, role=role, content=content)
    db.add(msg)
    await db.commit()
    await update_thread_timestamp(db, thread_id)
    return msg


async def get_chat_response(
    message: str, history: list[dict[str, str]], user_email: str
) -> str:
    langchain_history = _build_history(history)
    response = await chat_chain.ainvoke(
        {"human_input": message, "history": langchain_history},
        config={"metadata": {"user_email": user_email}},
    )
    return response


async def stream_chat_response(
    message: str, history: list[dict[str, str]], user_email: str
) -> AsyncGenerator[str, None]:
    langchain_history = _build_history(history)
    async for chunk in chat_chain.astream(
        {"human_input": message, "history": langchain_history},
        config={"metadata": {"user_email": user_email}},
    ):
        yield chunk
