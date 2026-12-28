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
from sqlalchemy import delete, select, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings as app_config
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import Driver, Order, OrderEvent, Settings, User
from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    UserRole,
    VehicleType,
)


BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
TEST_PASSWORD = "StrongPhase1TestPassword123!"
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


@pytest_asyncio.fixture
async def isolated_phase1_env(tmp_path, monkeypatch):
    monkeypatch.setattr(app_config, "PROOF_UPLOAD_DIR", str(tmp_path))

    db_name = f"swift_logistics_p1_{uuid.uuid4().hex[:10]}"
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

    def _run_alembic_upgrade(rev: str = "head") -> None:
        monkeypatch.setenv(
            "DATABASE_URL",
            test_url.render_as_string(hide_password=False),
        )
        command.upgrade(_make_alembic_config(test_url), rev)

    await asyncio.to_thread(_run_alembic_upgrade, "head")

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
            admin = User(
                full_name="Phase1 Admin",
                email="p1-admin@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                full_name="Phase1 Dispatcher",
                email="p1-disp@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            drv1_user = User(
                full_name="Driver One",
                email="p1-drv1@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            drv2_user = User(
                full_name="Driver Two",
                email="p1-drv2@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            db.add_all([admin, dispatcher, drv1_user, drv2_user])
            await db.flush()

            drv1 = Driver(
                user_id=drv1_user.id,
                licence_no="LIC-P1-0001",
                vehicle_type=VehicleType.CAR,
                vehicle_no="MH12P10001",
                status=DriverStatus.OFFLINE,
                is_verified=True,
            )
            drv2 = Driver(
                user_id=drv2_user.id,
                licence_no="LIC-P1-0002",
                vehicle_type=VehicleType.VAN,
                vehicle_no="MH12P10002",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
                idle_since=datetime.now(timezone.utc) - timedelta(hours=2),
            )
            settings_row = Settings(
                singleton_key=1,
                company_name="Swift Logistics",
                auto_dispatch_enabled=False,
            )
            db.add_all([drv1, drv2, settings_row])
            await db.commit()

            tokens = {
                "admin": create_access_token(admin.id, UserRole.ADMIN),
                "dispatcher": create_access_token(dispatcher.id, UserRole.DISPATCHER),
                "driver1": create_access_token(drv1_user.id, UserRole.DRIVER),
                "driver2": create_access_token(drv2_user.id, UserRole.DRIVER),
            }
            ids = {
                "admin_id": admin.id,
                "dispatcher_id": dispatcher.id,
                "driver1_id": drv1.id,
                "driver2_id": drv2.id,
            }

        async def create_order(
            *,
            status: OrderStatus = OrderStatus.PENDING,
            driver_id: uuid.UUID | None = None,
            retry_count: int = 0,
        ) -> Order:
            async with SessionLocal() as db:
                ord_obj = Order(
                    number=f"ORD-P1-{uuid.uuid4().hex[:10].upper()}",
                    tracking_code=uuid.uuid4().hex,
                    customer_name="Phase1 Customer",
                    customer_phone="+919876500999",
                    pickup_address="FC Road, Pune",
                    pickup_lat=Decimal("18.5204"),
                    pickup_lng=Decimal("73.8567"),
                    drop_address="Hinjewadi, Pune",
                    drop_lat=Decimal("18.5913"),
                    drop_lng=Decimal("73.7389"),
                    category=OrderCategory.PARCEL,
                    description="Phase 1 test parcel",
                    weight_kg=Decimal("3.00"),
                    distance_km=Decimal("10.00"),
                    base_amount=Decimal("5.00"),
                    distance_amount=Decimal("15.00"),
                    weight_amount=Decimal("0.00"),
                    total=Decimal("20.00"),
                    status=status,
                    driver_id=driver_id,
                    retry_count=retry_count,
                )
                db.add(ord_obj)
                await db.commit()
                await db.refresh(ord_obj)
                return ord_obj

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            yield {
                "client": client,
                "tokens": tokens,
                "ids": ids,
                "create_order": create_order,
                "session_factory": SessionLocal,
                "test_url": test_url,
                "db_name": db_name,
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        await engine.dispose()
        async with admin_engine.connect() as conn:
            await conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) "
                    "FROM pg_stat_activity "
                    "WHERE datname = :db_name AND pid <> pg_backend_pid()"
                ),
                {"db_name": db_name},
            )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
        await admin_engine.dispose()


