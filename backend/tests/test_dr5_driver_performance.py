from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings as app_config
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import AuditLog, Driver, Order, Rating, Settings, User
from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    ProofType,
    UserRole,
    VehicleType,
)
from app.schemas.orders import OrderStatusUpdateRequest
from app.services import orders_service


BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
TEST_PASSWORD = "StrongDr5TestPassword123!"
PNG_1X1_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00"
    b"\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _build_db_url(db_name: str) -> URL:
    return URL.create(
        drivername="postgresql+asyncpg",
        username=app_config.POSTGRES_USER,
        password=app_config.POSTGRES_PASSWORD,
        host=app_config.POSTGRES_HOST,
        port=app_config.POSTGRES_PORT,
        database=db_name,
    )


def _make_alembic_config(db_url: URL) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option(
        "sqlalchemy.url",
        db_url.render_as_string(hide_password=False).replace("%", "%%"),
    )
    return cfg


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _make_order(
    *,
    number: str,
    status: OrderStatus,
    driver_id: uuid.UUID | None = None,
    picked_up_at: datetime | None = None,
    delivered_at: datetime | None = None,
    failed_at: datetime | None = None,
    retry_count: int = 0,
) -> Order:
    return Order(
        number=number,
        tracking_code=f"trk-{uuid.uuid4().hex[:18]}",
        customer_name="Test Customer",
        customer_phone="+919876543210",
        pickup_address="Pickup Point",
        pickup_lat=Decimal("19.8762000"),
        pickup_lng=Decimal("75.3433000"),
        drop_address="Drop Point",
        drop_lat=Decimal("19.8862000"),
        drop_lng=Decimal("75.3533000"),
        category=OrderCategory.PARCEL,
        description="DR-5 test parcel",
        weight_kg=Decimal("2.50"),
        distance_km=Decimal("5.00"),
        base_amount=Decimal("50.00"),
        distance_amount=Decimal("25.00"),
        weight_amount=Decimal("0.00"),
        total=Decimal("75.00"),
        status=status,
        driver_id=driver_id,
        picked_up_at=picked_up_at,
        delivered_at=delivered_at,
        failed_at=failed_at,
        retry_count=retry_count,
    )


@pytest_asyncio.fixture
async def dr5_env(tmp_path, monkeypatch):
    monkeypatch.setattr(app_config, "PROOF_UPLOAD_DIR", str(tmp_path))

    db_name = f"swift_logistics_dr5_{uuid.uuid4().hex[:10]}"
    admin_url = _build_db_url("postgres")
    test_url = _build_db_url(db_name)

    admin_engine = create_async_engine(
        admin_url,
        isolation_level="AUTOCOMMIT",
        poolclass=NullPool,
    )
    async with admin_engine.connect() as conn:
        await conn.execute(
            text(
                f'CREATE DATABASE "{db_name}" '
                f'OWNER "{app_config.POSTGRES_USER}"'
            )
        )

    def _run_upgrade() -> None:
        monkeypatch.setenv(
            "DATABASE_URL",
            test_url.render_as_string(hide_password=False),
        )
        command.upgrade(_make_alembic_config(test_url), "head")

    await asyncio.to_thread(_run_upgrade)

    engine = create_async_engine(
        test_url,
        poolclass=NullPool,
        pool_pre_ping=True,
    )
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_db():
        async with SessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db

    try:
        async with SessionLocal() as db:
            db.add(Settings(singleton_key=1, currency_code="INR"))

            admin = User(
                full_name="DR5 Admin",
                email="dr5-admin@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                full_name="DR5 Dispatcher",
                email="dr5-disp@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            drv1_user = User(
                full_name="Driver One",
                email="dr5-drv1@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            drv2_user = User(
                full_name="Driver Two",
                email="dr5-drv2@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            drv3_user = User(
                full_name="Driver Empty",
                email="dr5-drv3@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            db.add_all([admin, dispatcher, drv1_user, drv2_user, drv3_user])
            await db.flush()

            drv1 = Driver(
                user_id=drv1_user.id,
                licence_no="LIC-DR5-0001",
                vehicle_type=VehicleType.CAR,
                vehicle_no="MH20DR5001",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
            )
            drv2 = Driver(
                user_id=drv2_user.id,
                licence_no="LIC-DR5-0002",
                vehicle_type=VehicleType.VAN,
                vehicle_no="MH20DR5002",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
            )
            drv3 = Driver(
                user_id=drv3_user.id,
                licence_no="LIC-DR5-0003",
                vehicle_type=VehicleType.MOTORCYCLE,
                vehicle_no="MH20DR5003",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
            )
            db.add_all([drv1, drv2, drv3])
            await db.commit()

            tokens = {
                "admin": create_access_token(admin.id, admin.role),
                "dispatcher": create_access_token(
                    dispatcher.id, dispatcher.role
                ),
                "driver1": create_access_token(drv1_user.id, drv1_user.role),
                "driver2": create_access_token(drv2_user.id, drv2_user.role),
            }

            ids = {
                "admin": admin,
                "dispatcher": dispatcher,
                "drv1_user": drv1_user,
                "drv2_user": drv2_user,
                "drv1_id": drv1.id,
                "drv2_id": drv2.id,
                "drv3_id": drv3.id,
            }

        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            yield {
                "client": client,
                "session_factory": SessionLocal,
                "tokens": tokens,
                "ids": ids,
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        await engine.dispose()
        async with admin_engine.connect() as conn:
            await conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db_name AND pid <> pg_backend_pid()"
                ),
                {"db_name": db_name},
            )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
        await admin_engine.dispose()


