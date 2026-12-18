import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.config import settings
from app.core.security import hash_password
from app.database import Base, get_db
from app.main import app
from app.models.system import AuditLog, RefreshToken
from app.models.user import User, UserRole
from app.services.user_service import _ensure_not_last_active_admin

TEST_PASSWORD = "SwiftTest@2026!"


@asynccontextmanager
async def _test_client_with_clean_db():
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )

    async def override_get_db():
        async with session_factory() as session:
            yield session

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            yield client, session_factory
    finally:
        app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


async def _create_user(session_factory, email: str, role: UserRole) -> uuid.UUID:
    user_id = uuid.uuid4()
    async with session_factory() as session:
        session.add(
            User(
                id=user_id,
                email=email,
                password_hash=hash_password(TEST_PASSWORD),
                role=role,
                is_active=True,
            )
        )
        await session.commit()
    return user_id


async def _cleanup_users(session_factory, user_ids: list[uuid.UUID]) -> None:
    if not user_ids:
        return
    async with session_factory() as session:
        await session.execute(
            delete(AuditLog).where(
                (AuditLog.user_id.in_(user_ids)) | (AuditLog.entity_id.in_(user_ids))
            )
        )
        await session.execute(
            delete(RefreshToken).where(RefreshToken.user_id.in_(user_ids))
        )
        await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()


