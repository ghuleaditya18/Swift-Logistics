from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import math
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.websockets import WebSocketDisconnect

from app.api import ws as ws_api
from app.core.config import settings as app_config
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import (
    Driver,
    LocationPoint,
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
from app.services import orders_service, scheduler_jobs_service
from app.services.eta_service import calculate_approximate_eta, clear_eta_cache
from app.services.rate_limiter import public_tracking_rate_limiter
from app.services.realtime_manager import realtime_manager


BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
TEST_PASSWORD = "StrongTrackingTestPassword123!"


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
async def tracking_env(monkeypatch):
    test_db_name = f"swift_logistics_lv_{uuid.uuid4().hex[:10]}"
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

    def _run_alembic_cycle() -> None:
        monkeypatch.setenv(
            "DATABASE_URL",
            test_url.render_as_string(hide_password=False),
        )
        cfg = _make_alembic_config(test_url)
        command.upgrade(cfg, "head")
        # Verify clean downgrade and re-upgrade of LV migration.
        command.downgrade(cfg, "d8f3a1c9b204")
        command.upgrade(cfg, "head")

    await asyncio.to_thread(_run_alembic_cycle)

    engine = create_async_engine(
        test_url,
        poolclass=NullPool,
        pool_pre_ping=True,
    )
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_db():
        async with SessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(ws_api, "AsyncSessionLocal", SessionLocal)
    monkeypatch.setattr(app_config, "GEOAPIFY_API_KEY", None)

    await realtime_manager.reset()
    await public_tracking_rate_limiter.reset()
    clear_eta_cache()

    async with SessionLocal() as db:
        db.add(Settings(singleton_key=1))
        pw_hash = hash_password(TEST_PASSWORD)

        admin_user = User(
            full_name="Asha Admin",
            email="admin@lvtest.local",
            password_hash=pw_hash,
            role=UserRole.ADMIN,
            is_active=True,
        )
        dispatcher_user = User(
            full_name="Dev Dispatcher",
            email="dispatcher@lvtest.local",
            password_hash=pw_hash,
            role=UserRole.DISPATCHER,
            is_active=True,
        )
        driver1_user = User(
            full_name="Kiran Deshpande",
            email="kiran@lvtest.local",
            password_hash=pw_hash,
            role=UserRole.DRIVER,
            is_active=True,
        )
        driver2_user = User(
            full_name="Meera Joshi",
            email="meera@lvtest.local",
            password_hash=pw_hash,
            role=UserRole.DRIVER,
            is_active=True,
        )
        idle_driver_user = User(
            full_name="Rohit Idle",
            email="rohit@lvtest.local",
            password_hash=pw_hash,
            role=UserRole.DRIVER,
            is_active=True,
        )
        db.add_all(
            [
                admin_user,
                dispatcher_user,
                driver1_user,
                driver2_user,
                idle_driver_user,
            ]
        )
        await db.flush()

        driver1 = Driver(
            user_id=driver1_user.id,
            licence_no="MH12LV0001",
            vehicle_type=VehicleType.VAN,
            vehicle_no="MH12LV1111",
            status=DriverStatus.BUSY,
            is_verified=True,
        )
        driver2 = Driver(
            user_id=driver2_user.id,
            licence_no="MH12LV0002",
            vehicle_type=VehicleType.CAR,
            vehicle_no="MH12LV2222",
            status=DriverStatus.BUSY,
            is_verified=True,
        )
        idle_driver = Driver(
            user_id=idle_driver_user.id,
            licence_no="MH12LV0003",
            vehicle_type=VehicleType.MOTORCYCLE,
            vehicle_no="MH12LV3333",
            status=DriverStatus.AVAILABLE,
            is_verified=True,
            idle_since=datetime.now(timezone.utc) - timedelta(minutes=20),
        )
        db.add_all([driver1, driver2, idle_driver])
        await db.flush()

        now = datetime.now(timezone.utc)
        code1 = await orders_service.generate_unique_tracking_code(db)
        code2 = await orders_service.generate_unique_tracking_code(db)
        code_pending = await orders_service.generate_unique_tracking_code(db)
        code_delivered = await orders_service.generate_unique_tracking_code(db)
        code_expired = await orders_service.generate_unique_tracking_code(db)
        code_cancelled = await orders_service.generate_unique_tracking_code(db)

        def make_order(
            *,
            number: str,
            code: str,
            status: OrderStatus,
            driver_id=None,
            assigned_at=None,
            picked_up_at=None,
            delivered_at=None,
        ) -> Order:
            return Order(
                number=number,
                tracking_code=code,
                customer_name="Private Customer Name",
                customer_phone="+919876543210",
                customer_email="private-customer@example.com",
                pickup_address="Hinjewadi Phase 2, Pune",
                pickup_lat=Decimal("18.5912700"),
                pickup_lng=Decimal("73.7389100"),
                drop_address="MG Road Camp, Pune",
                drop_lat=Decimal("18.5167200"),
                drop_lng=Decimal("73.8789500"),
                category=OrderCategory.PARCEL,
                description="Sensitive internal description",
                weight_kg=Decimal("2.50"),
                instructions="Secret gate code 9876",
                distance_km=Decimal("18.50"),
                base_amount=Decimal("50.00"),
                distance_amount=Decimal("185.00"),
                weight_amount=Decimal("0.00"),
                total=Decimal("235.00"),
                status=status,
                driver_id=driver_id,
                assigned_at=assigned_at,
                picked_up_at=picked_up_at,
                delivered_at=delivered_at,
            )

        order1 = make_order(
            number="ORD-LV-0001",
            code=code1,
            status=OrderStatus.IN_TRANSIT,
            driver_id=driver1.id,
            assigned_at=now - timedelta(minutes=30),
            picked_up_at=now - timedelta(minutes=15),
        )
        order2 = make_order(
            number="ORD-LV-0002",
            code=code2,
            status=OrderStatus.ASSIGNED,
            driver_id=driver2.id,
            assigned_at=now - timedelta(minutes=10),
        )
        order_pending = make_order(
            number="ORD-LV-0003",
            code=code_pending,
            status=OrderStatus.PENDING,
        )
        order_delivered = make_order(
            number="ORD-LV-0004",
            code=code_delivered,
            status=OrderStatus.DELIVERED,
            driver_id=driver1.id,
            assigned_at=now - timedelta(days=2),
            picked_up_at=now - timedelta(days=2),
            delivered_at=now - timedelta(days=1),
        )
        order_expired = make_order(
            number="ORD-LV-0005",
            code=code_expired,
            status=OrderStatus.DELIVERED,
            driver_id=driver1.id,
            assigned_at=now - timedelta(days=10),
            picked_up_at=now - timedelta(days=10),
            delivered_at=now - timedelta(days=8),
        )
        order_cancelled = make_order(
            number="ORD-LV-0006",
            code=code_cancelled,
            status=OrderStatus.CANCELLED,
        )
        db.add_all(
            [
                order1,
                order2,
                order_pending,
                order_delivered,
                order_expired,
                order_cancelled,
            ]
        )
        await db.flush()

        db.add_all(
            [
                OrderEvent(
                    order_id=order1.id,
                    old_status=None,
                    new_status=OrderStatus.PENDING,
                    reason="Internal creation note",
                    event_at=now - timedelta(minutes=45),
                ),
                OrderEvent(
                    order_id=order1.id,
                    old_status=OrderStatus.PENDING,
                    new_status=OrderStatus.IN_TRANSIT,
                    reason="Internal pickup note",
                    event_at=now - timedelta(minutes=15),
                ),
                OrderEvent(
                    order_id=order_cancelled.id,
                    old_status=OrderStatus.PENDING,
                    new_status=OrderStatus.CANCELLED,
                    reason="Internal cancel note",
                    event_at=now - timedelta(days=8),
                ),
            ]
        )
        await db.commit()

        env_data = {
            "session_factory": SessionLocal,
            "engine": engine,
            "admin_token": create_access_token(admin_user.id, UserRole.ADMIN),
            "dispatcher_token": create_access_token(
                dispatcher_user.id, UserRole.DISPATCHER
            ),
            "driver1_token": create_access_token(driver1_user.id, UserRole.DRIVER),
            "driver2_token": create_access_token(driver2_user.id, UserRole.DRIVER),
            "idle_driver_token": create_access_token(
                idle_driver_user.id, UserRole.DRIVER
            ),
            "driver1_id": driver1.id,
            "driver2_id": driver2.id,
            "idle_driver_id": idle_driver.id,
            "order1_id": order1.id,
            "order2_id": order2.id,
            "order1_code": code1,
            "order2_code": code2,
            "pending_code": code_pending,
            "delivered_code": code_delivered,
            "expired_code": code_expired,
            "cancelled_code": code_cancelled,
        }

    yield env_data

    await realtime_manager.reset()
    await public_tracking_rate_limiter.reset()
    clear_eta_cache()
    app.dependency_overrides.clear()
    await engine.dispose()

    drop_engine = create_async_engine(
        admin_url,
        isolation_level="AUTOCOMMIT",
        poolclass=NullPool,
    )
    async with drop_engine.connect() as conn:
        await conn.execute(
            text(
                f"""
                SELECT pg_terminate_backend(pid)
                FROM pg_stat_activity
                WHERE datname = '{test_db_name}' AND pid <> pg_backend_pid()
                """
            )
        )
        await conn.execute(text(f'DROP DATABASE IF EXISTS "{test_db_name}"'))
    await drop_engine.dispose()


class FakeWebSocket:
    def __init__(self) -> None:
        self.messages: list[dict] = []
        self.closed = False
        self.close_code: int | None = None

    async def send_json(self, payload: dict) -> None:
        if self.closed:
            raise RuntimeError("socket closed")
        self.messages.append(payload)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed = True
        self.close_code = code


class BrokenWebSocket(FakeWebSocket):
    async def send_json(self, payload: dict) -> None:
        raise ConnectionResetError("client disconnected")


# =====================================================================
# LV-1: Driver Location Sending
# =====================================================================


@pytest.mark.asyncio
async def test_lv1_driver_submits_valid_location_updates_driver_and_history(
    tracking_env,
):
    SessionLocal = tracking_env["session_factory"]
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver1_token"]),
            json={
                "lat": 18.5555123,
                "lng": 73.8012345,
                "accuracy": 12.5,
            },
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["driver_id"] == str(tracking_env["driver1_id"])
    assert body["order_id"] == str(tracking_env["order1_id"])
    assert body["order_status"] == "in_transit"
    assert math.isclose(body["lat"], 18.5555123, rel_tol=1e-6)
    assert math.isclose(body["lng"], 73.8012345, rel_tol=1e-6)
    assert body["accuracy"] == 12.5
    assert body["deduplicated"] is False

    # Confirm DB persisted both driver latest location and location_points row.
    async with SessionLocal() as db:
        drv = await db.get(Driver, tracking_env["driver1_id"])
        assert drv is not None
        assert float(drv.last_lat) == pytest.approx(18.5555123, abs=1e-6)
        assert float(drv.last_lng) == pytest.approx(73.8012345, abs=1e-6)
        assert drv.last_seen_at is not None

        pts = (
            await db.scalars(
                select(LocationPoint).where(
                    LocationPoint.order_id == tracking_env["order1_id"]
                )
            )
        ).all()
        assert len(pts) == 1
        assert pts[0].driver_id == tracking_env["driver1_id"]


@pytest.mark.asyncio
async def test_lv1_ignores_spoofed_driver_id_and_rejects_other_drivers_order(
    tracking_env,
):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # Attempting to pass another driver's driver_id in payload must be ignored;
        # driver identity always derives from JWT.
        resp_spoof = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver1_token"]),
            json={
                "driver_id": str(tracking_env["driver2_id"]),
                "lat": 18.56,
                "lng": 73.81,
            },
        )
        assert resp_spoof.status_code == 200
        assert resp_spoof.json()["driver_id"] == str(tracking_env["driver1_id"])

        # Attempting to submit location for another driver's order must be 403.
        resp_other_order = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver1_token"]),
            json={
                "order_id": str(tracking_env["order2_id"]),
                "lat": 18.56,
                "lng": 73.81,
            },
        )
        assert resp_other_order.status_code == 403


