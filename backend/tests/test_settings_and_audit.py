import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.config import settings
from app.core.security import hash_password
from app.database import Base, get_db
from app.main import app
from app.models.system import AuditLog, RefreshToken, Setting
from app.models.user import User, UserRole
from app.services.audit_service import sanitize_audit_payload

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


async def _snapshot_settings(
    session_factory,
) -> dict[str, tuple[dict, uuid.UUID | None]]:
    async with session_factory() as session:
        rows = (await session.execute(select(Setting))).scalars().all()
        return {row.key: (dict(row.value), row.updated_by) for row in rows}


async def _restore_settings_and_cleanup(
    session_factory,
    *,
    user_ids: list[uuid.UUID],
    entity_ids: list[uuid.UUID],
    initial_settings: dict[str, tuple[dict, uuid.UUID | None]] | None = None,
) -> None:
    async with session_factory() as session:
        if user_ids or entity_ids:
            if user_ids:
                await session.execute(
                    delete(AuditLog).where(AuditLog.user_id.in_(user_ids))
                )
            if entity_ids:
                await session.execute(
                    delete(AuditLog).where(AuditLog.entity_id.in_(entity_ids))
                )

        if initial_settings is not None:
            current_rows = (await session.execute(select(Setting))).scalars().all()
            for row in current_rows:
                if row.key not in initial_settings:
                    await session.execute(
                        delete(AuditLog).where(AuditLog.entity_id == row.id)
                    )
                    await session.delete(row)
                else:
                    orig_val, orig_by = initial_settings[row.key]
                    row.value = orig_val
                    row.updated_by = orig_by

        if user_ids:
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