@pytest.mark.asyncio
async def test_dr5_permissions_and_not_found(dr5_env):
    client = dr5_env["client"]
    tokens = dr5_env["tokens"]
    drv1_id = dr5_env["ids"]["drv1_id"]
    drv2_id = dr5_env["ids"]["drv2_id"]

    # Unauthenticated -> 401
    unauth = await client.get(f"/api/v1/drivers/{drv1_id}/performance")
    assert unauth.status_code == 401

    # Driver accessing another driver's performance -> 403
    drv_other = await client.get(
        f"/api/v1/drivers/{drv2_id}/performance",
        headers=_auth_header(tokens["driver1"]),
    )
    assert drv_other.status_code == 403

    # Driver accessing own driver_id directly -> 403
    drv_self = await client.get(
        f"/api/v1/drivers/{drv1_id}/performance",
        headers=_auth_header(tokens["driver1"]),
    )
    assert drv_self.status_code == 403

    # Unknown driver -> 404 with standard error envelope
    missing = await client.get(
        f"/api/v1/drivers/{uuid.uuid4()}/performance",
        headers=_auth_header(tokens["admin"]),
    )
    assert missing.status_code == 404
    body = missing.json()
    assert body["error"]["code"] == "not_found"

    # Admin & Dispatcher -> 200 with exact schema structure
    for role in ("admin", "dispatcher"):
        res = await client.get(
            f"/api/v1/drivers/{drv1_id}/performance",
            headers=_auth_header(tokens[role]),
        )
        assert res.status_code == 200
        payload = res.json()
        assert payload == {
            "driver_id": str(drv1_id),
            "performance": {
                "delivered_orders": 0,
                "failed_orders": 0,
                "success_rate": None,
                "average_rating": None,
                "average_delivery_time_minutes": None,
            },
        }


