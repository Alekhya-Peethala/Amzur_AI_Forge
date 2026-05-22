import base64
import uuid
from collections.abc import AsyncGenerator

from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.chains.chat import chat_chain, prompt as chat_prompt
from app.ai.chains.rag import rag_chain
from app.ai.llm import llm
from app.config import settings
from app.models import Attachment, Message, Thread, User
from app.services.threads import create_thread, generate_thread_title, update_thread_timestamp
from app.storage import download_file

# Maximum number of prior exchange pairs to include as memory.
MAX_MEMORY_EXCHANGES = 5
# Each exchange is one user + one assistant message.
MAX_MEMORY_MESSAGES = MAX_MEMORY_EXCHANGES * 2


def _build_history(raw_messages: list[dict]) -> list[HumanMessage | AIMessage]:
    """Convert role/content dicts into LangChain message objects.

    Supports multimodal content (image_url) for vision-capable models.
    Silently skips entries with missing or unrecognised roles.
    """
    messages: list[HumanMessage | AIMessage] = []
    for msg in raw_messages:
        role = msg.get("role")
        content = msg.get("content", "")
        images = msg.get("images", [])
        if not content and not images:
            continue
        if role == "user":
            if images:
                # Build multimodal content list for vision
                parts = []
                if content:
                    parts.append({"type": "text", "text": content})
                for img in images:
                    parts.append({
                        "type": "image_url",
                        "image_url": {"url": img},
                    })
                messages.append(HumanMessage(content=parts))
            else:
                messages.append(HumanMessage(content=content))
        elif role == "assistant":
            messages.append(AIMessage(content=content))
    return messages


async def fetch_thread_memory(
    db: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID
) -> list[dict[str, str]]:
    """Return the last MAX_MEMORY_MESSAGES messages for a thread owned by user.

    Messages are returned in chronological order (oldest first) so they can be
    fed directly into the prompt's history placeholder.
    Attachment extracted_text is appended to the message content for LLM context.
    """
    from sqlalchemy.orm import selectinload

    result = await db.execute(
        select(Message)
        .where(Message.thread_id == thread_id, Message.user_id == user_id)
        .order_by(Message.created_at.desc())
        .limit(MAX_MEMORY_MESSAGES)
        .options(selectinload(Message.attachments))
    )
    rows = list(result.scalars().all())
    # Reverse so oldest is first.
    rows.reverse()

    history: list[dict] = []
    # Find the most recent user message that has image/video attachments.
    # We include multimodal data for that message (images are compressed to 512px JPEG).
    last_visual_idx = None
    for i, m in enumerate(rows):
        if m.role == "user" and m.attachments:
            has_visual = any(
                att.attachment_type in ("image", "video") for att in m.attachments
            )
            if has_visual:
                last_visual_idx = i

    for i, m in enumerate(rows):
        if m.role not in ("user", "assistant"):
            continue
        content = m.content
        images = []
        if m.attachments:
            extras = []
            for att in m.attachments:
                if att.attachment_type == "image" and i == last_visual_idx:
                    # Load resized image for vision
                    data_uri = await _load_image_as_data_uri(att.storage_path, att.mime_type)
                    if data_uri:
                        images.append(data_uri)
                    extras.append(f"\n[Attached {att.attachment_type}: {att.file_name}]")
                elif att.attachment_type == "video" and i == last_visual_idx:
                    # Extract frames from video for vision analysis
                    frame_uris = await _extract_video_frames(att.storage_path)
                    images.extend(frame_uris)
                    extras.append(f"\n[Attached video: {att.file_name} — {len(frame_uris)} frames extracted for analysis]")
                elif att.extracted_text:
                    extras.append(f"\n[Attached {att.attachment_type}: {att.file_name}]\n{att.extracted_text}")
                else:
                    extras.append(f"\n[Attached {att.attachment_type}: {att.file_name}]")
            content += "".join(extras)
        entry = {"role": m.role, "content": content}
        if images:
            entry["images"] = images
        history.append(entry)
    return history


# Max dimension for image resizing before sending to LLM
_IMAGE_MAX_DIM = 512


