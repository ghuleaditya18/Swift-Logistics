from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
from apscheduler.triggers.interval import IntervalTrigger
from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import func, select, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings as app_config
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import (
    AuditLog,
    Driver,
    Invoice,
    Notification,
    Order,
    OrderEvent,
    Settings,
    User,
)
from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    UserRole,
    VehicleType,
)
from app.providers.notification_provider import (
    FakeNotificationProvider,
    NotificationDeliveryOutcome,
)
from app.schemas.orders import OrderAssignRequest
from app.services import (
    assignment_service,
    notifications_service,
    scheduler_jobs_service,
)
from app.worker import (
    _run_isolated_job,
    _write_heartbeat,
    build_scheduler,
    shutdown_worker_gracefully,
)


BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
TEST_PASSWORD = "StrongPhase4TestPassword123!"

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
async def phase4_env(monkeypatch):
    db_name = f"swift_logistics_p4_{uuid.uuid4().hex[:10]}"
    admin_url = _build_db_url("postgres")
    test_url = _build_db_url(db_name)

    admin_engine = create_async_engine(
        admin_url,
        isolation_level="AUTOCOMMIT",
        poolclass=NullPool,
    )
    async with admin_engine.connect() as conn:
        await conn.execute(
            text(f'CREATE DATABASE "{db_name}" OWNER "{app_config.POSTGRES_USER}"')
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
    session_factory = async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
    )

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    async with session_factory() as session:
        session.add(Settings(singleton_key=1))

        admin = User(
            id=uuid.uuid4(),
            full_name="Phase4 Admin",
            email="p4admin@swiftlogistics.com",
            password_hash=hash_password(TEST_PASSWORD),
            role=UserRole.ADMIN,
            is_active=True,
        )
        dispatcher = User(
            id=uuid.uuid4(),
            full_name="Phase4 Dispatcher",
            email="p4dispatch@swiftlogistics.com",
            password_hash=hash_password(TEST_PASSWORD),
            role=UserRole.DISPATCHER,
            is_active=True,
        )
        driver_viewer = User(
            id=uuid.uuid4(),
            full_name="Phase4 Driver",
            email="p4driver@swiftlogistics.com",
            password_hash=hash_password(TEST_PASSWORD),
            role=UserRole.DRIVER,
            is_active=True,
        )
        session.add_all([admin, dispatcher, driver_viewer])
        await session.commit()

    tokens = {
        "admin": create_access_token(
            user_id=admin.id,
            role=admin.role,
        ),
        "dispatcher": create_access_token(
            user_id=dispatcher.id,
            role=dispatcher.role,
        ),
        "driver": create_access_token(
            user_id=driver_viewer.id,
            role=driver_viewer.role,
        ),
    }

    try:
        yield {
            "db_url": test_url,
            "engine": engine,
            "session_factory": session_factory,
            "tokens": tokens,
            "admin_id": admin.id,
            "dispatcher_id": dispatcher.id,
        }
    finally:
        app.dependency_overrides.clear()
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


async def _create_driver(
    session,
    *,
    tag: str,
    status: DriverStatus = DriverStatus.AVAILABLE,
    is_verified: bool = True,
    is_active: bool = True,
    idle_since: datetime | None = None,
    last_lat: Decimal | None = None,
    last_lng: Decimal | None = None,
    last_seen_at: datetime | None = None,
) -> Driver:
    user = User(
        id=uuid.uuid4(),
        full_name=f"Driver {tag}",
        email=f"drv_{tag}_{uuid.uuid4().hex[:6]}@swiftlogistics.com",
        password_hash=hash_password(TEST_PASSWORD),
        role=UserRole.DRIVER,
        is_active=is_active,
    )
    session.add(user)
    await session.flush()

    drv = Driver(
        id=uuid.uuid4(),
        user_id=user.id,
        vehicle_type=VehicleType.MOTORCYCLE,
        vehicle_no=f"MH20{uuid.uuid4().hex[:6].upper()}",
        licence_no=f"LIC-{tag}-{uuid.uuid4().hex[:8].upper()}",
        status=status,
        is_verified=is_verified,
        idle_since=idle_since,
        last_lat=last_lat,
        last_lng=last_lng,
        last_seen_at=last_seen_at,
    )
    session.add(drv)
    await session.flush()
    return drv