def test_settings_defaults_rbac_validation_persistence_and_audit():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        admin_email = f"set-adm-{suffix}@swift.example"
        mgr_email = f"set-mgr-{suffix}@swift.example"
        agt_email = f"set-agt-{suffix}@swift.example"

        async with _test_client_with_clean_db() as (client, session_factory):
            initial_settings = await _snapshot_settings(session_factory)
            admin_id = await _create_user(session_factory, admin_email, UserRole.ADMIN)
            mgr_id = await _create_user(session_factory, mgr_email, UserRole.MANAGER)
            agt_id = await _create_user(session_factory, agt_email, UserRole.AGENT)

            try:
                # Unauthenticated blocked
                assert (await client.get("/api/settings")).status_code == 401

                # Manager and Agent cannot read or modify settings
                for role_email in (mgr_email, agt_email):
                    tok = await _login(client, role_email)
                    hdr = {"Authorization": f"Bearer {tok['access_token']}"}
                    assert (
                        await client.get("/api/settings", headers=hdr)
                    ).status_code == 403
                    assert (
                        await client.patch(
                            "/api/settings",
                            headers=hdr,
                            json={
                                "regional_settings": {
                                    "timezone": "UTC",
                                    "default_country_code": "+1",
                                }
                            },
                        )
                    ).status_code == 403

                admin_tok = await _login(client, admin_email)
                adm_hdr = {"Authorization": f"Bearer {admin_tok['access_token']}"}

                # Admin retrieves defaults (idempotent)
                get_resp = await client.get("/api/settings", headers=adm_hdr)
                assert get_resp.status_code == 200, get_resp.text
                defaults = get_resp.json()
                assert defaults["priority_limits"]["vip_min_order_value"] == 5000.0
                assert defaults["priority_limits"]["high_min_order_value"] == 1000.0
                assert defaults["priority_limits"]["lookback_days"] == 90
                assert defaults["complaint_service_times"]["high"] == {
                    "first_response_hours": 2,
                    "resolution_hours": 24,
                }
                assert defaults["complaint_service_times"]["medium"] == {
                    "first_response_hours": 8,
                    "resolution_hours": 72,
                }
                assert defaults["complaint_service_times"]["low"] == {
                    "first_response_hours": 24,
                    "resolution_hours": 168,
                }

                # Count audit logs before invalid updates
                async with session_factory() as session:
                    before_invalid_count = int(
                        await session.scalar(
                            select(func.count())
                            .select_from(AuditLog)
                            .where(AuditLog.user_id == admin_id)
                        )
                        or 0
                    )

                # Invalid settings rejected with 422 and produce NO audit records
                invalid_payloads = [
                    {
                        "regional_settings": {
                            "timezone": "Invalid/Zone",
                            "default_country_code": "+91",
                        }
                    },
                    {
                        "regional_settings": {
                            "timezone": "UTC",
                            "default_country_code": "91",
                        }
                    },
                    {
                        "priority_limits": {
                            "vip_min_order_value": 1000,
                            "high_min_order_value": 2000,
                            "lookback_days": 90,
                        }
                    },
                    {
                        "complaint_service_times": {
                            "high": {
                                "first_response_hours": 10,
                                "resolution_hours": 5,
                            },
                            "medium": {
                                "first_response_hours": 8,
                                "resolution_hours": 72,
                            },
                            "low": {
                                "first_response_hours": 24,
                                "resolution_hours": 168,
                            },
                        }
                    },
                    {
                        "categories": {
                            "complaint_categories": [],
                            "customer_categories": ["Enterprise"],
                        }
                    },
                ]
                for bad_payload in invalid_payloads:
                    bad_resp = await client.patch(
                        "/api/settings", headers=adm_hdr, json=bad_payload
                    )
                    assert bad_resp.status_code == 422

                async with session_factory() as session:
                    after_invalid_count = int(
                        await session.scalar(
                            select(func.count())
                            .select_from(AuditLog)
                            .where(AuditLog.user_id == admin_id)
                        )
                        or 0
                    )
                assert after_invalid_count == before_invalid_count

                # Valid settings update persists and records audit logs
                update_resp = await client.patch(
                    "/api/settings",
                    headers=adm_hdr,
                    json={
                        "regional_settings": {
                            "timezone": "UTC",
                            "default_country_code": "+44",
                        },
                        "priority_limits": {
                            "vip_min_order_value": 7500,
                            "high_min_order_value": 1500,
                            "lookback_days": 60,
                        },
                    },
                )
                assert update_resp.status_code == 200, update_resp.text

                persisted_resp = await client.get("/api/settings", headers=adm_hdr)
                assert persisted_resp.status_code == 200
                persisted = persisted_resp.json()
                assert persisted["regional_settings"]["timezone"] == "UTC"
                assert persisted["regional_settings"]["default_country_code"] == "+44"
                assert persisted["priority_limits"]["vip_min_order_value"] == 7500.0
                assert persisted["priority_limits"]["lookback_days"] == 60

                # Verify audit records contain previous & updated values
                audit_resp = await client.get(
                    "/api/audit-logs",
                    headers=adm_hdr,
                    params={"user_id": str(admin_id), "entity_type": "setting"},
                )
                assert audit_resp.status_code == 200
                audit_items = audit_resp.json()["items"]
                assert len(audit_items) >= 2
                by_section = {
                    item["new_values"]["section"]: item for item in audit_items
                }
                assert by_section["regional_settings"]["old_values"]["timezone"] == (
                    defaults["regional_settings"]["timezone"]
                )
                assert (
                    by_section["regional_settings"]["new_values"]["timezone"] == "UTC"
                )
                assert (
                    by_section["priority_limits"]["new_values"]["vip_min_order_value"]
                    == 7500.0
                )
            finally:
                await _restore_settings_and_cleanup(
                    session_factory,
                    user_ids=[admin_id, mgr_id, agt_id],
                    entity_ids=[],
                    initial_settings=initial_settings,
                )

    asyncio.run(scenario())


