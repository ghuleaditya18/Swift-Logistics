from decimal import Decimal
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.orders import get_distance_service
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
from app.providers import DistanceService, FakeDistanceProvider
from app.services.settings_service import AUDITED_SETTINGS_FIELDS


TEST_PASSWORD = "StrongEditArchiveTestPassword123!"


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def edit_archive_env():
    engine = create_async_engine(
        app_config.database_url,
        poolclass=NullPool,
        pool_pre_ping=True,
    )
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_db():
        async with SessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_distance_service] = lambda: DistanceService(
        primary_provider=FakeDistanceProvider(distance_km=Decimal("20.00"))
    )

    user_ids: list[uuid.UUID] = []
    driver_ids: list[uuid.UUID] = []
    order_ids: list[uuid.UUID] = []
    original_settings_snapshot = None
    settings_existed = False
    tag = uuid.uuid4().hex[:8].upper()

    try:
        async with SessionLocal() as db:
            existing_settings = await db.scalar(
                select(Settings).where(Settings.singleton_key == 1)
            )
            if existing_settings is not None:
                settings_existed = True
                original_settings_snapshot = {
                    f: getattr(existing_settings, f)
                    for f in AUDITED_SETTINGS_FIELDS
                }
                existing_settings.base_amount = Decimal("5.00")
                existing_settings.rate_per_km = Decimal("1.50")
                existing_settings.free_weight_kg = Decimal("5.00")
                existing_settings.rate_per_kg = Decimal("0.50")
                existing_settings.tax_rate = Decimal("0.1800")
                existing_settings.country_code = "+91"

            admin = User(
                email=f"ea-admin-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                email=f"ea-disp-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            drv_user = User(
                email=f"ea-drv-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            db.add_all([admin, dispatcher, drv_user])
            await db.flush()

            drv = Driver(
                user_id=drv_user.id,
                licence_no=f"LIC-EA-{tag}",
                vehicle_type=VehicleType.CAR,
                vehicle_no=f"MH20EA{tag[:4]}",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
            )
            db.add(drv)
            await db.commit()

            user_ids.extend([admin.id, dispatcher.id, drv_user.id])
            driver_ids.append(drv.id)

        async def create_order(
            *,
            status: OrderStatus = OrderStatus.PENDING,
            driver_id: uuid.UUID | None = None,
            customer_name: str = "Editable Customer",
            with_event: bool = True,
        ) -> Order:
            async with SessionLocal() as db:
                ord_obj = Order(
                    number=f"ORD-EA-{uuid.uuid4().hex[:10].upper()}",
                    tracking_code=uuid.uuid4().hex,
                    customer_name=customer_name,
                    customer_phone="+919876500222",
                    customer_email="edit.test@swiftlogistics.com",
                    pickup_address="FC Road, Pune",
                    pickup_lat=Decimal("18.5204000"),
                    pickup_lng=Decimal("73.8567000"),
                    drop_address="Hinjewadi, Pune",
                    drop_lat=Decimal("18.5913000"),
                    drop_lng=Decimal("73.7389000"),
                    category=OrderCategory.PARCEL,
                    description="Test parcel",
                    weight_kg=Decimal("5.00"),
                    instructions="Leave at desk",
                    distance_km=Decimal("10.00"),
                    base_amount=Decimal("5.00"),
                    distance_amount=Decimal("15.00"),
                    weight_amount=Decimal("0.00"),
                    total=Decimal("20.00"),
                    status=status,
                    driver_id=driver_id,
                    failure_reason=(
                        "Cancelled by customer"
                        if status == OrderStatus.CANCELLED
                        else None
                    ),
                )
                db.add(ord_obj)
                await db.flush()
                if with_event:
                    db.add(
                        OrderEvent(
                            order_id=ord_obj.id,
                            old_status=None,
                            new_status=status,
                            user_id=user_ids[0],
                            reason="Initial test event",
                            event_at=ord_obj.created_at
                            or __import__("datetime").datetime.now(
                                __import__("datetime").timezone.utc
                            ),
                        )
                    )
                await db.commit()
                await db.refresh(ord_obj)
                order_ids.append(ord_obj.id)
                return ord_obj

        tokens = {
            "admin": create_access_token(user_ids[0], UserRole.ADMIN),
            "dispatcher": create_access_token(user_ids[1], UserRole.DISPATCHER),
            "driver": create_access_token(user_ids[2], UserRole.DRIVER),
        }

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            yield {
                "client": client,
                "tokens": tokens,
                "driver_id": driver_ids[0],
                "create_order": create_order,
                "session_factory": SessionLocal,
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_distance_service, None)
        async with SessionLocal() as db:
            if order_ids:
                await db.execute(
                    delete(OrderEvent).where(OrderEvent.order_id.in_(order_ids))
                )
                await db.execute(
                    delete(AuditLog).where(AuditLog.entity_id.in_(order_ids))
                )
                await db.execute(delete(Order).where(Order.id.in_(order_ids)))
            if driver_ids:
                await db.execute(delete(Driver).where(Driver.id.in_(driver_ids)))
            if user_ids:
                await db.execute(
                    delete(AuditLog).where(AuditLog.user_id.in_(user_ids))
                )
                await db.execute(delete(User).where(User.id.in_(user_ids)))
            if settings_existed and original_settings_snapshot is not None:
                existing_settings = await db.scalar(
                    select(Settings).where(Settings.singleton_key == 1)
                )
                if existing_settings is not None:
                    for f, val in original_settings_snapshot.items():
                        setattr(existing_settings, f, val)
            await db.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_edit_pending_order_recalculates_pricing_and_blocks_non_pending(
    edit_archive_env,
):
    client = edit_archive_env["client"]
    tokens = edit_archive_env["tokens"]
    driver_id = edit_archive_env["driver_id"]
    create_order = edit_archive_env["create_order"]
    SessionLocal = edit_archive_env["session_factory"]

    pending = await create_order(status=OrderStatus.PENDING)

    # Unauthenticated -> 401, Driver -> 403
    assert (
        await client.patch(
            f"/api/v1/orders/{pending.id}",
            json={"customer_name": "Nope", "expected_version": pending.version},
        )
    ).status_code == 401

    assert (
        await client.patch(
            f"/api/v1/orders/{pending.id}",
            headers=_auth_header(tokens["driver"]),
            json={"customer_name": "Nope", "expected_version": pending.version},
        )
    ).status_code == 403

    # Omitting expected_version is rejected via request validation -> 422
    missing_ver = await client.patch(
        f"/api/v1/orders/{pending.id}",
        headers=_auth_header(tokens["dispatcher"]),
        json={"customer_name": "Missing Version"},
    )
    assert missing_ver.status_code == 422

    # Edit Pending order with new drop coords + weight -> server recalculates:
    # 5.00 + (20.00 * 1.50) + ((9.00 - 5.00) * 0.50) = 5 + 30 + 2 = 37.00
    res = await client.patch(
        f"/api/v1/orders/{pending.id}",
        headers=_auth_header(tokens["dispatcher"]),
        json={
            "customer_name": "Updated Customer",
            "customer_phone": "09876543210",
            "drop_lat": "18.6200000",
            "drop_lng": "73.7900000",
            "weight_kg": "9.00",
            "expected_version": pending.version,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["customer_name"] == "Updated Customer"
    assert body["customer_phone"] == "+919876543210"
    assert body["number"] == pending.number
    assert body["tracking_code"] == pending.tracking_code
    assert body["status"] == "pending"
    assert body["distance_km"] == "20.00"
    assert body["total"] == "37.00"
    assert body["version"] == pending.version + 1

    # Stale expected_version -> 409 Conflict
    stale_res = await client.patch(
        f"/api/v1/orders/{pending.id}",
        headers=_auth_header(tokens["admin"]),
        json={"customer_name": "Stale Edit", "expected_version": pending.version},
    )
    assert stale_res.status_code == 409

    # Audit log & OrderEvent integrity preserved
    async with SessionLocal() as db:
        audit = await db.scalar(
            select(AuditLog)
            .where(AuditLog.entity_id == pending.id, AuditLog.action == "UPDATE")
            .limit(1)
        )
        assert audit is not None
        assert audit.new_values["customer_name"] == "Updated Customer"
        ev = await db.scalar(
            select(OrderEvent).where(OrderEvent.order_id == pending.id)
        )
        assert ev is not None

    # Non-pending statuses cannot be edited -> 409
    for st in (
        OrderStatus.ASSIGNED,
        OrderStatus.IN_TRANSIT,
        OrderStatus.DELIVERED,
        OrderStatus.FAILED,
        OrderStatus.CANCELLED,
    ):
        non_pending = await create_order(
            status=st,
            driver_id=(
                driver_id
                if st in (OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT)
                else None
            ),
        )
        blocked = await client.patch(
            f"/api/v1/orders/{non_pending.id}",
            headers=_auth_header(tokens["admin"]),
            json={
                "customer_name": "Blocked Edit",
                "expected_version": non_pending.version,
            },
        )
        assert blocked.status_code == 409


@pytest.mark.asyncio
async def test_individual_archive_restore_and_retention(edit_archive_env):
    client = edit_archive_env["client"]
    tokens = edit_archive_env["tokens"]
    driver_id = edit_archive_env["driver_id"]
    create_order = edit_archive_env["create_order"]
    SessionLocal = edit_archive_env["session_factory"]

    cancelled = await create_order(
        status=OrderStatus.CANCELLED,
        customer_name="Archivable Cancelled",
    )
    pending = await create_order(status=OrderStatus.PENDING)
    assigned = await create_order(status=OrderStatus.ASSIGNED, driver_id=driver_id)

    # Pending & Assigned cannot be archived -> 409
    assert (
        await client.post(
            f"/api/v1/orders/{pending.id}/archive",
            headers=_auth_header(tokens["admin"]),
        )
    ).status_code == 409
    assert (
        await client.post(
            f"/api/v1/orders/{assigned.id}/archive",
            headers=_auth_header(tokens["dispatcher"]),
        )
    ).status_code == 409

    # Driver unauthorized -> 403
    assert (
        await client.post(
            f"/api/v1/orders/{cancelled.id}/archive",
            headers=_auth_header(tokens["driver"]),
        )
    ).status_code == 403

    # Cancelled order archives cleanly
    arch_res = await client.post(
        f"/api/v1/orders/{cancelled.id}/archive",
        headers=_auth_header(tokens["dispatcher"]),
        json={"archive_reason": "Old cancelled record"},
    )
    assert arch_res.status_code == 200
    assert arch_res.json()["archived_at"] is not None
    assert arch_res.json()["archive_reason"] == "Old cancelled record"

    # Re-archiving returns 409
    assert (
        await client.post(
            f"/api/v1/orders/{cancelled.id}/archive",
            headers=_auth_header(tokens["admin"]),
        )
    ).status_code == 409

    # Disappears from active listing, appears in archived=true listing
    active_list = await client.get(
        f"/api/v1/orders?q={cancelled.number}",
        headers=_auth_header(tokens["admin"]),
    )
    assert active_list.status_code == 200
    assert active_list.json()["total"] == 0

    arch_list = await client.get(
        f"/api/v1/orders?archived=true&q={cancelled.number}",
        headers=_auth_header(tokens["admin"]),
    )
    assert arch_list.status_code == 200
    assert arch_list.json()["total"] == 1
    assert arch_list.json()["items"][0]["status"] == "cancelled"

    # Driver cannot query archived=true -> 403
    assert (
        await client.get(
            "/api/v1/orders?archived=true",
            headers=_auth_header(tokens["driver"]),
        )
    ).status_code == 403

    # DB row, OrderEvents, and ARCHIVE audit entry remain intact
    async with SessionLocal() as db:
        row = await db.scalar(select(Order).where(Order.id == cancelled.id))
        assert row is not None and row.archived_at is not None
        ev = await db.scalar(
            select(OrderEvent).where(OrderEvent.order_id == cancelled.id)
        )
        assert ev is not None
        audit = await db.scalar(
            select(AuditLog)
            .where(AuditLog.entity_id == cancelled.id, AuditLog.action == "ARCHIVE")
            .limit(1)
        )
        assert audit is not None

    # Restore returns order to active listing as Cancelled and records RESTORE audit
    rest_res = await client.post(
        f"/api/v1/orders/{cancelled.id}/restore",
        headers=_auth_header(tokens["admin"]),
    )
    assert rest_res.status_code == 200
    assert rest_res.json()["archived_at"] is None
    assert rest_res.json()["status"] == "cancelled"

    active_after = await client.get(
        f"/api/v1/orders?q={cancelled.number}",
        headers=_auth_header(tokens["admin"]),
    )
    assert active_after.json()["total"] == 1

    async with SessionLocal() as db:
        rest_audit = await db.scalar(
            select(AuditLog)
            .where(AuditLog.entity_id == cancelled.id, AuditLog.action == "RESTORE")
            .limit(1)
        )
        assert rest_audit is not None


@pytest.mark.asyncio
async def test_bulk_archive_validation_rollback_and_success(edit_archive_env):
    client = edit_archive_env["client"]
    tokens = edit_archive_env["tokens"]
    create_order = edit_archive_env["create_order"]
    SessionLocal = edit_archive_env["session_factory"]

    c1 = await create_order(status=OrderStatus.CANCELLED)
    c2 = await create_order(status=OrderStatus.CANCELLED)
    p1 = await create_order(status=OrderStatus.PENDING)

    # Duplicate IDs -> 422
    assert (
        await client.post(
            "/api/v1/orders/bulk-archive",
            headers=_auth_header(tokens["admin"]),
            json={"order_ids": [str(c1.id), str(c1.id)]},
        )
    ).status_code == 422

    # More than 100 IDs -> 422
    too_many = [str(uuid.uuid4()) for _ in range(101)]
    assert (
        await client.post(
            "/api/v1/orders/bulk-archive",
            headers=_auth_header(tokens["admin"]),
            json={"order_ids": too_many},
        )
    ).status_code == 422

    # Unknown ID -> 404 and c1 remains unarchived
    assert (
        await client.post(
            "/api/v1/orders/bulk-archive",
            headers=_auth_header(tokens["admin"]),
            json={"order_ids": [str(c1.id), str(uuid.uuid4())]},
        )
    ).status_code == 404

    # Mixed status (Cancelled + Pending) -> 409 and NEITHER is archived (all-or-nothing)
    mixed_res = await client.post(
        "/api/v1/orders/bulk-archive",
        headers=_auth_header(tokens["dispatcher"]),
        json={"order_ids": [str(c1.id), str(p1.id)]},
    )
    assert mixed_res.status_code == 409

    async with SessionLocal() as db:
        c1_row = await db.scalar(select(Order).where(Order.id == c1.id))
        assert c1_row.archived_at is None

    # Valid bulk archive of c1 & c2 succeeds and creates audit logs for each
    ok_res = await client.post(
        "/api/v1/orders/bulk-archive",
        headers=_auth_header(tokens["admin"]),
        json={
            "order_ids": [str(c1.id), str(c2.id)],
            "archive_reason": "End of week cleanup",
        },
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["archived_count"] == 2
    assert set(ok_res.json()["archived_order_ids"]) == {str(c1.id), str(c2.id)}

    async with SessionLocal() as db:
        for oid in (c1.id, c2.id):
            row = await db.scalar(select(Order).where(Order.id == oid))
            assert row.archived_at is not None
            audit = await db.scalar(
                select(AuditLog)
                .where(AuditLog.entity_id == oid, AuditLog.action == "ARCHIVE")
                .limit(1)
            )
            assert audit is not None