async def _create_order(
    session,
    *,
    number: str | None = None,
    tracking_code: str | None = None,
    status: OrderStatus = OrderStatus.PENDING,
    driver_id: uuid.UUID | None = None,
    customer_email: str | None = "customer@example.com",
    customer_phone: str = "+919876543210",
    picked_up_at: datetime | None = None,
    failed_at: datetime | None = None,
    retry_count: int = 0,
    created_at: datetime | None = None,
    archived_at: datetime | None = None,
) -> Order:
    now_utc = datetime.now(timezone.utc)
    order = Order(
        id=uuid.uuid4(),
        number=number or f"ORD-P4-{uuid.uuid4().hex[:8].upper()}",
        tracking_code=tracking_code or f"TRK-{uuid.uuid4().hex[:12].upper()}",
        customer_name="Customer Test",
        customer_phone=customer_phone,
        customer_email=customer_email,
        pickup_address="FC Road, Pune",
        pickup_lat=PICKUP_LAT,
        pickup_lng=PICKUP_LNG,
        drop_address="Koregaon Park, Pune",
        drop_lat=Decimal("18.5362000"),
        drop_lng=Decimal("73.8939000"),
        category=OrderCategory.PARCEL,
        description="Phase 4 test package",
        weight_kg=Decimal("2.50"),
        distance_km=Decimal("5.00"),
        base_amount=Decimal("50.00"),
        distance_amount=Decimal("40.00"),
        weight_amount=Decimal("10.00"),
        total=Decimal("100.00"),
        status=status,
        driver_id=driver_id,
        picked_up_at=picked_up_at,
        failed_at=failed_at,
        retry_count=retry_count,
        archived_at=archived_at,
        created_at=created_at or now_utc,
        updated_at=created_at or now_utc,
    )
    session.add(order)
    await session.flush()
    return order


# ---------------------------------------------------------------------------
# 1. JOB 1 — AUTOMATIC DISPATCH (SCENARIOS 1-7)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_auto_dispatch_respects_disabled_flag_and_no_pending_orders(phase4_env):
    sf = phase4_env["session_factory"]
    engine = phase4_env["engine"]
    now = datetime.now(timezone.utc)

    async with sf() as db:
        await _create_driver(db, tag="disabled1", idle_since=now - timedelta(hours=1))
        o1 = await _create_order(db, number="ORD-DISABLED-1")
        await db.commit()

    # Scenario 1: auto_dispatch_enabled defaults to False -> skips cleanly
    res1 = await scheduler_jobs_service.run_auto_dispatch_job(sf, lock_engine=engine)
    assert res1["executed"] is True
    assert res1["skipped_disabled"] is True
    assert res1["assigned_count"] == 0

    async with sf() as db:
        refreshed = await db.get(Order, o1.id)
        assert refreshed.status == OrderStatus.PENDING
        await db.delete(refreshed)
        await db.execute(text("UPDATE settings SET auto_dispatch_enabled = TRUE"))
        await db.commit()

    # Scenario 2: enabled, zero pending orders -> does nothing cleanly
    res2 = await scheduler_jobs_service.run_auto_dispatch_job(sf, lock_engine=engine)
    assert res2["executed"] is True
    assert res2["assigned_count"] == 0


@pytest.mark.asyncio
async def test_auto_dispatch_oldest_first_phase3_selection_and_stop_limits(phase4_env):
    sf = phase4_env["session_factory"]
    engine = phase4_env["engine"]
    now = datetime.now(timezone.utc)

    async with sf() as db:
        await db.execute(text("UPDATE settings SET auto_dispatch_enabled = TRUE"))
        # Nearest driver with fresh location (<10 min)
        drv_near = await _create_driver(
            db,
            tag="near",
            last_lat=Decimal("18.5210000"),
            last_lng=Decimal("73.8570000"),
            last_seen_at=now - timedelta(minutes=2),
            idle_since=now - timedelta(minutes=10),
        )
        # Fallback driver with stale location (>10 min) and longer idle time
        drv_idle = await _create_driver(
            db,
            tag="idle",
            last_lat=Decimal("18.5205000"),
            last_lng=Decimal("73.8568000"),
            last_seen_at=now - timedelta(minutes=25),
            idle_since=now - timedelta(hours=3),
        )
        # Ineligible drivers: unverified, offline, already active order
        await _create_driver(db, tag="unverified", is_verified=False)
        await _create_driver(db, tag="offline", status=DriverStatus.OFFLINE)

        o_oldest = await _create_order(
            db, number="ORD-AGE-1", created_at=now - timedelta(hours=3)
        )
        o_second = await _create_order(
            db, number="ORD-AGE-2", created_at=now - timedelta(hours=2)
        )
        o_newest = await _create_order(
            db, number="ORD-AGE-3", created_at=now - timedelta(hours=1)
        )
        o_archived = await _create_order(
            db,
            number="ORD-ARCHIVED",
            created_at=now - timedelta(hours=5),
            archived_at=now - timedelta(hours=1),
        )
        o_delivered = await _create_order(
            db,
            number="ORD-DONE",
            status=OrderStatus.DELIVERED,
            created_at=now - timedelta(hours=6),
        )
        await db.commit()

    # Scenarios 3, 4, 5, 6, 7
    res = await scheduler_jobs_service.run_auto_dispatch_job(sf, lock_engine=engine)
    assert res["assigned_count"] == 2
    assert res["stopped_reason"] == "no_eligible_drivers"

    async with sf() as db:
        r_oldest = await db.get(Order, o_oldest.id)
        r_second = await db.get(Order, o_second.id)
        r_newest = await db.get(Order, o_newest.id)
        r_archived = await db.get(Order, o_archived.id)
        r_delivered = await db.get(Order, o_delivered.id)

        assert r_oldest.status == OrderStatus.ASSIGNED
        assert r_oldest.driver_id == drv_near.id  # Fresh nearest picked first
        assert r_second.status == OrderStatus.ASSIGNED
        assert (
            r_second.driver_id == drv_idle.id
        )  # Second oldest gets remaining eligible driver
        assert (
            r_newest.status == OrderStatus.PENDING
        )  # Left pending when no driver left
        assert r_archived.status == OrderStatus.PENDING  # Archived skipped
        assert r_delivered.status == OrderStatus.DELIVERED  # Incorrect status untouched


