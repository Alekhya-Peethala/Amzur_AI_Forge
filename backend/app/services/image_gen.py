"""Image generation service using Gemini Imagen via LiteLLM proxy."""

import base64
import uuid
from io import BytesIO

from openai import OpenAIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import openai_client
from app.config import settings
from app.models import GeneratedImage, Message
from app.storage import upload_file


def is_image_generation_request(message: str) -> bool:
    """Detect if a user message is requesting image generation.

    Uses keyword heuristics to identify image generation intent.
    """
    msg_lower = message.lower().strip()

    # Explicit generation triggers
    explicit_prefixes = [
        "generate an image",
        "generate image",
        "create an image",
        "create image",
        "draw ",
        "draw me ",
        "make an image",
        "make image",
        "generate a picture",
        "create a picture",
        "generate a photo",
        "create a photo",
        "paint ",
        "illustrate ",
        "/imagine ",
    ]
    for prefix in explicit_prefixes:
        if msg_lower.startswith(prefix):
            return True

    # Pattern: verb + noun for image generation
    gen_verbs = ["generate", "create", "make", "draw", "paint", "design", "produce", "want", "need", "give me", "show me", "get me"]
    gen_nouns = ["image", "picture", "photo", "illustration", "artwork", "painting", "portrait", "visual"]

    has_verb = any(v in msg_lower for v in gen_verbs)
    has_noun = any(n in msg_lower for n in gen_nouns)

    if has_verb and has_noun:
        return True

    return False


def extract_image_prompt(message: str) -> str:
    """Extract the image generation prompt from the user's message.

    Strips common prefixes to get the core description.
    """
    msg = message.strip()
    prefixes_to_strip = [
        "generate an image of ",
        "generate an image: ",
        "generate image of ",
        "generate image: ",
        "create an image of ",
        "create an image: ",
        "create image of ",
        "create image: ",
        "draw me ",
        "draw ",
        "make an image of ",
        "make image of ",
        "generate a picture of ",
        "create a picture of ",
        "generate a photo of ",
        "create a photo of ",
        "paint ",
        "illustrate ",
        "/imagine ",
    ]

    msg_lower = msg.lower()
    for prefix in prefixes_to_strip:
        if msg_lower.startswith(prefix):
            return msg[len(prefix):].strip()

    return msg


async def generate_image(
    prompt: str,
    user_email: str,
) -> bytes:
    """Call the Imagen model via LiteLLM proxy to generate an image.

    Returns raw PNG bytes.
    Raises OpenAIError or Exception on failure.
    """
    response = openai_client.images.generate(
        model=settings.IMAGE_GEN_MODEL,
        prompt=prompt,
        n=1,
        size="1024x1024",
        response_format="b64_json",
        user=user_email,
        extra_body={
            "metadata": {
                "application": settings.APP_NAME,
                "environment": settings.ENVIRONMENT,
            }
        },
    )

    b64_data = response.data[0].b64_json
    return base64.b64decode(b64_data)


async def save_generated_image(
    db: AsyncSession,
    user_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    prompt: str,
    image_bytes: bytes,
) -> GeneratedImage:
    """Upload generated image to Supabase Storage and persist metadata to DB."""
    # Generate unique filename
    file_id = uuid.uuid4().hex[:12]
    file_name = f"generated_{file_id}.png"

    # Upload to Supabase Storage under generated/<user_id>/<thread_id>/
    storage_path = f"generated/{user_id}/{thread_id}/{file_name}"
    await upload_file(storage_path, image_bytes, "image/png")

    file_size = len(image_bytes)

    # Try to get dimensions
    width, height = None, None
    try:
        from PIL import Image
        img = Image.open(BytesIO(image_bytes))
        width, height = img.size
    except Exception:
        pass

    record = GeneratedImage(
        user_id=user_id,
        thread_id=thread_id,
        message_id=message_id,
        prompt=prompt,
        model_name=settings.IMAGE_GEN_MODEL,
        storage_path=storage_path,
        file_name=file_name,
        mime_type="image/png",
        file_size=file_size,
        width=width,
        height=height,
        generation_status="completed",
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record
