from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import select, text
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
from app.schemas.orders import OrderStatusUpdateRequest
from app.services import orders_service


BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
TEST_PASSWORD = "StrongDriverPodTestPassword123!"

PNG_1X1_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00"
    b"\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)
JPEG_MIN_BYTES = (
    b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    b"\xff\xdb\x00C\x00\x08\x06\x06\x07\x06\x05\x08\x07\x07\x07\t\t\x08\n"
    b"\x0c\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f\x14\x1d\x1a\x1f\x1e\x1d"
    b"\x1a\x1c\x1c $.' \",#\x1c\x1c(7),01444\x1f'9=82<.342\xff\xd9"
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
async def dr3_dr4_env(tmp_path, monkeypatch):
    monkeypatch.setattr(app_config, "PROOF_UPLOAD_DIR", str(tmp_path))

    test_db_name = f"swift_logistics_dr34_{uuid.uuid4().hex[:10]}"
    admin_url = _build_db_url("postgres")
    test_url = _build_db_url(test_db_name)

    admin_engine = create_async_engine(
        admin_url,
        isolation_level="AUTOCOMMIT",
        poolclass=NullPool,
    )
    async with admin_engine.connect() as conn:
        await conn.execute(text(f'CREATE DATABASE "{test_db_name}"'))
    await admin_engine.dispose()

    def _run_alembic_upgrade() -> None:
        monkeypatch.setenv(
            "DATABASE_URL",
            test_url.render_as_string(hide_password=False),
        )
        command.upgrade(_make_alembic_config(test_url), "head")

    await asyncio.to_thread(_run_alembic_upgrade)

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
            settings_row = Settings(
                singleton_key=1,
                company_name="Swift Logistics Test",
                currency_code="INR",
                time_zone="Asia/Kolkata",
                country_code="+91",
                base_amount=Decimal("50.00"),
                rate_per_km=Decimal("10.00"),
                free_weight_kg=Decimal("5.00"),
                rate_per_kg=Decimal("5.00"),
                tax_rate=Decimal("0.1800"),
                notifications_enabled=True,
            )
            admin = User(
                full_name="Test Admin",
                email="dr34-admin@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                full_name="Test Dispatcher",
                email="dr34-disp@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            drv1_user = User(
                full_name="Amit Patil",
                email="dr34-drv1@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            drv2_user = User(
                full_name="Rohan Verma",
                email="dr34-drv2@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            db.add_all([settings_row, admin, dispatcher, drv1_user, drv2_user])
            await db.flush()

            drv1 = Driver(
                user_id=drv1_user.id,
                licence_no="LIC-DR34-001",
                vehicle_type=VehicleType.VAN,
                vehicle_no="MH12DR0001",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
                idle_since=datetime.now(timezone.utc),
            )
            drv2 = Driver(
                user_id=drv2_user.id,
                licence_no="LIC-DR34-002",
                vehicle_type=VehicleType.MOTORCYCLE,
                vehicle_no="MH12DR0002",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
                idle_since=datetime.now(timezone.utc),
            )
            db.add_all([drv1, drv2])
            await db.commit()

            tokens = {
                "admin": create_access_token(admin.id, UserRole.ADMIN),
                "dispatcher": create_access_token(
                    dispatcher.id, UserRole.DISPATCHER
                ),
                "driver1": create_access_token(drv1_user.id, UserRole.DRIVER),
                "driver2": create_access_token(drv2_user.id, UserRole.DRIVER),
            }
            ids = {
                "admin_id": admin.id,
                "dispatcher_id": dispatcher.id,
                "driver1_id": drv1.id,
                "driver2_id": drv2.id,
                "driver1_user_id": drv1_user.id,
            }

        async def seed_order(
            *,
            status: OrderStatus = OrderStatus.PENDING,
            driver_id: uuid.UUID | None = None,
            accepted_at: datetime | None = None,
            customer_email: str | None = "cust@example.com",
        ) -> Order:
            async with SessionLocal() as db:
                ord_obj = Order(
                    number=f"ORD-DR-{uuid.uuid4().hex[:8].upper()}",
                    tracking_code=uuid.uuid4().hex[:20],
                    customer_name="Priya Sharma",
                    customer_phone="+919876543210",
                    customer_email=customer_email,
                    pickup_address="FC Road, Pune",
                    pickup_lat=Decimal("18.5204000"),
                    pickup_lng=Decimal("73.8567000"),
                    drop_address="Hinjewadi Phase 2, Pune",
                    drop_lat=Decimal("18.5913000"),
                    drop_lng=Decimal("73.7389000"),
                    category=OrderCategory.PARCEL,
                    description="Important parcel",
                    weight_kg=Decimal("3.50"),
                    instructions="Call at main gate",
                    distance_km=Decimal("12.00"),
                    base_amount=Decimal("50.00"),
                    distance_amount=Decimal("120.00"),
                    weight_amount=Decimal("0.00"),
                    total=Decimal("170.00"),
                    status=status,
                    driver_id=driver_id,
                    assigned_at=(
                        datetime.now(timezone.utc)
                        if driver_id is not None
                        else None
                    ),
                    accepted_at=accepted_at,
                    picked_up_at=(
                        datetime.now(timezone.utc)
                        if status == OrderStatus.IN_TRANSIT
                        else None
                    ),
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
                "seed_order": seed_order,
                "session_factory": SessionLocal,
                "upload_dir": tmp_path,
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        await engine.dispose()
        drop_engine = create_async_engine(
            admin_url,
            isolation_level="AUTOCOMMIT",
            poolclass=NullPool,
        )
        async with drop_engine.connect() as conn:
            await conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) "
                    "FROM pg_stat_activity "
                    f"WHERE datname = '{test_db_name}' AND pid <> pg_backend_pid()"
                )
            )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{test_db_name}"'))
        await drop_engine.dispose()