# ---------------------------------------------------------------------------
# 2. JOB 2 — STALE TRANSIT FAILURE (SCENARIOS 8-15)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stale_transit_failure_releases_driver_audits_notifies_idempotently(
    phase4_env,
):
    sf = phase4_env["session_factory"]
    engine = phase4_env["engine"]
    now = datetime.now(timezone.utc)

    async with sf() as db:
        drv_active = await _create_driver(
            db, tag="stale_active", status=DriverStatus.BUSY
        )
        drv_inactive = await _create_driver(
            db,
            tag="stale_inactive",
            status=DriverStatus.BUSY,
            is_active=False,
        )
        drv_fresh = await _create_driver(
            db, tag="fresh_transit", status=DriverStatus.BUSY
        )

        stale_old = await _create_order(
            db,
            number="ORD-STALE-25H",
            status=OrderStatus.IN_TRANSIT,
            driver_id=drv_active.id,
            picked_up_at=now - timedelta(hours=25),
        )
        stale_inactive = await _create_order(
            db,
            number="ORD-STALE-INACT",
            status=OrderStatus.IN_TRANSIT,
            driver_id=drv_inactive.id,
            picked_up_at=now - timedelta(hours=26),
        )
        recent_transit = await _create_order(
            db,
            number="ORD-RECENT-10H",
            status=OrderStatus.IN_TRANSIT,
            driver_id=drv_fresh.id,
            picked_up_at=now - timedelta(hours=10),
        )
        await db.commit()

    # Scenarios 8-14
    res = await scheduler_jobs_service.run_stale_transit_failure_job(
        sf, lock_engine=engine
    )
    assert res["failed_count"] == 2

    async with sf() as db:
        o_stale = await db.get(Order, stale_old.id)
        o_inact = await db.get(Order, stale_inactive.id)
        o_recent = await db.get(Order, recent_transit.id)
        d_act = await db.get(Driver, drv_active.id)
        d_inact = await db.get(Driver, drv_inactive.id)
        d_fresh = await db.get(Driver, drv_fresh.id)

        assert o_stale.status == OrderStatus.FAILED
        assert o_stale.failed_at is not None
        assert "24 hours" in (o_stale.failure_reason or "")
        assert d_act.status == DriverStatus.AVAILABLE
        assert d_act.idle_since is not None

        assert o_inact.status == OrderStatus.FAILED
        assert d_inact.status == DriverStatus.OFFLINE  # Inactive driver stays offline

        assert o_recent.status == OrderStatus.IN_TRANSIT
        assert d_fresh.status == DriverStatus.BUSY

        events_count = await db.scalar(
            select(func.count(OrderEvent.id)).where(OrderEvent.order_id == stale_old.id)
        )
        audits_count = await db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.entity_type == "order",
                AuditLog.entity_id == stale_old.id,
            )
        )
        notifs_count = await db.scalar(
            select(func.count(Notification.id)).where(
                Notification.order_id == stale_old.id
            )
        )
        assert events_count == 1
        assert audits_count == 1
        assert notifs_count == 2  # email + sms

    # Scenario 15: repeated execution does not duplicate events/audits/notifications
    res_repeat = await scheduler_jobs_service.run_stale_transit_failure_job(
        sf, lock_engine=engine
    )
    assert res_repeat["failed_count"] == 0

    async with sf() as db:
        assert (
            await db.scalar(
                select(func.count(OrderEvent.id)).where(
                    OrderEvent.order_id == stale_old.id
                )
            )
            == 1
        )
        assert (
            await db.scalar(
                select(func.count(Notification.id)).where(
                    Notification.order_id == stale_old.id
                )
            )
            == 2
        )