@pytest.mark.asyncio
async def test_lv1_validation_auth_and_idle_driver_rules(tracking_env):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # Unauthenticated
        r_unauth = await client.post(
            "/api/v1/driver/location", json={"lat": 18.55, "lng": 73.80}
        )
        assert r_unauth.status_code == 401

        # Invalid role (dispatcher cannot submit driver location)
        r_role = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["dispatcher_token"]),
            json={"lat": 18.55, "lng": 73.80},
        )
        assert r_role.status_code == 403

        # Invalid latitude (>90)
        r_lat = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver1_token"]),
            json={"lat": 95.0, "lng": 73.80},
        )
        assert r_lat.status_code == 422

        # Invalid longitude (<-180)
        r_lng = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver1_token"]),
            json={"lat": 18.55, "lng": -190.0},
        )
        assert r_lng.status_code == 422

        # Malformed coordinates / (0, 0) / missing
        r_zero = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver1_token"]),
            json={"lat": 0, "lng": 0},
        )
        assert r_zero.status_code == 422

        r_bad = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver1_token"]),
            json={"lat": "not-a-number", "lng": 73.80},
        )
        assert r_bad.status_code == 422

        # Driver without an active job cannot submit active-job location
        r_idle = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["idle_driver_token"]),
            json={"lat": 18.55, "lng": 73.80},
        )
        assert r_idle.status_code == 409


