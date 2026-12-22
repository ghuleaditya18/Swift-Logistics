from decimal import Decimal
import json
import uuid

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings as app_config
from app.models import Order, Settings
from app.models.driver import Driver
from app.models.enums import DriverStatus, OrderCategory, OrderStatus, VehicleType
from app.providers import (
    DistanceProviderError,
    DistanceService,
    FakeDistanceProvider,
    GeoapifyDistanceProvider,
    GeoapifyGeocodingProvider,
    GeocodingProviderError,
    GeocodingService,
    HttpMapsDistanceProvider,
    VehicleSpecs,
    calculate_haversine_distance_km,
    select_routing_profile,
    validate_coordinates,
)
from app.services.orders_service import estimate_order_travel_eta
from app.services.pricing_service import (
    calculate_order_pricing,
    quote_order_pricing,
)


def _default_settings_stub() -> Settings:
    return Settings(
        singleton_key=1,
        currency_code="INR",
        time_zone="Asia/Kolkata",
        country_code="+91",
        base_amount=Decimal("5.00"),
        rate_per_km=Decimal("1.50"),
        free_weight_kg=Decimal("5.00"),
        rate_per_kg=Decimal("0.50"),
        tax_rate=Decimal("0.1800"),
        auto_dispatch_enabled=False,
        notifications_enabled=True,
        tracking_enabled=True,
    )


@pytest_asyncio.fixture
async def pg_pricing_env():
    engine = create_async_engine(
        app_config.database_url,
        poolclass=NullPool,
        pool_pre_ping=True,
    )
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

    original_snapshot = None
    settings_existed = False
    created_order_ids: list[uuid.UUID] = []

    fields = (
        "base_amount",
        "rate_per_km",
        "free_weight_kg",
        "rate_per_kg",
        "tax_rate",
    )

    try:
        async with SessionLocal() as db:
            existing = await db.scalar(
                select(Settings).where(Settings.singleton_key == 1)
            )
            if existing is not None:
                settings_existed = True
                original_snapshot = {
                    f: getattr(existing, f) for f in fields
                }
            else:
                db.add(_default_settings_stub())
                await db.commit()

        yield SessionLocal, created_order_ids
    finally:
        async with SessionLocal() as db:
            if created_order_ids:
                await db.execute(
                    delete(Order).where(Order.id.in_(created_order_ids))
                )

            if settings_existed and original_snapshot is not None:
                existing = await db.scalar(
                    select(Settings).where(Settings.singleton_key == 1)
                )
                if existing is not None:
                    for f, val in original_snapshot.items():
                        setattr(existing, f, val)
            elif not settings_existed:
                await db.execute(
                    delete(Settings).where(Settings.singleton_key == 1)
                )
            await db.commit()

        await engine.dispose()


def test_coordinate_validation_rejects_invalid_and_zero_zero():
    with pytest.raises(ValueError):
        validate_coordinates(Decimal("0"), Decimal("0"), label="pickup")

    with pytest.raises(ValueError):
        validate_coordinates(Decimal("90.001"), Decimal("73.85"), label="pickup")

    with pytest.raises(ValueError):
        validate_coordinates(Decimal("18.52"), Decimal("-180.1"), label="drop")

    with pytest.raises(ValueError):
        validate_coordinates(None, Decimal("73.85"), label="pickup")


def test_haversine_formula_and_1_3_multiplier():
    p_lat, p_lng = Decimal("18.5204"), Decimal("73.8567")
    d_lat, d_lng = Decimal("19.0760"), Decimal("72.8777")

    straight = calculate_haversine_distance_km(
        p_lat,
        p_lng,
        d_lat,
        d_lng,
        multiplier=Decimal("1.0"),
    )
    adjusted = calculate_haversine_distance_km(p_lat, p_lng, d_lat, d_lng)

    assert straight > Decimal("110.00")
    assert adjusted == (straight * Decimal("1.3")).quantize(Decimal("0.01"))


@pytest.mark.asyncio
async def test_configured_distance_provider_and_http_extraction(monkeypatch):
    service = DistanceService(
        primary_provider=FakeDistanceProvider(distance_km=Decimal("12.40"))
    )
    res = await service.calculate_distance(
        Decimal("18.5204"),
        Decimal("73.8567"),
        Decimal("18.6298"),
        Decimal("73.7997"),
    )
    assert res.distance_km == Decimal("12.40")
    assert res.source == "maps_provider"
    assert res.fallback_used is False

    # Verify HttpMapsDistanceProvider parses real JSON response structure.
    def fake_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=json.dumps({"routes": [{"summary": {"distance": 12400}}]}),
        )

    transport = httpx.MockTransport(fake_handler)
    real_async_client = httpx.AsyncClient

    def patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", patched_client)

    http_provider = HttpMapsDistanceProvider(
        base_url="https://maps.example.test/route",
        api_key="test-key-only",
    )
    http_res = await http_provider.get_distance_km(
        Decimal("18.5204"),
        Decimal("73.8567"),
        Decimal("18.6298"),
        Decimal("73.7997"),
    )
    assert http_res.distance_km == Decimal("12.40")
    assert http_res.source == "maps_provider"


