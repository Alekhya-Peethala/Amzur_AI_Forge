from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.threads import router as threads_router
from app.database import engine
from app.models import Base


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        # Add hashed_password column if it doesn't exist on existing users table
        await conn.execute(text(
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS hashed_password VARCHAR(255)"
        ))
        # Create threads and messages tables if not exist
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


@app.get("/health")
async def health():
    return {"status": "ok"}