@pytest.mark.asyncio
async def test_lv1_dedupe_history_and_90_day_cleanup(tracking_env):
    SessionLocal = tracking_env["session_factory"]
    now = datetime.now(timezone.utc)
    ts = now - timedelta(seconds=1)

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver1_token"]),
            json={"lat": 18.5204, "lng": 73.8567, "recorded_at": ts.isoformat()},
        )
        dup = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver1_token"]),
            json={"lat": 18.5204, "lng": 73.8567, "recorded_at": ts.isoformat()},
        )
        assert first.status_code == 200
        assert dup.status_code == 200
        assert first.json()["deduplicated"] is False
        assert dup.json()["deduplicated"] is True

        # History endpoint for staff
        hist = await client.get(
            f"/api/v1/orders/{tracking_env['order1_id']}/locations",
            headers=_auth_header(tracking_env["admin_token"]),
        )
        assert hist.status_code == 200
        assert hist.json()["total"] == 1

    # Seed one 91-day-old point and verify retention cleanup deletes ONLY expired rows.
    async with SessionLocal() as db:
        db.add(
            LocationPoint(
                driver_id=tracking_env["driver1_id"],
                order_id=tracking_env["order1_id"],
                lat=Decimal("18.5000000"),
                lng=Decimal("73.8000000"),
                recorded_at=now - timedelta(days=91),
            )
        )
        await db.commit()

    cleanup_result = await scheduler_jobs_service.run_location_history_cleanup_job(
        SessionLocal,
        retention_days=90,
        lock_engine=tracking_env["engine"],
    )
    assert cleanup_result["executed"] is True
    assert cleanup_result["deleted_count"] == 1

    async with SessionLocal() as db:
        remaining = (await db.scalars(select(LocationPoint))).all()
        assert len(remaining) == 1


