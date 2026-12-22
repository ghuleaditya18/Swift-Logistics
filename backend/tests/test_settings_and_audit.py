from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings as app_config
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import AuditLog, Driver, Order, RefreshToken, Settings, User
from app.models.enums import UserRole
from app.services.audit_service import record_audit_log
from app.services.settings_service import AUDITED_SETTINGS_FIELDS


TEST_PASSWORD = "StrongTestPassword123!"


@pytest_asyncio.fixture
async def settings_test_env():
    engine = create_async_engine(
        app_config.database_url,
        poolclass=NullPool,
        pool_pre_ping=True,
    )

    SessionLocal = async_sessionmaker(
        engine,
        expire_on_commit=False,
    )

    async def override_get_db():
        async with SessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db

    admin_id = None
    dispatcher_id = None
    driver_id = None
    original_settings_snapshot = None
    settings_existed = False

    extra_user_ids: list[uuid.UUID] = []
    extra_entity_ids: list[uuid.UUID] = []

    admin_email = f"settings-admin-{uuid.uuid4().hex[:8]}@swiftlogistics.com"
    dispatcher_email = f"settings-disp-{uuid.uuid4().hex[:8]}@swiftlogistics.com"
    driver_email = f"settings-drv-{uuid.uuid4().hex[:8]}@swiftlogistics.com"

    try:
        async with SessionLocal() as db:
            existing = await db.scalar(
                select(Settings).where(Settings.singleton_key == 1)
            )
            if existing is not None:
                settings_existed = True
                original_settings_snapshot = {
                    field: getattr(existing, field)
                    for field in AUDITED_SETTINGS_FIELDS
                }

            admin = User(
                email=admin_email,
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                email=dispatcher_email,
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            driver = User(
                email=driver_email,
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )

            db.add_all([admin, dispatcher, driver])
            await db.commit()

            admin_id = admin.id
            dispatcher_id = dispatcher.id
            driver_id = driver.id

        tokens = {
            "admin": create_access_token(
                user_id=admin_id,
                role=UserRole.ADMIN,
            ),
            "dispatcher": create_access_token(
                user_id=dispatcher_id,
                role=UserRole.DISPATCHER,
            ),
            "driver": create_access_token(
                user_id=driver_id,
                role=UserRole.DRIVER,
            ),
        }

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            yield {
                "client": client,
                "session_factory": SessionLocal,
                "tokens": tokens,
                "admin_id": admin_id,
                "admin_email": admin_email,
                "dispatcher_id": dispatcher_id,
                "dispatcher_email": dispatcher_email,
                "driver_id": driver_id,
                "driver_email": driver_email,
                "extra_user_ids": extra_user_ids,
                "extra_entity_ids": extra_entity_ids,
            }

    finally:
        app.dependency_overrides.pop(get_db, None)

        async with SessionLocal() as db:
            user_ids = [
                uid
                for uid in (admin_id, dispatcher_id, driver_id, *extra_user_ids)
                if uid is not None
            ]
            entity_ids = [*user_ids, *extra_entity_ids]
            if user_ids:
                await db.execute(
                    delete(AuditLog).where(
                        or_(
                            AuditLog.user_id.in_(user_ids),
                            AuditLog.entity_id.in_(entity_ids),
                        )
                    )
                )
                await db.execute(
                    delete(RefreshToken).where(
                        RefreshToken.user_id.in_(user_ids)
                    )
                )
                await db.execute(
                    delete(Driver).where(Driver.user_id.in_(user_ids))
                )
                await db.execute(
                    delete(User).where(User.id.in_(user_ids))
                )

            if settings_existed and original_settings_snapshot is not None:
                existing = await db.scalar(
                    select(Settings).where(Settings.singleton_key == 1)
                )
                if existing is not None:
                    for field, value in original_settings_snapshot.items():
                        setattr(existing, field, value)
            elif not settings_existed:
                await db.execute(
                    delete(Settings).where(Settings.singleton_key == 1)
                )

            await db.commit()

        await engine.dispose()


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_settings_permissions_enforced(settings_test_env):
    client = settings_test_env["client"]
    tokens = settings_test_env["tokens"]

    # Unauthenticated requests return 401.
    unauth_get = await client.get("/api/v1/settings")
    assert unauth_get.status_code == 401

    unauth_put = await client.put("/api/v1/settings", json={"currency_code": "USD"})
    assert unauth_put.status_code == 401

    # Dispatcher and Driver receive 403 on GET and PUT.
    for role in ("dispatcher", "driver"):
        res_get = await client.get(
            "/api/v1/settings",
            headers=_auth_header(tokens[role]),
        )
        assert res_get.status_code == 403
        assert res_get.json()["error"]["code"] == "forbidden"

        res_put = await client.put(
            "/api/v1/settings",
            headers=_auth_header(tokens[role]),
            json={"base_amount": "10.00"},
        )
        assert res_put.status_code == 403
        assert res_put.json()["error"]["code"] == "forbidden"

    # Admin receives 200 and only one singleton row exists.
    admin_get = await client.get(
        "/api/v1/settings",
        headers=_auth_header(tokens["admin"]),
    )
    assert admin_get.status_code == 200
    body = admin_get.json()
    assert "currency_code" in body
    assert "tax_rate" in body

    async with settings_test_env["session_factory"]() as db:
        row_count = await db.scalar(select(func.count()).select_from(Settings))
        assert row_count == 1


@pytest.mark.asyncio
async def test_update_all_settings_sections_and_audit_log(settings_test_env):
    client = settings_test_env["client"]
    tokens = settings_test_env["tokens"]
    SessionLocal = settings_test_env["session_factory"]
    admin_id = settings_test_env["admin_id"]
    admin_email = settings_test_env["admin_email"]

    # Ensure singleton row exists and capture a historical order if present.
    before_res = await client.get(
        "/api/v1/settings",
        headers=_auth_header(tokens["admin"]),
    )
    assert before_res.status_code == 200
    before_data = before_res.json()

    async with SessionLocal() as db:
        sample_order = await db.scalar(select(Order).limit(1))
        sample_order_snapshot = (
            (
                sample_order.id,
                sample_order.base_amount,
                sample_order.distance_amount,
                sample_order.weight_amount,
                sample_order.total,
            )
            if sample_order is not None
            else None
        )

    update_payload = {
        "company_name": "Swift Logistics Global",
        "company_email": "OPS@SwiftLogistics.com",
        "company_phone": "9876543210",
        "company_address": "42 Express Hub, Mumbai",
        "currency_code": "usd",
        "time_zone": "UTC",
        "country_code": "+1",
        "base_amount": "12.50",
        "rate_per_km": "2.25",
        "free_weight_kg": "3.50",
        "rate_per_kg": "0.85",
        "tax_rate": "0.125",
        "auto_dispatch_enabled": True,
        "notifications_enabled": False,
        "tracking_enabled": False,
    }

    put_res = await client.put(
        "/api/v1/settings",
        headers=_auth_header(tokens["admin"]),
        json=update_payload,
    )
    assert put_res.status_code == 200
    updated = put_res.json()

    assert updated["company_name"] == "Swift Logistics Global"
    assert updated["company_email"] == "ops@swiftlogistics.com"
    assert updated["company_phone"] == "+19876543210"
    assert updated["company_address"] == "42 Express Hub, Mumbai"
    assert updated["currency_code"] == "USD"
    assert updated["time_zone"] == "UTC"
    assert updated["country_code"] == "+1"
    assert Decimal(updated["base_amount"]) == Decimal("12.50")
    assert Decimal(updated["rate_per_km"]) == Decimal("2.25")
    assert Decimal(updated["free_weight_kg"]) == Decimal("3.50")
    assert Decimal(updated["rate_per_kg"]) == Decimal("0.85")
    assert Decimal(updated["tax_rate"]) == Decimal("0.1250")
    assert updated["auto_dispatch_enabled"] is True
    assert updated["notifications_enabled"] is False
    assert updated["tracking_enabled"] is False

    # Singleton constraint preserved.
    async with SessionLocal() as db:
        row_count = await db.scalar(select(func.count()).select_from(Settings))
        assert row_count == 1

        # Historical orders remain unchanged.
        if sample_order_snapshot is not None:
            order_id, base_amt, dist_amt, weight_amt, total_amt = sample_order_snapshot
            after_order = await db.scalar(select(Order).where(Order.id == order_id))
            assert after_order is not None
            assert after_order.base_amount == base_amt
            assert after_order.distance_amount == dist_amt
            assert after_order.weight_amount == weight_amt
            assert after_order.total == total_amt

    # Re-sending identical values creates no extra audit log entry.
    repeat_res = await client.put(
        "/api/v1/settings",
        headers=_auth_header(tokens["admin"]),
        json=update_payload,
    )
    assert repeat_res.status_code == 200

    # Admin retrieves audit log and sees exact old/new diff and actor identity.
    audit_res = await client.get(
        "/api/v1/audit-log?entity_type=settings&action=UPDATE",
        headers=_auth_header(tokens["admin"]),
    )
    assert audit_res.status_code == 200
    audit_body = audit_res.json()
    assert audit_body["total"] >= 1

    admin_entries = [
        item for item in audit_body["items"] if item["user_id"] == str(admin_id)
    ]
    assert len(admin_entries) == 1
    entry = admin_entries[0]

    assert entry["user_email"] == admin_email
    assert entry["action"] == "UPDATE"
    assert entry["entity_type"] == "settings"
    assert entry["entity_id"] == updated["id"]
    assert entry["old_values"]["currency_code"] == before_data["currency_code"]
    assert entry["new_values"]["currency_code"] == "USD"
    assert entry["new_values"]["company_phone"] == "+19876543210"
    assert entry["new_values"]["tax_rate"] == "0.1250"
    assert entry["new_values"]["auto_dispatch_enabled"] is True


@pytest.mark.asyncio
async def test_settings_validation_and_failed_update_not_audited(settings_test_env):
    client = settings_test_env["client"]
    tokens = settings_test_env["tokens"]
    admin_id = settings_test_env["admin_id"]
    SessionLocal = settings_test_env["session_factory"]

    invalid_payloads = [
        {"currency_code": "INVALID"},
        {"time_zone": "Not/A Real/Zone/Here"},
        {"country_code": "91"},
        {"base_amount": "-1.00"},
        {"rate_per_km": "-5"},
        {"free_weight_kg": "-0.10"},
        {"rate_per_kg": "-2"},
        {"tax_rate": "1.25"},
        {"tax_rate": "-0.05"},
        {"company_email": "not-an-email"},
        {"company_phone": "abc"},
    ]

    for bad_payload in invalid_payloads:
        res = await client.put(
            "/api/v1/settings",
            headers=_auth_header(tokens["admin"]),
            json=bad_payload,
        )
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "validation_error"

    # Failed updates must not create audit records.
    async with SessionLocal() as db:
        count_for_admin = await db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.user_id == admin_id)
        )
        assert count_for_admin == 0


