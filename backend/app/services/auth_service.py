from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException, status

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)

from app.models.user import User
from app.models.refresh_token import RefreshToken
from app.services.audit_service import record_audit_log


def create_token_response(
    user: User,
    refresh_token: str,
) -> dict:

    return {
        "access_token": create_access_token(
            user.id,
            user.role,
        ),
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": (
            settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        ),
    }


def unauthorized():
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid email or password.",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def login(
    db: AsyncSession,
    email: str,
    password: str,
):

    now = datetime.now(timezone.utc)

    result = await db.execute(
        select(User)
        .where(User.email == email)
        .with_for_update()
    )

    user = result.scalar_one_or_none()

    if user is None:
        unauthorized()

    if not user.is_active:
        raise HTTPException(
            status_code=403,
            detail="This account is inactive.",
        )

    if user.locked_until is not None:

        if user.locked_until > now:

            remaining = max(
                1,
                int((user.locked_until - now).total_seconds()),
            )

            raise HTTPException(
                status_code=429,
                detail="Account temporarily locked. Please try again later.",
                headers={
                    "Retry-After": str(remaining),
                },
            )

        # Lockout period has expired.
        user.failed_login_attempts = 0
        user.locked_until = None

    if not verify_password(
        password,
        user.password_hash,
    ):

        user.failed_login_attempts += 1

        if (
            user.failed_login_attempts
            >= settings.MAX_LOGIN_ATTEMPTS
        ):

            user.locked_until = now + timedelta(
                minutes=settings.LOCKOUT_MINUTES
            )

            await db.commit()

            raise HTTPException(
                status_code=429,
                detail=(
                    "Too many failed attempts. "
                    "Account locked for 15 minutes."
                ),
                headers={
                    "Retry-After": str(
                        settings.LOCKOUT_MINUTES * 60
                    ),
                },
            )

        await db.commit()
        unauthorized()

    # Successful login resets failed attempts.
    user.failed_login_attempts = 0
    user.locked_until = None

    refresh_token = generate_refresh_token()

    refresh_record = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=now + timedelta(
            days=settings.REFRESH_TOKEN_EXPIRE_DAYS
        ),
    )

    db.add(refresh_record)

    await db.commit()

    return create_token_response(
        user,
        refresh_token,
    )


async def refresh_tokens(
    db: AsyncSession,
    raw_token: str,
):

    now = datetime.now(timezone.utc)

    token_hash = hash_refresh_token(raw_token)

    result = await db.execute(
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    )

    old_token = result.scalar_one_or_none()

    if old_token is None:
        unauthorized()

    if old_token.revoked_at is not None:

        # Reuse of an already-rotated token:
        # revoke the user's remaining active refresh tokens.
        await db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == old_token.user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

        await db.commit()
        unauthorized()

    if old_token.expires_at <= now:

        old_token.revoked_at = now
        await db.commit()
        unauthorized()

    user = await db.get(User, old_token.user_id)

    if user is None or not user.is_active:

        old_token.revoked_at = now
        await db.commit()
        unauthorized()

    # Rotate the old token.
    old_token.revoked_at = now

    new_token = generate_refresh_token()

    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(new_token),
            expires_at=now + timedelta(
                days=settings.REFRESH_TOKEN_EXPIRE_DAYS
            ),
        )
    )

    await db.commit()

    return create_token_response(
        user,
        new_token,
    )


async def logout(
    db: AsyncSession,
    user_id,
    raw_token: str,
):

    token_hash = hash_refresh_token(raw_token)

    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_hash,
            RefreshToken.user_id == user_id,
        )
    )

    token = result.scalar_one_or_none()

    if token is not None and token.revoked_at is None:

        token.revoked_at = datetime.now(timezone.utc)

        await db.commit()

    return {
        "message": "Successfully logged out."
    }


async def change_password(
    db: AsyncSession,
    user: User,
    current_password: str,
    new_password: str,
    ip_address: str | None = None,
    request_id: str | None = None,
):

    if not verify_password(
        current_password,
        user.password_hash,
    ):
        raise HTTPException(
            status_code=400,
            detail="Current password is incorrect.",
        )

    if verify_password(
        new_password,
        user.password_hash,
    ):
        raise HTTPException(
            status_code=400,
            detail="New password must differ from the current password.",
        )

    user.password_hash = hash_password(new_password)

    # Revoke all refresh tokens after password change.
    await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user.id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(
            revoked_at=datetime.now(timezone.utc)
        )
    )

    await record_audit_log(
        db,
        actor=user,
        module="Users",
        action="PASSWORD_CHANGE",
        entity_type="user",
        entity_id=user.id,
        description=f"Updated account password for {user.email}.",
        old_values={"credential": "password"},
        new_values={"credential": "password_updated"},
        ip_address=ip_address,
        request_id=request_id,
    )

    await db.commit()

    return {
        "message": "Password changed successfully. Please log in again."
    }


async def update_email(
    db: AsyncSession,
    user: User,
    new_email: str,
    current_password: str,
    ip_address: str | None = None,
    request_id: str | None = None,
):
    if not verify_password(
        current_password,
        user.password_hash,
    ):
        raise HTTPException(
            status_code=400,
            detail="Current password is incorrect.",
        )

    normalized = new_email.strip().lower()
    if normalized == user.email:
        raise HTTPException(
            status_code=400,
            detail="New email must differ from your current email.",
        )

    old_email = user.email
    user.email = normalized

    try:
        await db.flush()
        await record_audit_log(
            db,
            actor=user,
            module="Users",
            action="UPDATE",
            entity_type="user",
            entity_id=user.id,
            description=(
                f"Updated account email from {old_email} to {normalized}."
            ),
            old_values={"email": old_email},
            new_values={"email": normalized},
            ip_address=ip_address,
            request_id=request_id,
        )
        await db.commit()
        await db.refresh(user)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="An account with this email address already exists.",
        ) from exc
    except Exception:
        await db.rollback()
        raise

    return user


async def revoke_user_refresh_tokens(
    db: AsyncSession,
    user_id: UUID,
) -> None:
    """Revoke all active refresh tokens for a user within the active transaction."""
    await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=func.now())
    )