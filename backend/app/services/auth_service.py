import hashlib
from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_password,
)
from app.models.system import RefreshToken
from app.models.user import User
from app.schemas.auth import TokenResponse


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def login_user(
    db: AsyncSession,
    email: str,
    password: str,
) -> TokenResponse:

    result = await db.execute(
        select(User)
        .where(User.email == email)
        .with_for_update()
    )

    user = result.scalar_one_or_none()

    if not user or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password",
        )

    now = datetime.now(timezone.utc)

    # Check account lock
    if user.locked_until:
        if user.locked_until > now:
            raise HTTPException(
                status_code=423,
                detail="Account temporarily locked",
            )

        user.failed_login_attempts = 0
        user.locked_until = None

    # Verify password
    if not verify_password(password, user.password_hash):

        user.failed_login_attempts += 1

        if user.failed_login_attempts >= settings.MAX_LOGIN_ATTEMPTS:
            user.locked_until = now + timedelta(
                minutes=settings.ACCOUNT_LOCKOUT_MINUTES
            )

        await db.commit()

        if user.locked_until:
            raise HTTPException(
                status_code=423,
                detail="Account temporarily locked",
            )

        raise HTTPException(
            status_code=401,
            detail="Invalid email or password",
        )

    # Reset failed attempts after successful login
    user.failed_login_attempts = 0
    user.locked_until = None

    access_token = create_access_token(str(user.id))
    refresh_token = create_refresh_token(str(user.id))

    # Store refresh token hash
    token_record = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(refresh_token),
        expires_at=now + timedelta(
            days=settings.REFRESH_TOKEN_EXPIRE_DAYS
        ),
        revoked_at=None,
    )

    db.add(token_record)
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
    )

async def refresh_user_token(
    db: AsyncSession,
    refresh_token: str,
) -> TokenResponse:

    try:
        payload = decode_token(refresh_token, "refresh")
        user_id = UUID(payload["sub"])

    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired refresh token",
        )

    now = datetime.now(timezone.utc)

    result = await db.execute(
        select(RefreshToken)
        .where(
            RefreshToken.token_hash == hash_token(refresh_token),
            RefreshToken.user_id == user_id,
        )
        .with_for_update()
    )

    token_record = result.scalar_one_or_none()

    if (
        not token_record
        or token_record.revoked_at is not None
        or token_record.expires_at <= now
    ):
        raise HTTPException(
            status_code=401,
            detail="Refresh token is invalid or revoked",
        )

    user = await db.get(User, user_id)

    if (
        not user
        or not user.is_active
        or (user.locked_until and user.locked_until > now)
    ):
        raise HTTPException(
            status_code=401,
            detail="User account unavailable",
        )

    # Revoke old refresh token
    token_record.revoked_at = now

    # Generate new tokens
    access_token = create_access_token(str(user.id))
    new_refresh_token = create_refresh_token(str(user.id))

    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(new_refresh_token),
            expires_at=now + timedelta(
                days=settings.REFRESH_TOKEN_EXPIRE_DAYS
            ),
            revoked_at=None,
        )
    )

    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh_token,
    )


async def logout_user(
    db: AsyncSession,
    refresh_token: str,
):
    result = await db.execute(
        select(RefreshToken)
        .where(
            RefreshToken.token_hash == hash_token(refresh_token)
        )
        .with_for_update()
    )

    token_record = result.scalar_one_or_none()

    if token_record and token_record.revoked_at is None:
        token_record.revoked_at = datetime.now(timezone.utc)
        await db.commit()

    return {"message": "Logout successful"}