@pytest.mark.asyncio
async def test_distance_service_falls_back_on_timeout_and_failure(monkeypatch):
    failing_service = DistanceService(
        primary_provider=FakeDistanceProvider(
            error=DistanceProviderError("Provider timed out")
        )
    )
    fallback_res = await failing_service.calculate_distance(
        Decimal("18.5204"),
        Decimal("73.8567"),
        Decimal("18.6298"),
        Decimal("73.7997"),
    )
    expected_fallback = calculate_haversine_distance_km(
        Decimal("18.5204"),
        Decimal("73.8567"),
        Decimal("18.6298"),
        Decimal("73.7997"),
    )
    assert fallback_res.distance_km == expected_fallback
    assert fallback_res.source == "haversine_fallback"
    assert fallback_res.fallback_used is True

    # Simulate HTTP timeout on HttpMapsDistanceProvider inside DistanceService.
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    transport = httpx.MockTransport(timeout_handler)
    real_async_client = httpx.AsyncClient

    def patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", patched_client)

    resilient = DistanceService(
        primary_provider=HttpMapsDistanceProvider(
            base_url="https://maps.example.test/route",
            api_key="test-key-only",
        )
    )
    timeout_fallback = await resilient.calculate_distance(
        Decimal("18.5204"),
        Decimal("73.8567"),
        Decimal("18.6298"),
        Decimal("73.7997"),
    )
    assert timeout_fallback.distance_km == expected_fallback
    assert timeout_fallback.fallback_used is True


def test_srs_mandatory_acceptance_pricing_calculation():
    breakdown = calculate_order_pricing(
        distance_km=Decimal("12.4"),
        weight_kg=Decimal("8"),
        settings_row=_default_settings_stub(),
    )
    assert breakdown.base_amount == Decimal("5.00")
    assert breakdown.distance_amount == Decimal("18.60")
    assert breakdown.weight_amount == Decimal("1.50")
    assert breakdown.subtotal == Decimal("25.10")
    assert breakdown.tax == Decimal("4.52")
    assert breakdown.final_total == Decimal("29.62")


def test_pricing_free_weight_half_up_rounding_and_validation():
    cfg = _default_settings_stub()

    # Weight under free weight (<= 5 kg) incurs zero extra weight charge.
    within_free = calculate_order_pricing(
        distance_km=Decimal("0"),
        weight_kg=Decimal("5.00"),
        settings_row=cfg,
    )
    assert within_free.weight_amount == Decimal("0.00")
    assert within_free.subtotal == Decimal("5.00")
    assert within_free.tax == Decimal("0.90")

    # Verify exact ROUND_HALF_UP behavior (.005 rounds UP to .01, not banker's even).
    cfg.base_amount = Decimal("10.05")
    cfg.rate_per_km = Decimal("1.00")
    cfg.tax_rate = Decimal("0.1000")
    half_up = calculate_order_pricing(
        distance_km=Decimal("0.00"),
        weight_kg=Decimal("1.00"),
        settings_row=cfg,
    )
    # 10.05 * 0.10 = 1.005 -> 1.01
    assert half_up.tax == Decimal("1.01")
    assert half_up.final_total == Decimal("11.06")

    with pytest.raises(ValueError):
        calculate_order_pricing(
            distance_km=Decimal("-1"),
            weight_kg=Decimal("2"),
            settings_row=cfg,
        )

    with pytest.raises(ValueError):
        calculate_order_pricing(
            distance_km=Decimal("5"),
            weight_kg=Decimal("0"),
            settings_row=cfg,
        )