# ---------------------------------------------------------------------------
# 3. JOB 3 — FAILED-ORDER RETRY (SCENARIOS 16-22)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_failed_order_retry_eligibility_limits_and_idempotency(phase4_env):
    sf = phase4_env["session_factory"]
    engine = phase4_env["engine"]
    now = datetime.now(timezone.utc)

    async with sf() as db:
        await db.execute(text("UPDATE settings SET auto_dispatch_enabled = TRUE"))
        await _create_driver(db, tag="no_auto_assign_in_job3")

        o_eligible = await _create_order(
            db,
            number="ORD-RETRY-OK",
            status=OrderStatus.FAILED,
            failed_at=now - timedelta(hours=12),
            retry_count=1,
        )
        # Preserve prior failure event
        db.add(
            OrderEvent(
                order_id=o_eligible.id,
                old_status=OrderStatus.IN_TRANSIT,
                new_status=OrderStatus.FAILED,
                reason="Initial delivery attempt failed.",
                event_at=now - timedelta(hours=12),
            )
        )
        o_maxed = await _create_order(
            db,
            number="ORD-RETRY-MAX3",
            status=OrderStatus.FAILED,
            failed_at=now - timedelta(hours=6),
            retry_count=3,
        )
        o_too_old = await _create_order(
            db,
            number="ORD-RETRY-OLD",
            status=OrderStatus.FAILED,
            failed_at=now - timedelta(hours=50),
            retry_count=0,
        )
        o_delivered = await _create_order(
            db,
            number="ORD-RETRY-DELIV",
            status=OrderStatus.DELIVERED,
            failed_at=now - timedelta(hours=2),
        )
        o_cancelled = await _create_order(
            db,
            number="ORD-RETRY-CANC",
            status=OrderStatus.CANCELLED,
            failed_at=now - timedelta(hours=2),
        )
        await db.commit()

    # Scenarios 16-21
    res = await scheduler_jobs_service.run_failed_order_retry_job(
        sf, lock_engine=engine
    )
    assert res["retried_count"] == 1

    async with sf() as db:
        r_ok = await db.get(Order, o_eligible.id)
        r_max = await db.get(Order, o_maxed.id)
        r_old = await db.get(Order, o_too_old.id)
        r_deliv = await db.get(Order, o_delivered.id)
        r_canc = await db.get(Order, o_cancelled.id)

        assert r_ok.status == OrderStatus.PENDING
        assert r_ok.driver_id is None  # Job 3 never auto-assigns
        assert r_ok.retry_count == 2
        assert r_ok.failed_at is None

        assert r_max.status == OrderStatus.FAILED
        assert r_max.retry_count == 3
        assert r_old.status == OrderStatus.FAILED
        assert r_deliv.status == OrderStatus.DELIVERED
        assert r_canc.status == OrderStatus.CANCELLED

        events = list(
            (
                await db.scalars(
                    select(OrderEvent)
                    .where(OrderEvent.order_id == o_eligible.id)
                    .order_by(OrderEvent.event_at.asc())
                )
            ).all()
        )
        assert [e.new_status for e in events] == [
            OrderStatus.FAILED,
            OrderStatus.PENDING,
        ]

    # Scenario 22: repeated execution does not increment retry_count again
    res_repeat = await scheduler_jobs_service.run_failed_order_retry_job(
        sf, lock_engine=engine
    )
    assert res_repeat["retried_count"] == 0
    async with sf() as db:
        r_ok = await db.get(Order, o_eligible.id)
        assert r_ok.retry_count == 2


