import asyncio
from decimal import Decimal
from pathlib import Path
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings as app_config
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import AuditLog, Driver, Invoice, Order, OrderEvent, Proof, User
from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    UserRole,
    VehicleType,
)
from app.schemas.orders import OrderStatusUpdateRequest
from app.services import orders_service


TEST_PASSWORD = "StrongStatusTestPassword123!"
PNG_1X1_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00"
    b"\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def status_test_env(tmp_path, monkeypatch):
    monkeypatch.setattr(app_config, "PROOF_UPLOAD_DIR", str(tmp_path))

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

    user_ids: list[uuid.UUID] = []
    driver_ids: list[uuid.UUID] = []
    order_ids: list[uuid.UUID] = []
    tag = uuid.uuid4().hex[:8].upper()

    try:
        async with SessionLocal() as db:
            admin = User(
                email=f"st-admin-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                email=f"st-disp-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            drv1_user = User(
                email=f"st-drv1-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            drv2_user = User(
                email=f"st-drv2-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            unverified_user = User(
                email=f"st-unv-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            offline_user = User(
                email=f"st-off-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            db.add_all(
                [admin, dispatcher, drv1_user, drv2_user, unverified_user, offline_user]
            )
            await db.flush()

            drv1 = Driver(
                user_id=drv1_user.id,
                licence_no=f"LIC-ST1-{tag}",
                vehicle_type=VehicleType.CAR,
                vehicle_no=f"MH20S1{tag[:4]}",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
            )
            drv2 = Driver(
                user_id=drv2_user.id,
                licence_no=f"LIC-ST2-{tag}",
                vehicle_type=VehicleType.MOTORCYCLE,
                vehicle_no=f"MH20S2{tag[:4]}",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
            )
            drv_unverified = Driver(
                user_id=unverified_user.id,
                licence_no=f"LIC-STU-{tag}",
                vehicle_type=VehicleType.CAR,
                vehicle_no=f"MH20SU{tag[:4]}",
                status=DriverStatus.AVAILABLE,
                is_verified=False,
            )
            drv_offline = Driver(
                user_id=offline_user.id,
                licence_no=f"LIC-STO-{tag}",
                vehicle_type=VehicleType.VAN,
                vehicle_no=f"MH20SO{tag[:4]}",
                status=DriverStatus.OFFLINE,
                is_verified=True,
            )
            db.add_all([drv1, drv2, drv_unverified, drv_offline])
            await db.commit()

            user_ids.extend(
                [
                    admin.id,
                    dispatcher.id,
                    drv1_user.id,
                    drv2_user.id,
                    unverified_user.id,
                    offline_user.id,
                ]
            )
            driver_ids.extend(
                [drv1.id, drv2.id, drv_unverified.id, drv_offline.id]
            )

        async def create_test_order(
            *,
            status: OrderStatus = OrderStatus.PENDING,
            driver_id: uuid.UUID | None = None,
            retry_count: int = 0,
        ) -> Order:
            async with SessionLocal() as db:
                ord_obj = Order(
                    number=f"ORD-ST-{uuid.uuid4().hex[:10].upper()}",
                    tracking_code=uuid.uuid4().hex,
                    customer_name="State Machine Customer",
                    customer_phone="+919876500111",
                    pickup_address="FC Road, Pune",
                    pickup_lat=Decimal("18.5204"),
                    pickup_lng=Decimal("73.8567"),
                    drop_address="Hinjewadi, Pune",
                    drop_lat=Decimal("18.5913"),
                    drop_lng=Decimal("73.7389"),
                    category=OrderCategory.PARCEL,
                    description="Test parcel",
                    weight_kg=Decimal("4.00"),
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
                order_ids.append(ord_obj.id)
                return ord_obj

        tokens = {
            "admin": create_access_token(user_ids[0], UserRole.ADMIN),
            "dispatcher": create_access_token(user_ids[1], UserRole.DISPATCHER),
            "driver1": create_access_token(user_ids[2], UserRole.DRIVER),
            "driver2": create_access_token(user_ids[3], UserRole.DRIVER),
        }

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            yield {
                "client": client,
                "tokens": tokens,
                "driver1_id": driver_ids[0],
                "driver2_id": driver_ids[1],
                "unverified_driver_id": driver_ids[2],
                "offline_driver_id": driver_ids[3],
                "create_order": create_test_order,
                "session_factory": SessionLocal,
                "upload_dir": tmp_path,
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        async with SessionLocal() as db:
            if order_ids:
                await db.execute(
                    delete(Invoice).where(Invoice.order_id.in_(order_ids))
                )
                await db.execute(
                    delete(Proof).where(Proof.order_id.in_(order_ids))
                )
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
            await db.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_all_refused_and_allowed_transition_pairs(status_test_env):
    client = status_test_env["client"]
    tokens = status_test_env["tokens"]
    driver1_id = status_test_env["driver1_id"]
    unverified_id = status_test_env["unverified_driver_id"]
    offline_id = status_test_env["offline_driver_id"]
    create_order = status_test_env["create_order"]
    SessionLocal = status_test_env["session_factory"]

    allowed_pairs = {
        (OrderStatus.PENDING, OrderStatus.ASSIGNED),
        (OrderStatus.ASSIGNED, OrderStatus.PENDING),
        (OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT),
        (OrderStatus.IN_TRANSIT, OrderStatus.DELIVERED),
        (OrderStatus.IN_TRANSIT, OrderStatus.FAILED),
        (OrderStatus.FAILED, OrderStatus.PENDING),
        (OrderStatus.PENDING, OrderStatus.CANCELLED),
        (OrderStatus.ASSIGNED, OrderStatus.CANCELLED),
    }

    # Verify EVERY refused transition pair (all 28 invalid pairs out of 36) returns 409
    all_statuses = list(OrderStatus)
    refused_count = 0
    for old_st in all_statuses:
        assigned_drv = (
            unverified_id
            if old_st == OrderStatus.ASSIGNED
            else (offline_id if old_st == OrderStatus.IN_TRANSIT else None)
        )
        ord_obj = await create_order(status=old_st, driver_id=assigned_drv)
        for new_st in all_statuses:
            if (old_st, new_st) in allowed_pairs:
                continue
            refused_count += 1
            res = await client.post(
                f"/api/v1/orders/{ord_obj.id}/status",
                headers=_auth_header(tokens["admin"]),
                json={"status": new_st.value, "reason": "Testing refused transition"},
            )
            assert res.status_code == 409, (
                f"Expected 409 for {old_st.value} -> "
                f"{new_st.value}, got {res.status_code}"
            )
    assert refused_count == 28

    # Now exercise full lifecycle across all 8 permitted transitions:
    # 1. Pending -> Assigned (Dispatcher) -> Driver becomes BUSY
    ord_a = await create_order(status=OrderStatus.PENDING)
    r1 = await client.post(
        f"/api/v1/orders/{ord_a.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "assigned", "driver_id": str(driver1_id)},
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "assigned"
    assert r1.json()["driver_id"] == str(driver1_id)

    async with SessionLocal() as db:
        drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
        assert drv.status == DriverStatus.BUSY

    # 2. Assigned -> Pending (Driver releases with reason) -> Driver becomes AVAILABLE
    r2 = await client.post(
        f"/api/v1/orders/{ord_a.id}/status",
        headers=_auth_header(tokens["driver1"]),
        json={"status": "pending", "reason": "Vehicle flat tire"},
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == "pending"
    assert r2.json()["driver_id"] is None

    async with SessionLocal() as db:
        drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
        assert drv.status == DriverStatus.AVAILABLE

    # Re-assign, then 3. Assigned -> In Transit (Driver) -> picked_up_at set
    await client.post(
        f"/api/v1/orders/{ord_a.id}/status",
        headers=_auth_header(tokens["admin"]),
        json={"status": "assigned", "driver_id": str(driver1_id)},
    )
    r3 = await client.post(
        f"/api/v1/orders/{ord_a.id}/status",
        headers=_auth_header(tokens["driver1"]),
        json={"status": "in_transit"},
    )
    assert r3.status_code == 200
    assert r3.json()["status"] == "in_transit"
    assert r3.json()["picked_up_at"] is not None

    # 4. In Transit -> Failed (Driver with reason) -> Driver becomes AVAILABLE
    r4 = await client.post(
        f"/api/v1/orders/{ord_a.id}/status",
        headers=_auth_header(tokens["driver1"]),
        json={"status": "failed", "reason": "Customer not available"},
    )
    assert r4.status_code == 200
    assert r4.json()["status"] == "failed"
    assert r4.json()["failure_reason"] == "Customer not available"

    async with SessionLocal() as db:
        drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
        assert drv.status == DriverStatus.AVAILABLE

    # 5. Failed -> Pending (Dispatcher) -> retry_count increments to 1
    r5 = await client.post(
        f"/api/v1/orders/{ord_a.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "pending", "reason": "Reattempt next slot"},
    )
    assert r5.status_code == 200
    assert r5.json()["status"] == "pending"
    assert r5.json()["retry_count"] == 1

    # Re-assign, Start Transit (Admin),
    # 6. In Transit -> Delivered (Driver multipart proof)
    await client.post(
        f"/api/v1/orders/{ord_a.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "assigned", "driver_id": str(driver1_id)},
    )
    await client.post(
        f"/api/v1/orders/{ord_a.id}/status",
        headers=_auth_header(tokens["admin"]),
        json={"status": "in_transit"},
    )
    r6 = await client.post(
        f"/api/v1/orders/{ord_a.id}/status",
        headers=_auth_header(tokens["driver1"]),
        data={
            "status": "delivered",
            "receiver_name": "Rohan Receiver",
            "proof_type": "photo",
            "reason": "Left with security",
        },
        files={"proof_file": ("proof.png", PNG_1X1_BYTES, "image/png")},
    )
    assert r6.status_code == 200
    delivered_body = r6.json()
    assert delivered_body["status"] == "delivered"
    assert delivered_body["delivered_at"] is not None
    assert delivered_body["invoice_number"] is not None
    assert delivered_body["proof_id"] is not None
    assert delivered_body["retry_count"] == 1  # unchanged outside failed->pending

    # Verify Invoice, Proof, Driver availability, and OrderEvent history
    async with SessionLocal() as db:
        drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
        assert drv.status == DriverStatus.AVAILABLE

        inv = await db.scalar(select(Invoice).where(Invoice.order_id == ord_a.id))
        assert inv is not None
        assert inv.subtotal == Decimal("20.00")
        assert inv.total > Decimal("20.00")

        proof = await db.scalar(select(Proof).where(Proof.order_id == ord_a.id))
        assert proof is not None
        assert proof.receiver_name == "Rohan Receiver"
        assert Path(proof.file_path).exists()

    events_res = await client.get(
        f"/api/v1/orders/{ord_a.id}/events",
        headers=_auth_header(tokens["admin"]),
    )
    assert events_res.status_code == 200
    events = events_res.json()["items"]
    assert len(events) == 9
    assert events[0]["old_status"] == "pending"
    assert events[0]["new_status"] == "assigned"
    assert events[0]["actor_email"] is not None
    assert events[-1]["new_status"] == "delivered"
    assert events[-1]["reason"] == "Left with security"

    # 7. Pending -> Cancelled (Dispatcher)
    ord_b = await create_order(status=OrderStatus.PENDING)
    r7 = await client.post(
        f"/api/v1/orders/{ord_b.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "cancelled", "reason": "Customer requested cancellation"},
    )
    assert r7.status_code == 200
    assert r7.json()["status"] == "cancelled"

    # 8. Assigned -> Cancelled (Admin) -> Driver becomes AVAILABLE
    ord_c = await create_order(status=OrderStatus.PENDING)
    await client.post(
        f"/api/v1/orders/{ord_c.id}/status",
        headers=_auth_header(tokens["admin"]),
        json={"status": "assigned", "driver_id": str(driver1_id)},
    )
    r8 = await client.post(
        f"/api/v1/orders/{ord_c.id}/status",
        headers=_auth_header(tokens["admin"]),
        json={"status": "cancelled", "reason": "Duplicate order"},
    )
    assert r8.status_code == 200
    assert r8.json()["status"] == "cancelled"
    async with SessionLocal() as db:
        drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
        assert drv.status == DriverStatus.AVAILABLE


@pytest.mark.asyncio
async def test_status_validation_rbac_retry_limit_and_driver_constraints(
    status_test_env,
):
    client = status_test_env["client"]
    tokens = status_test_env["tokens"]
    driver1_id = status_test_env["driver1_id"]
    driver2_id = status_test_env["driver2_id"]
    unverified_id = status_test_env["unverified_driver_id"]
    offline_id = status_test_env["offline_driver_id"]
    create_order = status_test_env["create_order"]

    ord_pending = await create_order(status=OrderStatus.PENDING)
    ord_assigned = await create_order(
        status=OrderStatus.ASSIGNED,
        driver_id=driver1_id,
    )
    ord_transit = await create_order(
        status=OrderStatus.IN_TRANSIT,
        driver_id=driver2_id,
    )

    # Unauthenticated -> 401
    assert (
        await client.post(
            f"/api/v1/orders/{ord_pending.id}/status",
            json={"status": "cancelled", "reason": "No auth"},
        )
    ).status_code == 401

    # Driver cannot assign, cancel, or view/modify another driver's order -> 403
    assert (
        await client.post(
            f"/api/v1/orders/{ord_pending.id}/status",
            headers=_auth_header(tokens["driver1"]),
            json={"status": "assigned", "driver_id": str(driver1_id)},
        )
    ).status_code == 403

    assert (
        await client.post(
            f"/api/v1/orders/{ord_assigned.id}/status",
            headers=_auth_header(tokens["driver2"]),
            json={"status": "in_transit"},
        )
    ).status_code == 403

    assert (
        await client.get(
            f"/api/v1/orders/{ord_assigned.id}/events",
            headers=_auth_header(tokens["driver2"]),
        )
    ).status_code == 403

    assert (
        await client.post(
            f"/api/v1/orders/{ord_assigned.id}/status",
            headers=_auth_header(tokens["driver1"]),
            json={"status": "cancelled", "reason": "Not allowed"},
        )
    ).status_code == 403

    # Dispatcher cannot start transit, deliver, or fail -> 403
    assert (
        await client.post(
            f"/api/v1/orders/{ord_assigned.id}/status",
            headers=_auth_header(tokens["dispatcher"]),
            json={"status": "in_transit"},
        )
    ).status_code == 403

    assert (
        await client.post(
            f"/api/v1/orders/{ord_transit.id}/status",
            headers=_auth_header(tokens["dispatcher"]),
            json={"status": "failed", "reason": "Not allowed"},
        )
    ).status_code == 403

    # Unverified, offline, and already-active driver checks -> 409
    assert (
        await client.post(
            f"/api/v1/orders/{ord_pending.id}/status",
            headers=_auth_header(tokens["admin"]),
            json={"status": "assigned", "driver_id": str(unverified_id)},
        )
    ).status_code == 409

    assert (
        await client.post(
            f"/api/v1/orders/{ord_pending.id}/status",
            headers=_auth_header(tokens["admin"]),
            json={"status": "assigned", "driver_id": str(offline_id)},
        )
    ).status_code == 409

    assert (
        await client.post(
            f"/api/v1/orders/{ord_pending.id}/status",
            headers=_auth_header(tokens["admin"]),
            json={"status": "assigned", "driver_id": str(driver1_id)},
        )
    ).status_code == 409

    # Missing mandatory reasons -> 422
    assert (
        await client.post(
            f"/api/v1/orders/{ord_pending.id}/status",
            headers=_auth_header(tokens["admin"]),
            json={"status": "cancelled", "reason": "   "},
        )
    ).status_code == 422

    assert (
        await client.post(
            f"/api/v1/orders/{ord_assigned.id}/status",
            headers=_auth_header(tokens["driver1"]),
            json={"status": "pending"},
        )
    ).status_code == 422

    assert (
        await client.post(
            f"/api/v1/orders/{ord_transit.id}/status",
            headers=_auth_header(tokens["driver2"]),
            json={"status": "failed"},
        )
    ).status_code == 422

    # Missing delivery proof & invalid receiver -> 422
    assert (
        await client.post(
            f"/api/v1/orders/{ord_transit.id}/status",
            headers=_auth_header(tokens["driver2"]),
            data={"status": "delivered", "receiver_name": "A", "proof_type": "photo"},
            files={"proof_file": ("proof.png", PNG_1X1_BYTES, "image/png")},
        )
    ).status_code == 422

    assert (
        await client.post(
            f"/api/v1/orders/{ord_transit.id}/status",
            headers=_auth_header(tokens["driver2"]),
            data={
                "status": "delivered",
                "receiver_name": "Valid Receiver",
                "proof_type": "signature",
            },
        )
    ).status_code == 422

    # Retry limit: retry_count == 3 -> 409
    ord_max_retry = await create_order(status=OrderStatus.FAILED, retry_count=3)
    retry_res = await client.post(
        f"/api/v1/orders/{ord_max_retry.id}/status",
        headers=_auth_header(tokens["admin"]),
        json={"status": "pending"},
    )
    assert retry_res.status_code == 409


@pytest.mark.asyncio
async def test_transaction_rollback_and_concurrent_transitions(
    status_test_env,
    monkeypatch,
):
    client = status_test_env["client"]
    tokens = status_test_env["tokens"]
    driver1_id = status_test_env["driver1_id"]
    driver2_id = status_test_env["driver2_id"]
    create_order = status_test_env["create_order"]
    SessionLocal = status_test_env["session_factory"]
    upload_dir = status_test_env["upload_dir"]

    # Rollback test: simulate failure inside invoice number generation during delivery
    ord_rb = await create_order(
        status=OrderStatus.IN_TRANSIT,
        driver_id=driver1_id,
    )

    async def boom_invoice(*args, **kwargs):
        raise RuntimeError("Simulated invoice DB failure")

    monkeypatch.setattr(orders_service, "generate_invoice_number", boom_invoice)

    with pytest.raises(RuntimeError, match="Simulated invoice DB failure"):
        async with SessionLocal() as db:
            admin_user = await db.scalar(
                select(User).where(User.role == UserRole.ADMIN).limit(1)
            )
            await orders_service.transition_order_status(
                db=db,
                order_id=ord_rb.id,
                payload=OrderStatusUpdateRequest(
                    status=OrderStatus.DELIVERED,
                    receiver_name="Rollback Receiver",
                    proof_type="photo",
                ),
                actor=admin_user,
                proof_bytes=PNG_1X1_BYTES,
                proof_filename="proof.png",
                proof_content_type="image/png",
            )

    monkeypatch.undo()

    # Order status, Proof, Invoice, OrderEvent, and disk proof file must roll back
    async with SessionLocal() as db:
        refreshed = await db.scalar(select(Order).where(Order.id == ord_rb.id))
        assert refreshed.status == OrderStatus.IN_TRANSIT
        assert await db.scalar(select(Proof).where(Proof.order_id == ord_rb.id)) is None
        inv_row = await db.scalar(select(Invoice).where(Invoice.order_id == ord_rb.id))
        assert inv_row is None
        assert (
            await db.scalar(select(OrderEvent).where(OrderEvent.order_id == ord_rb.id))
            is None
        )
    assert list(upload_dir.glob("*")) == []

    # Concurrent conflicting transitions -> one succeeds (200), one conflicts (409)
    ord_conc = await create_order(
        status=OrderStatus.ASSIGNED,
        driver_id=driver2_id,
    )
    r_transit, r_cancel = await asyncio.gather(
        client.post(
            f"/api/v1/orders/{ord_conc.id}/status",
            headers=_auth_header(tokens["admin"]),
            json={"status": "in_transit"},
        ),
        client.post(
            f"/api/v1/orders/{ord_conc.id}/status",
            headers=_auth_header(tokens["dispatcher"]),
            json={"status": "cancelled", "reason": "Concurrent cancel"},
        ),
    )
    assert sorted([r_transit.status_code, r_cancel.status_code]) == [200, 409]

    # Release driver1 and driver2 from previous orders before testing concurrent assign
    await client.post(
        f"/api/v1/orders/{ord_rb.id}/status",
        headers=_auth_header(tokens["admin"]),
        json={"status": "failed", "reason": "Cleanup before concurrency test"},
    )
    if r_transit.status_code == 200:
        await client.post(
            f"/api/v1/orders/{ord_conc.id}/status",
            headers=_auth_header(tokens["admin"]),
            json={"status": "failed", "reason": "Cleanup before concurrency test"},
        )

    # Simultaneous assigns -> one succeeds (200), one conflicts (409)
    ord_conc2 = await create_order(status=OrderStatus.PENDING)
    r_d1, r_d2 = await asyncio.gather(
        client.post(
            f"/api/v1/orders/{ord_conc2.id}/status",
            headers=_auth_header(tokens["admin"]),
            json={"status": "assigned", "driver_id": str(driver1_id)},
        ),
        client.post(
            f"/api/v1/orders/{ord_conc2.id}/status",
            headers=_auth_header(tokens["dispatcher"]),
            json={"status": "assigned", "driver_id": str(driver2_id)},
        ),
    )
    assert sorted([r_d1.status_code, r_d2.status_code]) == [200, 409]