def test_user_audit_logs_rbac_filtering_pagination_and_sanitization():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        admin_email = f"aud-adm-{suffix}@swift.example"
        mgr_email = f"aud-mgr-{suffix}@swift.example"
        agt_email = f"aud-agt-{suffix}@swift.example"
        target_email = f"aud-target-{suffix}@swift.example"

        async with _test_client_with_clean_db() as (client, session_factory):
            admin_id = await _create_user(session_factory, admin_email, UserRole.ADMIN)
            mgr_id = await _create_user(session_factory, mgr_email, UserRole.MANAGER)
            agt_id = await _create_user(session_factory, agt_email, UserRole.AGENT)
            created_ids = [admin_id, mgr_id, agt_id]

            try:
                admin_tok = await _login(client, admin_email)
                adm_hdr = {"Authorization": f"Bearer {admin_tok['access_token']}"}
                mgr_tok = await _login(client, mgr_email)
                mgr_hdr = {"Authorization": f"Bearer {mgr_tok['access_token']}"}
                agt_tok = await _login(client, agt_email)
                agt_hdr = {"Authorization": f"Bearer {agt_tok['access_token']}"}

                # Create user -> generates user.created audit log without password
                c_resp = await client.post(
                    "/api/users",
                    headers=adm_hdr,
                    json={
                        "email": target_email,
                        "password": TEST_PASSWORD,
                        "role": "agent",
                    },
                )
                assert c_resp.status_code == 201
                target_id = uuid.UUID(c_resp.json()["id"])
                created_ids.append(target_id)

                # Failed update (duplicate email) must not add an audit log
                dup_resp = await client.patch(
                    f"/api/users/{target_id}",
                    headers=adm_hdr,
                    json={"email": mgr_email},
                )
                assert dup_resp.status_code == 409

                # Update role -> user.role_updated
                r_resp = await client.patch(
                    f"/api/users/{target_id}/role",
                    headers=adm_hdr,
                    json={"role": "manager"},
                )
                assert r_resp.status_code == 200

                # Deactivate -> user.deactivated, Reactivate -> user.activated
                d_resp = await client.patch(
                    f"/api/users/{target_id}/status",
                    headers=adm_hdr,
                    json={"is_active": False},
                )
                assert d_resp.status_code == 200
                a_resp = await client.patch(
                    f"/api/users/{target_id}/status",
                    headers=adm_hdr,
                    json={"is_active": True},
                )
                assert a_resp.status_code == 200

                # Lock target user and unlock -> user.unlocked
                for _ in range(5):
                    await client.post(
                        "/api/auth/login",
                        json={"email": target_email, "password": "WrongPassword!9"},
                    )
                u_resp = await client.patch(
                    f"/api/users/{target_id}",
                    headers=adm_hdr,
                    json={"unlock_account": True},
                )
                assert u_resp.status_code == 200

                # Admin and Manager can view team audit logs & filter by user/date
                adm_logs = await client.get(
                    "/api/audit-logs",
                    headers=adm_hdr,
                    params={"user_id": str(admin_id), "page": 1, "page_size": 2},
                )
                assert adm_logs.status_code == 200
                adm_data = adm_logs.json()
                assert adm_data["total"] == 5
                assert len(adm_data["items"]) == 2
                assert adm_data["total_pages"] == 3
                # Newest first: user.unlocked should be first
                assert adm_data["items"][0]["action"] == "user.unlocked"

                # Manager can view team audit logs and filter by action + date
                today_str = datetime.now(timezone.utc).date().isoformat()
                tomorrow_str = (
                    datetime.now(timezone.utc).date() + timedelta(days=1)
                ).isoformat()
                mgr_logs = await client.get(
                    "/api/audit-logs",
                    headers=mgr_hdr,
                    params={
                        "user_email": admin_email,
                        "action": "user.role_updated",
                        "entity_type": "user",
                        "date_from": today_str,
                        "date_to": tomorrow_str,
                    },
                )
                assert mgr_logs.status_code == 200
                mgr_items = mgr_logs.json()["items"]
                assert len(mgr_items) == 1
                assert mgr_items[0]["old_values"] == {"role": "agent"}
                assert mgr_items[0]["new_values"] == {"role": "manager"}

                # Sensitive info excluded from all audit records
                all_adm_logs = await client.get(
                    "/api/audit-logs",
                    headers=adm_hdr,
                    params={"user_id": str(admin_id), "page_size": 20},
                )
                raw_text = all_adm_logs.text.lower()
                assert TEST_PASSWORD.lower() not in raw_text
                assert "password_hash" not in raw_text
                assert "refresh_token" not in raw_text

                # Agent cannot access other users' audit logs
                agt_forbidden = await client.get(
                    "/api/audit-logs",
                    headers=agt_hdr,
                    params={"user_id": str(admin_id)},
                )
                assert agt_forbidden.status_code == 403

                agt_own = await client.get("/api/audit-logs", headers=agt_hdr)
                assert agt_own.status_code == 200
                for item in agt_own.json()["items"]:
                    assert item["user_id"] == str(agt_id)

                # Audit logs cannot be edited or deleted through API
                if mgr_items:
                    log_id = mgr_items[0]["id"]
                    assert (
                        await client.delete(
                            f"/api/audit-logs/{log_id}", headers=adm_hdr
                        )
                    ).status_code in (404, 405)
                    assert (
                        await client.patch(
                            f"/api/audit-logs/{log_id}",
                            headers=adm_hdr,
                            json={"action": "tampered"},
                        )
                    ).status_code in (404, 405)
            finally:
                await _restore_settings_and_cleanup(
                    session_factory,
                    user_ids=created_ids,
                    entity_ids=created_ids,
                    initial_settings=None,
                )

    asyncio.run(scenario())


def test_audit_sanitization_strips_sensitive_keys():
    cleaned = sanitize_audit_payload(
        {
            "email": "user@swift.example",
            "password": "PlaintextPassword1!",
            "password_hash": "argon2hash",
            "refresh_token": "tok123",
            "nested": {
                "jwt_secret": "shh",
                "role": UserRole.MANAGER,
            },
        }
    )
    assert cleaned == {
        "email": "user@swift.example",
        "nested": {"role": "manager"},
    }