async def _load_image_as_data_uri(storage_path: str, mime_type: str) -> str | None:
    """Download image from Supabase Storage, resize, return as base64 JPEG data URI."""
    from io import BytesIO
    from PIL import Image

    try:
        data, _ = await download_file(storage_path)
        img = Image.open(BytesIO(data))
        img.thumbnail((_IMAGE_MAX_DIM, _IMAGE_MAX_DIM), Image.LANCZOS)
        # Convert to RGB (in case of RGBA/palette) and compress as JPEG
        if img.mode in ("RGBA", "P", "LA"):
            img = img.convert("RGB")
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=75)
        b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
        return f"data:image/jpeg;base64,{b64}"
    except Exception:
        return None


# Number of frames to extract from video for analysis
_VIDEO_FRAME_COUNT = 4


async def _extract_video_frames(storage_path: str) -> list[str]:
    """Download video from Supabase Storage, extract frames as base64 JPEG data URIs."""
    import cv2
    import tempfile
    from io import BytesIO
    from PIL import Image

    frames: list[str] = []
    try:
        data, _ = await download_file(storage_path)
        # cv2 needs a file on disk; write to a temp file
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name

        cap = cv2.VideoCapture(tmp_path)
        if not cap.isOpened():
            return frames
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames <= 0:
            return frames

        # Pick evenly-spaced frame indices
        indices = [
            int(i * total_frames / (_VIDEO_FRAME_COUNT + 1))
            for i in range(1, _VIDEO_FRAME_COUNT + 1)
        ]

        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ret, frame = cap.read()
            if not ret:
                continue
            # Convert BGR to RGB
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(frame_rgb)
            img.thumbnail((_IMAGE_MAX_DIM, _IMAGE_MAX_DIM), Image.LANCZOS)
            buf = BytesIO()
            img.save(buf, format="JPEG", quality=70)
            b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
            frames.append(f"data:image/jpeg;base64,{b64}")

        cap.release()

        import os
        os.unlink(tmp_path)
    except Exception:
        pass
    return frames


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
    db: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID,
    message: str, user_email: str,
) -> str:
    from app.services.rag import has_indexed_documents, retrieve_context, format_context_for_prompt
    from app.services.ticket_chat_handler import detect_and_handle_ticket

    # Check for ticket intent before normal chat flow
    ticket_response = await detect_and_handle_ticket(
        db, user_email, message, thread_id=str(thread_id)
    )
    if ticket_response:
        return ticket_response

    memory = await fetch_thread_memory(db, user_id, thread_id)
    langchain_history = _build_history(memory)

    # Check if global knowledge base has RAG documents — use RAG chain if so
    if has_indexed_documents():
        chunks = await retrieve_context(message)
        context = format_context_for_prompt(chunks)
        response = await rag_chain.ainvoke(
            {"human_input": message, "history": langchain_history, "context": context},
            config={"metadata": {"user_email": user_email}},
        )
    else:
        response = await chat_chain.ainvoke(
            {"human_input": message, "history": langchain_history},
            config={"metadata": {"user_email": user_email}},
        )
    return response


async def stream_chat_response(
    db: AsyncSession, user_id: uuid.UUID, thread_id: uuid.UUID,
    message: str, user_email: str,
) -> AsyncGenerator[str, None]:
    from app.services.rag import has_indexed_documents, retrieve_context, format_context_for_prompt
    from app.services.ticket_chat_handler import detect_and_handle_ticket

    # Check for ticket intent before normal chat flow
    ticket_response = await detect_and_handle_ticket(
        db, user_email, message, thread_id=str(thread_id)
    )
    if ticket_response:
        yield ticket_response
        return

    memory = await fetch_thread_memory(db, user_id, thread_id)
    langchain_history = _build_history(memory)

    # Check if global knowledge base has RAG documents — use RAG chain if so
    if has_indexed_documents():
        chunks = await retrieve_context(message)
        context = format_context_for_prompt(chunks)
        async for chunk in rag_chain.astream(
            {"human_input": message, "history": langchain_history, "context": context},
            config={"metadata": {"user_email": user_email}},
        ):
            yield chunk
    else:
        async for chunk in chat_chain.astream(
            {"human_input": message, "history": langchain_history},
            config={"metadata": {"user_email": user_email}},
        ):
            yield chunk