@pytest.mark.asyncio
async def test_driver_jobs_listing_authorization_and_query_tampering(
    dr3_dr4_env,
):
    client = dr3_dr4_env["client"]
    tokens = dr3_dr4_env["tokens"]
    ids = dr3_dr4_env["ids"]
    seed_order = dr3_dr4_env["seed_order"]

    # Unauthenticated access rejected (401)
    assert (await client.get("/api/v1/driver/jobs")).status_code == 401

    # Admin and Dispatcher rejected from driver-only job endpoint (403)
    assert (
        await client.get(
            "/api/v1/driver/jobs", headers=_auth_header(tokens["admin"])
        )
    ).status_code == 403
    assert (
        await client.get(
            "/api/v1/driver/jobs", headers=_auth_header(tokens["dispatcher"])
        )
    ).status_code == 403

    # Empty jobs list handled cleanly
    empty_res = await client.get(
        "/api/v1/driver/jobs", headers=_auth_header(tokens["driver1"])
    )
    assert empty_res.status_code == 200
    assert empty_res.json()["items"] == []
    assert empty_res.json()["total"] == 0
    assert empty_res.json()["driver"]["full_name"] == "Amit Patil"

    # Seed assigned for driver1, delivered for driver1, and in_transit for driver2
    # (uq_orders_active_driver enforces at most 1 active order per driver)
    ord_d1_assigned = await seed_order(
        status=OrderStatus.ASSIGNED, driver_id=ids["driver1_id"]
    )
    ord_d1_delivered = await seed_order(
        status=OrderStatus.DELIVERED, driver_id=ids["driver1_id"]
    )
    ord_d2_transit = await seed_order(
        status=OrderStatus.IN_TRANSIT, driver_id=ids["driver2_id"]
    )

    # Driver1 receives only active assigned job belonging to driver1
    res1 = await client.get(
        "/api/v1/driver/jobs", headers=_auth_header(tokens["driver1"])
    )
    assert res1.status_code == 200
    returned_ids = {item["id"] for item in res1.json()["items"]}
    assert returned_ids == {str(ord_d1_assigned.id)}
    assert str(ord_d1_delivered.id) not in returned_ids
    assert str(ord_d2_transit.id) not in returned_ids

    # Driver2 receives only active in_transit job belonging to driver2
    res2 = await client.get(
        "/api/v1/driver/jobs", headers=_auth_header(tokens["driver2"])
    )
    assert res2.status_code == 200
    assert {item["id"] for item in res2.json()["items"]} == {
        str(ord_d2_transit.id)
    }

    # Passing another driver's ID in query params cannot leak another driver's jobs
    tampered_res = await client.get(
        f"/api/v1/driver/jobs?driver_id={ids['driver2_id']}",
        headers=_auth_header(tokens["driver1"]),
    )
    assert tampered_res.status_code == 200
    tampered_ids = {item["id"] for item in tampered_res.json()["items"]}
    assert tampered_ids == {str(ord_d1_assigned.id)}

    # Driver1 cannot view driver2's job detail
    assert (
        await client.get(
            f"/api/v1/driver/jobs/{ord_d2_transit.id}",
            headers=_auth_header(tokens["driver1"]),
        )
    ).status_code == 403

    # Driver1 can view own job detail
    detail_res = await client.get(
        f"/api/v1/driver/jobs/{ord_d1_assigned.id}",
        headers=_auth_header(tokens["driver1"]),
    )
    assert detail_res.status_code == 200
    assert detail_res.json()["customer_phone"] == "+919876543210"
    assert detail_res.json()["instructions"] == "Call at main gate"


