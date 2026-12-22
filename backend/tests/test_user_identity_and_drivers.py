import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import delete, or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings as app_config
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import AuditLog, Driver, Order, OrderEvent, RefreshToken, User
from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    UserRole,
    VehicleType,
)


TEST_PASSWORD = "StrongTestPassword123!"


@pytest_asyncio.fixture
async def identity_env():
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

    admin_id = None
    dispatcher_id = None
    driver_user_id = None
    hist_driver_user_id = None
    driver_id = None
    hist_driver_id = None
    order_id = None

    extra_user_ids: list[uuid.UUID] = []
    extra_order_ids: list[uuid.UUID] = []

    admin_email = f"id-admin-{uuid.uuid4().hex[:8]}@swiftlogistics.com"
    dispatcher_email = f"id-disp-{uuid.uuid4().hex[:8]}@swiftlogistics.com"
    driver_email = f"id-drv-{uuid.uuid4().hex[:8]}@swiftlogistics.com"
    hist_driver_email = f"id-hist-{uuid.uuid4().hex[:8]}@swiftlogistics.com"

    try:
        async with SessionLocal() as db:
            admin = User(
                full_name="Aditya Ghule",
                email=admin_email,
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                full_name="Rahul Sharma",
                email=dispatcher_email,
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            driver_user = User(
                full_name="Amit Patil",
                email=driver_email,
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            # Historical user with full_name = None
            hist_driver_user = User(
                full_name=None,
                email=hist_driver_email,
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            db.add_all([admin, dispatcher, driver_user, hist_driver_user])
            await db.flush()

            drv = Driver(
                user_id=driver_user.id,
                licence_no=f"LIC-ID-{uuid.uuid4().hex[:8].upper()}",
                vehicle_type=VehicleType.MOTORCYCLE,
                vehicle_no="MH20XY0001",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
            )
            hist_drv = Driver(
                user_id=hist_driver_user.id,
                licence_no=f"LIC-HIST-{uuid.uuid4().hex[:8].upper()}",
                vehicle_type=VehicleType.VAN,
                vehicle_no="MH20XY0002",
                status=DriverStatus.OFFLINE,
                is_verified=False,
            )
            db.add_all([drv, hist_drv])
            await db.flush()

            order = Order(
                number=f"ORD-20261222-{uuid.uuid4().hex[:6].upper()}",
                tracking_code=f"trk-{uuid.uuid4().hex[:12]}",
                customer_name="Kiran Deshmukh",
                customer_phone="+919876543210",
                pickup_address="FC Road, Pune",
                pickup_lat=18.5204,
                pickup_lng=73.8567,
                drop_address="Hinjewadi, Pune",
                drop_lat=18.5913,
                drop_lng=73.7389,
                category=OrderCategory.PARCEL,
                description="Identity test parcel",
                weight_kg=2.5,
                distance_km=12.5,
                base_amount=50,
                distance_amount=25,
                weight_amount=0,
                total=75,
                status=OrderStatus.PENDING,
            )
            db.add(order)
            await db.commit()

            admin_id = admin.id
            dispatcher_id = dispatcher.id
            driver_user_id = driver_user.id
            hist_driver_user_id = hist_driver_user.id
            driver_id = drv.id
            hist_driver_id = hist_drv.id
            order_id = order.id

        tokens = {
            "admin": create_access_token(user_id=admin_id, role=UserRole.ADMIN),
            "dispatcher": create_access_token(
                user_id=dispatcher_id, role=UserRole.DISPATCHER
            ),
            "driver": create_access_token(
                user_id=driver_user_id, role=UserRole.DRIVER
            ),
            "hist_driver": create_access_token(
                user_id=hist_driver_user_id, role=UserRole.DRIVER
            ),
        }

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            yield {
                "client": client,
                "session_factory": SessionLocal,
                "tokens": tokens,
                "admin_id": admin_id,
                "admin_email": admin_email,
                "dispatcher_email": dispatcher_email,
                "driver_id": driver_id,
                "driver_email": driver_email,
                "hist_driver_id": hist_driver_id,
                "hist_driver_user_id": hist_driver_user_id,
                "hist_driver_email": hist_driver_email,
                "order_id": order_id,
                "order_number": order.number,
                "extra_user_ids": extra_user_ids,
                "extra_order_ids": extra_order_ids,
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        async with SessionLocal() as db:
            all_order_ids = [oid for oid in (order_id, *extra_order_ids) if oid]
            all_user_ids = [
                uid
                for uid in (
                    admin_id,
                    dispatcher_id,
                    driver_user_id,
                    hist_driver_user_id,
                    *extra_user_ids,
                )
                if uid
            ]
            all_drv_ids = [did for did in (driver_id, hist_driver_id) if did]
            entity_ids = [*all_order_ids, *all_user_ids, *all_drv_ids]

            if all_order_ids:
                await db.execute(
                    delete(OrderEvent).where(OrderEvent.order_id.in_(all_order_ids))
                )
                await db.execute(delete(Order).where(Order.id.in_(all_order_ids)))

            if entity_ids:
                await db.execute(
                    delete(AuditLog).where(
                        or_(
                            AuditLog.user_id.in_(all_user_ids),
                            AuditLog.entity_id.in_(entity_ids),
                        )
                    )
                )
            if all_user_ids:
                await db.execute(
                    delete(RefreshToken).where(
                        RefreshToken.user_id.in_(all_user_ids)
                    )
                )
                await db.execute(
                    delete(Driver).where(Driver.user_id.in_(all_user_ids))
                )
                await db.execute(delete(User).where(User.id.in_(all_user_ids)))
            await db.commit()
        await engine.dispose()


def _h(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_user_full_name_schema_and_auth_responses(identity_env):
    client = identity_env["client"]
    tokens = identity_env["tokens"]
    SessionLocal = identity_env["session_factory"]
    extra_user_ids = identity_env["extra_user_ids"]

    # Confirm drivers and orders tables did NOT duplicate full_name
    async with SessionLocal() as db:
        drv_cols = (
            await db.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'drivers'"
                )
            )
        ).scalars().all()
        assert "full_name" not in drv_cols

        # DB check constraint rejects whitespace-only full_name
        with pytest.raises(IntegrityError):
            await db.execute(
                text(
                    "UPDATE users SET full_name = '   ' WHERE id = :uid"
                ),
                {"uid": identity_env["admin_id"]},
            )
        await db.rollback()

    # /auth/me handles named and historical unnamed users without exposing hashes
    me_named = await client.get("/api/v1/auth/me", headers=_h(tokens["admin"]))
    assert me_named.status_code == 200
    assert me_named.json()["full_name"] == "Aditya Ghule"
    assert "password_hash" not in me_named.json()

    me_hist = await client.get(
        "/api/v1/auth/me", headers=_h(tokens["hist_driver"])
    )
    assert me_hist.status_code == 200
    assert me_hist.json()["full_name"] is None
    assert me_hist.json()["email"] == identity_env["hist_driver_email"]

    # Missing or whitespace-only full_name rejected on user creation (422)
    for bad_name in (None, "", "   "):
        payload = {
            "email": f"bad-{uuid.uuid4().hex[:6]}@swiftlogistics.com",
            "password": "ValidPassword123!",
            "role": "dispatcher",
        }
        if bad_name is not None:
            payload["full_name"] = bad_name
        res = await client.post(
            "/api/v1/users",
            headers=_h(tokens["admin"]),
            json=payload,
        )
        assert res.status_code == 422

    # Creating user trims whitespace and returns driver_details if driver
    created = await client.post(
        "/api/v1/users",
        headers=_h(tokens["admin"]),
        json={
            "full_name": "   Neha Kulkarni   ",
            "email": f"neha-{uuid.uuid4().hex[:6]}@swiftlogistics.com",
            "password": "ValidPassword123!",
            "role": "dispatcher",
        },
    )
    assert created.status_code == 201
    created_data = created.json()
    extra_user_ids.append(uuid.UUID(created_data["id"]))
    assert created_data["full_name"] == "Neha Kulkarni"
    assert "password_hash" not in created_data

    # Updating user persists full_name & rejects whitespace-only full_name
    bad_patch = await client.patch(
        f"/api/v1/users/{created_data['id']}",
        headers=_h(tokens["admin"]),
        json={"full_name": "   "},
    )
    assert bad_patch.status_code == 422

    good_patch = await client.patch(
        f"/api/v1/users/{created_data['id']}",
        headers=_h(tokens["admin"]),
        json={"full_name": "  Neha S. Kulkarni  "},
    )
    assert good_patch.status_code == 200
    assert good_patch.json()["full_name"] == "Neha S. Kulkarni"

    # Historical user can still update active state without full_name
    hist_patch = await client.patch(
        f"/api/v1/users/{identity_env['hist_driver_user_id']}",
        headers=_h(tokens["admin"]),
        json={"is_active": False},
    )
    assert hist_patch.status_code == 200
    assert hist_patch.json()["is_active"] is False

    # Search by full_name in /api/v1/users
    search_res = await client.get(
        "/api/v1/users?search=Neha+S.+Kulkarni",
        headers=_h(tokens["admin"]),
    )
    assert search_res.status_code == 200
    assert any(
        item["id"] == created_data["id"] for item in search_res.json()["items"]
    )


@pytest.mark.asyncio
async def test_drivers_orders_and_audit_identity_resolution(identity_env):
    client = identity_env["client"]
    tokens = identity_env["tokens"]
    driver_id = identity_env["driver_id"]
    hist_driver_id = identity_env["hist_driver_id"]
    order_id = identity_env["order_id"]
    order_number = identity_env["order_number"]

    # Drivers endpoint includes linked User full_name & email; Driver gets 403
    drv_forbidden = await client.get(
        "/api/v1/drivers", headers=_h(tokens["driver"])
    )
    assert drv_forbidden.status_code == 403

    drv_list = await client.get(
        f"/api/v1/drivers?search={identity_env['driver_email']}",
        headers=_h(tokens["dispatcher"]),
    )
    assert drv_list.status_code == 200
    items = drv_list.json()["items"]
    assert len(items) == 1
    assert items[0]["full_name"] == "Amit Patil"
    assert items[0]["vehicle_type"] == "motorcycle"
    assert items[0]["vehicle_no"] == "MH20XY0001"
    assert items[0]["is_verified"] is True

    # Dispatcher cannot patch driver (Admin only)
    patch_forbidden = await client.patch(
        f"/api/v1/drivers/{hist_driver_id}",
        headers=_h(tokens["dispatcher"]),
        json={"is_verified": True},
    )
    assert patch_forbidden.status_code == 403

    # Assign eligible driver -> Orders list & events return driver_full_name
    assign_res = await client.post(
        f"/api/v1/orders/{order_id}/status",
        headers=_h(tokens["dispatcher"]),
        json={"status": "assigned", "driver_id": str(driver_id)},
    )
    assert assign_res.status_code == 200
    assigned_body = assign_res.json()
    assert assigned_body["driver_full_name"] == "Amit Patil"
    assert assigned_body["driver_vehicle_type"] == "motorcycle"
    assert assigned_body["driver_vehicle_no"] == "MH20XY0001"

    list_res = await client.get(
        f"/api/v1/orders?q={order_number}",
        headers=_h(tokens["admin"]),
    )
    assert list_res.status_code == 200
    listed_order = list_res.json()["items"][0]
    assert listed_order["driver_full_name"] == "Amit Patil"
    assert listed_order["driver_email"] == identity_env["driver_email"]

    events_res = await client.get(
        f"/api/v1/orders/{order_id}/events",
        headers=_h(tokens["admin"]),
    )
    assert events_res.status_code == 200
    assert events_res.json()["items"][-1]["actor_full_name"] == "Rahul Sharma"

    # Cancel & archive -> Audit resolves actor_full_name, related_record, description
    cancel_res = await client.post(
        f"/api/v1/orders/{order_id}/status",
        headers=_h(tokens["admin"]),
        json={"status": "cancelled", "reason": "Customer requested cancellation"},
    )
    assert cancel_res.status_code == 200

    arch_res = await client.post(
        f"/api/v1/orders/{order_id}/archive",
        headers=_h(tokens["admin"]),
        json={"archive_reason": "Audit test"},
    )
    assert arch_res.status_code == 200

    audit_res = await client.get(
        f"/api/v1/audit-logs?search={order_number}&page_size=20",
        headers=_h(tokens["admin"]),
    )
    assert audit_res.status_code == 200
    audit_items = audit_res.json()["items"]
    arch_audit = next(
        (item for item in audit_items if item["action"] == "ARCHIVE"), None
    )
    assert arch_audit is not None
    assert arch_audit["actor_full_name"] == "Aditya Ghule"
    assert arch_audit["actor_email"] == identity_env["admin_email"]
    assert arch_audit["related_record"] == order_number
    assert arch_audit["action_label"] == "Archived"
    assert (
        arch_audit["human_description"]
        == f"The cancelled order {order_number} was successfully archived."
    )

    assign_audit = next(
        (
            item
            for item in audit_items
            if item["entity_id"] == str(order_id)
            and (item.get("new_values") or {}).get("driver_id") == str(driver_id)
        ),
        None,
    )
    assert assign_audit is not None
    assert assign_audit["actor_full_name"] == "Rahul Sharma"
    assert assign_audit["action_label"] == "Driver Assigned"
    resolved_refs = assign_audit.get("resolved_references") or {}
    assert resolved_refs.get(str(driver_id)) == "Amit Patil"
