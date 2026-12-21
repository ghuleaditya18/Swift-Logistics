import asyncio
from decimal import Decimal
import re
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.orders import get_distance_service, get_geocoding_service
from app.core.config import settings as app_config
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import AuditLog, Order, OrderEvent, Settings, User
from app.models.enums import UserRole
from app.providers import (
    AddressSuggestion,
    DistanceService,
    FakeDistanceProvider,
    FakeGeocodingProvider,
    GeocodingService,
)
from app.services.settings_service import AUDITED_SETTINGS_FIELDS


TEST_PASSWORD = "StrongOrderTestPassword123!"


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def orders_test_env():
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
    # Isolate integration tests from live Geoapify network calls by default.
    app.dependency_overrides[get_distance_service] = lambda: DistanceService(
        primary_provider=None
    )
    app.dependency_overrides[get_geocoding_service] = lambda: GeocodingService(
        provider=None
    )

    admin_id = None
    dispatcher_id = None
    driver_id = None
    created_order_ids: list[uuid.UUID] = []
    original_settings_snapshot = None
    settings_existed = False

    admin_email = f"ord-admin-{uuid.uuid4().hex[:8]}@swiftlogistics.com"
    dispatcher_email = f"ord-disp-{uuid.uuid4().hex[:8]}@swiftlogistics.com"
    driver_email = f"ord-drv-{uuid.uuid4().hex[:8]}@swiftlogistics.com"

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
                email=admin_email,
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                email=dispatcher_email,
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            driver = User(
                email=driver_email,
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            db.add_all([admin, dispatcher, driver])
            await db.commit()

            admin_id = admin.id
            dispatcher_id = dispatcher.id
            driver_id = driver.id

        tokens = {
            "admin": create_access_token(admin_id, UserRole.ADMIN),
            "dispatcher": create_access_token(
                dispatcher_id, UserRole.DISPATCHER
            ),
            "driver": create_access_token(driver_id, UserRole.DRIVER),
        }

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            yield {
                "client": client,
                "tokens": tokens,
                "session_factory": SessionLocal,
                "admin_id": admin_id,
                "dispatcher_id": dispatcher_id,
                "created_order_ids": created_order_ids,
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_distance_service, None)
        app.dependency_overrides.pop(get_geocoding_service, None)

        async with SessionLocal() as db:
            user_ids = [
                uid
                for uid in (admin_id, dispatcher_id, driver_id)
                if uid is not None
            ]
            if created_order_ids:
                await db.execute(
                    delete(OrderEvent).where(
                        OrderEvent.order_id.in_(created_order_ids)
                    )
                )
                await db.execute(
                    delete(AuditLog).where(
                        AuditLog.entity_id.in_(created_order_ids)
                    )
                )
                await db.execute(
                    delete(Order).where(Order.id.in_(created_order_ids))
                )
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


def _valid_order_payload(phone: str = "9876543210") -> dict:
    return {
        "customer_name": "Rohan Sharma",
        "customer_phone": phone,
        "customer_email": "rohan.sharma@swiftlogistics.com",
        "pickup_address": "FC Road, Shivajinagar, Pune",
        "pickup_lat": "18.5204000",
        "pickup_lng": "73.8567000",
        "drop_address": "Phase 2, Hinjewadi, Pune",
        "drop_lat": "18.5913000",
        "drop_lng": "73.7389000",
        "category": "parcel",
        "description": "Electronics accessory box",
        "weight_kg": "8.00",
        "instructions": "Call upon arrival at gate.",
    }


@pytest.mark.asyncio
async def test_create_order_permissions_and_acceptance_pricing(orders_test_env):
    client = orders_test_env["client"]
    tokens = orders_test_env["tokens"]
    SessionLocal = orders_test_env["session_factory"]
    created_order_ids = orders_test_env["created_order_ids"]

    # Unauthenticated -> 401; Driver -> 403.
    unauth = await client.post("/api/v1/orders", json=_valid_order_payload())
    assert unauth.status_code == 401

    driver_quote = await client.post(
        "/api/v1/orders/quote",
        headers=_auth_header(tokens["driver"]),
        json={
            "pickup_lat": "18.5204",
            "pickup_lng": "73.8567",
            "drop_lat": "18.5913",
            "drop_lng": "73.7389",
            "weight_kg": "8.00",
        },
    )
    assert driver_quote.status_code == 403

    driver_create = await client.post(
        "/api/v1/orders",
        headers=_auth_header(tokens["driver"]),
        json=_valid_order_payload(),
    )
    assert driver_create.status_code == 403

    # Inject deterministic 12.4 km distance provider for SRS acceptance test.
    app.dependency_overrides[get_distance_service] = lambda: DistanceService(
        primary_provider=FakeDistanceProvider(distance_km=Decimal("12.40"))
    )

    quote_res = await client.post(
        "/api/v1/orders/quote",
        headers=_auth_header(tokens["dispatcher"]),
        json={
            "pickup_lat": "18.5204",
            "pickup_lng": "73.8567",
            "drop_lat": "18.5913",
            "drop_lng": "73.7389",
            "weight_kg": "8.00",
        },
    )
    assert quote_res.status_code == 200
    quote_body = quote_res.json()
    assert quote_body["distance_km"] == "12.40"
    assert quote_body["base_amount"] == "5.00"
    assert quote_body["distance_amount"] == "18.60"
    assert quote_body["weight_amount"] == "1.50"
    assert quote_body["subtotal"] == "25.10"
    assert quote_body["tax"] == "4.52"
    assert quote_body["final_total"] == "29.62"

    # Dispatcher creates order; phone normalizes to +919876543210.
    create_res = await client.post(
        "/api/v1/orders",
        headers=_auth_header(tokens["dispatcher"]),
        json=_valid_order_payload("09876543210"),
    )
    assert create_res.status_code == 201
    order_data = create_res.json()
    order_id = uuid.UUID(order_data["id"])
    created_order_ids.append(order_id)

    assert re.match(r"^ORD-\d{8}-\d{4,}$", order_data["number"])
    assert len(order_data["tracking_code"]) >= 20
    assert order_data["customer_phone"] == "+919876543210"
    assert order_data["status"] == "pending"
    assert order_data["distance_km"] == "12.40"
    assert order_data["base_amount"] == "5.00"
    assert order_data["distance_amount"] == "18.60"
    assert order_data["weight_amount"] == "1.50"
    assert order_data["total"] == "25.10"
    assert order_data["tax"] == "4.52"
    assert order_data["final_total"] == "29.62"

    # Verify initial pending OrderEvent + AuditLog written transactionally.
    async with SessionLocal() as db:
        event = await db.scalar(
            select(OrderEvent).where(OrderEvent.order_id == order_id)
        )
        assert event is not None
        assert event.old_status is None
        assert event.new_status.value == "pending"

        audit = await db.scalar(
            select(AuditLog).where(AuditLog.entity_id == order_id)
        )
        assert audit is not None
        assert audit.module == "Orders"
        assert audit.action == "CREATE"


@pytest.mark.asyncio
async def test_create_order_haversine_fallback_and_validation_errors(
    orders_test_env,
):
    client = orders_test_env["client"]
    tokens = orders_test_env["tokens"]
    created_order_ids = orders_test_env["created_order_ids"]

    # Without external maps provider, DistanceService uses Haversine x 1.3.
    quote_res = await client.post(
        "/api/v1/orders/quote",
        headers=_auth_header(tokens["admin"]),
        json={
            "pickup_lat": "18.5204",
            "pickup_lng": "73.8567",
            "drop_lat": "18.5913",
            "drop_lng": "73.7389",
            "weight_kg": "2.00",
        },
    )
    assert quote_res.status_code == 200
    assert quote_res.json()["distance_source"] == "haversine_fallback"
    assert quote_res.json()["fallback_used"] is True
    assert quote_res.json()["weight_amount"] == "0.00"

    invalid_cases = [
        {**_valid_order_payload(), "customer_name": "A"},
        {**_valid_order_payload(), "customer_phone": "abc"},
        {**_valid_order_payload(), "customer_email": "bad-email"},
        {**_valid_order_payload(), "category": "electronics"},
        {**_valid_order_payload(), "weight_kg": "0.05"},
        {**_valid_order_payload(), "weight_kg": "1000.01"},
        {**_valid_order_payload(), "pickup_address": "AB"},
        {**_valid_order_payload(), "drop_address": ""},
        {**_valid_order_payload(), "pickup_lat": "0", "pickup_lng": "0"},
        {**_valid_order_payload(), "drop_lat": "0.0", "drop_lng": "0.0"},
        {**_valid_order_payload(), "pickup_lat": "95.0", "pickup_lng": "73.8"},
    ]

    for bad_payload in invalid_cases:
        bad_res = await client.post(
            "/api/v1/orders",
            headers=_auth_header(tokens["admin"]),
            json=bad_payload,
        )
        assert bad_res.status_code == 422
        assert bad_res.json()["error"]["code"] == "validation_error"

    # Valid Admin creation via Haversine fallback (including .test lookup) succeeds.
    ok_res = await client.post(
        "/api/v1/orders",
        headers=_auth_header(tokens["admin"]),
        json={
            **_valid_order_payload("+919811122233"),
            "customer_email": "customer1@example.test",
        },
    )
    assert ok_res.status_code == 201
    created_order_ids.append(uuid.UUID(ok_res.json()["id"]))


@pytest.mark.asyncio
async def test_customer_lookup_geocoding_and_concurrent_order_numbers(
    orders_test_env,
):
    client = orders_test_env["client"]
    tokens = orders_test_env["tokens"]
    created_order_ids = orders_test_env["created_order_ids"]

    unique_phone = f"+9199{uuid.uuid4().int % 100000000:08d}"

    # Unknown phone returns found=False without inventing customer data.
    not_found = await client.get(
        f"/api/v1/orders/customers/lookup?phone={unique_phone}",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert not_found.status_code == 200
    assert not_found.json()["found"] is False

    # Create order, then lookup by local 10-digit phone (E.164 normalization).
    local_ten = unique_phone.replace("+91", "")
    res = await client.post(
        "/api/v1/orders",
        headers=_auth_header(tokens["dispatcher"]),
        json=_valid_order_payload(unique_phone),
    )
    assert res.status_code == 201
    created_order_ids.append(uuid.UUID(res.json()["id"]))

    found = await client.get(
        f"/api/v1/orders/customers/lookup?phone={local_ten}",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert found.status_code == 200
    found_body = found.json()
    assert found_body["found"] is True
    assert found_body["customer_phone"] == unique_phone
    assert found_body["customer_name"] == "Rohan Sharma"
    assert found_body["pickup_address"] == "FC Road, Shivajinagar, Pune"

    # Driver cannot lookup customer or search locations -> 403.
    drv_lookup = await client.get(
        f"/api/v1/orders/customers/lookup?phone={local_ten}",
        headers=_auth_header(tokens["driver"]),
    )
    assert drv_lookup.status_code == 403

    # Staff location config returns region_codes derived from Settings.country_code.
    cfg_res = await client.get(
        "/api/v1/orders/locations/config",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert cfg_res.status_code == 200
    assert cfg_res.json()["country_code"].startswith("+")
    assert isinstance(cfg_res.json()["region_codes"], list)

    # Unconfigured geocoding returns configured=False cleanly.
    unconf_geo = await client.get(
        "/api/v1/orders/locations/search?q=Pune",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert unconf_geo.status_code == 200
    assert unconf_geo.json()["configured"] is False
    assert unconf_geo.json()["suggestions"] == []

    # Configured geocoding returns validated suggestions.
    app.dependency_overrides[get_geocoding_service] = lambda: GeocodingService(
        provider=FakeGeocodingProvider(
            suggestions=[
                AddressSuggestion(
                    address="Shivajinagar, Pune",
                    lat=Decimal("18.5308"),
                    lng=Decimal("73.8475"),
                )
            ]
        )
    )
    conf_geo = await client.get(
        "/api/v1/orders/locations/search?q=Pune",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert conf_geo.status_code == 200
    assert conf_geo.json()["configured"] is True
    assert len(conf_geo.json()["suggestions"]) == 1

    # Concurrent creations receive distinct order numbers and tracking codes.
    concurrent_tasks = [
        client.post(
            "/api/v1/orders",
            headers=_auth_header(tokens["admin"]),
            json=_valid_order_payload("+919822233344"),
        )
        for _ in range(3)
    ]
    responses = await asyncio.gather(*concurrent_tasks)
    numbers = set()
    tracking_codes = set()
    for resp in responses:
        assert resp.status_code == 201
        body = resp.json()
        created_order_ids.append(uuid.UUID(body["id"]))
        numbers.add(body["number"])
        tracking_codes.add(body["tracking_code"])

    assert len(numbers) == 3
    assert len(tracking_codes) == 3


@pytest.mark.asyncio
async def test_reverse_geocoding_and_routing_quote_endpoints(orders_test_env):
    client = orders_test_env["client"]
    tokens = orders_test_env["tokens"]

    # Unconfigured reverse geocoding returns found=False safely.
    unconf_rev = await client.get(
        "/api/v1/orders/locations/reverse?lat=18.5308&lon=73.8475",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert unconf_rev.status_code == 200
    assert unconf_rev.json()["found"] is False

    # Configured reverse geocoding returns resolved address & place_id.
    app.dependency_overrides[get_geocoding_service] = lambda: GeocodingService(
        provider=FakeGeocodingProvider(
            reverse_result=AddressSuggestion(
                address="JM Road, Pune, Maharashtra, India",
                lat=Decimal("18.5236"),
                lng=Decimal("73.8478"),
                place_id="geo-rev-jm",
            )
        )
    )
    conf_rev = await client.get(
        "/api/v1/orders/locations/reverse?lat=18.5236&lon=73.8478",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert conf_rev.status_code == 200
    body = conf_rev.json()
    assert body["found"] is True
    assert body["address"] == "JM Road, Pune, Maharashtra, India"
    assert body["place_id"] == "geo-rev-jm"

    # Rejects (0, 0) coordinates and denies Driver role.
    zero_rev = await client.get(
        "/api/v1/orders/locations/reverse?lat=0&lon=0",
        headers=_auth_header(tokens["dispatcher"]),
    )
    assert zero_rev.status_code == 422

    drv_rev = await client.get(
        "/api/v1/orders/locations/reverse?lat=18.5236&lon=73.8478",
        headers=_auth_header(tokens["driver"]),
    )
    assert drv_rev.status_code == 403

    # Quote returns duration_seconds & route_geometry when primary routing returns them.
    app.dependency_overrides[get_distance_service] = lambda: DistanceService(
        primary_provider=FakeDistanceProvider(
            distance_km=Decimal("10.00"),
            duration_seconds=1200,
            route_geometry=[[18.5204, 73.8567], [18.5913, 73.7389]],
            provider_name="geoapify",
        )
    )
    quote_res = await client.post(
        "/api/v1/orders/quote",
        headers=_auth_header(tokens["dispatcher"]),
        json={
            "pickup_lat": "18.5204",
            "pickup_lng": "73.8567",
            "drop_lat": "18.5913",
            "drop_lng": "73.7389",
            "weight_kg": "5.00",
        },
    )
    assert quote_res.status_code == 200
    q_body = quote_res.json()
    assert q_body["duration_seconds"] == 1200
    assert q_body["route_geometry"] == [[18.5204, 73.8567], [18.5913, 73.7389]]