@pytest.mark.asyncio
async def test_driver_idle_since_lifecycle(isolated_phase1_env):
    client = isolated_phase1_env["client"]
    tokens = isolated_phase1_env["tokens"]
    driver1_id = isolated_phase1_env["ids"]["driver1_id"]
    SessionLocal = isolated_phase1_env["session_factory"]

    # 1. Creating a new driver via /users starts offline with idle_since = None
    create_res = await client.post(
        "/api/v1/users",
        headers=_auth_header(tokens["admin"]),
        json={
            "full_name": "Fresh Driver",
            "email": "fresh-drv@swiftlogistics.com",
            "password": "ValidPassword123!",
            "role": "driver",
            "driver_details": {
                "licence_no": "LIC-FRESH-01",
                "vehicle_type": "motorcycle",
                "vehicle_no": "MH12FR0001",
            },
        },
    )
    assert create_res.status_code == 201
    fresh_driver_id = uuid.UUID(create_res.json()["driver_details"]["id"])

    async with SessionLocal() as db:
        fresh_drv = await db.scalar(
            select(Driver).where(Driver.id == fresh_driver_id)
        )
        assert fresh_drv.status == DriverStatus.OFFLINE
        assert fresh_drv.idle_since is None

    # 2. Updating non-status field on offline driver preserves idle_since = None
    patch_vehicle = await client.patch(
        f"/api/v1/drivers/{fresh_driver_id}",
        headers=_auth_header(tokens["admin"]),
        json={"vehicle_no": "MH12FR0002", "is_verified": True},
    )
    assert patch_vehicle.status_code == 200
    assert patch_vehicle.json()["idle_since"] is None

    # 3. Transitioning offline -> available sets idle_since
    before = datetime.now(timezone.utc)
    patch_avail = await client.patch(
        f"/api/v1/drivers/{driver1_id}",
        headers=_auth_header(tokens["admin"]),
        json={"status": "available"},
    )
    assert patch_avail.status_code == 200
    idle_str = patch_avail.json()["idle_since"]
    assert idle_str is not None
    idle_dt = datetime.fromisoformat(idle_str)
    assert idle_dt.tzinfo is not None
    assert idle_dt >= before - timedelta(seconds=2)

    # 4. Updating non-status field while already available preserves idle_since
    patch_same = await client.patch(
        f"/api/v1/drivers/{driver1_id}",
        headers=_auth_header(tokens["admin"]),
        json={"vehicle_no": "MH12P10099", "status": "available"},
    )
    assert patch_same.status_code == 200
    assert datetime.fromisoformat(patch_same.json()["idle_since"]) == idle_dt

    # 5. Transitioning available -> offline clears idle_since
    patch_off = await client.patch(
        f"/api/v1/drivers/{driver1_id}",
        headers=_auth_header(tokens["admin"]),
        json={"status": "offline"},
    )
    assert patch_off.status_code == 200
    assert patch_off.json()["idle_since"] is None