# =====================================================================
# LV-2: WebSocket Authentication, Broadcasting & Live Map Snapshot
# =====================================================================


def test_lv2_staff_websocket_auth_roles_and_rejection(tracking_env, monkeypatch):
    import jwt as pyjwt

    # Verify strict 5-second max timeout configuration.
    assert ws_api.MAX_WS_AUTH_TIMEOUT_SECONDS == 5.0
    assert app_config.WS_AUTH_TIMEOUT_SECONDS == 5.0

    # Defense-in-depth: manager itself refuses non-staff roles.
    with pytest.raises(ValueError):
        asyncio.run(
            realtime_manager.register_staff(
                FakeWebSocket(),
                user_id=uuid.uuid4(),
                role=UserRole.DRIVER,
            )
        )

    now = datetime.now(timezone.utc)
    expired_token = pyjwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "role": UserRole.ADMIN.value,
            "type": "access",
            "iat": now - timedelta(minutes=60),
            "exp": now - timedelta(minutes=1),
        },
        app_config.SECRET_KEY,
        algorithm=app_config.JWT_ALGORITHM,
    )

    with TestClient(app) as client:
        # 1. Admin connects using first-frame auth message
        with client.websocket_connect("/ws/staff") as ws:
            ws.send_json({"type": "auth", "token": tracking_env["admin_token"]})
            ready = ws.receive_json()
            assert ready["type"] == "connection.ready"
            assert ready["data"]["role"] == "admin"

            ws.send_json({"type": "ping"})
            pong = ws.receive_json()
            assert pong["type"] == "pong"

        # 2. Dispatcher connects using first-frame auth message
        with client.websocket_connect("/ws/staff") as ws:
            ws.send_json({"type": "auth", "token": tracking_env["dispatcher_token"]})
            ready = ws.receive_json()
            assert ready["type"] == "connection.ready"
            assert ready["data"]["role"] == "dispatcher"

        # 3. Query-string JWT authentication is explicitly rejected even if valid!
        with pytest.raises(WebSocketDisconnect) as exc_query:
            with client.websocket_connect(
                f"/ws/staff?token={tracking_env['admin_token']}"
            ) as ws:
                ws.receive_json()
        assert exc_query.value.code == 4401

        # 4. Driver is rejected (4403) and never registered
        with client.websocket_connect("/ws/staff") as ws:
            ws.send_json({"type": "auth", "token": tracking_env["driver1_token"]})
            err = ws.receive_json()
            assert err["type"] == "error"
            assert err["data"]["code"] == 4403
            assert tracking_env["driver1_token"] not in str(err)
            with pytest.raises(WebSocketDisconnect) as exc_driver:
                ws.receive_json()
            assert exc_driver.value.code == 4403

        # 5. Invalid JWT is rejected (4401) and token never echoed
        bad_jwt = "not-a-valid-jwt-secret"
        with client.websocket_connect("/ws/staff") as ws:
            ws.send_json({"type": "auth", "token": bad_jwt})
            err = ws.receive_json()
            assert err["type"] == "error"
            assert err["data"]["code"] == 4401
            assert bad_jwt not in str(err)
            with pytest.raises(WebSocketDisconnect) as exc_invalid:
                ws.receive_json()
            assert exc_invalid.value.code == 4401

        # 6. Expired JWT is rejected (4401) and token never echoed
        with client.websocket_connect("/ws/staff") as ws:
            ws.send_json({"type": "auth", "token": expired_token})
            err = ws.receive_json()
            assert err["type"] == "error"
            assert err["data"]["code"] == 4401
            assert "expired" in err["data"]["message"].lower()
            assert expired_token not in str(err)
            with pytest.raises(WebSocketDisconnect) as exc_expired:
                ws.receive_json()
            assert exc_expired.value.code == 4401

        # 7. Malformed auth messages are rejected (4401)
        for bad_payload in (
            "not-json",
            '{"type": "ping"}',
            '{"type": "auth"}',
            '{"type": "auth", "token": 12345}',
            '{"type": "auth", "token": "   "}',
            '{"type": "auth", "token": "' + ("x" * 5000) + '"}',
        ):
            with client.websocket_connect("/ws/staff") as ws:
                ws.send_text(bad_payload)
                err = ws.receive_json()
                assert err["type"] == "error"
                assert err["data"]["code"] == 4401
                with pytest.raises(WebSocketDisconnect) as exc_bad:
                    ws.receive_json()
                assert exc_bad.value.code == 4401

        # 8. Missing auth message times out and receives NO staff broadcasts
        monkeypatch.setattr(app_config, "WS_AUTH_TIMEOUT_SECONDS", 0.35)
        with client.websocket_connect("/ws/staff") as ws:
            assert realtime_manager.staff_count == 0
            sent = asyncio.run(
                realtime_manager.broadcast_staff(
                    "driver.location_updated",
                    {"order_id": "secret-order", "lat": 18.55, "lng": 73.80},
                )
            )
            assert sent == 0
            err = ws.receive_json()
            assert err["type"] == "error"
            assert err["data"]["code"] == 4401
            assert "timed out" in err["data"]["message"].lower()
            with pytest.raises(WebSocketDisconnect) as exc_timeout:
                ws.receive_json()
            assert exc_timeout.value.code == 4401

        assert realtime_manager.staff_count == 0