@pytest.mark.asyncio
async def test_driver_accept_release_start_and_fail_workflows(dr3_dr4_env):
    client = dr3_dr4_env["client"]
    tokens = dr3_dr4_env["tokens"]
    ids = dr3_dr4_env["ids"]
    seed_order = dr3_dr4_env["seed_order"]
    SessionLocal = dr3_dr4_env["session_factory"]

    ord_a = await seed_order(status=OrderStatus.PENDING)

    # Assign via admin endpoint so driver1 becomes BUSY
    assign_res = await client.post(
        f"/api/v1/orders/{ord_a.id}/assign",
        headers=_auth_header(tokens["admin"]),
        json={"mode": "manual", "driver_id": str(ids["driver1_id"])},
    )
    assert assign_res.status_code == 200

    # Driver2 cannot accept driver1's job -> 403
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_a.id}/accept",
            headers=_auth_header(tokens["driver2"]),
        )
    ).status_code == 403

    # Driver1 accepts assigned job -> accepted_at set, status remains 'assigned'
    acc_res = await client.post(
        f"/api/v1/driver/jobs/{ord_a.id}/accept",
        headers=_auth_header(tokens["driver1"]),
    )
    assert acc_res.status_code == 200
    assert acc_res.json()["status"] == "assigned"
    assert acc_res.json()["accepted_at"] is not None

    # Repeated acceptance rejected (409) without duplicate events
    dup_acc = await client.post(
        f"/api/v1/driver/jobs/{ord_a.id}/accept",
        headers=_auth_header(tokens["driver1"]),
    )
    assert dup_acc.status_code == 409

    # Driver1 releases job with reason -> PENDING, driver1 becomes AVAILABLE
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_a.id}/release",
            headers=_auth_header(tokens["driver1"]),
            json={"reason": "   "},
        )
    ).status_code == 422

    rel_res = await client.post(
        f"/api/v1/driver/jobs/{ord_a.id}/release",
        headers=_auth_header(tokens["driver1"]),
        json={"reason": "Vehicle breakdown"},
    )
    assert rel_res.status_code == 200
    assert rel_res.json()["status"] == "pending"
    assert rel_res.json()["driver_id"] is None
    assert rel_res.json()["accepted_at"] is None

    async with SessionLocal() as db:
        drv1 = await db.scalar(
            select(Driver).where(Driver.id == ids["driver1_id"])
        )
        assert drv1.status == DriverStatus.AVAILABLE
        assert drv1.idle_since is not None

    # Re-assign, accept, start delivery -> IN_TRANSIT, picked_up_at set, driver1 BUSY
    await client.post(
        f"/api/v1/orders/{ord_a.id}/assign",
        headers=_auth_header(tokens["dispatcher"]),
        json={"mode": "manual", "driver_id": str(ids["driver1_id"])},
    )
    start_res = await client.post(
        f"/api/v1/driver/jobs/{ord_a.id}/start",
        headers=_auth_header(tokens["driver1"]),
    )
    assert start_res.status_code == 200
    assert start_res.json()["status"] == "in_transit"
    assert start_res.json()["picked_up_at"] is not None

    # Cannot accept or release an in-transit job -> 409
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_a.id}/accept",
            headers=_auth_header(tokens["driver1"]),
        )
    ).status_code == 409
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_a.id}/release",
            headers=_auth_header(tokens["driver1"]),
            json={"reason": "Too late to release"},
        )
    ).status_code == 409

    # Fail delivery without reason rejected (422); with reason sets failed_at
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_a.id}/fail",
            headers=_auth_header(tokens["driver1"]),
            json={"reason": " "},
        )
    ).status_code == 422

    fail_res = await client.post(
        f"/api/v1/driver/jobs/{ord_a.id}/fail",
        headers=_auth_header(tokens["driver1"]),
        json={"reason": "Recipient unavailable"},
    )
    assert fail_res.status_code == 200
    assert fail_res.json()["status"] == "failed"
    assert fail_res.json()["failed_at"] is not None
    assert fail_res.json()["failure_reason"] == "Recipient unavailable"

    async with SessionLocal() as db:
        drv1 = await db.scalar(
            select(Driver).where(Driver.id == ids["driver1_id"])
        )
        assert drv1.status == DriverStatus.AVAILABLE
        assert drv1.idle_since is not None

        events = (
            await db.scalars(
                select(OrderEvent)
                .where(OrderEvent.order_id == ord_a.id)
                .order_by(OrderEvent.event_at.asc(), OrderEvent.id.asc())
            )
        ).all()
        assert len(events) >= 5
        assert any(ev.reason == "Job accepted by driver." for ev in events)

        audits = (
            await db.scalars(
                select(AuditLog).where(AuditLog.entity_id == ord_a.id)
            )
        ).all()
        assert any(a.action == "ACCEPT" for a in audits)
        assert any(a.action == "STATUS_CHANGE" for a in audits)