@pytest.mark.asyncio
async def test_pricing_uses_postgres_settings_and_preserves_existing_orders(
    pg_pricing_env,
):
    SessionLocal, created_order_ids = pg_pricing_env

    async with SessionLocal() as db:
        row = await db.scalar(select(Settings).where(Settings.singleton_key == 1))
        assert row is not None
        row.base_amount = Decimal("5.00")
        row.rate_per_km = Decimal("1.50")
        row.free_weight_kg = Decimal("5.00")
        row.rate_per_kg = Decimal("0.50")
        row.tax_rate = Decimal("0.1800")
        await db.commit()

        quote_before = await quote_order_pricing(
            db,
            distance_km=Decimal("12.40"),
            weight_kg=Decimal("8.00"),
        )
        assert quote_before.subtotal == Decimal("25.10")
        assert quote_before.final_total == Decimal("29.62")

        saved_order = Order(
            number=f"ORD-TEST-{uuid.uuid4().hex[:8].upper()}",
            tracking_code=uuid.uuid4().hex,
            customer_name="Pricing Snapshot Test",
            customer_phone="+919876500001",
            customer_email="pricing-test@swiftlogistics.com",
            pickup_address="Shivajinagar, Pune",
            pickup_lat=Decimal("18.5308"),
            pickup_lng=Decimal("73.8475"),
            drop_address="Hinjewadi, Pune",
            drop_lat=Decimal("18.5913"),
            drop_lng=Decimal("73.7389"),
            category=OrderCategory.PARCEL,
            description="Sealed box",
            weight_kg=Decimal("8.00"),
            distance_km=quote_before.distance_km,
            base_amount=quote_before.base_amount,
            distance_amount=quote_before.distance_amount,
            weight_amount=quote_before.weight_amount,
            total=quote_before.subtotal,
            status=OrderStatus.PENDING,
        )
        db.add(saved_order)
        await db.commit()
        created_order_ids.append(saved_order.id)

        # Update Settings in PostgreSQL.
        row.base_amount = Decimal("20.00")
        row.rate_per_km = Decimal("3.00")
        row.rate_per_kg = Decimal("2.00")
        row.tax_rate = Decimal("0.1000")
        await db.commit()

        quote_after = await quote_order_pricing(
            db,
            distance_km=Decimal("12.40"),
            weight_kg=Decimal("8.00"),
        )
        assert quote_after.base_amount == Decimal("20.00")
        assert quote_after.distance_amount == Decimal("37.20")
        assert quote_after.weight_amount == Decimal("6.00")
        assert quote_after.subtotal == Decimal("63.20")
        assert quote_after.tax == Decimal("6.32")
        assert quote_after.final_total == Decimal("69.52")

        # Previously saved order retains its frozen prices.
        persisted = await db.scalar(
            select(Order).where(Order.id == saved_order.id)
        )
        assert persisted is not None
        assert persisted.base_amount == Decimal("5.00")
        assert persisted.distance_amount == Decimal("18.60")
        assert persisted.weight_amount == Decimal("1.50")
        assert persisted.total == Decimal("25.10")


