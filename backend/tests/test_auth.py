import uuid
from types import SimpleNamespace

import pytest
import pytest_asyncio

from fastapi import HTTPException

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.security import hash_password, verify_password

from app.models import User, RefreshToken
from app.models.enums import UserRole

from app.services.auth_service import (
    login,
    logout,
    refresh_tokens,
)

from app.core.dependencies import require_roles


TEST_PASSWORD = "StrongTestPassword123!"


@pytest_asyncio.fixture
async def auth_user():

    engine = create_async_engine(
        settings.database_url,
        poolclass=NullPool,
        pool_pre_ping=True,
    )

    TestSessionLocal = async_sessionmaker(
        engine,
        expire_on_commit=False,
    )

    email = f"auth-test-{uuid.uuid4().hex}@example.test"

    user_id = None

    try:
        async with TestSessionLocal() as db:

            user = User(
                email=email,
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )

            db.add(user)
            await db.commit()

            user_id = user.id

        yield TestSessionLocal, email, user_id

    finally:

        if user_id is not None:

            async with TestSessionLocal() as db:

                await db.execute(
                    delete(RefreshToken).where(
                        RefreshToken.user_id == user_id
                    )
                )

                await db.execute(
                    delete(User).where(
                        User.id == user_id
                    )
                )

                await db.commit()

        await engine.dispose()


def test_password_hashing():

    password_hash = hash_password(TEST_PASSWORD)

    assert password_hash != TEST_PASSWORD

    assert verify_password(
        TEST_PASSWORD,
        password_hash,
    )

    assert not verify_password(
        "WrongPassword123!",
        password_hash,
    )


@pytest.mark.asyncio
async def test_login_and_refresh_rotation(auth_user):

    session_factory, email, _ = auth_user

    async with session_factory() as db:

        tokens = await login(
            db,
            email,
            TEST_PASSWORD,
        )

        assert tokens["access_token"]
        assert tokens["refresh_token"]

        old_refresh_token = tokens["refresh_token"]

        refreshed = await refresh_tokens(
            db,
            old_refresh_token,
        )

        assert refreshed["access_token"]

        assert (
            refreshed["refresh_token"]
            != old_refresh_token
        )

        with pytest.raises(HTTPException) as exc:

            await refresh_tokens(
                db,
                old_refresh_token,
            )

        assert exc.value.status_code == 401

        with pytest.raises(HTTPException) as exc:

            await refresh_tokens(
                db,
                refreshed["refresh_token"],
            )

        assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_refresh_token(auth_user):

    session_factory, email, user_id = auth_user

    async with session_factory() as db:

        tokens = await login(
            db,
            email,
            TEST_PASSWORD,
        )

        result = await logout(
            db,
            user_id,
            tokens["refresh_token"],
        )

        assert result["message"] == "Successfully logged out."

        with pytest.raises(HTTPException) as exc:

            await refresh_tokens(
                db,
                tokens["refresh_token"],
            )

        assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_account_lockout_after_five_failed_attempts(auth_user):

    session_factory, email, _ = auth_user

    async with session_factory() as db:

        for _ in range(4):

            with pytest.raises(HTTPException) as exc:

                await login(
                    db,
                    email,
                    "IncorrectPassword123!",
                )

            assert exc.value.status_code == 401

        with pytest.raises(HTTPException) as exc:

            await login(
                db,
                email,
                "IncorrectPassword123!",
            )

        assert exc.value.status_code == 429

        with pytest.raises(HTTPException) as exc:

            await login(
                db,
                email,
                TEST_PASSWORD,
            )

        assert exc.value.status_code == 429


@pytest.mark.asyncio
async def test_admin_role_allowed():

    checker = require_roles(UserRole.ADMIN)

    user = SimpleNamespace(
        role=UserRole.ADMIN
    )

    result = await checker(user)

    assert result is user


@pytest.mark.asyncio
async def test_dispatcher_denied_admin_only_permission():

    checker = require_roles(UserRole.ADMIN)

    user = SimpleNamespace(
        role=UserRole.DISPATCHER
    )

    with pytest.raises(HTTPException) as exc:

        await checker(user)

    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_driver_denied_admin_only_permission():

    checker = require_roles(UserRole.ADMIN)

    user = SimpleNamespace(
        role=UserRole.DRIVER
    )

    with pytest.raises(HTTPException) as exc:

        await checker(user)

    assert exc.value.status_code == 403