# ---------------------------------------------------------------------------
# 4. JOB 4 — UNPAID INVOICE REMINDERS (SCENARIOS 23-30)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unpaid_invoice_reminders_rules_sms_fallback_and_concurrency(phase4_env):
    sf = phase4_env["session_factory"]
    engine = phase4_env["engine"]
    now = datetime.now(timezone.utc)

    async with sf() as db:
        # 23: Eligible unpaid >30d with email
        o_elig = await _create_order(
            db, number="ORD-INV-ELIG", customer_email="bill@example.com"
        )
        inv_elig = Invoice(
            number="INV-ELIG-1",
            order_id=o_elig.id,
            subtotal=Decimal("100.00"),
            tax_rate=Decimal("0.18"),
            tax=Decimal("18.00"),
            total=Decimal("118.00"),
            created_at=now - timedelta(days=35),
            updated_at=now - timedelta(days=35),
        )
        # 28: Missing email -> SMS fallback
        o_sms = await _create_order(
            db,
            number="ORD-INV-SMS",
            customer_email=None,
            customer_phone="+919988776655",
        )
        inv_sms = Invoice(
            number="INV-SMS-1",
            order_id=o_sms.id,
            subtotal=Decimal("100.00"),
            tax_rate=Decimal("0.18"),
            tax=Decimal("18.00"),
            total=Decimal("118.00"),
            created_at=now - timedelta(days=40),
            updated_at=now - timedelta(days=40),
            reminder_count=1,
            last_reminded_at=now - timedelta(days=8),
        )
        # 24: Younger than 30 days -> excluded
        o_young = await _create_order(db, number="ORD-INV-YOUNG")
        inv_young = Invoice(
            number="INV-YOUNG-1",
            order_id=o_young.id,
            subtotal=Decimal("100.00"),
            tax_rate=Decimal("0.18"),
            tax=Decimal("18.00"),
            total=Decimal("118.00"),
            created_at=now - timedelta(days=20),
            updated_at=now - timedelta(days=20),
        )
        # 25: Paid -> excluded
        o_paid = await _create_order(db, number="ORD-INV-PAID")
        inv_paid = Invoice(
            number="INV-PAID-1",
            order_id=o_paid.id,
            subtotal=Decimal("100.00"),
            tax_rate=Decimal("0.18"),
            tax=Decimal("18.00"),
            total=Decimal("118.00"),
            paid_at=now - timedelta(days=1),
            created_at=now - timedelta(days=45),
            updated_at=now - timedelta(days=1),
        )
        # 26: Within 7-day cooldown -> excluded
        o_cool = await _create_order(db, number="ORD-INV-COOL")
        inv_cool = Invoice(
            number="INV-COOL-1",
            order_id=o_cool.id,
            subtotal=Decimal("100.00"),
            tax_rate=Decimal("0.18"),
            tax=Decimal("18.00"),
            total=Decimal("118.00"),
            created_at=now - timedelta(days=45),
            updated_at=now - timedelta(days=3),
            reminder_count=1,
            last_reminded_at=now - timedelta(days=3),
        )
        # 27: Exhausted 3 reminders -> excluded
        o_max = await _create_order(db, number="ORD-INV-MAX3")
        inv_max = Invoice(
            number="INV-MAX-1",
            order_id=o_max.id,
            subtotal=Decimal("100.00"),
            tax_rate=Decimal("0.18"),
            tax=Decimal("18.00"),
            total=Decimal("118.00"),
            created_at=now - timedelta(days=60),
            updated_at=now - timedelta(days=10),
            reminder_count=3,
            last_reminded_at=now - timedelta(days=10),
        )
        session_items = [inv_elig, inv_sms, inv_young, inv_paid, inv_cool, inv_max]
        db.add_all(session_items)
        await db.commit()

    res = await scheduler_jobs_service.run_unpaid_invoice_reminder_job(
        sf, lock_engine=engine
    )
    assert res["reminded_count"] == 2

    async with sf() as db:
        r_elig = await db.get(Invoice, inv_elig.id)
        r_sms = await db.get(Invoice, inv_sms.id)
        r_young = await db.get(Invoice, inv_young.id)
        r_paid = await db.get(Invoice, inv_paid.id)
        r_cool = await db.get(Invoice, inv_cool.id)
        r_max = await db.get(Invoice, inv_max.id)

        assert r_elig.reminder_count == 1
        assert r_elig.last_reminded_at is not None
        assert r_sms.reminder_count == 2
        assert r_young.reminder_count == 0
        assert r_paid.reminder_count == 0
        assert r_cool.reminder_count == 1
        assert r_max.reminder_count == 3

        notif_elig = await db.scalar(
            select(Notification).where(Notification.order_id == o_elig.id)
        )
        notif_sms = await db.scalar(
            select(Notification).where(Notification.order_id == o_sms.id)
        )
        assert notif_elig.channel == "email"
        assert notif_elig.recipient == "bill@example.com"
        assert notif_sms.channel == "sms"
        assert notif_sms.recipient == "+919988776655"

    # Scenario 29: repeated execution does not queue duplicate reminders
    res_rep = await scheduler_jobs_service.run_unpaid_invoice_reminder_job(
        sf, lock_engine=engine
    )
    assert res_rep["reminded_count"] == 0

    # Scenario 30: concurrent reminder invocations safely guard invoice updates
    async with sf() as db:
        o_conc = await _create_order(db, number="ORD-INV-CONC")
        inv_conc = Invoice(
            number="INV-CONC-1",
            order_id=o_conc.id,
            subtotal=Decimal("200.00"),
            tax_rate=Decimal("0.18"),
            tax=Decimal("36.00"),
            total=Decimal("236.00"),
            created_at=now - timedelta(days=35),
            updated_at=now - timedelta(days=35),
        )
        db.add(inv_conc)
        await db.commit()

    # Hold FOR UPDATE row lock in connection A while two worker tasks attempt Job 4
    # or run two concurrent reminder jobs simultaneously without advisory skip by
    # testing parallel row-lock contention directly against PostgreSQL
    async with sf() as locker_db:
        await locker_db.scalars(
            select(Invoice).where(Invoice.id == inv_conc.id).with_for_update()
        )
        blocked_res = await scheduler_jobs_service.run_unpaid_invoice_reminder_job(
            sf, lock_engine=engine
        )
        assert blocked_res["reminded_count"] == 0
        await locker_db.rollback()

    r1, r2 = await asyncio.gather(
        scheduler_jobs_service.run_unpaid_invoice_reminder_job(sf, lock_engine=engine),
        scheduler_jobs_service.run_unpaid_invoice_reminder_job(sf, lock_engine=engine),
    )
    assert (r1["reminded_count"] + r2["reminded_count"]) == 1