@pytest.mark.asyncio
async def test_proof_of_delivery_uploads_security_and_staff_only_access(
    dr3_dr4_env,
    monkeypatch,
):
    client = dr3_dr4_env["client"]
    tokens = dr3_dr4_env["tokens"]
    ids = dr3_dr4_env["ids"]
    seed_order = dr3_dr4_env["seed_order"]
    SessionLocal = dr3_dr4_env["session_factory"]
    upload_dir = dr3_dr4_env["upload_dir"]

    # Order 1: test validations + JPEG upload + staff-only access
    ord_jpg = await seed_order(status=OrderStatus.PENDING)
    await client.post(
        f"/api/v1/orders/{ord_jpg.id}/assign",
        headers=_auth_header(tokens["admin"]),
        json={"mode": "manual", "driver_id": str(ids["driver1_id"])},
    )

    # Cannot deliver when still ASSIGNED (not IN_TRANSIT) -> 409
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_jpg.id}/deliver",
            headers=_auth_header(tokens["driver1"]),
            data={"receiver_name": "Riya", "proof_type": "photo"},
            files={"proof_file": ("p.jpg", JPEG_MIN_BYTES, "image/jpeg")},
        )
    ).status_code == 409

    await client.post(
        f"/api/v1/driver/jobs/{ord_jpg.id}/start",
        headers=_auth_header(tokens["driver1"]),
    )

    # Missing receiver name -> 422
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_jpg.id}/deliver",
            headers=_auth_header(tokens["driver1"]),
            data={"receiver_name": "   ", "proof_type": "photo"},
            files={"proof_file": ("p.jpg", JPEG_MIN_BYTES, "image/jpeg")},
        )
    ).status_code == 422

    # Missing proof file -> 422
    assert (
        await client.post(
            f"/api/v1/orders/{ord_jpg.id}/status",
            headers=_auth_header(tokens["driver1"]),
            data={
                "status": "delivered",
                "receiver_name": "Riya",
                "proof_type": "photo",
            },
        )
    ).status_code == 422

    # Unsupported format (.webp / .txt) -> 422
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_jpg.id}/deliver",
            headers=_auth_header(tokens["driver1"]),
            data={"receiver_name": "Riya", "proof_type": "photo"},
            files={"proof_file": ("p.webp", b"RIFF1234WEBP", "image/webp")},
        )
    ).status_code == 422

    # MIME spoofing: plain text pretending to be PNG -> 422
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_jpg.id}/deliver",
            headers=_auth_header(tokens["driver1"]),
            data={"receiver_name": "Riya", "proof_type": "photo"},
            files={
                "proof_file": (
                    "evil.png",
                    b"<script>alert(1)</script>",
                    "image/png",
                )
            },
        )
    ).status_code == 422

    # MIME spoofing: JPEG bytes pretending to be PNG -> 422
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_jpg.id}/deliver",
            headers=_auth_header(tokens["driver1"]),
            data={"receiver_name": "Riya", "proof_type": "photo"},
            files={"proof_file": ("spoof.png", JPEG_MIN_BYTES, "image/png")},
        )
    ).status_code == 422

    # Empty signature -> 422
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_jpg.id}/deliver",
            headers=_auth_header(tokens["driver1"]),
            data={"receiver_name": "Riya", "proof_type": "signature"},
            files={"proof_file": ("sig.png", b"", "image/png")},
        )
    ).status_code == 422

    # Oversized (> 5 MB) -> 422
    oversized = PNG_1X1_BYTES + (b"\x00" * (5 * 1024 * 1024 + 10))
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_jpg.id}/deliver",
            headers=_auth_header(tokens["driver1"]),
            data={"receiver_name": "Riya", "proof_type": "photo"},
            files={"proof_file": ("big.png", oversized, "image/png")},
        )
    ).status_code == 422

    # Driver2 cannot deliver driver1's order -> 403
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_jpg.id}/deliver",
            headers=_auth_header(tokens["driver2"]),
            data={"receiver_name": "Riya", "proof_type": "photo"},
            files={"proof_file": ("p.jpg", JPEG_MIN_BYTES, "image/jpeg")},
        )
    ).status_code == 403

    # Dispatcher cannot deliver -> 403
    assert (
        await client.post(
            f"/api/v1/orders/{ord_jpg.id}/status",
            headers=_auth_header(tokens["dispatcher"]),
            data={
                "status": "delivered",
                "receiver_name": "Riya",
                "proof_type": "photo",
            },
            files={"proof_file": ("p.jpg", JPEG_MIN_BYTES, "image/jpeg")},
        )
    ).status_code == 403

    # Successful JPEG upload by driver1 (with path-traversal filename sanitized)
    del_jpg = await client.post(
        f"/api/v1/driver/jobs/{ord_jpg.id}/deliver",
        headers=_auth_header(tokens["driver1"]),
        data={"receiver_name": "  Riya Kulkarni  ", "proof_type": "photo"},
        files={
            "proof_file": ("../../traversal.jpg", JPEG_MIN_BYTES, "image/jpeg")
        },
    )
    assert del_jpg.status_code == 200
    assert del_jpg.json()["status"] == "delivered"
    assert del_jpg.json()["invoice_number"] is not None
    assert del_jpg.json()["proof_id"] is not None

    # Duplicate delivery attempt on delivered order -> 409
    assert (
        await client.post(
            f"/api/v1/driver/jobs/{ord_jpg.id}/deliver",
            headers=_auth_header(tokens["driver1"]),
            data={"receiver_name": "Riya", "proof_type": "photo"},
            files={"proof_file": ("p.jpg", JPEG_MIN_BYTES, "image/jpeg")},
        )
    ).status_code == 409

    # Staff-only proof viewing: Admin 200, Dispatcher 200, Drivers 403, Unauth 401
    assert (
        await client.get(f"/api/v1/orders/{ord_jpg.id}/proof")
    ).status_code == 401
    assert (
        await client.get(
            f"/api/v1/orders/{ord_jpg.id}/proof",
            headers=_auth_header(tokens["driver1"]),
        )
    ).status_code == 403
    assert (
        await client.get(
            f"/api/v1/orders/{ord_jpg.id}/proof",
            headers=_auth_header(tokens["driver2"]),
        )
    ).status_code == 403

    admin_proof = await client.get(
        f"/api/v1/orders/{ord_jpg.id}/proof",
        headers=_auth_header(tokens["admin"]),
    )
    assert admin_proof.status_code == 200
    assert admin_proof.headers["content-type"].startswith("image/jpeg")
    assert admin_proof.content == JPEG_MIN_BYTES

    disp_proof = await client.get(
        f"/api/v1/orders/{ord_jpg.id}/proof",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert disp_proof.status_code == 200
    assert disp_proof.content == JPEG_MIN_BYTES

    # Verify DB state: Invoice, Proof (inside upload_dir), Notification, Driver idle
    async with SessionLocal() as db:
        drv1 = await db.scalar(
            select(Driver).where(Driver.id == ids["driver1_id"])
        )
        assert drv1.status == DriverStatus.AVAILABLE
        assert drv1.idle_since is not None

        proof = await db.scalar(
            select(Proof).where(Proof.order_id == ord_jpg.id)
        )
        assert proof.receiver_name == "Riya Kulkarni"
        assert proof.proof_type == ProofType.PHOTO
        assert Path(proof.file_path).resolve().is_relative_to(upload_dir.resolve())

        invoices = (
            await db.scalars(
                select(Invoice).where(Invoice.order_id == ord_jpg.id)
            )
        ).all()
        assert len(invoices) == 1

        notifs = (
            await db.scalars(
                select(Notification).where(Notification.order_id == ord_jpg.id)
            )
        ).all()
        assert len(notifs) >= 1

    # Order 2: PNG upload
    ord_png = await seed_order(
        status=OrderStatus.IN_TRANSIT, driver_id=ids["driver1_id"]
    )
    del_png = await client.post(
        f"/api/v1/driver/jobs/{ord_png.id}/deliver",
        headers=_auth_header(tokens["driver1"]),
        data={"receiver_name": "Karan Mehta", "proof_type": "photo"},
        files={"proof_file": ("photo.png", PNG_1X1_BYTES, "image/png")},
    )
    assert del_png.status_code == 200
    assert (
        await client.get(
            f"/api/v1/orders/{ord_png.id}/proof",
            headers=_auth_header(tokens["admin"]),
        )
    ).headers["content-type"].startswith("image/png")

    # Order 3: Drawn signature PNG Blob upload
    ord_sig = await seed_order(
        status=OrderStatus.IN_TRANSIT, driver_id=ids["driver2_id"]
    )
    del_sig = await client.post(
        f"/api/v1/driver/jobs/{ord_sig.id}/deliver",
        headers=_auth_header(tokens["driver2"]),
        data={"receiver_name": "Neha Signer", "proof_type": "signature"},
        files={"proof_file": ("signature.png", PNG_1X1_BYTES, "image/png")},
    )
    assert del_sig.status_code == 200
    async with SessionLocal() as db:
        sig_proof = await db.scalar(
            select(Proof).where(Proof.order_id == ord_sig.id)
        )
        assert sig_proof.proof_type == ProofType.SIGNATURE
        assert sig_proof.receiver_name == "Neha Signer"

    # Order 4: Failed DB transaction cleans up written proof file
    ord_fail = await seed_order(
        status=OrderStatus.IN_TRANSIT, driver_id=ids["driver2_id"]
    )
    before_files = set(upload_dir.iterdir())

    async def boom_invoice(*args, **kwargs):
        raise RuntimeError("Simulated DB invoice failure")

    monkeypatch.setattr(orders_service, "generate_invoice_number", boom_invoice)

    with pytest.raises(RuntimeError, match="Simulated DB invoice failure"):
        async with SessionLocal() as db:
            drv2_user = await db.scalar(
                select(User).where(User.email == "dr34-drv2@swiftlogistics.com")
            )
            await orders_service.transition_order_status(
                db=db,
                order_id=ord_fail.id,
                payload=OrderStatusUpdateRequest(
                    status=OrderStatus.DELIVERED,
                    receiver_name="Rollback User",
                    proof_type=ProofType.SIGNATURE,
                ),
                actor=drv2_user,
                proof_bytes=PNG_1X1_BYTES,
                proof_filename="signature.png",
                proof_content_type="image/png",
            )

    monkeypatch.undo()
    after_files = set(upload_dir.iterdir())
    assert after_files == before_files