@pytest.mark.asyncio
async def test_lv2_broadcast_after_commit_cleanup_and_snapshot(tracking_env):
    staff_ws = FakeWebSocket()
    broken_ws = BrokenWebSocket()
    await realtime_manager.register_staff(
        staff_ws,
        user_id=uuid.uuid4(),
        role=UserRole.ADMIN,
    )
    await realtime_manager.register_staff(
        broken_ws,
        user_id=uuid.uuid4(),
        role=UserRole.DISPATCHER,
    )
    assert realtime_manager.staff_count == 2

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver1_token"]),
            json={"lat": 18.54, "lng": 73.84, "accuracy": 9.0},
        )
        assert resp.status_code == 200

        # Dead socket was automatically cleaned up.
        assert realtime_manager.staff_count == 1
        assert len(staff_ws.messages) == 1
        evt = staff_ws.messages[0]
        assert evt["type"] == "driver.location_updated"
        assert evt["data"]["order_id"] == str(tracking_env["order1_id"])
        assert evt["data"]["driver_id"] == str(tracking_env["driver1_id"])
        assert evt["data"]["lat"] == pytest.approx(18.54, abs=1e-6)
        assert "customer_phone" not in evt["data"]
        assert "customer_email" not in evt["data"]

        # Snapshot returns latest known position for staff, rejects drivers.
        snap = await client.get(
            "/api/v1/live-map/snapshot",
            headers=_auth_header(tracking_env["dispatcher_token"]),
        )
        assert snap.status_code == 200
        snap_body = snap.json()
        d1 = next(
            i
            for i in snap_body["items"]
            if i["driver_id"] == str(tracking_env["driver1_id"])
        )
        assert d1["lat"] == pytest.approx(18.54, abs=1e-6)
        assert d1["freshness"] == "fresh"
        assert d1["active_order"]["number"] == "ORD-LV-0001"

        snap_driver = await client.get(
            "/api/v1/live-map/snapshot",
            headers=_auth_header(tracking_env["driver1_token"]),
        )
        assert snap_driver.status_code == 403