@pytest.mark.asyncio
async def test_failed_at_and_retry_and_order_transitions(isolated_phase1_env):
    client = isolated_phase1_env["client"]
    tokens = isolated_phase1_env["tokens"]
    driver1_id = isolated_phase1_env["ids"]["driver1_id"]
    create_order = isolated_phase1_env["create_order"]
    SessionLocal = isolated_phase1_env["session_factory"]

    # Make driver1 available
    await client.patch(
        f"/api/v1/drivers/{driver1_id}",
        headers=_auth_header(tokens["admin"]),
        json={"status": "available"},
    )

    order = await create_order(status=OrderStatus.PENDING)
    assert order.failed_at is None

    # Pending -> Assigned clears driver.idle_since
    r_assign = await client.post(
        f"/api/v1/orders/{order.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "assigned", "driver_id": str(driver1_id)},
    )
    assert r_assign.status_code == 200
    async with SessionLocal() as db:
        drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
        assert drv.status == DriverStatus.BUSY
        assert drv.idle_since is None

    # Assigned -> In Transit
    r_transit = await client.post(
        f"/api/v1/orders/{order.id}/status",
        headers=_auth_header(tokens["driver1"]),
        json={"status": "in_transit"},
    )
    assert r_transit.status_code == 200

    # In Transit -> Failed sets failed_at and driver.idle_since
    r_fail1 = await client.post(
        f"/api/v1/orders/{order.id}/status",
        headers=_auth_header(tokens["driver1"]),
        json={"status": "failed", "reason": "Recipient unavailable"},
    )
    assert r_fail1.status_code == 200
    fail1_body = r_fail1.json()
    assert fail1_body["status"] == "failed"
    assert fail1_body["failed_at"] is not None
    first_failed_at = datetime.fromisoformat(fail1_body["failed_at"])
    assert first_failed_at.tzinfo is not None

    async with SessionLocal() as db:
        drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
        assert drv.status == DriverStatus.AVAILABLE
        assert drv.idle_since is not None

    # Failed -> Pending (retry) clears failed_at and increments retry_count
    r_retry = await client.post(
        f"/api/v1/orders/{order.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "pending", "reason": "Retry delivery"},
    )
    assert r_retry.status_code == 200
    assert r_retry.json()["retry_count"] == 1
    assert r_retry.json()["failed_at"] is None

    # Second failure gets a new failed_at >= first_failed_at
    await client.post(
        f"/api/v1/orders/{order.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "assigned", "driver_id": str(driver1_id)},
    )
    await client.post(
        f"/api/v1/orders/{order.id}/status",
        headers=_auth_header(tokens["driver1"]),
        json={"status": "in_transit"},
    )
    await asyncio.sleep(0.02)
    r_fail2 = await client.post(
        f"/api/v1/orders/{order.id}/status",
        headers=_auth_header(tokens["driver1"]),
        json={"status": "failed", "reason": "Second attempt failed"},
    )
    assert r_fail2.status_code == 200
    second_failed_at = datetime.fromisoformat(r_fail2.json()["failed_at"])
    assert second_failed_at > first_failed_at

    # Retry again and deliver cleanly
    await client.post(
        f"/api/v1/orders/{order.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "pending", "reason": "Retry #2"},
    )
    await client.post(
        f"/api/v1/orders/{order.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "assigned", "driver_id": str(driver1_id)},
    )
    await client.post(
        f"/api/v1/orders/{order.id}/status",
        headers=_auth_header(tokens["driver1"]),
        json={"status": "in_transit"},
    )
    r_deliver = await client.post(
        f"/api/v1/orders/{order.id}/status",
        headers=_auth_header(tokens["driver1"]),
        data={
            "status": "delivered",
            "receiver_name": "Receiver One",
            "proof_type": "photo",
        },
        files={"proof_file": ("proof.png", PNG_1X1_BYTES, "image/png")},
    )
    assert r_deliver.status_code == 200
    assert r_deliver.json()["status"] == "delivered"

    # Unassign & cancel transitions also refresh driver.idle_since
    order_c = await create_order(status=OrderStatus.PENDING)
    await client.post(
        f"/api/v1/orders/{order_c.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "assigned", "driver_id": str(driver1_id)},
    )
    r_unassign = await client.post(
        f"/api/v1/orders/{order_c.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "pending", "reason": "Reassigning"},
    )
    assert r_unassign.status_code == 200
    async with SessionLocal() as db:
        drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
        assert drv.status == DriverStatus.AVAILABLE
        assert drv.idle_since is not None

    await client.post(
        f"/api/v1/orders/{order_c.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "assigned", "driver_id": str(driver1_id)},
    )
    r_cancel = await client.post(
        f"/api/v1/orders/{order_c.id}/status",
        headers=_auth_header(tokens["admin"]),
        json={"status": "cancelled", "reason": "Cancelled by customer"},
    )
    assert r_cancel.status_code == 200
    async with SessionLocal() as db:
        drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
        assert drv.status == DriverStatus.AVAILABLE
        assert drv.idle_since is not None