@pytest.mark.asyncio
async def test_geoapify_distance_provider_routing_fallback_and_secret_safety(
    monkeypatch,
):
    captured_requests = []

    class FakeResponse:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def raise_for_status(self):
            if self.status_code >= 400:
                req = httpx.Request(
                    "GET",
                    "https://api.geoapify.com/v1/routing?apiKey=secret-routing-key",
                )
                raise httpx.HTTPStatusError(
                    "Unauthorized",
                    request=req,
                    response=httpx.Response(self.status_code, request=req),
                )

        def json(self):
            return self._payload

    async def fake_get(self, url, **kwargs):
        captured_requests.append((str(url), kwargs.get("params")))
        return FakeResponse(
            200,
            {
                "results": [
                    {
                        "distance": 14250,
                        "time": 1320,
                        "geometry": [
                            [
                                {"lon": 73.8567, "lat": 18.5204},
                                {"lon": 73.8001, "lat": 18.5512},
                                {"lon": 73.7389, "lat": 18.5913},
                            ]
                        ],
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    provider = GeoapifyDistanceProvider(
        api_key="secret-routing-key",
        routing_mode="drive",
    )
    svc = DistanceService(primary_provider=provider)
    res = await svc.calculate_distance(
        Decimal("18.5204"),
        Decimal("73.8567"),
        Decimal("18.5913"),
        Decimal("73.7389"),
    )

    assert len(captured_requests) == 1
    req_url, req_params = captured_requests[0]
    assert req_url.endswith("/v1/routing")
    assert req_params["waypoints"] == "18.5204,73.8567|18.5913,73.7389"
    assert req_params["mode"] == "drive"
    assert req_params["traffic"] == "approximated"
    assert req_params["format"] == "json"
    assert res.distance_km == Decimal("14.25")
    assert res.duration_seconds == 1320
    assert res.routing_mode == "drive"
    assert res.traffic_model == "approximated"
    assert res.source == "geoapify_routing"
    assert res.provider_name == "geoapify"
    assert res.fallback_used is False
    assert res.route_geometry == [
        [18.5204, 73.8567],
        [18.5512, 73.8001],
        [18.5913, 73.7389],
    ]

    # Error path must not leak secret key; DistanceService falls back to Haversine.
    async def failing_get(self, url, **kwargs):
        return FakeResponse(401, {})

    monkeypatch.setattr(httpx.AsyncClient, "get", failing_get)
    with pytest.raises(DistanceProviderError) as exc_info:
        await provider.get_distance_km(
            Decimal("18.5204"),
            Decimal("73.8567"),
            Decimal("18.5913"),
            Decimal("73.7389"),
        )
    assert "secret-routing-key" not in str(exc_info.value)

    fallback = await svc.calculate_distance(
        Decimal("18.5204"),
        Decimal("73.8567"),
        Decimal("18.5913"),
        Decimal("73.7389"),
    )
    assert fallback.fallback_used is True
    assert fallback.source == "haversine_fallback"


@pytest.mark.asyncio
async def test_geoapify_geocoding_autocomplete_reverse_and_cache(monkeypatch):
    calls = []

    class FakeResponse:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def raise_for_status(self):
            if self.status_code >= 400:
                req = httpx.Request(
                    "GET",
                    "https://api.geoapify.com/v1/geocode/reverse?apiKey=secret-geo-key",
                )
                raise httpx.HTTPStatusError(
                    "Server Error",
                    request=req,
                    response=httpx.Response(self.status_code, request=req),
                )

        def json(self):
            return self._payload

    async def fake_get(self, url, **kwargs):
        calls.append((str(url), kwargs.get("params")))
        if "reverse" in str(url):
            return FakeResponse(
                200,
                {
                    "results": [
                        {
                            "formatted": "FC Road, Shivajinagar, Pune 411004, India",
                            "lat": 18.5204,
                            "lon": 73.8415,
                            "place_id": "geo-rev-1",
                        }
                    ]
                },
            )
        return FakeResponse(
            200,
            {
                "results": [
                    {
                        "formatted": "Shivajinagar, Pune, Maharashtra, India",
                        "address_line1": "Shivajinagar",
                        "address_line2": "Pune, Maharashtra, India",
                        "lat": 18.5308,
                        "lon": 73.8475,
                        "place_id": "geo-ac-1",
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    provider = GeoapifyGeocodingProvider(api_key="secret-geo-key")
    svc = GeocodingService(provider=provider)

    ac1 = await svc.search_addresses(
        "Shivajinagar",
        limit=5,
        country_codes=["in"],
        mode="autocomplete",
    )
    ac2 = await svc.search_addresses(
        "Shivajinagar",
        limit=5,
        country_codes=["in"],
        mode="autocomplete",
    )

    assert ac2.suggestions == ac1.suggestions
    assert ac1.configured is True
    assert ac1.provider == "geoapify"
    assert len(ac1.suggestions) == 1
    assert ac1.suggestions[0].place_id == "geo-ac-1"
    assert ac1.suggestions[0].primary_text == "Shivajinagar"
    assert len(calls) == 1  # Second identical query served from TTL cache
    assert calls[0][1]["filter"] == "countrycode:in"

    sr1 = await svc.search_addresses(
        "Shivajinagar",
        limit=5,
        country_codes=["in"],
        mode="search",
    )
    assert len(sr1.suggestions) == 1
    assert "geocode/search" in calls[1][0]

    rev1 = await svc.reverse_geocode(Decimal("18.5204"), Decimal("73.8415"))
    rev2 = await svc.reverse_geocode(Decimal("18.5204"), Decimal("73.8415"))
    assert rev1.found is True
    assert rev1.address == "FC Road, Shivajinagar, Pune 411004, India"
    assert rev2.address == rev1.address
    assert len(calls) == 3  # Reverse query also cached cleanly

    # HTTP failure scrubs API key and returns clean message
    async def broken_get(self, url, **kwargs):
        return FakeResponse(500, {})

    monkeypatch.setattr(httpx.AsyncClient, "get", broken_get)
    with pytest.raises(GeocodingProviderError) as exc_info:
        await provider.reverse(Decimal("19.0760"), Decimal("72.8777"))
    assert "secret-geo-key" not in str(exc_info.value)

    failed_rev = await svc.reverse_geocode(
        Decimal("19.0760"), Decimal("72.8777")
    )
    assert failed_rev.found is False
    assert failed_rev.address is None
    assert "manually" in (failed_rev.message or "").lower()


@pytest.mark.asyncio
async def test_vehicle_routing_profile_traffic_model_and_frozen_pricing(monkeypatch):
    # Pre-assignment defaults to drive + approximated traffic
    unassigned_profile = select_routing_profile(None)
    assert unassigned_profile.mode == "drive"
    assert unassigned_profile.label == "Estimated car travel time"
    assert unassigned_profile.traffic_supported is True

    # Motorcycle, Car, Bicycle mappings
    assert select_routing_profile(VehicleType.MOTORCYCLE).mode == "motorcycle"
    assert select_routing_profile(VehicleType.CAR).mode == "drive"
    bike_profile = select_routing_profile(VehicleType.BICYCLE)
    assert bike_profile.mode == "bicycle"
    assert bike_profile.traffic_supported is False

    # Van/Truck do not invent dimensions when specs are unknown
    van_no_specs = select_routing_profile(VehicleType.VAN)
    assert van_no_specs.mode == "drive"
    assert van_no_specs.specs_verified is False

    van_with_specs = select_routing_profile(
        VehicleType.VAN,
        vehicle_specs=VehicleSpecs(weight_kg=Decimal("2800"), height_m=Decimal("2.4")),
    )
    assert van_with_specs.mode == "light_truck"
    assert van_with_specs.specs_verified is True

    truck_no_specs = select_routing_profile(VehicleType.TRUCK)
    assert truck_no_specs.mode == "drive"
    assert truck_no_specs.specs_verified is False

    truck_heavy = select_routing_profile(
        VehicleType.TRUCK,
        vehicle_specs=VehicleSpecs(weight_kg=Decimal("12000"), height_m=Decimal("3.8")),
    )
    assert truck_heavy.mode == "heavy_truck"
    assert truck_heavy.specs_verified is True

    # Non-motorized mode omits traffic param;
    # free_flow is passed for motorized when configured
    captured = []

    class FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"results": [{"distance": 8500, "time": 900}]}

    async def fake_get(self, url, **kwargs):
        captured.append(kwargs.get("params"))
        return FakeResp()

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    provider = GeoapifyDistanceProvider(
        api_key="test-key",
        routing_mode="drive",
        traffic_model="free_flow",
    )
    res_moto = await provider.get_distance_km(
        Decimal("18.5204"),
        Decimal("73.8567"),
        Decimal("18.5913"),
        Decimal("73.7389"),
        routing_mode="motorcycle",
    )
    assert captured[-1]["mode"] == "motorcycle"
    assert captured[-1]["traffic"] == "free_flow"
    assert res_moto.traffic_model == "free_flow"

    res_bike = await provider.get_distance_km(
        Decimal("18.5204"),
        Decimal("73.8567"),
        Decimal("18.5913"),
        Decimal("73.7389"),
        routing_mode="bicycle",
    )
    assert captured[-1]["mode"] == "bicycle"
    assert "traffic" not in captured[-1]
    assert res_bike.traffic_model is None

    # ETA refresh never alters frozen pricing fields on an Order
    frozen_order = Order(
        number="ORD-ETA-001",
        tracking_code="trk-eta-001",
        customer_name="ETA Test",
        customer_phone="+919876500002",
        pickup_address="Pickup",
        pickup_lat=Decimal("18.5204"),
        pickup_lng=Decimal("73.8567"),
        drop_address="Drop",
        drop_lat=Decimal("18.5913"),
        drop_lng=Decimal("73.7389"),
        category=OrderCategory.PARCEL,
        description="Box",
        weight_kg=Decimal("4.00"),
        distance_km=Decimal("10.00"),
        base_amount=Decimal("5.00"),
        distance_amount=Decimal("15.00"),
        weight_amount=Decimal("0.00"),
        total=Decimal("20.00"),
        status=OrderStatus.ASSIGNED,
    )
    driver = Driver(
        user_id=uuid.uuid4(),
        licence_no="LIC-ETA-1",
        vehicle_type=VehicleType.MOTORCYCLE,
        vehicle_no="MH20ET0001",
        status=DriverStatus.BUSY,
        is_verified=True,
    )
    eta = await estimate_order_travel_eta(
        frozen_order,
        driver=driver,
        distance_service=DistanceService(
            primary_provider=FakeDistanceProvider(
                distance_km=Decimal("18.00"),
                duration_seconds=1500,
                provider_name="geoapify",
            )
        ),
    )
    assert eta["routing_mode"] == "motorcycle"
    assert eta["duration_seconds"] == 1500
    assert frozen_order.distance_km == Decimal("10.00")
    assert frozen_order.total == Decimal("20.00")