# =====================================================================
# LV-3: Public Tracking API, Privacy, Expiry, Rate Limit & Public WS
# =====================================================================


@pytest.mark.asyncio
async def test_lv3_tracking_code_entropy_and_lookup_privacy(tracking_env):
    code1 = tracking_env["order1_code"]
    code2 = tracking_env["order2_code"]
    # secrets.token_urlsafe(16) => 22 URL-safe chars => 128 bits entropy.
    assert len(code1) >= 22
    assert code1 != code2

    # First give driver1 (in_transit) and driver2 (assigned) locations.
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver1_token"]),
            json={"lat": 18.55, "lng": 73.81, "accuracy": 10},
        )
        await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver2_token"]),
            json={"lat": 18.58, "lng": 73.76, "accuracy": 10},
        )

        # In-transit order exposes driver first name, position, and ETA ONLY.
        r1 = await client.get(f"/api/v1/public/track/{code1}")
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["order_number"] == "ORD-LV-0001"
        assert body1["status"] == "in_transit"
        assert body1["driver_first_name"] == "Kiran"
        assert body1["driver_location"] is not None
        assert body1["eta"] is not None
        assert body1["eta"]["is_approximate"] is True

        raw_text = r1.text
        for forbidden in (
            "Deshpande",
            "kiran@lvtest.local",
            "+919876543210",
            "private-customer@example.com",
            "Private Customer Name",
            "Secret gate code",
            "MH12LV0001",
            "MH12LV1111",
            "Internal pickup note",
            str(tracking_env["driver1_id"]),
        ):
            assert forbidden not in raw_text

        # Assigned order MUST NOT expose driver coordinates yet.
        r2 = await client.get(f"/api/v1/public/track/{code2}")
        assert r2.status_code == 200
        body2 = r2.json()
        assert body2["status"] == "assigned"
        assert body2["driver_first_name"] == "Meera"
        assert body2["driver_location"] is None
        assert body2["eta"] is None

        # Pending order has no driver and no coords.
        rp = await client.get(f"/api/v1/public/track/{tracking_env['pending_code']}")
        assert rp.status_code == 200
        assert rp.json()["driver_first_name"] is None
        assert rp.json()["driver_location"] is None

        # Invalid & 1-char modified codes return 404.
        bad_resp = await client.get("/api/v1/public/track/invalidcode1234567890")
        assert bad_resp.status_code == 404
        tampered = ("A" if code1[0] != "A" else "B") + code1[1:]
        assert (await client.get(f"/api/v1/public/track/{tampered}")).status_code == 404

        # Recently delivered (<7d) still works; >7d expired returns 410.
        assert (
            await client.get(f"/api/v1/public/track/{tracking_env['delivered_code']}")
        ).status_code == 200
        assert (
            await client.get(f"/api/v1/public/track/{tracking_env['expired_code']}")
        ).status_code == 410
        assert (
            await client.get(f"/api/v1/public/track/{tracking_env['cancelled_code']}")
        ).status_code == 410


