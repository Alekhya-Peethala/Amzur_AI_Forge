import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import httpx
import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import User


ALLOWED_DOMAINS = [d.strip() for d in settings.ALLOWED_DOMAINS.split(",")]

GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def _verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


def _is_allowed_domain(email: str) -> bool:
    domain = email.split("@")[-1].lower()
    return domain in ALLOWED_DOMAINS


def _create_token(user_id: uuid.UUID, email: str) -> str:
    payload = {
        "sub": str(user_id),
        "email": email,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


async def register_user(email: str, password: str, name: str, db: AsyncSession) -> User:
    if not _is_allowed_domain(email):
        raise HTTPException(
            status_code=403,
            detail={"error": "forbidden", "message": "Only Amzur and Stackyon employees can register"},
        )

    existing = await db.execute(select(User).where(User.email == email))
    existing_user = existing.scalar_one_or_none()

    if existing_user:
        # If user exists but has no password (e.g. Google OAuth user), set password
        if not existing_user.hashed_password:
            existing_user.hashed_password = _hash_password(password)
            if name:
                existing_user.name = name
            await db.commit()
            await db.refresh(existing_user)
            return existing_user
        raise HTTPException(
            status_code=409,
            detail={"error": "conflict", "message": "User already exists"},
        )

    user = User(
        id=uuid.uuid4(),
        email=email,
        hashed_password=_hash_password(password),
        name=name,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def authenticate_user(email: str, password: str, db: AsyncSession) -> tuple[User, str]:
    if not _is_allowed_domain(email):
        raise HTTPException(
            status_code=403,
            detail={"error": "forbidden", "message": "Only Amzur and Stackyon employees can log in"},
        )

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if not user or not user.hashed_password or not _verify_password(password, user.hashed_password):
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "message": "Invalid email or password"},
        )

    token = _create_token(user.id, user.email)
    return user, token


async def get_current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "message": "Not authenticated"},
        )

    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
        user_id = uuid.UUID(payload["sub"])
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError, KeyError, ValueError):
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "message": "Invalid or expired token"},
        )

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "message": "User not found"},
        )

    return user


async def google_exchange_code(code: str, db: AsyncSession) -> tuple[User, str]:
    """Exchange Google authorization code for user info, create/link user, return token."""
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise HTTPException(
            status_code=500,
            detail={"error": "config_error", "message": "Google OAuth not configured"},
        )

    async with httpx.AsyncClient() as client:
        token_resp = await client.post(GOOGLE_TOKEN_URL, data={
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
            "grant_type": "authorization_code",
        })

    if token_resp.status_code != 200:
        raise HTTPException(
            status_code=401,
            detail={"error": "oauth_error", "message": "Failed to exchange code with Google"},
        )

    tokens = token_resp.json()
    access_token = tokens.get("access_token")

    async with httpx.AsyncClient() as client:
        userinfo_resp = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )

    if userinfo_resp.status_code != 200:
        raise HTTPException(
            status_code=401,
            detail={"error": "oauth_error", "message": "Failed to get Google user info"},
        )

    profile = userinfo_resp.json()
    email = profile.get("email", "")
    google_id = profile.get("id", "")
    name = profile.get("name", "")
    picture = profile.get("picture", "")

    if not _is_allowed_domain(email):
        raise HTTPException(
            status_code=403,
            detail={"error": "forbidden", "message": "Only Amzur and Stackyon employees can sign in"},
        )

    # Check if user exists by google_id or email
    result = await db.execute(select(User).where(User.google_id == google_id))
    user = result.scalar_one_or_none()

    if not user:
        result = await db.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()

    if user:
        # Link/update existing user
        user.google_id = google_id
        if name and not user.name:
            user.name = name
        if picture:
            user.picture = picture
        await db.commit()
        await db.refresh(user)
    else:
        # Create new user
        user = User(
            id=uuid.uuid4(),
            email=email,
            google_id=google_id,
            name=name,
            picture=picture,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

    token = _create_token(user.id, user.email)
    return user, token