@pytest.mark.asyncio
async def test_partial_unique_index_enforces_single_active_order_per_driver(
    isolated_phase1_env,
):
    driver1_id = isolated_phase1_env["ids"]["driver1_id"]
    driver2_id = isolated_phase1_env["ids"]["driver2_id"]
    create_order = isolated_phase1_env["create_order"]
    SessionLocal = isolated_phase1_env["session_factory"]

    # 1. One driver gets one active order; different drivers can work concurrently
    ord_drv1_active = await create_order(
        status=OrderStatus.ASSIGNED,
        driver_id=driver1_id,
    )
    ord_drv2_active = await create_order(
        status=OrderStatus.IN_TRANSIT,
        driver_id=driver2_id,
    )
    assert ord_drv1_active.driver_id == driver1_id
    assert ord_drv2_active.driver_id == driver2_id

    # 2. Historical non-active orders for driver1 are allowed
    for hist_status in (
        OrderStatus.DELIVERED,
        OrderStatus.FAILED,
        OrderStatus.CANCELLED,
    ):
        hist_ord = await create_order(status=hist_status, driver_id=driver1_id)
        assert hist_ord.driver_id == driver1_id

    # 3. Direct DB insert of a second active order for driver1 fails
    for conflicting_status in (OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT):
        async with SessionLocal() as db:
            dup_ord = Order(
                number=f"ORD-DUP-{uuid.uuid4().hex[:10].upper()}",
                tracking_code=uuid.uuid4().hex,
                customer_name="Duplicate Test",
                customer_phone="+919876500888",
                pickup_address="FC Road, Pune",
                pickup_lat=Decimal("18.5204"),
                pickup_lng=Decimal("73.8567"),
                drop_address="Hinjewadi, Pune",
                drop_lat=Decimal("18.5913"),
                drop_lng=Decimal("73.7389"),
                category=OrderCategory.PARCEL,
                description="Bypass test",
                weight_kg=Decimal("2.00"),
                distance_km=Decimal("5.00"),
                base_amount=Decimal("5.00"),
                distance_amount=Decimal("7.50"),
                weight_amount=Decimal("0.00"),
                total=Decimal("12.50"),
                status=conflicting_status,
                driver_id=driver1_id,
            )
            db.add(dup_ord)
            with pytest.raises(IntegrityError) as exc_info:
                await db.commit()
            assert "uq_orders_active_driver" in str(exc_info.value)
            await db.rollback()