async def _login(
    client: httpx.AsyncClient, email: str, password: str = TEST_PASSWORD
) -> dict:
    response = await client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_auth_refresh_rotation_and_logout():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        email = f"auth-user-{suffix}@swift.example"

        async with _test_client_with_clean_db() as (client, session_factory):
            user_id = await _create_user(session_factory, email, UserRole.AGENT)
            try:
                tokens = await _login(client, email)
                access_token = tokens["access_token"]
                refresh_token = tokens["refresh_token"]

                me_resp = await client.get(
                    "/api/auth/me",
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                assert me_resp.status_code == 200
                profile = me_resp.json()
                assert profile["email"] == email
                assert profile["role"] == "agent"
                assert "password_hash" not in profile

                # Refresh rotates token and invalidates the previous refresh token
                refresh_resp = await client.post(
                    "/api/auth/refresh",
                    json={"refresh_token": refresh_token},
                )
                assert refresh_resp.status_code == 200
                rotated = refresh_resp.json()
                assert rotated["refresh_token"] != refresh_token

                replay_resp = await client.post(
                    "/api/auth/refresh",
                    json={"refresh_token": refresh_token},
                )
                assert replay_resp.status_code == 401

                # Logout revokes the rotated refresh token
                logout_resp = await client.post(
                    "/api/auth/logout",
                    json={"refresh_token": rotated["refresh_token"]},
                )
                assert logout_resp.status_code == 200

                post_logout_refresh = await client.post(
                    "/api/auth/refresh",
                    json={"refresh_token": rotated["refresh_token"]},
                )
                assert post_logout_refresh.status_code == 401
            finally:
                await _cleanup_users(session_factory, [user_id])

    asyncio.run(scenario())


def test_rbac_blocks_non_admin_user_management():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        manager_email = f"mgr-{suffix}@swift.example"
        agent_email = f"agt-{suffix}@swift.example"

        async with _test_client_with_clean_db() as (client, session_factory):
            manager_id = await _create_user(
                session_factory, manager_email, UserRole.MANAGER
            )
            agent_id = await _create_user(
                session_factory, agent_email, UserRole.AGENT
            )
            try:
                unauth_resp = await client.get("/api/users")
                assert unauth_resp.status_code == 401

                for role_email in (manager_email, agent_email):
                    tokens = await _login(client, role_email)
                    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

                    list_resp = await client.get("/api/users", headers=headers)
                    assert list_resp.status_code == 403

                    create_resp = await client.post(
                        "/api/users",
                        headers=headers,
                        json={
                            "email": f"blocked-{suffix}@swift.example",
                            "password": TEST_PASSWORD,
                            "role": "agent",
                        },
                    )
                    assert create_resp.status_code == 403

                    status_resp = await client.patch(
                        f"/api/users/{agent_id}/status",
                        headers=headers,
                        json={"is_active": False},
                    )
                    assert status_resp.status_code == 403
            finally:
                await _cleanup_users(session_factory, [manager_id, agent_id])

    asyncio.run(scenario())


def test_admin_user_management_crud_filters_and_lockout_unlock():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        admin_email = f"adm-{suffix}@swift.example"
        managed_email = f"managed-{suffix}@swift.example"
        updated_email = f"updated-{suffix}@swift.example"

        async with _test_client_with_clean_db() as (client, session_factory):
            admin_id = await _create_user(
                session_factory, admin_email, UserRole.ADMIN
            )
            created_ids = [admin_id]
            try:
                admin_tokens = await _login(client, admin_email)
                headers = {"Authorization": f"Bearer {admin_tokens['access_token']}"}

                # Create user
                create_resp = await client.post(
                    "/api/users",
                    headers=headers,
                    json={
                        "email": managed_email,
                        "password": TEST_PASSWORD,
                        "role": "agent",
                        "is_active": True,
                    },
                )
                assert create_resp.status_code == 201, create_resp.text
                created_user = create_resp.json()
                created_user_id = uuid.UUID(created_user["id"])
                created_ids.append(created_user_id)
                assert created_user["email"] == managed_email
                assert created_user["role"] == "agent"
                assert created_user["is_active"] is True
                assert "password_hash" not in created_user
                assert "refresh_token" not in created_user

                # Duplicate email rejected
                dup_resp = await client.post(
                    "/api/users",
                    headers=headers,
                    json={
                        "email": managed_email.upper(),
                        "password": TEST_PASSWORD,
                        "role": "agent",
                    },
                )
                assert dup_resp.status_code == 409

                # Weak password rejected
                weak_resp = await client.post(
                    "/api/users",
                    headers=headers,
                    json={
                        "email": f"weak-{suffix}@swift.example",
                        "password": "short",
                        "role": "agent",
                    },
                )
                assert weak_resp.status_code == 422

                # Search and filter
                list_resp = await client.get(
                    "/api/users",
                    headers=headers,
                    params={
                        "search": f"managed-{suffix}",
                        "role": "agent",
                        "is_active": True,
                    },
                )
                assert list_resp.status_code == 200
                list_data = list_resp.json()
                assert list_data["total"] == 1
                assert list_data["items"][0]["id"] == str(created_user_id)
                assert "password_hash" not in list_data["items"][0]

                # Update role and email
                patch_resp = await client.patch(
                    f"/api/users/{created_user_id}",
                    headers=headers,
                    json={"email": updated_email, "role": "manager"},
                )
                assert patch_resp.status_code == 200
                assert patch_resp.json()["email"] == updated_email
                assert patch_resp.json()["role"] == "manager"

                # Trigger lockout (5 failed attempts) then unlock via admin API
                for _ in range(5):
                    await client.post(
                        "/api/auth/login",
                        json={"email": updated_email, "password": "WrongPassword!9"},
                    )

                locked_login = await client.post(
                    "/api/auth/login",
                    json={"email": updated_email, "password": TEST_PASSWORD},
                )
                assert locked_login.status_code == 423

                unlock_resp = await client.patch(
                    f"/api/users/{created_user_id}",
                    headers=headers,
                    json={"unlock_account": True},
                )
                assert unlock_resp.status_code == 200
                assert unlock_resp.json()["locked_until"] is None
                assert unlock_resp.json()["failed_login_attempts"] == 0

                # Log in as unlocked user, then deactivate and confirm token revocation
                managed_tokens = await _login(client, updated_email)
                deactivate_resp = await client.patch(
                    f"/api/users/{created_user_id}/status",
                    headers=headers,
                    json={"is_active": False},
                )
                assert deactivate_resp.status_code == 200
                assert deactivate_resp.json()["is_active"] is False

                revoked_refresh = await client.post(
                    "/api/auth/refresh",
                    json={"refresh_token": managed_tokens["refresh_token"]},
                )
                assert revoked_refresh.status_code == 401

                # Reactivate user
                reactivate_resp = await client.patch(
                    f"/api/users/{created_user_id}/status",
                    headers=headers,
                    json={"is_active": True},
                )
                assert reactivate_resp.status_code == 200
                assert reactivate_resp.json()["is_active"] is True

                # Admin cannot deactivate themselves
                self_deactivate = await client.patch(
                    f"/api/users/{admin_id}/status",
                    headers=headers,
                    json={"is_active": False},
                )
                assert self_deactivate.status_code == 400
            finally:
                await _cleanup_users(session_factory, created_ids)

    asyncio.run(scenario())


def test_last_active_admin_cannot_be_deactivated_or_demoted():
    admin_user = User(
        id=uuid.uuid4(),
        email="sole-admin@swift.example",
        password_hash="hashed",
        role=UserRole.ADMIN,
        is_active=True,
        failed_login_attempts=0,
        locked_until=datetime.now(timezone.utc) + timedelta(minutes=10),
    )

    mock_scalars = MagicMock()
    mock_scalars.all.return_value = []
    mock_result = MagicMock()
    mock_result.scalars.return_value = mock_scalars

    mock_db = AsyncMock(spec=AsyncSession)
    mock_db.execute.return_value = mock_result

    with pytest.raises(HTTPException) as deactivate_exc:
        asyncio.run(
            _ensure_not_last_active_admin(
                mock_db, admin_user, UserRole.ADMIN, False
            )
        )
    assert deactivate_exc.value.status_code == 400
    assert "last active administrator" in deactivate_exc.value.detail

    with pytest.raises(HTTPException) as demote_exc:
        asyncio.run(
            _ensure_not_last_active_admin(
                mock_db, admin_user, UserRole.MANAGER, True
            )
        )
    assert demote_exc.value.status_code == 400
    assert "last active administrator" in demote_exc.value.detail
