from datetime import datetime, timezone
from decimal import Decimal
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
from app.models import (
    AuditLog,
    Driver,
    Invoice,
    Order,
    OrderEvent,
    Proof,
    Settings,
    User,
)
from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    ProofType,
    UserRole,
    VehicleType,
)
from app.services.settings_service import AUDITED_SETTINGS_FIELDS


TEST_PASSWORD = "StrongDetailTestPassword123!"


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def order_detail_env(tmp_path):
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
                existing_settings.currency_code = "INR"

            admin = User(
                full_name="Detail Admin",
                email=f"dt-admin-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                full_name="Detail Dispatcher",
                email=f"dt-disp-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            drv1_user = User(
                full_name="Kiran Deshpande",
                email=f"dt-drv1-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            drv2_user = User(
                full_name="Other Driver",
                email=f"dt-drv2-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            db.add_all([admin, dispatcher, drv1_user, drv2_user])
            await db.flush()
            user_ids.extend([admin.id, dispatcher.id, drv1_user.id, drv2_user.id])

            drv1 = Driver(
                user_id=drv1_user.id,
                licence_no=f"LIC-DT1-{tag}",
                vehicle_type=VehicleType.VAN,
                vehicle_no=f"MH12DT{tag[:4]}",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
            )
            drv2 = Driver(
                user_id=drv2_user.id,
                licence_no=f"LIC-DT2-{tag}",
                vehicle_type=VehicleType.CAR,
                vehicle_no=f"MH14DT{tag[:4]}",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
            )
            db.add_all([drv1, drv2])
            await db.flush()
            driver_ids.extend([drv1.id, drv2.id])
            await db.commit()

        async def create_order(
            *,
            status: OrderStatus = OrderStatus.PENDING,
            driver_id: uuid.UUID | None = None,
            with_invoice_and_proof: bool = False,
            archived: bool = False,
        ) -> Order:
            now_utc = datetime.now(timezone.utc)
            async with SessionLocal() as db:
                ord_obj = Order(
                    number=f"ORD-DT-{uuid.uuid4().hex[:10].upper()}",
                    tracking_code=uuid.uuid4().hex,
                    customer_name="Detail Customer",
                    customer_phone="+919876511223",
                    customer_email="detail.customer@example.com",
                    pickup_address="FC Road, Pune",
                    pickup_lat=Decimal("18.5204000"),
                    pickup_lng=Decimal("73.8567000"),
                    drop_address="Baner Road, Pune",
                    drop_lat=Decimal("18.5590000"),
                    drop_lng=Decimal("73.7868000"),
                    category=OrderCategory.PARCEL,
                    description="Fragile box",
                    weight_kg=Decimal("8.00"),
                    instructions="Call on arrival",
                    distance_km=Decimal("12.40"),
                    base_amount=Decimal("5.00"),
                    distance_amount=Decimal("18.60"),
                    weight_amount=Decimal("1.50"),
                    total=Decimal("25.10"),
                    status=status,
                    driver_id=driver_id,
                    assigned_at=now_utc if driver_id else None,
                    picked_up_at=(
                        now_utc
                        if status in (OrderStatus.IN_TRANSIT, OrderStatus.DELIVERED)
                        else None
                    ),
                    delivered_at=(
                        now_utc if status == OrderStatus.DELIVERED else None
                    ),
                    archived_at=now_utc if archived else None,
                    archived_by_id=user_ids[0] if archived else None,
                    archive_reason="Archived test detail" if archived else None,
                )
                db.add(ord_obj)
                await db.flush()

                db.add(
                    OrderEvent(
                        order_id=ord_obj.id,
                        old_status=None,
                        new_status=OrderStatus.PENDING,
                        user_id=user_ids[1],
                        reason="Order created",
                        event_at=now_utc,
                    )
                )
                if status != OrderStatus.PENDING:
                    db.add(
                        OrderEvent(
                            order_id=ord_obj.id,
                            old_status=OrderStatus.PENDING,
                            new_status=status,
                            user_id=user_ids[0],
                            reason=f"Moved to {status.value}",
                            event_at=now_utc,
                        )
                    )

                if with_invoice_and_proof:
                    proof_file = tmp_path / f"{ord_obj.id}.png"
                    proof_file.write_bytes(b"png-stub")
                    db.add(
                        Proof(
                            order_id=ord_obj.id,
                            receiver_name="Riya Kulkarni",
                            file_path=str(proof_file),
                            proof_type=ProofType.PHOTO,
                            lat=Decimal("18.5591000"),
                            lng=Decimal("73.7869000"),
                            delivered_at=now_utc,
                        )
                    )
                    db.add(
                        Invoice(
                            number=f"INV-DT-{uuid.uuid4().hex[:8].upper()}",
                            order_id=ord_obj.id,
                            subtotal=Decimal("25.10"),
                            tax_rate=Decimal("0.1800"),
                            tax=Decimal("4.52"),
                            total=Decimal("29.62"),
                            paid_at=now_utc,
                            method="upi",
                            reference="UPI-REF-7788",
                        )
                    )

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
                "create_order": create_order,
                "session_factory": SessionLocal,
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
async def test_order_detail_rbac_and_not_found(order_detail_env):
    client = order_detail_env["client"]
    tokens = order_detail_env["tokens"]
    driver1_id = order_detail_env["driver1_id"]
    create_order = order_detail_env["create_order"]

    assigned = await create_order(
        status=OrderStatus.ASSIGNED,
        driver_id=driver1_id,
    )
    unassigned = await create_order(status=OrderStatus.PENDING)

    # 401 Unauthenticated
    unauth = await client.get(f"/api/v1/orders/{assigned.id}")
    assert unauth.status_code == 401

    # 404 Non-existent order
    missing = await client.get(
        f"/api/v1/orders/{uuid.uuid4()}",
        headers=_auth_header(tokens["admin"]),
    )
    assert missing.status_code == 404

    # 403 Driver accessing unassigned or another driver's order
    assert (
        await client.get(
            f"/api/v1/orders/{assigned.id}",
            headers=_auth_header(tokens["driver2"]),
        )
    ).status_code == 403
    assert (
        await client.get(
            f"/api/v1/orders/{unassigned.id}",
            headers=_auth_header(tokens["driver1"]),
        )
    ).status_code == 403

    # 200 Driver accessing own assigned order
    own = await client.get(
        f"/api/v1/orders/{assigned.id}",
        headers=_auth_header(tokens["driver1"]),
    )
    assert own.status_code == 200
    assert own.json()["id"] == str(assigned.id)
    assert own.json()["driver"]["full_name"] == "Kiran Deshpande"


@pytest.mark.asyncio
async def test_order_detail_unassigned_estimate_and_delivered_invoice_proof(
    order_detail_env,
):
    client = order_detail_env["client"]
    tokens = order_detail_env["tokens"]
    driver1_id = order_detail_env["driver1_id"]
    create_order = order_detail_env["create_order"]
    SessionLocal = order_detail_env["session_factory"]

    pending = await create_order(status=OrderStatus.PENDING)
    pending_res = await client.get(
        f"/api/v1/orders/{pending.id}",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert pending_res.status_code == 200
    p_body = pending_res.json()

    assert p_body["driver"] is None
    assert p_body["proof"] is None
    assert p_body["invoice"] is None
    assert p_body["total"] == "25.10"
    assert p_body["pricing"]["subtotal"] == "25.10"
    assert p_body["pricing"]["tax_rate"] == "0.1800"
    assert p_body["pricing"]["tax_amount"] == "4.52"
    assert p_body["pricing"]["final_total"] == "29.62"
    assert p_body["pricing"]["is_estimate"] is True
    assert p_body["pricing"]["pricing_source"] == "estimated_from_settings"
    assert p_body["pricing"]["currency_code"] == "INR"
    assert len(p_body["events"]) == 1

    delivered = await create_order(
        status=OrderStatus.DELIVERED,
        driver_id=driver1_id,
        with_invoice_and_proof=True,
    )

    # Change live settings tax_rate to verify invoice pricing remains authoritative
    async with SessionLocal() as db:
        s_row = await db.scalar(select(Settings).where(Settings.singleton_key == 1))
        assert s_row is not None
        s_row.tax_rate = Decimal("0.2500")
        await db.commit()

    del_res = await client.get(
        f"/api/v1/orders/{delivered.id}",
        headers=_auth_header(tokens["admin"]),
    )
    assert del_res.status_code == 200
    d_body = del_res.json()

    # Historical invoice pricing must remain authoritative (18%, not live 25%)
    assert d_body["pricing"]["subtotal"] == "25.10"
    assert d_body["pricing"]["tax_rate"] == "0.1800"
    assert d_body["pricing"]["tax_amount"] == "4.52"
    assert d_body["pricing"]["final_total"] == "29.62"
    assert d_body["pricing"]["is_estimate"] is False
    assert d_body["pricing"]["pricing_source"] == "invoice"

    assert d_body["invoice"]["number"].startswith("INV-DT-")
    assert d_body["invoice"]["method"] == "upi"
    assert d_body["invoice"]["reference"] == "UPI-REF-7788"

    # Proof metadata exposed cleanly without file_path leakage
    assert d_body["proof"]["receiver_name"] == "Riya Kulkarni"
    assert d_body["proof"]["proof_type"] == "photo"
    assert d_body["proof"]["has_file"] is True
    assert d_body["proof"]["file_extension"] == "png"
    assert "file_path" not in d_body["proof"]

    # Driver details + full history returned
    assert d_body["driver"]["licence_no"].startswith("LIC-DT1-")
    assert d_body["driver"]["is_verified"] is True
    assert len(d_body["events"]) == 2