# ---------------------------------------------------------------------------
# 5. NOTIFICATION OUTBOX, DELIVERY WORKER & API (SCENARIOS 31-38)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_notification_outbox_delivery_retries_concurrency_and_settings(
    phase4_env,
):
    sf = phase4_env["session_factory"]
    now = datetime.now(timezone.utc)

    # Queue transactional outbox on order assignment -> in_transit
    async with sf() as db:
        drv = await _create_driver(
            db, tag="notif_drv", idle_since=now - timedelta(hours=1)
        )
        o1 = await _create_order(
            db, number="ORD-NOTIF-1", customer_email="notify@example.com"
        )
        await db.commit()

        await assignment_service.assign_driver(
            db,
            order_id=o1.id,
            payload=OrderAssignRequest(mode="manual", driver_id=drv.id),
            actor=None,
            is_system=True,
        )

    async with sf() as db:
        queued = list(
            (
                await db.scalars(
                    select(Notification).where(Notification.order_id == o1.id)
                )
            ).all()
        )
        assert len(queued) == 2
        email_n = next(n for n in queued if n.channel == "email")
        sms_n = next(n for n in queued if n.channel == "sms")

        # Mark SMS already sent; keep email pending to test delivery paths
        sms_n.status = "sent"
        sms_n.attempts = 1
        sms_n.sent_at = now
        await db.commit()

    # Scenario 32-34: Temporary failures retry up to 3 retries (4 total) -> failed
    fail_provider = FakeNotificationProvider(
        scripted_outcomes=[
            "temporary_failure",
            "temporary_failure",
            "temporary_failure",
            NotificationDeliveryOutcome(
                status="temporary_failure",
                provider_name="fake",
                error="Final gateway timeout error.",
            ),
        ]
    )

    for attempt_idx in range(1, 5):
        async with sf() as db:
            stats = await notifications_service.process_pending_notifications(
                db,
                provider=fail_provider,
                max_retries=3,
                retry_delay_seconds=0,
            )
        async with sf() as db:
            row = await db.get(Notification, email_n.id)
            assert row.attempts == attempt_idx
            if attempt_idx < 4:
                assert row.status == "pending"
                assert row.next_retry_at is not None
                assert stats["retried"] == 1
            else:
                assert row.status == "failed"
                assert row.error == "Final gateway timeout error."
                assert row.next_retry_at is None
                assert stats["failed"] == 1

    # Scenario 38: Repeated run does not process already completed notifications
    extra_provider = FakeNotificationProvider(default_status="sent")
    async with sf() as db:
        stats_none = await notifications_service.process_pending_notifications(
            db, provider=extra_provider
        )
    assert stats_none["processed"] == 0
    assert len(extra_provider.deliveries) == 0

    # Scenario 31 & 35: Pending delivery + concurrent SKIP LOCKED protection
    async with sf() as db:
        o2 = await _create_order(db, number="ORD-NOTIF-2")
        n_conc = Notification(
            order_id=o2.id,
            channel="email",
            recipient="conc@example.com",
            subject="Subject",
            body="Body",
            event_key=f"manual-conc:{o2.id}",
        )
        db.add(n_conc)
        await db.commit()

    # Worker 1 holds row lock inside transaction via SKIP LOCKED; Worker 2 skips it
    async with sf() as lock_session:
        locked = (
            await lock_session.scalars(
                select(Notification)
                .where(Notification.id == n_conc.id)
                .with_for_update(skip_locked=True)
            )
        ).first()
        assert locked is not None

        concurrent_provider = FakeNotificationProvider(default_status="sent")
        async with sf() as worker2_session:
            w2_stats = await notifications_service.process_pending_notifications(
                worker2_session, provider=concurrent_provider
            )
        assert w2_stats["processed"] == 0
        assert len(concurrent_provider.deliveries) == 0
        await lock_session.rollback()

    ok_provider = FakeNotificationProvider(default_status="sent")
    async with sf() as db:
        ok_stats = await notifications_service.process_pending_notifications(
            db, provider=ok_provider
        )
    assert ok_stats["sent"] == 1
    async with sf() as db:
        n_done = await db.get(Notification, n_conc.id)
        assert n_done.status == "sent"
        assert n_done.attempts == 1
        assert n_done.sent_at is not None

    # Scenario 36: notifications_enabled = False prevents outbox & delivery
    async with sf() as db:
        await db.execute(text("UPDATE settings SET notifications_enabled = FALSE"))
        n_waiting = Notification(
            order_id=o2.id,
            channel="sms",
            recipient="+919000000001",
            subject="Waiting",
            body="Waiting body",
            event_key=f"disabled-check:{o2.id}",
        )
        db.add(n_waiting)
        await db.commit()

        queued_when_disabled = (
            await notifications_service.queue_order_notification_in_session(
                db,
                order=o2,
                event_type="delivered",
                order_event_id=uuid.uuid4(),
            )
        )
        assert queued_when_disabled == []

        skipped_stats = await notifications_service.process_pending_notifications(
            db, provider=ok_provider
        )
        assert skipped_stats["skipped"] is True
        assert skipped_stats["reason"] == "notifications_disabled"
        await db.execute(text("UPDATE settings SET notifications_enabled = TRUE"))
        await db.commit()


