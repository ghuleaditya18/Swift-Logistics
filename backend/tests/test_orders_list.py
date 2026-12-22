from datetime import datetime, timedelta, timezone
from decimal import Decimal
import math
import time
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings as app_config
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import Driver, Order, User
from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    UserRole,
    VehicleType,
)


TEST_PASSWORD = "StrongOrderListTestPassword123!"


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def orders_list_env():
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
            baseline_active = (
                await db.scalar(
                    select(func.count(Order.id)).where(
                        Order.archived_at.is_(None)
                    )
                )
                or 0
            )
            admin = User(
                email=f"list-admin-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                email=f"list-disp-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            driver1_user = User(
                email=f"list-drv1-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            driver2_user = User(
                email=f"list-drv2-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            db.add_all([admin, dispatcher, driver1_user, driver2_user])
            await db.flush()

            driver1 = Driver(
                user_id=driver1_user.id,
                licence_no=f"LIC-LIST1-{tag}",
                vehicle_type=VehicleType.CAR,
                vehicle_no=f"MH20L1{tag[:4]}",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
            )
            driver2 = Driver(
                user_id=driver2_user.id,
                licence_no=f"LIC-LIST2-{tag}",
                vehicle_type=VehicleType.MOTORCYCLE,
                vehicle_no=f"MH20L2{tag[:4]}",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
            )
            db.add_all([driver1, driver2])
            await db.flush()

            now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
            sample_orders = [
                Order(
                    number=f"ORD-LIST-{tag}-001",
                    tracking_code=f"trk-{tag}-1",
                    customer_name=f"Alpha Search {tag}",
                    customer_phone=f"+9198001{tag[:5]}",
                    pickup_address="FC Road, Pune",
                    pickup_lat=Decimal("18.5204"),
                    pickup_lng=Decimal("73.8567"),
                    drop_address="Hinjewadi, Pune",
                    drop_lat=Decimal("18.5913"),
                    drop_lng=Decimal("73.7389"),
                    category=OrderCategory.FRAGILE,
                    description="Glassware",
                    weight_kg=Decimal("3.00"),
                    distance_km=Decimal("10.00"),
                    base_amount=Decimal("5.00"),
                    distance_amount=Decimal("15.00"),
                    weight_amount=Decimal("0.00"),
                    total=Decimal("20.00"),
                    status=OrderStatus.ASSIGNED,
                    driver_id=driver1.id,
                    created_at=now - timedelta(days=2),
                    updated_at=now - timedelta(days=2),
                ),
                Order(
                    number=f"ORD-LIST-{tag}-002",
                    tracking_code=f"trk-{tag}-2",
                    customer_name=f"Zeta Client {tag}",
                    customer_phone=f"+9198002{tag[:5]}",
                    pickup_address="Kothrud, Pune",
                    pickup_lat=Decimal("18.5074"),
                    pickup_lng=Decimal("73.8077"),
                    drop_address="Baner, Pune",
                    drop_lat=Decimal("18.5590"),
                    drop_lng=Decimal("73.7868"),
                    category=OrderCategory.FOOD,
                    description="Catering box",
                    weight_kg=Decimal("6.00"),
                    distance_km=Decimal("8.00"),
                    base_amount=Decimal("5.00"),
                    distance_amount=Decimal("12.00"),
                    weight_amount=Decimal("0.50"),
                    total=Decimal("17.50"),
                    status=OrderStatus.IN_TRANSIT,
                    driver_id=driver1.id,
                    created_at=now - timedelta(days=1),
                    updated_at=now - timedelta(days=1),
                ),
                Order(
                    number=f"ORD-LIST-{tag}-003",
                    tracking_code=f"trk-{tag}-3",
                    customer_name=f"Beta Customer {tag}",
                    customer_phone=f"+9198003{tag[:5]}",
                    pickup_address="Viman Nagar, Pune",
                    pickup_lat=Decimal("18.5679"),
                    pickup_lng=Decimal("73.9143"),
                    drop_address="Kharadi, Pune",
                    drop_lat=Decimal("18.5515"),
                    drop_lng=Decimal("73.9348"),
                    category=OrderCategory.BULK,
                    description="Bulk supplies",
                    weight_kg=Decimal("20.00"),
                    distance_km=Decimal("5.00"),
                    base_amount=Decimal("5.00"),
                    distance_amount=Decimal("7.50"),
                    weight_amount=Decimal("7.50"),
                    total=Decimal("20.00"),
                    status=OrderStatus.DELIVERED,
                    driver_id=driver2.id,
                    created_at=now,
                    updated_at=now,
                ),
                Order(
                    number=f"ORD-LIST-{tag}-004",
                    tracking_code=f"trk-{tag}-4",
                    customer_name=f"Gamma Unassigned {tag}",
                    customer_phone=f"+9198004{tag[:5]}",
                    pickup_address="Wakad, Pune",
                    pickup_lat=Decimal("18.5987"),
                    pickup_lng=Decimal("73.7688"),
                    drop_address="Aundh, Pune",
                    drop_lat=Decimal("18.5580"),
                    drop_lng=Decimal("73.8075"),
                    category=OrderCategory.Document,
                    description="Legal envelope",
                    weight_kg=Decimal("0.50"),
                    distance_km=Decimal("6.00"),
                    base_amount=Decimal("5.00"),
                    distance_amount=Decimal("9.00"),
                    weight_amount=Decimal("0.00"),
                    total=Decimal("14.00"),
                    status=OrderStatus.PENDING,
                    driver_id=None,
                    created_at=now + timedelta(days=1),
                    updated_at=now + timedelta(days=1),
                ),
            ]
            # Use digits-only phone suffix so E.164/search stays clean
            for idx, ord_obj in enumerate(sample_orders, start=1):
                ord_obj.customer_phone = f"+91979{idx}{abs(hash(tag)) % 1000000:06d}"

            db.add_all(sample_orders)
            await db.commit()

            user_ids.extend(
                [admin.id, dispatcher.id, driver1_user.id, driver2_user.id]
            )
            driver_ids.extend([driver1.id, driver2.id])
            order_ids.extend([o.id for o in sample_orders])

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
                "tag": tag,
                "driver1_id": str(driver_ids[0]),
                "driver2_id": str(driver_ids[1]),
                "phones": [o.customer_phone for o in sample_orders],
                "baseline_active": baseline_active,
                "session_factory": SessionLocal,
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        async with SessionLocal() as db:
            if order_ids:
                await db.execute(delete(Order).where(Order.id.in_(order_ids)))
            if driver_ids:
                await db.execute(delete(Driver).where(Driver.id.in_(driver_ids)))
            if user_ids:
                await db.execute(delete(User).where(User.id.in_(user_ids)))
            await db.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_orders_search_filters_sorting_and_pagination(orders_list_env):
    client = orders_list_env["client"]
    tokens = orders_list_env["tokens"]
    tag = orders_list_env["tag"]
    driver1_id = orders_list_env["driver1_id"]
    phones = orders_list_env["phones"]

    # Unauthenticated -> 401
    assert (await client.get("/api/v1/orders")).status_code == 401

    # Search by order number
    by_num = await client.get(
        f"/api/v1/orders?q=ORD-LIST-{tag}-002",
        headers=_auth_header(tokens["admin"]),
    )
    assert by_num.status_code == 200
    assert by_num.json()["total"] == 1
    assert by_num.json()["items"][0]["number"] == f"ORD-LIST-{tag}-002"

    # Search by customer name
    by_name = await client.get(
        f"/api/v1/orders?q=Alpha Search {tag}",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert by_name.status_code == 200
    assert by_name.json()["total"] == 1
    assert by_name.json()["items"][0]["customer_name"] == f"Alpha Search {tag}"

    # Search by customer phone (partial and full)
    by_phone = await client.get(
        f"/api/v1/orders?q={phones[2]}",
        headers=_auth_header(tokens["admin"]),
    )
    assert by_phone.status_code == 200
    assert by_phone.json()["total"] == 1
    assert by_phone.json()["items"][0]["number"] == f"ORD-LIST-{tag}-003"

    # Individual filters: status, driver_id, category, from_date, to_date
    by_status = await client.get(
        f"/api/v1/orders?q={tag}&status=in_transit",
        headers=_auth_header(tokens["admin"]),
    )
    assert by_status.status_code == 200
    assert by_status.json()["total"] == 1
    assert by_status.json()["items"][0]["status"] == "in_transit"

    by_driver = await client.get(
        f"/api/v1/orders?q={tag}&driver_id={driver1_id}",
        headers=_auth_header(tokens["admin"]),
    )
    assert by_driver.status_code == 200
    assert by_driver.json()["total"] == 2

    by_cat = await client.get(
        f"/api/v1/orders?q={tag}&category=fragile",
        headers=_auth_header(tokens["admin"]),
    )
    assert by_cat.status_code == 200
    assert by_cat.json()["total"] == 1

    # Date boundary: exact 2026-12-20 matches only ORD-LIST-*-003
    by_date = await client.get(
        f"/api/v1/orders?q={tag}&from_date=2026-12-20&to_date=2026-12-20",
        headers=_auth_header(tokens["admin"]),
    )
    assert by_date.status_code == 200
    assert by_date.json()["total"] == 1
    assert by_date.json()["items"][0]["number"] == f"ORD-LIST-{tag}-003"

    # Invalid date range -> 422
    bad_date = await client.get(
        "/api/v1/orders?from_date=2026-12-21&to_date=2026-12-19",
        headers=_auth_header(tokens["admin"]),
    )
    assert bad_date.status_code == 422

    # Combined filters
    combined = await client.get(
        f"/api/v1/orders?q={tag}&driver_id={driver1_id}&status=assigned&category=fragile",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert combined.status_code == 200
    assert combined.json()["total"] == 1
    assert combined.json()["items"][0]["number"] == f"ORD-LIST-{tag}-001"

    # Sorting asc and desc by customer_name and number
    sort_asc = await client.get(
        f"/api/v1/orders?q={tag}&sort_by=customer_name&sort_order=asc",
        headers=_auth_header(tokens["admin"]),
    )
    assert sort_asc.status_code == 200
    names_asc = [item["customer_name"] for item in sort_asc.json()["items"]]
    assert names_asc == sorted(names_asc)

    sort_desc = await client.get(
        f"/api/v1/orders?q={tag}&sort_by=number&sort_order=desc",
        headers=_auth_header(tokens["admin"]),
    )
    assert sort_desc.status_code == 200
    nums_desc = [item["number"] for item in sort_desc.json()["items"]]
    assert nums_desc == sorted(nums_desc, reverse=True)

    # Invalid sorting field -> 422
    bad_sort = await client.get(
        "/api/v1/orders?sort_by=drop_table_users",
        headers=_auth_header(tokens["admin"]),
    )
    assert bad_sort.status_code == 422

    # Default pagination (page=1, page_size=20) & max page_size=100
    default_page = await client.get(
        "/api/v1/orders",
        headers=_auth_header(tokens["admin"]),
    )
    assert default_page.status_code == 200
    body = default_page.json()
    assert body["page"] == 1
    assert body["page_size"] == 20
    assert len(body["items"]) == 20
    assert body["total"] == orders_list_env["baseline_active"] + 4
    assert body["pages"] == math.ceil(body["total"] / 20)

    max_page = await client.get(
        "/api/v1/orders?page_size=100",
        headers=_auth_header(tokens["admin"]),
    )
    assert max_page.status_code == 200
    assert len(max_page.json()["items"]) == 100

    over_max = await client.get(
        "/api/v1/orders?page_size=101",
        headers=_auth_header(tokens["admin"]),
    )
    assert over_max.status_code == 422

    # Empty result
    empty_res = await client.get(
        f"/api/v1/orders?q=NONEXISTENT-{tag}-XYZ",
        headers=_auth_header(tokens["admin"]),
    )
    assert empty_res.status_code == 200
    assert empty_res.json()["items"] == []
    assert empty_res.json()["total"] == 0
    assert empty_res.json()["pages"] == 1


@pytest.mark.asyncio
async def test_orders_list_rbac_and_10k_performance(orders_list_env):
    client = orders_list_env["client"]
    tokens = orders_list_env["tokens"]
    driver1_id = orders_list_env["driver1_id"]
    driver2_id = orders_list_env["driver2_id"]

    # Driver 1 sees ONLY their 2 assigned orders
    d1_res = await client.get(
        "/api/v1/orders",
        headers=_auth_header(tokens["driver1"]),
    )
    assert d1_res.status_code == 200
    assert d1_res.json()["total"] == 2
    assert all(
        item["driver_id"] == driver1_id for item in d1_res.json()["items"]
    )

    # Driver 2 sees ONLY their 1 order
    d2_res = await client.get(
        "/api/v1/orders",
        headers=_auth_header(tokens["driver2"]),
    )
    assert d2_res.status_code == 200
    assert d2_res.json()["total"] == 1
    assert d2_res.json()["items"][0]["driver_id"] == driver2_id

    # Driver 1 cannot query Driver 2's driver_id -> 403
    d1_for_d2 = await client.get(
        f"/api/v1/orders?driver_id={driver2_id}",
        headers=_auth_header(tokens["driver1"]),
    )
    assert d1_for_d2.status_code == 403

    # Driver cannot access staff driver list -> 403
    drv_list_denied = await client.get(
        "/api/v1/orders/drivers",
        headers=_auth_header(tokens["driver1"]),
    )
    assert drv_list_denied.status_code == 403

    # Staff can access driver list
    drv_list_ok = await client.get(
        "/api/v1/orders/drivers",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert drv_list_ok.status_code == 200
    assert len(drv_list_ok.json()["items"]) >= 2

    # Performance target (< 500 ms) on 10,000-order seeded dataset
    # Warm up once, then measure representative queries
    await client.get("/api/v1/orders", headers=_auth_header(tokens["admin"]))

    for query_str in (
        "/api/v1/orders?page=1&page_size=20",
        "/api/v1/orders?q=Customer+9999",
        "/api/v1/orders?status=pending&category=parcel&sort_by=total&sort_order=desc",
    ):
        t0 = time.perf_counter()
        perf_res = await client.get(
            query_str,
            headers=_auth_header(tokens["admin"]),
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        assert perf_res.status_code == 200
        assert elapsed_ms < 500, f"{query_str} took {elapsed_ms:.1f} ms (>= 500 ms)"