@pytest.mark.asyncio
async def test_audit_log_permissions_pagination_and_secret_filtering(settings_test_env):
    client = settings_test_env["client"]
    tokens = settings_test_env["tokens"]
    SessionLocal = settings_test_env["session_factory"]
    admin_id = settings_test_env["admin_id"]

    # Unauthorized roles receive 403; unauthenticated receives 401.
    unauth = await client.get("/api/v1/audit-log")
    assert unauth.status_code == 401

    for role in ("dispatcher", "driver"):
        forbidden = await client.get(
            "/api/v1/audit-log",
            headers=_auth_header(tokens[role]),
        )
        assert forbidden.status_code == 403
        assert forbidden.json()["error"]["code"] == "forbidden"

    # Record a synthetic audit entry containing secret-looking keys to verify filtering.
    entity_id = uuid.uuid4()
    async with SessionLocal() as db:
        entry = await record_audit_log(
            db,
            user_id=admin_id,
            action="create",
            entity_type="users",
            entity_id=entity_id,
            old_values=None,
            new_values={
                "email": "safe@swiftlogistics.com",
                "password": "PlaintextSecretPassword!",
                "password_hash": "hash",
                "refresh_token": "rt-secret",
                "access_token": "jwt-secret",
            },
        )
        await db.commit()
        assert entry is not None

    list_res = await client.get(
        "/api/v1/audit-log?page=1&page_size=10&action=CREATE&entity_type=users",
        headers=_auth_header(tokens["admin"]),
    )
    assert list_res.status_code == 200
    payload = list_res.json()
    assert payload["page"] == 1
    assert payload["page_size"] == 10
    assert payload["pages"] >= 1

    matched = [
        item for item in payload["items"] if item["entity_id"] == str(entity_id)
    ]
    assert len(matched) == 1
    logged_new = matched[0]["new_values"]
    assert logged_new == {"email": "safe@swiftlogistics.com"}
    for forbidden_key in ("password", "password_hash", "refresh_token", "access_token"):
        assert forbidden_key not in logged_new