@pytest.mark.asyncio
async def test_notification_api_rbac_filters_and_concurrent_resend(phase4_env):
    sf = phase4_env["session_factory"]
    tokens = phase4_env["tokens"]

    async with sf() as db:
        o = await _create_order(
            db,
            number="ORD-API-NOTIF",
            customer_email="apiclient@example.com",
        )
        n_failed = Notification(
            order_id=o.id,
            channel="email",
            recipient="apiclient@example.com",
            subject="Delivery Update for ORD-API-NOTIF",
            body="Failed delivery notice",
            event_key=f"api-failed:{o.id}",
            status="failed",
            attempts=4,
            error="Simulated permanent failure",
        )
        n_sent = Notification(
            order_id=o.id,
            channel="sms",
            recipient="+919876543210",
            subject="Order Assigned",
            body="Sent notice",
            event_key=f"api-sent:{o.id}",
            status="sent",
            attempts=1,
            sent_at=datetime.now(timezone.utc),
        )
        db.add_all([n_failed, n_sent])
        await db.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        # Driver rejected with 403
        r_drv = await client.get(
            "/api/v1/notifications",
            headers=_h(tokens["driver"]),
        )
        assert r_drv.status_code == 403

        # Dispatcher allowed to list/filter/search/view detail
        r_list = await client.get(
            "/api/v1/notifications",
            params={"status": "failed", "channel": "email", "search": "ORD-API-NOTIF"},
            headers=_h(tokens["dispatcher"]),
        )
        assert r_list.status_code == 200
        body = r_list.json()
        assert body["total"] == 1
        assert body["items"][0]["id"] == str(n_failed.id)
        assert body["summary"]["failed_count"] == 1
        assert body["summary"]["sent_count"] == 1

        r_detail = await client.get(
            f"/api/v1/notifications/{n_failed.id}",
            headers=_h(tokens["dispatcher"]),
        )
        assert r_detail.status_code == 200
        assert r_detail.json()["error"] == "Simulated permanent failure"

        # Resending a non-failed notification -> 409
        r_bad_resend = await client.post(
            f"/api/v1/notifications/{n_sent.id}/resend",
            headers=_h(tokens["admin"]),
        )
        assert r_bad_resend.status_code == 409

        # Scenario 37: Two concurrent resend calls on same failed notification
        r1, r2 = await asyncio.gather(
            client.post(
                f"/api/v1/notifications/{n_failed.id}/resend",
                json={"reason": "Retry after fixing gateway"},
                headers=_h(tokens["dispatcher"]),
            ),
            client.post(
                f"/api/v1/notifications/{n_failed.id}/resend",
                json={"reason": "Duplicate click"},
                headers=_h(tokens["admin"]),
            ),
        )
        codes = sorted([r1.status_code, r2.status_code])
        assert codes == [200, 409]
        winner = r1 if r1.status_code == 200 else r2
        assert winner.json()["status"] == "pending"
        assert winner.json()["attempts"] == 0
        assert winner.json()["error"] is None

    async with sf() as db:
        audit_resends = await db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.module == "Notifications",
                AuditLog.action == "RESEND",
                AuditLog.entity_id == n_failed.id,
            )
        )
        assert audit_resends == 1


