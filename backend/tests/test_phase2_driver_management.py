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
from sqlalchemy import select, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings as app_config
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import Driver, Order, Settings, User
from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    UserRole,
    VehicleType,
)


BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
TEST_PASSWORD = "StrongPhase2TestPassword123!"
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
async def phase2_env(tmp_path, monkeypatch):
    monkeypatch.setattr(app_config, "PROOF_UPLOAD_DIR", str(tmp_path))

    db_name = f"swift_logistics_p2_{uuid.uuid4().hex[:10]}"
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
                full_name="Phase2 Admin",
                email="p2-admin@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                full_name="Phase2 Dispatcher",
                email="p2-disp@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            drv1_user = User(
                full_name="Driver Alpha",
                email="p2-drv1@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            drv2_user = User(
                full_name="Driver Beta",
                email="p2-drv2@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            db.add_all([admin, dispatcher, drv1_user, drv2_user])
            await db.flush()

            initial_idle = datetime.now(timezone.utc) - timedelta(hours=3)
            drv1 = Driver(
                user_id=drv1_user.id,
                licence_no="LIC-P2-0001",
                vehicle_type=VehicleType.CAR,
                vehicle_no="MH12P20001",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
                idle_since=initial_idle,
            )
            drv2 = Driver(
                user_id=drv2_user.id,
                licence_no="LIC-P2-0002",
                vehicle_type=VehicleType.VAN,
                vehicle_no="MH12P20002",
                status=DriverStatus.OFFLINE,
                is_verified=False,
                idle_since=None,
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
                "driver1_user_id": drv1_user.id,
                "driver2_id": drv2.id,
                "driver2_user_id": drv2_user.id,
                "initial_idle": initial_idle,
            }

        async def create_order(
            *,
            status: OrderStatus = OrderStatus.PENDING,
            driver_id: uuid.UUID | None = None,
        ) -> Order:
            async with SessionLocal() as db:
                ord_obj = Order(
                    number=f"ORD-P2-{uuid.uuid4().hex[:10].upper()}",
                    tracking_code=uuid.uuid4().hex,
                    customer_name="Phase2 Customer",
                    customer_phone="+919876512345",
                    pickup_address="FC Road, Pune",
                    pickup_lat=Decimal("18.5204"),
                    pickup_lng=Decimal("73.8567"),
                    drop_address="Hinjewadi, Pune",
                    drop_lat=Decimal("18.5913"),
                    drop_lng=Decimal("73.7389"),
                    category=OrderCategory.PARCEL,
                    description="Phase 2 test parcel",
                    weight_kg=Decimal("2.50"),
                    distance_km=Decimal("8.00"),
                    base_amount=Decimal("5.00"),
                    distance_amount=Decimal("12.00"),
                    weight_amount=Decimal("0.00"),
                    total=Decimal("17.00"),
                    status=status,
                    driver_id=driver_id,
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
async def test_driver_profile_update_verify_deactivate_and_rbac(phase2_env):
    client = phase2_env["client"]
    tokens = phase2_env["tokens"]
    ids = phase2_env["ids"]
    driver1_id = ids["driver1_id"]
    driver2_id = ids["driver2_id"]
    initial_idle = ids["initial_idle"]
    SessionLocal = phase2_env["session_factory"]

    # 12. Role-based access checks
    assert (
        await client.get("/api/v1/drivers")
    ).status_code == 401
    assert (
        await client.get(
            "/api/v1/drivers", headers=_auth_header(tokens["driver1"])
        )
    ).status_code == 403
    assert (
        await client.get(
            "/api/v1/drivers", headers=_auth_header(tokens["dispatcher"])
        )
    ).status_code == 200
    assert (
        await client.patch(
            f"/api/v1/drivers/{driver2_id}",
            headers=_auth_header(tokens["dispatcher"]),
            json={"is_verified": True},
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/drivers/{driver2_id}",
            headers=_auth_header(tokens["driver2"]),
            json={"status": "available"},
        )
    ).status_code == 403

    # 1 & 11. Update licence & vehicle info; unrelated update preserves idle_since
    upd_res = await client.patch(
        f"/api/v1/drivers/{driver1_id}",
        headers=_auth_header(tokens["admin"]),
        json={
            "full_name": "Driver Alpha Updated",
            "licence_no": "LIC-P2-0001-NEW",
            "vehicle_type": "motorcycle",
            "vehicle_no": "MH12P29999",
        },
    )
    assert upd_res.status_code == 200
    upd_body = upd_res.json()
    assert upd_body["full_name"] == "Driver Alpha Updated"
    assert upd_body["licence_no"] == "LIC-P2-0001-NEW"
    assert upd_body["vehicle_type"] == "motorcycle"
    assert upd_body["vehicle_no"] == "MH12P29999"
    assert datetime.fromisoformat(upd_body["idle_since"]) == initial_idle

    # Duplicate licence rejected with 409
    dup_lic = await client.patch(
        f"/api/v1/drivers/{driver2_id}",
        headers=_auth_header(tokens["admin"]),
        json={"licence_no": "LIC-P2-0001-NEW"},
    )
    assert dup_lic.status_code == 409

    # Manual transition into BUSY is blocked with 409
    manual_busy = await client.patch(
        f"/api/v1/drivers/{driver1_id}",
        headers=_auth_header(tokens["admin"]),
        json={"status": "busy"},
    )
    assert manual_busy.status_code == 409

    # 2. Verify eligible driver (preserves driver1's idle_since when verifying/etc.)
    ver_res = await client.patch(
        f"/api/v1/drivers/{driver2_id}",
        headers=_auth_header(tokens["admin"]),
        json={"is_verified": True},
    )
    assert ver_res.status_code == 200
    assert ver_res.json()["is_verified"] is True

    # 3. Deactivate driver with no active order -> sets offline & idle_since=None
    deact_res = await client.patch(
        f"/api/v1/drivers/{driver1_id}",
        headers=_auth_header(tokens["admin"]),
        json={"is_active": False},
    )
    assert deact_res.status_code == 200
    assert deact_res.json()["is_active"] is False
    assert deact_res.json()["status"] == "offline"
    assert deact_res.json()["idle_since"] is None

    # Inactive driver cannot be marked Available
    avail_inactive = await client.patch(
        f"/api/v1/drivers/{driver1_id}",
        headers=_auth_header(tokens["admin"]),
        json={"status": "available"},
    )
    assert avail_inactive.status_code == 409

    # Filter by is_active=false returns driver1
    inactive_list = await client.get(
        "/api/v1/drivers?is_active=false",
        headers=_auth_header(tokens["admin"]),
    )
    assert inactive_list.status_code == 200
    assert [d["id"] for d in inactive_list.json()["items"]] == [str(driver1_id)]

    # Verify DB state matches
    async with SessionLocal() as db:
        drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
        assert drv.status == DriverStatus.OFFLINE
        assert drv.idle_since is None


@pytest.mark.asyncio
async def test_active_order_protections_across_drivers_and_users_apis(phase2_env):
    client = phase2_env["client"]
    tokens = phase2_env["tokens"]
    ids = phase2_env["ids"]
    driver1_id = ids["driver1_id"]
    driver1_user_id = ids["driver1_user_id"]
    create_order = phase2_env["create_order"]

    # Create and assign an order to driver1 -> status = ASSIGNED
    ord_obj = await create_order(status=OrderStatus.PENDING)
    assign_res = await client.post(
        f"/api/v1/orders/{ord_obj.id}/status",
        headers=_auth_header(tokens["dispatcher"]),
        json={"status": "assigned", "driver_id": str(driver1_id)},
    )
    assert assign_res.status_code == 200

    # Check protections while ASSIGNED, then transition to IN_TRANSIT and re-check
    for phase_label in ("assigned", "in_transit"):
        if phase_label == "in_transit":
            tr_res = await client.post(
                f"/api/v1/orders/{ord_obj.id}/status",
                headers=_auth_header(tokens["driver1"]),
                json={"status": "in_transit"},
            )
            assert tr_res.status_code == 200

        # 4 & 5. Reject deactivation via PATCH /drivers/{id}
        r_drv_deact = await client.patch(
            f"/api/v1/drivers/{driver1_id}",
            headers=_auth_header(tokens["admin"]),
            json={"is_active": False},
        )
        assert r_drv_deact.status_code == 409

        # 8. Reject unverification while active order exists
        r_unverify = await client.patch(
            f"/api/v1/drivers/{driver1_id}",
            headers=_auth_header(tokens["admin"]),
            json={"is_verified": False},
        )
        assert r_unverify.status_code == 409

        # 9. Reject switching offline or available while active order exists
        r_offline = await client.patch(
            f"/api/v1/drivers/{driver1_id}",
            headers=_auth_header(tokens["admin"]),
            json={"status": "offline"},
        )
        assert r_offline.status_code == 409

        r_avail = await client.patch(
            f"/api/v1/drivers/{driver1_id}",
            headers=_auth_header(tokens["admin"]),
            json={"status": "available"},
        )
        assert r_avail.status_code == 409

        # 6. Reject deactivation & role change through Users API
        r_usr_patch = await client.patch(
            f"/api/v1/users/{driver1_user_id}",
            headers=_auth_header(tokens["admin"]),
            json={"is_active": False},
        )
        assert r_usr_patch.status_code == 409

        r_usr_role = await client.patch(
            f"/api/v1/users/{driver1_user_id}",
            headers=_auth_header(tokens["admin"]),
            json={"role": "dispatcher"},
        )
        assert r_usr_role.status_code == 409

        r_usr_deact = await client.patch(
            f"/api/v1/users/{driver1_user_id}/deactivate",
            headers=_auth_header(tokens["admin"]),
        )
        assert r_usr_deact.status_code == 409

        # 7. Reject deletion of driver with active order
        r_usr_del = await client.delete(
            f"/api/v1/users/{driver1_user_id}",
            headers=_auth_header(tokens["admin"]),
        )
        assert r_usr_del.status_code == 409

    # Complete delivery -> protections lift and driver can be deactivated via Users API
    r_deliv = await client.post(
        f"/api/v1/orders/{ord_obj.id}/status",
        headers=_auth_header(tokens["driver1"]),
        data={
            "status": "delivered",
            "receiver_name": "Receiver Two",
            "proof_type": "photo",
        },
        files={"proof_file": ("proof.png", PNG_1X1_BYTES, "image/png")},
    )
    assert r_deliv.status_code == 200

    r_deact_after = await client.patch(
        f"/api/v1/users/{driver1_user_id}/deactivate",
        headers=_auth_header(tokens["admin"]),
    )
    assert r_deact_after.status_code == 200


@pytest.mark.asyncio
async def test_inactive_and_offline_drivers_never_become_available_on_order_completion(
    phase2_env,
):
    client = phase2_env["client"]
    tokens = phase2_env["tokens"]
    ids = phase2_env["ids"]
    driver1_id = ids["driver1_id"]
    driver1_user_id = ids["driver1_user_id"]
    driver2_id = ids["driver2_id"]
    create_order = phase2_env["create_order"]
    SessionLocal = phase2_env["session_factory"]

    # 10a. Legacy/edge case: an active order belongs to an inactive user ->
    # completing/failing/unassigning/cancelling must NEVER make them AVAILABLE.
    for target_status in ("delivered", "failed", "pending", "cancelled"):
        initial_order_status = (
            OrderStatus.IN_TRANSIT
            if target_status in ("delivered", "failed")
            else OrderStatus.ASSIGNED
        )
        ord_edge = await create_order(
            status=initial_order_status,
            driver_id=driver1_id,
        )
        async with SessionLocal() as db:
            usr = await db.scalar(select(User).where(User.id == driver1_user_id))
            drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
            usr.is_active = False
            drv.status = DriverStatus.BUSY
            drv.idle_since = None
            await db.commit()

        if target_status == "delivered":
            res = await client.post(
                f"/api/v1/orders/{ord_edge.id}/status",
                headers=_auth_header(tokens["admin"]),
                data={
                    "status": "delivered",
                    "receiver_name": "Edge Receiver",
                    "proof_type": "photo",
                },
                files={"proof_file": ("proof.png", PNG_1X1_BYTES, "image/png")},
            )
        elif target_status == "failed":
            res = await client.post(
                f"/api/v1/orders/{ord_edge.id}/status",
                headers=_auth_header(tokens["admin"]),
                json={"status": "failed", "reason": "Inactive driver test"},
            )
        elif target_status == "pending":
            res = await client.post(
                f"/api/v1/orders/{ord_edge.id}/status",
                headers=_auth_header(tokens["admin"]),
                json={"status": "pending", "reason": "Unassign inactive"},
            )
        else:
            res = await client.post(
                f"/api/v1/orders/{ord_edge.id}/status",
                headers=_auth_header(tokens["admin"]),
                json={"status": "cancelled", "reason": "Cancel inactive"},
            )
        assert res.status_code == 200

        async with SessionLocal() as db:
            drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
            assert drv.status == DriverStatus.OFFLINE
            assert drv.idle_since is None

    # 10b. Active driver who is OFFLINE on an edge-case order stays OFFLINE
    ord_off = await create_order(
        status=OrderStatus.IN_TRANSIT,
        driver_id=driver2_id,
    )
    res_off = await client.post(
        f"/api/v1/orders/{ord_off.id}/status",
        headers=_auth_header(tokens["admin"]),
        json={"status": "failed", "reason": "Offline driver edge case"},
    )
    assert res_off.status_code == 200
    async with SessionLocal() as db:
        drv2 = await db.scalar(select(Driver).where(Driver.id == driver2_id))
        assert drv2.status == DriverStatus.OFFLINE
        assert drv2.idle_since is None


@pytest.mark.asyncio
async def test_concurrent_assignment_versus_driver_deactivation(phase2_env):
    client = phase2_env["client"]
    tokens = phase2_env["tokens"]
    ids = phase2_env["ids"]
    driver1_id = ids["driver1_id"]
    driver1_user_id = ids["driver1_user_id"]
    create_order = phase2_env["create_order"]
    SessionLocal = phase2_env["session_factory"]

    # Run several concurrent races across both /drivers/{id} and /users/{id}/deactivate
    for attempt in range(4):
        async with SessionLocal() as db:
            usr = await db.scalar(select(User).where(User.id == driver1_user_id))
            drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
            usr.is_active = True
            drv.is_verified = True
            drv.status = DriverStatus.AVAILABLE
            drv.idle_since = datetime.now(timezone.utc)
            await db.commit()

        ord_race = await create_order(status=OrderStatus.PENDING)

        deact_req = (
            client.patch(
                f"/api/v1/drivers/{driver1_id}",
                headers=_auth_header(tokens["admin"]),
                json={"is_active": False},
            )
            if attempt % 2 == 0
            else client.patch(
                f"/api/v1/users/{driver1_user_id}/deactivate",
                headers=_auth_header(tokens["admin"]),
            )
        )
        assign_req = client.post(
            f"/api/v1/orders/{ord_race.id}/status",
            headers=_auth_header(tokens["dispatcher"]),
            json={"status": "assigned", "driver_id": str(driver1_id)},
        )

        r_assign, r_deact = await asyncio.gather(assign_req, deact_req)

        # Exactly one succeeds (200) and the other is rejected with 409
        assert sorted([r_assign.status_code, r_deact.status_code]) == [200, 409]

        async with SessionLocal() as db:
            usr = await db.scalar(select(User).where(User.id == driver1_user_id))
            drv = await db.scalar(select(Driver).where(Driver.id == driver1_id))
            refreshed_ord = await db.scalar(
                select(Order).where(Order.id == ord_race.id)
            )
            if not usr.is_active:
                assert refreshed_ord.status == OrderStatus.PENDING
                assert refreshed_ord.driver_id is None
                assert drv.status == DriverStatus.OFFLINE
            else:
                assert refreshed_ord.status == OrderStatus.ASSIGNED
                assert refreshed_ord.driver_id == driver1_id
                assert drv.status == DriverStatus.BUSY

            # Reset order so next iteration has no lingering active order
            if refreshed_ord.status == OrderStatus.ASSIGNED:
                refreshed_ord.status = OrderStatus.CANCELLED
                drv.status = DriverStatus.AVAILABLE
                await db.commit()
