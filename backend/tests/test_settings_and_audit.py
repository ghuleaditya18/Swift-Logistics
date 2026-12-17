from decimal import Decimal
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings as app_config
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import AuditLog, Order, Settings, User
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

    admin_email = f"settings-admin-{uuid.uuid4().hex[:8]}@example.test"
    dispatcher_email = f"settings-disp-{uuid.uuid4().hex[:8]}@example.test"
    driver_email = f"settings-drv-{uuid.uuid4().hex[:8]}@example.test"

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
            }

    finally:
        app.dependency_overrides.pop(get_db, None)

        async with SessionLocal() as db:
            user_ids = [
                uid for uid in (admin_id, dispatcher_id, driver_id) if uid is not None
            ]
            if user_ids:
                await db.execute(
                    delete(AuditLog).where(AuditLog.user_id.in_(user_ids))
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