@pytest.mark.asyncio
async def test_lv3_public_rate_limit_30_per_minute(tracking_env):
    await public_tracking_rate_limiter.reset()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        for _ in range(30):
            r = await client.get(
                f"/api/v1/public/track/{tracking_env['pending_code']}",
                headers={"X-Forwarded-For": "203.0.113.42"},
            )
            assert r.status_code == 200

        blocked = await client.get(
            f"/api/v1/public/track/{tracking_env['pending_code']}",
            headers={"X-Forwarded-For": "203.0.113.42"},
        )
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers


@pytest.mark.asyncio
async def test_lv3_public_websocket_isolation_and_expiry(tracking_env):
    ws_order1 = FakeWebSocket()
    ws_order2 = FakeWebSocket()
    await realtime_manager.register_public(tracking_env["order1_code"], ws_order1)
    await realtime_manager.register_public(tracking_env["order2_code"], ws_order2)

    # Submitting driver1's location reaches ONLY order1's public socket.
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/driver/location",
            headers=_auth_header(tracking_env["driver1_token"]),
            json={"lat": 18.53, "lng": 73.85},
        )
        assert resp.status_code == 200

    assert len(ws_order1.messages) == 1
    assert ws_order1.messages[0]["type"] == "driver.location_updated"
    assert ws_order1.messages[0]["data"]["tracking_code"] == tracking_env["order1_code"]
    assert len(ws_order2.messages) == 0

    # Staff-only broadcasts NEVER leak into public tracking sockets.
    staff_sent = await realtime_manager.broadcast_staff(
        "driver.status_changed",
        {"driver_id": str(tracking_env["driver1_id"]), "status": "busy"},
    )
    assert staff_sent == 0
    assert len(ws_order1.messages) == 1
    assert len(ws_order2.messages) == 0

    # Sync TestClient checks for /ws/track/{code} handshake, invalid 4404, expired 4410.
    with TestClient(app) as sync_client:
        with sync_client.websocket_connect(
            f"/ws/track/{tracking_env['order1_code']}"
        ) as ws:
            snap = ws.receive_json()
            assert snap["type"] == "tracking.snapshot"
            assert snap["data"]["tracking_code"] == tracking_env["order1_code"]
            # Attempt to subscribe to another order is ignored safely.
            ws.send_json(
                {
                    "type": "subscribe",
                    "tracking_code": tracking_env["order2_code"],
                }
            )
            ws.send_json({"type": "ping"})
            pong = ws.receive_json()
            assert pong["type"] == "pong"

        with pytest.raises(WebSocketDisconnect) as exc_404:
            with sync_client.websocket_connect(
                "/ws/track/invalidcode00000000000"
            ) as ws:
                ws.receive_json()
        assert exc_404.value.code == 4404

        with pytest.raises(WebSocketDisconnect) as exc_410:
            with sync_client.websocket_connect(
                f"/ws/track/{tracking_env['expired_code']}"
            ) as ws:
                ws.receive_json()
        assert exc_410.value.code == 4410


def test_eta_approximate_calculation():
    eta = calculate_approximate_eta(
        18.59127,
        73.73891,
        18.51672,
        73.87895,
    )
    assert eta is not None
    assert eta.is_approximate is True
    assert eta.method == "haversine_estimate"
    assert eta.estimated_minutes > 0
    assert eta.label.startswith("Approx. ")
    assert calculate_approximate_eta(None, 73.0, 18.5, 73.8) is None