@pytest.mark.asyncio
async def test_admin_update_own_email_and_audit_summary(settings_test_env):
    client = settings_test_env["client"]
    tokens = settings_test_env["tokens"]
    admin_id = settings_test_env["admin_id"]
    old_email = settings_test_env["admin_email"]

    # Wrong current password is rejected.
    bad_pwd = await client.patch(
        "/api/v1/auth/me/email",
        headers=_auth_header(tokens["admin"]),
        json={
            "new_email": f"updated-{uuid.uuid4().hex[:8]}@swiftlogistics.com",
            "current_password": "WrongPassword123!",
        },
    )
    assert bad_pwd.status_code == 400

    # Valid update persists new email and records audit entry.
    new_email = f"updated-{uuid.uuid4().hex[:8]}@swiftlogistics.com"
    ok_res = await client.patch(
        "/api/v1/auth/me/email",
        headers=_auth_header(tokens["admin"]),
        json={
            "new_email": new_email,
            "current_password": TEST_PASSWORD,
        },
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["email"] == new_email

    # Audit log returns summary counters and filters by user_id and days.
    audit_res = await client.get(
        f"/api/v1/audit-logs?user_id={admin_id}&days=30",
        headers=_auth_header(tokens["admin"]),
    )
    assert audit_res.status_code == 200
    body = audit_res.json()
    assert body["summary"]["total_activities"] >= 1
    assert body["summary"]["user_actions"] >= 1
    assert any(
        item["old_values"] == {"email": old_email}
        and item["new_values"] == {"email": new_email}
        and item["module"] == "Users"
        for item in body["items"]
    )


@pytest.mark.asyncio
async def test_settings_audit_metadata_and_user_action_classification(
    settings_test_env,
):
    client = settings_test_env["client"]
    tokens = settings_test_env["tokens"]
    admin_id = settings_test_env["admin_id"]
    admin_email = settings_test_env["admin_email"]

    # Reject blank company_name and record no audit entry.
    bad_company = await client.put(
        "/api/v1/settings",
        headers=_auth_header(tokens["admin"]),
        json={"company_name": "   "},
    )
    assert bad_company.status_code == 422

    before_summary = (
        await client.get(
            "/api/v1/audit-logs",
            headers=_auth_header(tokens["admin"]),
        )
    ).json()["summary"]

    res = await client.put(
        "/api/v1/settings",
        headers={
            **_auth_header(tokens["admin"]),
            "X-Request-Id": "req-settings-day5",
        },
        json={"company_address": "Hinjewadi Phase 2, Pune"},
    )
    assert res.status_code == 200

    audit_body = (
        await client.get(
            f"/api/v1/audit-logs?module=Settings&user_id={admin_id}",
            headers=_auth_header(tokens["admin"]),
        )
    ).json()

    after_summary = audit_body["summary"]
    assert after_summary["user_actions"] == before_summary["user_actions"] + 1
    assert after_summary["system_events"] == before_summary["system_events"]

    matching = [
        item for item in audit_body["items"] if item["user_id"] == str(admin_id)
    ]
    assert len(matching) == 1
    entry = matching[0]
    assert entry["actor_email"] == admin_email
    assert entry["actor_role"] == "admin"
    assert entry["module"] == "Settings"
    assert entry["action"] == "UPDATE"
    assert entry["request_id"] == "req-settings-day5"
    assert "company_address" in entry["new_values"]
    assert entry["description"]


@pytest.mark.asyncio
async def test_user_management_operations_are_audited(settings_test_env):
    client = settings_test_env["client"]
    tokens = settings_test_env["tokens"]
    admin_id = settings_test_env["admin_id"]
    admin_email = settings_test_env["admin_email"]
    extra_user_ids = settings_test_env["extra_user_ids"]

    disp_email = f"audit-disp-{uuid.uuid4().hex[:8]}@swiftlogistics.com"
    create_disp = await client.post(
        "/api/v1/users",
        headers=_auth_header(tokens["admin"]),
        json={
            "full_name": "Test Dispatcher",
            "email": disp_email,
            "password": "DispatcherPass123!",
            "role": "dispatcher",
            "is_active": True,
        },
    )
    assert create_disp.status_code == 201
    disp_id = uuid.UUID(create_disp.json()["id"])
    extra_user_ids.append(disp_id)

    driver_email = f"audit-drv-{uuid.uuid4().hex[:8]}@swiftlogistics.com"
    create_drv = await client.post(
        "/api/v1/users",
        headers=_auth_header(tokens["admin"]),
        json={
            "full_name": "Test Driver",
            "email": driver_email,
            "password": "DriverPass123!",
            "role": "driver",
            "is_active": True,
            "driver_details": {
                "licence_no": "MH12-2026-9988",
                "vehicle_type": "van",
                "vehicle_no": "MH12AB1234",
            },
        },
    )
    assert create_drv.status_code == 201
    drv_id = uuid.UUID(create_drv.json()["id"])
    extra_user_ids.append(drv_id)

    # Update driver vehicle details and verify Drivers module audit.
    drv_upd = await client.patch(
        f"/api/v1/users/{drv_id}",
        headers=_auth_header(tokens["admin"]),
        json={
            "driver_details": {
                "licence_no": "MH12-2026-9988",
                "vehicle_type": "truck",
                "vehicle_no": "MH12TR9999",
            }
        },
    )
    assert drv_upd.status_code == 200

    drivers_audit = await client.get(
        f"/api/v1/audit-logs?module=Drivers&user_id={admin_id}&page_size=50",
        headers=_auth_header(tokens["admin"]),
    )
    assert drivers_audit.status_code == 200
    driver_items = [
        row
        for row in drivers_audit.json()["items"]
        if driver_email in (row.get("description") or "")
    ]
    assert len(driver_items) >= 2
    assert {row["action"] for row in driver_items} >= {"CREATE", "UPDATE"}
    for row in driver_items:
        assert row["module"] == "Drivers"
        assert row["entity_type"] == "driver"
        assert row["actor_email"] == admin_email

    # Duplicate email failure rolls back without leaving CREATE audit row.
    dup_res = await client.post(
        "/api/v1/users",
        headers=_auth_header(tokens["admin"]),
        json={
            "full_name": "Duplicate Dispatcher",
            "email": disp_email,
            "password": "DispatcherPass123!",
            "role": "dispatcher",
        },
    )
    assert dup_res.status_code == 409

    # Update email & role on dispatcher.
    new_disp_email = f"audit-disp-new-{uuid.uuid4().hex[:8]}@swiftlogistics.com"
    upd_res = await client.patch(
        f"/api/v1/users/{disp_id}",
        headers=_auth_header(tokens["admin"]),
        json={"email": new_disp_email},
    )
    assert upd_res.status_code == 200

    # Deactivate then activate user.
    deact_res = await client.patch(
        f"/api/v1/users/{disp_id}/deactivate",
        headers=_auth_header(tokens["admin"]),
    )
    assert deact_res.status_code == 200

    act_res = await client.patch(
        f"/api/v1/users/{disp_id}",
        headers=_auth_header(tokens["admin"]),
        json={"is_active": True},
    )
    assert act_res.status_code == 200

    audit_res = await client.get(
        f"/api/v1/audit-logs?module=Users&user_id={admin_id}&page_size=50",
        headers=_auth_header(tokens["admin"]),
    )
    assert audit_res.status_code == 200
    items = audit_res.json()["items"]

    disp_items = [row for row in items if row["entity_id"] == str(disp_id)]
    actions = {row["action"] for row in disp_items}
    assert {"CREATE", "UPDATE", "DEACTIVATE", "ACTIVATE"}.issubset(actions)

    for row in disp_items:
        assert row["actor_email"] == admin_email
        assert row["module"] == "Users"
        if row["new_values"]:
            assert "password" not in row["new_values"]
            assert "password_hash" not in row["new_values"]


@pytest.mark.asyncio
async def test_security_events_audit_filters_and_immutability(
    settings_test_env,
):
    client = settings_test_env["client"]
    tokens = settings_test_env["tokens"]
    admin_id = settings_test_env["admin_id"]
    extra_user_ids = settings_test_env["extra_user_ids"]

    before_summary = (
        await client.get(
            "/api/v1/audit-logs",
            headers=_auth_header(tokens["admin"]),
        )
    ).json()["summary"]

    # Unauthorized role still receives 403.
    denied_res = await client.get(
        "/api/v1/audit-logs",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert denied_res.status_code == 403

    # Create disposable user to exercise password change audit safely.
    sec_email = f"sec-user-{uuid.uuid4().hex[:8]}@swiftlogistics.com"
    create_sec = await client.post(
        "/api/v1/users",
        headers=_auth_header(tokens["admin"]),
        json={
            "full_name": "Security User",
            "email": sec_email,
            "password": "InitialPassword123!",
            "role": "dispatcher",
        },
    )
    assert create_sec.status_code == 201
    sec_id = uuid.UUID(create_sec.json()["id"])
    extra_user_ids.append(sec_id)

    login_ok = await client.post(
        "/api/v1/auth/login",
        json={"email": sec_email, "password": "InitialPassword123!"},
    )
    assert login_ok.status_code == 200
    sec_tokens = login_ok.json()

    pwd_change = await client.post(
        "/api/v1/auth/change-password",
        headers=_auth_header(sec_tokens["access_token"]),
        json={
            "current_password": "InitialPassword123!",
            "new_password": "UpdatedPassword456!",
        },
    )
    assert pwd_change.status_code == 200

    # Filter by Users module & date range; Authentication module is not emitted.
    today_str = datetime.now(timezone.utc).date().isoformat()
    sec_logs = await client.get(
        f"/api/v1/audit-logs?module=Users"
        f"&from_date={today_str}&to_date={today_str}&page=1&page_size=50",
        headers=_auth_header(tokens["admin"]),
    )
    assert sec_logs.status_code == 200
    sec_body = sec_logs.json()

    after_summary = sec_body["summary"]
    assert (
        after_summary["security_events"]
        == before_summary["security_events"] + 1
    )
    assert after_summary["total_activities"] >= (
        after_summary["user_actions"]
        + after_summary["system_events"]
        + after_summary["security_events"]
    )
    assert all(
        row["module"] != "Authentication" for row in sec_body["items"]
    )

    # Search filter finds password change event without exposing passwords.
    search_res = await client.get(
        f"/api/v1/audit-logs?search={sec_email}&action=PASSWORD_CHANGE",
        headers=_auth_header(tokens["admin"]),
    )
    assert search_res.status_code == 200
    search_items = search_res.json()["items"]
    assert len(search_items) == 1
    assert search_items[0]["module"] == "Users"
    assert "InitialPassword123!" not in str(search_items[0])
    assert "UpdatedPassword456!" not in str(search_items[0])

    # Future date window excludes today's records cleanly.
    tomorrow = (
        datetime.now(timezone.utc).date() + timedelta(days=2)
    ).isoformat()
    future_res = await client.get(
        f"/api/v1/audit-logs?from_date={tomorrow}&user_id={admin_id}",
        headers=_auth_header(tokens["admin"]),
    )
    assert future_res.status_code == 200
    assert future_res.json()["total"] == 0

    # Audit log immutability: edit/delete HTTP methods are not permitted.
    sample_id = search_items[0]["id"]
    del_res = await client.delete(
        f"/api/v1/audit-logs/{sample_id}",
        headers=_auth_header(tokens["admin"]),
    )
    assert del_res.status_code in (404, 405)

    put_res = await client.put(
        f"/api/v1/audit-logs/{sample_id}",
        headers=_auth_header(tokens["admin"]),
        json={"description": "tamper"},
    )
    assert put_res.status_code in (404, 405)


@pytest.mark.asyncio
async def test_auth_integration_roles_refresh_inactive_and_users_api(
    settings_test_env,
):
    client = settings_test_env["client"]
    admin_email = settings_test_env["admin_email"]
    dispatcher_email = settings_test_env["dispatcher_email"]
    dispatcher_id = settings_test_env["dispatcher_id"]
    driver_email = settings_test_env["driver_email"]

    # Invalid credentials return 401 with standard error envelope.
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": admin_email, "password": "WrongPassword123!"},
    )
    assert bad_login.status_code == 401
    assert bad_login.json()["error"]["code"] == "unauthorized"

    # Admin, Dispatcher, and Driver logins + /auth/me identity check.
    role_tokens = {}
    for expected_role, email in (
        ("admin", admin_email),
        ("dispatcher", dispatcher_email),
        ("driver", driver_email),
    ):
        login_res = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": TEST_PASSWORD},
        )
        assert login_res.status_code == 200
        token_pair = login_res.json()
        assert token_pair["token_type"] == "bearer"
        role_tokens[expected_role] = token_pair

        me_res = await client.get(
            "/api/v1/auth/me",
            headers=_auth_header(token_pair["access_token"]),
        )
        assert me_res.status_code == 200
        me_body = me_res.json()
        assert me_body["email"] == email
        assert me_body["role"] == expected_role
        assert "password" not in me_body
        assert "password_hash" not in me_body

    # Refresh token rotation & reuse rejection.
    old_refresh = role_tokens["admin"]["refresh_token"]
    refresh_res = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh},
    )
    assert refresh_res.status_code == 200
    rotated_pair = refresh_res.json()
    assert rotated_pair["refresh_token"] != old_refresh

    reuse_res = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh},
    )
    assert reuse_res.status_code == 401

    # Logout revokes refresh token cleanly.
    logout_res = await client.post(
        "/api/v1/auth/logout",
        headers=_auth_header(role_tokens["driver"]["access_token"]),
        json={"refresh_token": role_tokens["driver"]["refresh_token"]},
    )
    assert logout_res.status_code == 200
    post_logout_refresh = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": role_tokens["driver"]["refresh_token"]},
    )
    assert post_logout_refresh.status_code == 401

    # Users API: Admin allowed with search/filter/pagination, others get 403.
    users_res = await client.get(
        f"/api/v1/users?search={dispatcher_email}&role=dispatcher"
        "&is_active=true&page=1&page_size=10",
        headers=_auth_header(rotated_pair["access_token"]),
    )
    assert users_res.status_code == 200
    users_payload = users_res.json()
    assert users_payload["total"] >= 1
    assert any(
        item["email"] == dispatcher_email for item in users_payload["items"]
    )

    for non_admin in ("dispatcher", "driver"):
        forbidden_users = await client.get(
            "/api/v1/users",
            headers=_auth_header(role_tokens[non_admin]["access_token"]),
        )
        assert forbidden_users.status_code == 403

    # Deactivating dispatcher blocks login and existing access token.
    deact_res = await client.patch(
        f"/api/v1/users/{dispatcher_id}/deactivate",
        headers=_auth_header(rotated_pair["access_token"]),
    )
    assert deact_res.status_code == 200

    inactive_me = await client.get(
        "/api/v1/auth/me",
        headers=_auth_header(role_tokens["dispatcher"]["access_token"]),
    )
    assert inactive_me.status_code == 401

    inactive_login = await client.post(
        "/api/v1/auth/login",
        json={"email": dispatcher_email, "password": TEST_PASSWORD},
    )
    assert inactive_login.status_code == 403