@pytest.mark.asyncio
async def test_migration_upgrade_downgrade_backfill_and_duplicate_guard(
    isolated_phase1_env,
    monkeypatch,
):
    driver1_id = isolated_phase1_env["ids"]["driver1_id"]
    admin_id = isolated_phase1_env["ids"]["admin_id"]
    create_order = isolated_phase1_env["create_order"]
    SessionLocal = isolated_phase1_env["session_factory"]
    test_url = isolated_phase1_env["test_url"]

    # Create a historical failed order with an OrderEvent before downgrading
    failed_ord = await create_order(status=OrderStatus.FAILED, driver_id=driver1_id)
    historical_fail_time = datetime(2026, 12, 20, 10, 15, tzinfo=timezone.utc)
    async with SessionLocal() as db:
        db.add(
            OrderEvent(
                order_id=failed_ord.id,
                old_status=OrderStatus.IN_TRANSIT,
                new_status=OrderStatus.FAILED,
                user_id=admin_id,
                reason="Historical failure",
                event_at=historical_fail_time,
            )
        )
        await db.commit()

    def _downgrade():
        monkeypatch.setenv(
            "DATABASE_URL",
            test_url.render_as_string(hide_password=False),
        )
        command.downgrade(_make_alembic_config(test_url), "b7e4d2a1c803")

    def _upgrade():
        monkeypatch.setenv(
            "DATABASE_URL",
            test_url.render_as_string(hide_password=False),
        )
        command.upgrade(_make_alembic_config(test_url), "80a656973144")

    # 1. Downgrade removes columns and indexes while preserving rows
    await asyncio.to_thread(_downgrade)
    async with SessionLocal() as db:
        cols = (
            await db.execute(
                text(
                    "SELECT table_name, column_name "
                    "FROM information_schema.columns "
                    "WHERE (table_name = 'drivers' AND column_name = 'idle_since') "
                    "OR (table_name = 'orders' AND column_name = 'failed_at')"
                )
            )
        ).all()
        assert cols == []

        idxs = (
            await db.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE indexname IN ("
                    "'uq_orders_active_driver', "
                    "'ix_drivers_status_verified_last_seen', "
                    "'ix_drivers_status_verified_idle_since', "
                    "'ix_orders_pending_created_at', "
                    "'ix_orders_in_transit_picked_up_at', "
                    "'ix_orders_failed_retry_failed_at', "
                    "'ix_invoices_unpaid_reminder'"
                    ")"
                )
            )
        ).scalars().all()
        assert idxs == []

        # Insert duplicate active orders via SQL while downgraded (no failed_at col)
        for suffix, st in (("A", "assigned"), ("B", "in_transit")):
            await db.execute(
                text(
                    """
                    INSERT INTO orders (
                        id, number, tracking_code, customer_name,
                        customer_phone, pickup_address, pickup_lat, pickup_lng,
                        drop_address, drop_lat, drop_lng, category,
                        description, weight_kg, distance_km, base_amount,
                        distance_amount, weight_amount, total, status,
                        driver_id
                    ) VALUES (
                        :id, :number, :tracking_code, :customer_name,
                        :customer_phone, 'A', 18.5204, 73.8567,
                        'B', 18.5913, 73.7389, 'parcel',
                        :description, 1.00, 2.00, 5.00,
                        3.00, 0.00, 8.00, :status,
                        :driver_id
                    )
                    """
                ),
                {
                    "id": uuid.uuid4(),
                    "number": f"ORD-DUP-MIG-{suffix}",
                    "tracking_code": f"trk-dup-mig-{suffix.lower()}",
                    "customer_name": f"Dup {suffix}",
                    "customer_phone": f"+91987650070{suffix}",
                    "description": f"Dup {suffix}",
                    "status": st,
                    "driver_id": driver1_id,
                },
            )
        await db.commit()

    # 2. Upgrade refuses cleanly when duplicate active assignments exist
    with pytest.raises(RuntimeError, match="duplicate active assignments"):
        await asyncio.to_thread(_upgrade)

    # Clean up duplicate test rows, then verify upgrade succeeds and backfills failed_at
    async with SessionLocal() as db:
        await db.execute(
            delete(Order).where(
                Order.number.in_(["ORD-DUP-MIG-A", "ORD-DUP-MIG-B"])
            )
        )
        await db.commit()

    await asyncio.to_thread(_upgrade)

    def _upgrade_head():
        monkeypatch.setenv(
            "DATABASE_URL",
            test_url.render_as_string(hide_password=False),
        )
        command.upgrade(_make_alembic_config(test_url), "head")

    await asyncio.to_thread(_upgrade_head)

    async with SessionLocal() as db:
        refreshed_failed = await db.scalar(
            select(Order).where(Order.id == failed_ord.id)
        )
        assert refreshed_failed is not None
        assert refreshed_failed.failed_at == historical_fail_time

        idxs = (
            await db.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE indexname IN ("
                    "'uq_orders_active_driver', "
                    "'ix_drivers_status_verified_last_seen', "
                    "'ix_drivers_status_verified_idle_since', "
                    "'ix_orders_pending_created_at', "
                    "'ix_orders_in_transit_picked_up_at', "
                    "'ix_orders_failed_retry_failed_at', "
                    "'ix_invoices_unpaid_reminder'"
                    ")"
                )
            )
        ).scalars().all()
        assert len(idxs) == 7
