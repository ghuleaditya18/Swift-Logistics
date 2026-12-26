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
from sqlalchemy import func, select, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings as app_config
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import AuditLog, Driver, Order, OrderEvent, Settings, User
from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    UserRole,
    VehicleType,
)
from app.schemas.orders import OrderAssignRequest
from app.services import assignment_service


BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
TEST_PASSWORD = "StrongPhase3TestPassword123!"

# Pickup center: FC Road, Pune (18.5204, 73.8567)
PICKUP_LAT = Decimal("18.5204000")
PICKUP_LNG = Decimal("73.8567000")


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


def _h(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def phase3_env(monkeypatch):
    db_name = f"swift_logistics_p3_{uuid.uuid4().hex[:10]}"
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
            admin = User(
                full_name="Phase3 Admin",
                email="p3-admin@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                full_name="Phase3 Dispatcher",
                email="p3-disp@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            settings_row = Settings(
                singleton_key=1,
                company_name="Swift Logistics",
                auto_dispatch_enabled=False,
            )
            db.add_all([admin, dispatcher, settings_row])
            await db.commit()

            tokens = {
                "admin": create_access_token(admin.id, UserRole.ADMIN),
                "dispatcher": create_access_token(
                    dispatcher.id, UserRole.DISPATCHER
                ),
            }

        async def create_driver(
            *,
            name: str,
            is_active: bool = True,
            is_verified: bool = True,
            status: DriverStatus = DriverStatus.AVAILABLE,
            last_lat: Decimal | None = None,
            last_lng: Decimal | None = None,
            last_seen_at: datetime | None = None,
            idle_since: datetime | None = None,
            vehicle_type: VehicleType = VehicleType.CAR,
        ) -> tuple[User, Driver]:
            tag = uuid.uuid4().hex[:8]
            async with SessionLocal() as db:
                usr = User(
                    full_name=name,
                    email=f"drv-{tag}@swiftlogistics.com",
                    password_hash=hash_password(TEST_PASSWORD),
                    role=UserRole.DRIVER,
                    is_active=is_active,
                )
                db.add(usr)
                await db.flush()
                drv = Driver(
                    user_id=usr.id,
                    licence_no=f"LIC-P3-{tag.upper()}",
                    vehicle_type=vehicle_type,
                    vehicle_no=f"MH12{tag[:6].upper()}",
                    status=status,
                    is_verified=is_verified,
                    last_lat=last_lat,
                    last_lng=last_lng,
                    last_seen_at=last_seen_at,
                    idle_since=idle_since,
                )
                db.add(drv)
                await db.commit()
                await db.refresh(usr)
                await db.refresh(drv)
                return usr, drv

        async def create_order(
            *,
            status: OrderStatus = OrderStatus.PENDING,
            driver_id: uuid.UUID | None = None,
            archived: bool = False,
            pickup_lat: Decimal = PICKUP_LAT,
            pickup_lng: Decimal = PICKUP_LNG,
        ) -> Order:
            now_utc = datetime.now(timezone.utc)
            async with SessionLocal() as db:
                ord_obj = Order(
                    number=f"ORD-P3-{uuid.uuid4().hex[:10].upper()}",
                    tracking_code=uuid.uuid4().hex,
                    customer_name="Phase3 Customer",
                    customer_phone="+919876598765",
                    pickup_address="FC Road, Pune",
                    pickup_lat=pickup_lat,
                    pickup_lng=pickup_lng,
                    drop_address="Hinjewadi, Pune",
                    drop_lat=Decimal("18.5913000"),
                    drop_lng=Decimal("73.7389000"),
                    category=OrderCategory.PARCEL,
                    description="Phase 3 parcel",
                    weight_kg=Decimal("3.00"),
                    distance_km=Decimal("10.00"),
                    base_amount=Decimal("5.00"),
                    distance_amount=Decimal("15.00"),
                    weight_amount=Decimal("0.00"),
                    total=Decimal("20.00"),
                    status=status,
                    driver_id=driver_id,
                    archived_at=now_utc if archived else None,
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
                "admin_id": admin.id,
                "dispatcher_id": dispatcher.id,
                "create_driver": create_driver,
                "create_order": create_order,
                "session_factory": SessionLocal,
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
async def test_manual_assignment_validation_rbac_state_and_history(phase3_env):
    client = phase3_env["client"]
    tokens = phase3_env["tokens"]
    create_driver = phase3_env["create_driver"]
    create_order = phase3_env["create_order"]
    SessionLocal = phase3_env["session_factory"]

    now_utc = datetime.now(timezone.utc)
    drv_ok_user, drv_ok = await create_driver(
        name="Eligible Manual",
        idle_since=now_utc - timedelta(hours=1),
    )
    _, drv_unverified = await create_driver(name="Unverified", is_verified=False)
    _, drv_inactive = await create_driver(name="Inactive", is_active=False)
    _, drv_offline = await create_driver(
        name="Offline", status=DriverStatus.OFFLINE
    )
    _, drv_busy = await create_driver(name="Busy", status=DriverStatus.BUSY)
    _, drv_has_active = await create_driver(name="Has Active")
    await create_order(status=OrderStatus.ASSIGNED, driver_id=drv_has_active.id)

    ord_target = await create_order(status=OrderStatus.PENDING)
    ord_delivered = await create_order(status=OrderStatus.DELIVERED)
    ord_archived = await create_order(status=OrderStatus.PENDING, archived=True)

    driver_token = create_access_token(drv_ok_user.id, UserRole.DRIVER)

    # RBAC & schema validation
    assert (
        await client.post(
            f"/api/v1/orders/{ord_target.id}/assign",
            json={"mode": "manual", "driver_id": str(drv_ok.id)},
        )
    ).status_code == 401
    assert (
        await client.post(
            f"/api/v1/orders/{ord_target.id}/assign",
            headers=_h(driver_token),
            json={"mode": "manual", "driver_id": str(drv_ok.id)},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/orders/{ord_target.id}/assign",
            headers=_h(tokens["dispatcher"]),
            json={"mode": "manual"},
        )
    ).status_code == 422
    assert (
        await client.post(
            f"/api/v1/orders/{ord_target.id}/assign",
            headers=_h(tokens["dispatcher"]),
            json={"mode": "automatic", "driver_id": str(drv_ok.id)},
        )
    ).status_code == 422

    # Reject ineligible drivers -> 409
    for bad_drv in (
        drv_unverified,
        drv_inactive,
        drv_offline,
        drv_busy,
        drv_has_active,
    ):
        res = await client.post(
            f"/api/v1/orders/{ord_target.id}/assign",
            headers=_h(tokens["dispatcher"]),
            json={"mode": "manual", "driver_id": str(bad_drv.id)},
        )
        assert res.status_code == 409

    # Reject ineligible order & archived order -> 409; missing order -> 404
    assert (
        await client.post(
            f"/api/v1/orders/{ord_delivered.id}/assign",
            headers=_h(tokens["admin"]),
            json={"mode": "manual", "driver_id": str(drv_ok.id)},
        )
    ).status_code == 409
    assert (
        await client.post(
            f"/api/v1/orders/{ord_archived.id}/assign",
            headers=_h(tokens["admin"]),
            json={"mode": "manual", "driver_id": str(drv_ok.id)},
        )
    ).status_code == 409
    assert (
        await client.post(
            f"/api/v1/orders/{uuid.uuid4()}/assign",
            headers=_h(tokens["admin"]),
            json={"mode": "manual", "driver_id": str(drv_ok.id)},
        )
    ).status_code == 404

    # Reject stale expected_version -> 409
    stale_res = await client.post(
        f"/api/v1/orders/{ord_target.id}/assign",
        headers=_h(tokens["dispatcher"]),
        json={
            "mode": "manual",
            "driver_id": str(drv_ok.id),
            "expected_version": ord_target.version + 5,
        },
    )
    assert stale_res.status_code == 409

    # Successful manual assignment
    ok_res = await client.post(
        f"/api/v1/orders/{ord_target.id}/assign",
        headers=_h(tokens["dispatcher"]),
        json={
            "mode": "manual",
            "driver_id": str(drv_ok.id),
            "expected_version": ord_target.version,
        },
    )
    assert ok_res.status_code == 200
    body = ok_res.json()
    assert body["status"] == "assigned"
    assert body["driver_id"] == str(drv_ok.id)
    assert body["assigned_at"] is not None
    assert body["version"] == ord_target.version + 1
    assert body["assignment_mode"] == "manual"
    assert body["selection_strategy"] == "manual"
    assert body["event_id"] is not None

    # Verify DB: driver is BUSY, idle_since cleared, OrderEvent & AuditLog persisted
    async with SessionLocal() as db:
        refreshed_drv = await db.scalar(
            select(Driver).where(Driver.id == drv_ok.id)
        )
        assert refreshed_drv.status == DriverStatus.BUSY
        assert refreshed_drv.idle_since is None

        ev = await db.scalar(
            select(OrderEvent).where(OrderEvent.order_id == ord_target.id)
        )
        assert ev is not None
        assert ev.old_status == OrderStatus.PENDING
        assert ev.new_status == OrderStatus.ASSIGNED

        audit = await db.scalar(
            select(AuditLog).where(
                AuditLog.entity_id == ord_target.id,
                AuditLog.action == "STATUS_CHANGE",
            )
        )
        assert audit is not None
        assert audit.module == "Orders"
        assert audit.new_values["driver_id"] == str(drv_ok.id)


@pytest.mark.asyncio
async def test_automatic_assignment_priority_and_fallback_policies(phase3_env):
    client = phase3_env["client"]
    tokens = phase3_env["tokens"]
    create_driver = phase3_env["create_driver"]
    create_order = phase3_env["create_order"]
    SessionLocal = phase3_env["session_factory"]

    now_utc = datetime.now(timezone.utc)

    # Ineligible drivers closer to pickup than anyone else (must be ignored)
    await create_driver(
        name="Closer Unverified",
        is_verified=False,
        last_lat=PICKUP_LAT,
        last_lng=PICKUP_LNG,
        last_seen_at=now_utc - timedelta(minutes=1),
    )
    await create_driver(
        name="Closer Inactive",
        is_active=False,
        last_lat=PICKUP_LAT,
        last_lng=PICKUP_LNG,
        last_seen_at=now_utc - timedelta(minutes=1),
    )
    await create_driver(
        name="Closer Offline",
        status=DriverStatus.OFFLINE,
        last_lat=PICKUP_LAT,
        last_lng=PICKUP_LNG,
        last_seen_at=now_utc - timedelta(minutes=1),
    )
    await create_driver(
        name="Closer Busy",
        status=DriverStatus.BUSY,
        last_lat=PICKUP_LAT,
        last_lng=PICKUP_LNG,
        last_seen_at=now_utc - timedelta(minutes=1),
    )
    _, drv_active = await create_driver(
        name="Closer Has Active",
        last_lat=PICKUP_LAT,
        last_lng=PICKUP_LNG,
        last_seen_at=now_utc - timedelta(minutes=1),
    )
    await create_order(status=OrderStatus.IN_TRANSIT, driver_id=drv_active.id)

    # Stale location (> 10 minutes old) closer to pickup -> ignored for Priority 1
    _, drv_stale = await create_driver(
        name="Stale Closer",
        last_lat=PICKUP_LAT,
        last_lng=PICKUP_LNG,
        last_seen_at=now_utc - timedelta(minutes=11),
        idle_since=now_utc - timedelta(minutes=20),
    )
    # Two fresh-location eligible drivers: drv_near (~0.5 km) vs drv_far (~7 km)
    _, drv_far = await create_driver(
        name="Fresh Far",
        last_lat=Decimal("18.5800000"),
        last_lng=Decimal("73.8567000"),
        last_seen_at=now_utc - timedelta(minutes=3),
        idle_since=now_utc - timedelta(hours=5),
    )
    _, drv_near = await create_driver(
        name="Fresh Near",
        last_lat=Decimal("18.5240000"),
        last_lng=Decimal("73.8567000"),
        last_seen_at=now_utc - timedelta(minutes=5),
        idle_since=now_utc - timedelta(minutes=30),
    )

    # Priority 1: Selects drv_near despite drv_stale (0m) and drv_far (longer idle)
    ord1 = await create_order(status=OrderStatus.PENDING)
    r1 = await client.post(
        f"/api/v1/orders/{ord1.id}/assign",
        headers=_h(tokens["dispatcher"]),
        json={"mode": "automatic", "expected_version": ord1.version},
    )
    assert r1.status_code == 200
    assert r1.json()["driver_id"] == str(drv_near.id)
    assert r1.json()["selection_strategy"] == "nearest_recent_location"

    # Second auto-assign picks drv_far (still fresh location < 10 min)
    ord2 = await create_order(status=OrderStatus.PENDING)
    r2 = await client.post(
        f"/api/v1/orders/{ord2.id}/assign",
        headers=_h(tokens["admin"]),
        json={"mode": "automatic"},
    )
    assert r2.status_code == 200
    assert r2.json()["driver_id"] == str(drv_far.id)
    assert r2.json()["selection_strategy"] == "nearest_recent_location"

    # Priority 2: drv_stale (idle 20m) remains; add longer-idle & NULL-idle drivers
    _, drv_null_idle = await create_driver(
        name="Null Idle Legacy",
        idle_since=None,
    )
    _, drv_longest_idle = await create_driver(
        name="Longest Idle",
        idle_since=now_utc - timedelta(hours=6),
    )

    ord3 = await create_order(status=OrderStatus.PENDING)
    r3 = await client.post(
        f"/api/v1/orders/{ord3.id}/assign",
        headers=_h(tokens["dispatcher"]),
        json={"mode": "automatic"},
    )
    assert r3.status_code == 200
    assert r3.json()["driver_id"] == str(drv_longest_idle.id)
    assert r3.json()["selection_strategy"] == "longest_idle"

    # Next fallback picks drv_stale (known idle 20m) BEFORE NULL (NULLS LAST policy)
    ord4 = await create_order(status=OrderStatus.PENDING)
    r4 = await client.post(
        f"/api/v1/orders/{ord4.id}/assign",
        headers=_h(tokens["dispatcher"]),
        json={"mode": "automatic"},
    )
    assert r4.status_code == 200
    assert r4.json()["driver_id"] == str(drv_stale.id)
    assert r4.json()["selection_strategy"] == "longest_idle"

    # Next fallback selects drv_null_idle cleanly without errors
    ord5 = await create_order(status=OrderStatus.PENDING)
    r5 = await client.post(
        f"/api/v1/orders/{ord5.id}/assign",
        headers=_h(tokens["dispatcher"]),
        json={"mode": "automatic"},
    )
    assert r5.status_code == 200
    assert r5.json()["driver_id"] == str(drv_null_idle.id)
    assert r5.json()["selection_strategy"] == "longest_idle"

    # Verify DB state on ord5 & drv_null_idle
    async with SessionLocal() as db:
        refreshed_drv = await db.scalar(
            select(Driver).where(Driver.id == drv_null_idle.id)
        )
        assert refreshed_drv.status == DriverStatus.BUSY
        assert refreshed_drv.idle_since is None
        ev = await db.scalar(
            select(OrderEvent).where(OrderEvent.order_id == ord5.id)
        )
        assert ev is not None
        audit = await db.scalar(
            select(AuditLog).where(AuditLog.entity_id == ord5.id)
        )
        assert audit is not None

    # No eligible drivers left -> HTTP 409
    ord6 = await create_order(status=OrderStatus.PENDING)
    r6 = await client.post(
        f"/api/v1/orders/{ord6.id}/assign",
        headers=_h(tokens["dispatcher"]),
        json={"mode": "automatic"},
    )
    assert r6.status_code == 409
    assert "No eligible available driver" in r6.json()["error"]["message"]


@pytest.mark.asyncio
async def test_concurrent_manual_and_auto_assignment_and_rollback(
    phase3_env,
    monkeypatch,
):
    client = phase3_env["client"]
    tokens = phase3_env["tokens"]
    create_driver = phase3_env["create_driver"]
    create_order = phase3_env["create_order"]
    SessionLocal = phase3_env["session_factory"]

    now_utc = datetime.now(timezone.utc)
    _, last_drv = await create_driver(
        name="Last Available Driver",
        idle_since=now_utc - timedelta(hours=1),
    )

    # 1. Two dispatchers assign two orders to the SAME last driver concurrently
    ord_a = await create_order(status=OrderStatus.PENDING)
    ord_b = await create_order(status=OrderStatus.PENDING)

    res_a, res_b = await asyncio.gather(
        client.post(
            f"/api/v1/orders/{ord_a.id}/assign",
            headers=_h(tokens["admin"]),
            json={"mode": "manual", "driver_id": str(last_drv.id)},
        ),
        client.post(
            f"/api/v1/orders/{ord_b.id}/assign",
            headers=_h(tokens["dispatcher"]),
            json={"mode": "manual", "driver_id": str(last_drv.id)},
        ),
    )
    assert sorted([res_a.status_code, res_b.status_code]) == [200, 409]

    async with SessionLocal() as db:
        active_count = await db.scalar(
            select(func.count(Order.id)).where(
                Order.driver_id == last_drv.id,
                Order.status.in_([OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT]),
            )
        )
        assert active_count == 1

        # Direct DB insert bypassing service still fails at uq_orders_active_driver
        direct_dup = Order(
            number=f"ORD-BYPASS-{uuid.uuid4().hex[:8].upper()}",
            tracking_code=uuid.uuid4().hex,
            customer_name="Bypass",
            customer_phone="+919876500000",
            pickup_address="A",
            pickup_lat=PICKUP_LAT,
            pickup_lng=PICKUP_LNG,
            drop_address="B",
            drop_lat=Decimal("18.5913000"),
            drop_lng=Decimal("73.7389000"),
            category=OrderCategory.PARCEL,
            description="Bypass",
            weight_kg=Decimal("1.00"),
            distance_km=Decimal("2.00"),
            base_amount=Decimal("5.00"),
            distance_amount=Decimal("3.00"),
            weight_amount=Decimal("0.00"),
            total=Decimal("8.00"),
            status=OrderStatus.ASSIGNED,
            driver_id=last_drv.id,
        )
        db.add(direct_dup)
        with pytest.raises(IntegrityError) as exc_info:
            await db.commit()
        assert "uq_orders_active_driver" in str(exc_info.value)
        await db.rollback()

    # 2. Concurrent automatic assignments with ONLY ONE available driver
    _, sole_auto_drv = await create_driver(
        name="Sole Auto Driver",
        idle_since=now_utc - timedelta(hours=2),
    )
    auto_1 = await create_order(status=OrderStatus.PENDING)
    auto_2 = await create_order(status=OrderStatus.PENDING)

    ra1, ra2 = await asyncio.gather(
        client.post(
            f"/api/v1/orders/{auto_1.id}/assign",
            headers=_h(tokens["admin"]),
            json={"mode": "automatic"},
        ),
        client.post(
            f"/api/v1/orders/{auto_2.id}/assign",
            headers=_h(tokens["dispatcher"]),
            json={"mode": "automatic"},
        ),
    )
    assert sorted([ra1.status_code, ra2.status_code]) == [200, 409]

    async with SessionLocal() as db:
        active_for_sole = await db.scalar(
            select(func.count(Order.id)).where(
                Order.driver_id == sole_auto_drv.id,
                Order.status.in_([OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT]),
            )
        )
        assert active_for_sole == 1

    # 3. Concurrent auto-assignments with TWO available drivers -> distinct drivers
    _, drv_x = await create_driver(
        name="Auto X",
        idle_since=now_utc - timedelta(hours=3),
    )
    _, drv_y = await create_driver(
        name="Auto Y",
        idle_since=now_utc - timedelta(hours=1),
    )
    pair_1 = await create_order(status=OrderStatus.PENDING)
    pair_2 = await create_order(status=OrderStatus.PENDING)

    rp1, rp2 = await asyncio.gather(
        client.post(
            f"/api/v1/orders/{pair_1.id}/assign",
            headers=_h(tokens["admin"]),
            json={"mode": "automatic"},
        ),
        client.post(
            f"/api/v1/orders/{pair_2.id}/assign",
            headers=_h(tokens["dispatcher"]),
            json={"mode": "automatic"},
        ),
    )
    assert rp1.status_code == 200
    assert rp2.status_code == 200
    assigned_driver_ids = {rp1.json()["driver_id"], rp2.json()["driver_id"]}
    assert assigned_driver_ids == {str(drv_x.id), str(drv_y.id)}

    # 4. Rollback test: failure during audit log leaves zero partial changes
    rb_idle = now_utc - timedelta(hours=4)
    _, rb_drv = await create_driver(name="Rollback Driver", idle_since=rb_idle)
    rb_ord = await create_order(status=OrderStatus.PENDING)

    async def boom_audit(*args, **kwargs):
        raise RuntimeError("Simulated audit DB failure")

    monkeypatch.setattr(assignment_service, "record_audit_log", boom_audit)
    with pytest.raises(RuntimeError, match="Simulated audit DB failure"):
        async with SessionLocal() as db:
            admin_usr = await db.scalar(
                select(User).where(User.role == UserRole.ADMIN).limit(1)
            )
            await assignment_service.assign_driver(
                db=db,
                order_id=rb_ord.id,
                payload=OrderAssignRequest(
                    mode="manual",
                    driver_id=rb_drv.id,
                ),
                actor=admin_usr,
            )
    monkeypatch.undo()

    async with SessionLocal() as db:
        ref_ord = await db.scalar(select(Order).where(Order.id == rb_ord.id))
        ref_drv = await db.scalar(select(Driver).where(Driver.id == rb_drv.id))
        assert ref_ord.status == OrderStatus.PENDING
        assert ref_ord.driver_id is None
        assert ref_ord.version == rb_ord.version
        assert ref_drv.status == DriverStatus.AVAILABLE
        assert ref_drv.idle_since == rb_idle
        assert (
            await db.scalar(
                select(OrderEvent).where(OrderEvent.order_id == rb_ord.id)
            )
            is None
        )
        assert (
            await db.scalar(
                select(AuditLog).where(AuditLog.entity_id == rb_ord.id)
            )
            is None
        )
