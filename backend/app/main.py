import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

from app.api.attachments import router as attachments_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.image_gen import router as image_gen_router
from app.api.rag import router as rag_router
from app.api.research import router as research_router
from app.api.research_mcp import router as research_mcp_router
from app.api.spreadsheet import router as spreadsheet_router
from app.api.sql import router as sql_router
from app.api.threads import router as threads_router
from app.api.tickets import router as tickets_router
from app.api.tictactoe import router as tictactoe_router
from app.config import settings
from app.database import engine
from app.models import Base

MAX_DB_RETRIES = 3
RETRY_DELAY_SECONDS = 3


async def _run_startup_migrations() -> None:
    """Run optional schema migrations with retry logic.

    These are idempotent ALTER TABLE IF NOT EXISTS statements.
    If they fail (e.g. DB sleeping, timeout), the app still starts —
    the columns likely already exist from a previous run.
    """
    migration_stmts = [
        (
            "Add hashed_password column",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS hashed_password VARCHAR(255)",
        ),
        (
            "Add indexing_status column",
            "ALTER TABLE attachments ADD COLUMN IF NOT EXISTS indexing_status VARCHAR(20)",
        ),
        (
            "Add chunk_count column",
            "ALTER TABLE attachments ADD COLUMN IF NOT EXISTS chunk_count INTEGER",
        ),
        (
            "Add source column to research_digests",
            "ALTER TABLE research_digests ADD COLUMN IF NOT EXISTS source VARCHAR(20) NOT NULL DEFAULT 'tool'",
        ),
    ]

    for attempt in range(1, MAX_DB_RETRIES + 1):
        try:
            print(f"[startup] DB migrations: attempt {attempt}/{MAX_DB_RETRIES}")
            async with engine.begin() as conn:
                for label, stmt in migration_stmts:
                    await conn.execute(text(stmt))

                # Check if generated_images needs recreation
                result = await conn.execute(text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'generated_images' AND column_name = 'model_name'"
                ))
                if result.fetchone() is None:
                    await conn.execute(text("DROP TABLE IF EXISTS generated_images CASCADE"))
                    print("[startup] Dropped outdated generated_images table (will be recreated)")

                # Create all tables if they don't exist
                await conn.run_sync(Base.metadata.create_all)

            print("[startup] DB migrations completed successfully")
            return
        except Exception as e:
            print(f"[startup] DB migration attempt {attempt}/{MAX_DB_RETRIES} failed: {type(e).__name__}: {e}")
            if attempt < MAX_DB_RETRIES:
                delay = RETRY_DELAY_SECONDS * attempt
                print(f"[startup] Retrying in {delay} seconds...")
                await asyncio.sleep(delay)

    print(
        f"[startup] WARNING: All {MAX_DB_RETRIES} migration attempts failed. "
        "App will start anyway — migrations are idempotent and likely already applied. "
        "Database operations may fail until connectivity is restored."
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure local directories exist
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    os.makedirs(settings.CHROMA_PERSIST_DIR, exist_ok=True)
    # Run DB migrations (graceful — won't crash app on failure)
    await _run_startup_migrations()

    print("[startup] Application startup complete")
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
app.include_router(spreadsheet_router, prefix="/api")
app.include_router(research_router, prefix="/api")
app.include_router(research_mcp_router, prefix="/api")
app.include_router(tictactoe_router, prefix="/api")
app.include_router(tickets_router, prefix="/api")


@app.get("/health")
async def health():
    return {"status": "ok"}
