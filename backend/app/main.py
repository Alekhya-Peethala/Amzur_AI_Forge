import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.attachments import router as attachments_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.image_gen import router as image_gen_router
from app.api.rag import router as rag_router
from app.api.sql import router as sql_router
from app.api.threads import router as threads_router
from app.config import settings
from app.database import engine
from app.models import Base


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure upload directory exists
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    # Ensure ChromaDB directory exists
    os.makedirs(settings.CHROMA_PERSIST_DIR, exist_ok=True)

    async with engine.begin() as conn:
        # Add hashed_password column if it doesn't exist on existing users table
        await conn.execute(text(
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS hashed_password VARCHAR(255)"
        ))
        # Ensure generated_images table has all required columns
        # (recreate if schema is outdated)
        result = await conn.execute(text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'generated_images' AND column_name = 'model_name'"
        ))
        if result.fetchone() is None:
            await conn.execute(text("DROP TABLE IF EXISTS generated_images CASCADE"))
        # Add RAG columns to attachments table
        await conn.execute(text(
            "ALTER TABLE attachments ADD COLUMN IF NOT EXISTS indexing_status VARCHAR(20)"
        ))
        await conn.execute(text(
            "ALTER TABLE attachments ADD COLUMN IF NOT EXISTS chunk_count INTEGER"
        ))
        # Create all tables if not exist
        await conn.run_sync(Base.metadata.create_all)
    yield


app = FastAPI(title="Amzur AI Chat", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5174"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/api")
app.include_router(chat_router, prefix="/api")
app.include_router(threads_router, prefix="/api")
app.include_router(attachments_router, prefix="/api")
app.include_router(image_gen_router, prefix="/api")
app.include_router(rag_router, prefix="/api")
app.include_router(sql_router, prefix="/api")


@app.get("/health")
async def health():
    return {"status": "ok"}