@pytest.mark.asyncio
async def test_dr5_metrics_timestamps_ratings_and_exclusions(dr5_env):
    client = dr5_env["client"]
    tokens = dr5_env["tokens"]
    SessionLocal = dr5_env["session_factory"]
    drv1_id = dr5_env["ids"]["drv1_id"]
    drv2_id = dr5_env["ids"]["drv2_id"]
    drv3_id = dr5_env["ids"]["drv3_id"]

    base_utc = datetime(2026, 12, 29, 10, 0, 0, tzinfo=timezone.utc)
    ist_tz = timezone(timedelta(hours=5, minutes=30))

    async with SessionLocal() as db:
        # drv1 delivered #1: 30m (mixed TZ: picked_up in IST, delivered UTC)
        d1_ord1 = _make_order(
            number="ORD-DR5-0001",
            status=OrderStatus.DELIVERED,
            driver_id=drv1_id,
            picked_up_at=(base_utc).astimezone(ist_tz),
            delivered_at=base_utc + timedelta(minutes=30),
        )
        # drv1 delivered order #2: 60 minutes
        d1_ord2 = _make_order(
            number="ORD-DR5-0002",
            status=OrderStatus.DELIVERED,
            driver_id=drv1_id,
            picked_up_at=base_utc,
            delivered_at=base_utc + timedelta(minutes=60),
        )
        # drv1 delivered #3: missing picked_up_at (excluded from avg time)
        d1_ord3 = _make_order(
            number="ORD-DR5-0003",
            status=OrderStatus.DELIVERED,
            driver_id=drv1_id,
            picked_up_at=None,
            delivered_at=base_utc + timedelta(minutes=90),
        )
        # drv1 delivered order #4: invalid negative duration (excluded from avg time)
        d1_ord4 = _make_order(
            number="ORD-DR5-0004",
            status=OrderStatus.DELIVERED,
            driver_id=drv1_id,
            picked_up_at=base_utc + timedelta(minutes=40),
            delivered_at=base_utc + timedelta(minutes=10),
        )
        # drv1 current failed order (not yet retried)
        d1_fail_curr = _make_order(
            number="ORD-DR5-0005",
            status=OrderStatus.FAILED,
            driver_id=drv1_id,
            failed_at=base_utc + timedelta(minutes=20),
        )
        # Non-completed orders for drv1 (excluded from success_rate & counts)
        d1_in_transit = _make_order(
            number="ORD-DR5-0006",
            status=OrderStatus.IN_TRANSIT,
            driver_id=drv1_id,
            picked_up_at=base_utc,
        )
        d1_cancelled = _make_order(
            number="ORD-DR5-0007",
            status=OrderStatus.CANCELLED,
            driver_id=drv1_id,
        )

        # drv2 delivered order + rating (must NOT bleed into drv1)
        d2_ord1 = _make_order(
            number="ORD-DR5-0008",
            status=OrderStatus.DELIVERED,
            driver_id=drv2_id,
            picked_up_at=base_utc,
            delivered_at=base_utc + timedelta(minutes=15),
        )

        db.add_all(
            [
                d1_ord1,
                d1_ord2,
                d1_ord3,
                d1_ord4,
                d1_fail_curr,
                d1_in_transit,
                d1_cancelled,
                d2_ord1,
            ]
        )
        await db.flush()

        # Ratings: drv1 has 5 & 4 delivered (avg 4.5); failed rating ignored
        db.add_all(
            [
                Rating(order_id=d1_ord1.id, rating=5),
                Rating(order_id=d1_ord2.id, rating=4),
                Rating(order_id=d1_fail_curr.id, rating=1),
                Rating(order_id=d2_ord1.id, rating=2),
            ]
        )
        await db.commit()

    # drv1: 4 delivered, 1 failed => 4 / 5 * 100 = 80.0%
    # avg delivery time: (30 + 60) / 2 = 45.0 min
    # avg rating: (5 + 4) / 2 = 4.5
    res1 = await client.get(
        f"/api/v1/drivers/{drv1_id}/performance",
        headers=_auth_header(tokens["admin"]),
    )
    assert res1.status_code == 200
    perf1 = res1.json()["performance"]
    assert perf1 == {
        "delivered_orders": 4,
        "failed_orders": 1,
        "success_rate": 80.0,
        "average_rating": 4.5,
        "average_delivery_time_minutes": 45.0,
    }

    # drv2: 1 delivered, 0 failed => 100.0%, rating 2.0, time 15.0 min
    res2 = await client.get(
        f"/api/v1/drivers/{drv2_id}/performance",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert res2.status_code == 200
    assert res2.json()["performance"] == {
        "delivered_orders": 1,
        "failed_orders": 0,
        "success_rate": 100.0,
        "average_rating": 2.0,
        "average_delivery_time_minutes": 15.0,
    }

    # drv3: zero completed orders => safe null metrics
    res3 = await client.get(
        f"/api/v1/drivers/{drv3_id}/performance",
        headers=_auth_header(tokens["admin"]),
    )
    assert res3.status_code == 200
    assert res3.json()["performance"] == {
        "delivered_orders": 0,
        "failed_orders": 0,
        "success_rate": None,
        "average_rating": None,
        "average_delivery_time_minutes": None,
    }


@pytest.mark.asyncio
async def test_dr5_retries_deduplication_and_reassignment_attribution(dr5_env):
    client = dr5_env["client"]
    tokens = dr5_env["tokens"]
    SessionLocal = dr5_env["session_factory"]
    admin = dr5_env["ids"]["admin"]
    drv1_id = dr5_env["ids"]["drv1_id"]
    drv2_id = dr5_env["ids"]["drv2_id"]

    # Create a real pending order and drive it through real transitions:
    # 1. Assign to drv1 -> in_transit -> fail -> retry (to pending)
    # 2. Reassign to drv1 -> in_transit -> fail -> retry (same driver fails again)
    # 3. Reassign to drv2 -> in_transit -> deliver (with proof & invoice)
    async with SessionLocal() as db:
        order = _make_order(
            number="ORD-DR5-RETRY-1",
            status=OrderStatus.PENDING,
        )
        db.add(order)
        await db.commit()
        order_id = order.id

    async with SessionLocal() as db:
        await orders_service.transition_order_status(
            db,
            order_id=order_id,
            payload=OrderStatusUpdateRequest(
                status=OrderStatus.ASSIGNED,
                driver_id=drv1_id,
            ),
            actor=admin,
        )
    async with SessionLocal() as db:
        await orders_service.transition_order_status(
            db,
            order_id=order_id,
            payload=OrderStatusUpdateRequest(status=OrderStatus.IN_TRANSIT),
            actor=admin,
        )
    async with SessionLocal() as db:
        await orders_service.transition_order_status(
            db,
            order_id=order_id,
            payload=OrderStatusUpdateRequest(
                status=OrderStatus.FAILED,
                reason="Customer unavailable attempt 1",
            ),
            actor=admin,
        )
    async with SessionLocal() as db:
        await orders_service.transition_order_status(
            db,
            order_id=order_id,
            payload=OrderStatusUpdateRequest(
                status=OrderStatus.PENDING,
                reason="Retry #1",
            ),
            actor=admin,
        )

    # Attempt #2: same driver drv1 fails the same order again -> retried
    async with SessionLocal() as db:
        await orders_service.transition_order_status(
            db,
            order_id=order_id,
            payload=OrderStatusUpdateRequest(
                status=OrderStatus.ASSIGNED,
                driver_id=drv1_id,
            ),
            actor=admin,
        )
    async with SessionLocal() as db:
        await orders_service.transition_order_status(
            db,
            order_id=order_id,
            payload=OrderStatusUpdateRequest(status=OrderStatus.IN_TRANSIT),
            actor=admin,
        )
    async with SessionLocal() as db:
        await orders_service.transition_order_status(
            db,
            order_id=order_id,
            payload=OrderStatusUpdateRequest(
                status=OrderStatus.FAILED,
                reason="Customer unavailable attempt 2",
            ),
            actor=admin,
        )
    async with SessionLocal() as db:
        await orders_service.transition_order_status(
            db,
            order_id=order_id,
            payload=OrderStatusUpdateRequest(
                status=OrderStatus.PENDING,
                reason="Retry #2",
            ),
            actor=admin,
        )

    # Attempt #3: reassigned to drv2 who delivers it
    async with SessionLocal() as db:
        await orders_service.transition_order_status(
            db,
            order_id=order_id,
            payload=OrderStatusUpdateRequest(
                status=OrderStatus.ASSIGNED,
                driver_id=drv2_id,
            ),
            actor=admin,
        )
    async with SessionLocal() as db:
        await orders_service.transition_order_status(
            db,
            order_id=order_id,
            payload=OrderStatusUpdateRequest(status=OrderStatus.IN_TRANSIT),
            actor=admin,
        )
    async with SessionLocal() as db:
        await orders_service.transition_order_status(
            db,
            order_id=order_id,
            payload=OrderStatusUpdateRequest(
                status=OrderStatus.DELIVERED,
                receiver_name="Amit Receiver",
                proof_type=ProofType.PHOTO,
            ),
            actor=admin,
            proof_bytes=PNG_1X1_BYTES,
            proof_filename="proof.png",
            proof_content_type="image/png",
        )

    # Also test orphan audit_log row (non-existent order) does NOT inflate failed_orders
    async with SessionLocal() as db:
        db.add(
            AuditLog(
                actor_role="system",
                module="Orders",
                action="STATUS_CHANGE",
                entity_type="order",
                entity_id=uuid.uuid4(),
                old_values={"status": "failed", "driver_id": str(drv1_id)},
                new_values={"status": "pending", "driver_id": None},
            )
        )
        await db.commit()

    # drv1: 0 delivered, 1 distinct failed order (NOT 2!) => success_rate = 0.0%
    res1 = await client.get(
        f"/api/v1/drivers/{drv1_id}/performance",
        headers=_auth_header(tokens["admin"]),
    )
    assert res1.status_code == 200
    assert res1.json()["performance"] == {
        "delivered_orders": 0,
        "failed_orders": 1,
        "success_rate": 0.0,
        "average_rating": None,
        "average_delivery_time_minutes": None,
    }

    # drv2: 1 delivered, 0 failed => success_rate = 100.0%
    res2 = await client.get(
        f"/api/v1/drivers/{drv2_id}/performance",
        headers=_auth_header(tokens["admin"]),
    )
    assert res2.status_code == 200
    perf2 = res2.json()["performance"]
    assert perf2["delivered_orders"] == 1
    assert perf2["failed_orders"] == 0
    assert perf2["success_rate"] == 100.0
    assert perf2["average_rating"] is None
    assert perf2["average_delivery_time_minutes"] is not None
    assert perf2["average_delivery_time_minutes"] >= 0

    # Existing driver management APIs remain functional
    list_res = await client.get(
        "/api/v1/drivers",
        headers=_auth_header(tokens["admin"]),
    )
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 3