# ---------------------------------------------------------------------------
# 6. SCHEDULER CONFIG, ADVISORY LOCKS, ISOLATION & SHUTDOWN (SCENARIOS 39-42)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scheduler_intervals_isolation_advisory_locks_and_shutdown(
    phase4_env,
    tmp_path,
):
    sf = phase4_env["session_factory"]
    engine = phase4_env["engine"]

    # Scenario 39: Configured intervals & UTC & deferred initial run
    scheduler = build_scheduler(session_factory=sf, lock_engine=engine)
    jobs = {job.id: job for job in scheduler.get_jobs()}

    assert str(scheduler.timezone) == "UTC"
    assert isinstance(jobs["job_auto_dispatch"].trigger, IntervalTrigger)
    assert jobs["job_auto_dispatch"].trigger.interval == timedelta(minutes=5)
    assert jobs["job_stale_transit_failure"].trigger.interval == timedelta(minutes=30)
    assert jobs["job_failed_order_retry"].trigger.interval == timedelta(hours=2)
    assert jobs["job_unpaid_invoice_reminder"].trigger.interval == timedelta(hours=6)

    scheduler.start()
    now_after_start = datetime.now(timezone.utc)
    try:
        for job_id in (
            "job_auto_dispatch",
            "job_stale_transit_failure",
            "job_failed_order_retry",
            "job_unpaid_invoice_reminder",
        ):
            job = scheduler.get_job(job_id)
            assert job.max_instances == 1
            assert job.coalesce is True
            # No immediate bulk execution on worker startup
            assert job.next_run_time > now_after_start + timedelta(minutes=1)

        # Scenario 41: A failed job does not propagate or crash the remaining scheduler
        async def _boom():
            raise RuntimeError("Simulated isolated job failure")

        failed_result = await _run_isolated_job("boom_job", _boom)
        assert failed_result is None
        assert scheduler.running is True
    finally:
        # Scenario 42: Graceful shutdown removes heartbeat and stops scheduler cleanly
        hb_path = tmp_path / "worker_hb"
        _write_heartbeat(hb_path)
        assert hb_path.exists()
        await shutdown_worker_gracefully(
            scheduler, close_db=False, heartbeat_path=hb_path
        )
        assert scheduler.running is False
        assert not hb_path.exists()

    # Scenario 40: PostgreSQL advisory lock prevents concurrent duplicate execution
    held_event = asyncio.Event()
    release_event = asyncio.Event()

    async def _hold_lock() -> None:
        async with scheduler_jobs_service.advisory_lock_session(
            lock_id=scheduler_jobs_service.JOB_LOCK_AUTO_DISPATCH,
            job_name="auto_dispatch_holder",
            lock_engine=engine,
        ) as acquired:
            assert acquired is True
            held_event.set()
            await release_event.wait()

    holder_task = asyncio.create_task(_hold_lock())
    await held_event.wait()
    try:
        skipped = await scheduler_jobs_service.run_auto_dispatch_job(
            sf, lock_engine=engine
        )
        assert skipped["executed"] is False
        assert skipped["skipped_locked"] is True
    finally:
        release_event.set()
        await holder_task

    # Once released, another invocation acquires and executes cleanly
    after_release = await scheduler_jobs_service.run_auto_dispatch_job(
        sf, lock_engine=engine
    )
    assert after_release["executed"] is True
    assert after_release["skipped_locked"] is False
