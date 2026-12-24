from decimal import Decimal
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select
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
from app.services import order_import_service
from app.services.settings_service import AUDITED_SETTINGS_FIELDS


TEST_PASSWORD = "StrongCsvTestPassword123!"
CSV_HEADER = (
    "customer_name,customer_phone,customer_email,"
    "pickup_address,pickup_lat,pickup_lng,"
    "drop_address,drop_lat,drop_lng,"
    "category,description,weight_kg,instructions"
)


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _csv_bytes(*rows: str) -> bytes:
    return ("\n".join([CSV_HEADER, *rows]) + "\n").encode("utf-8")


@pytest_asyncio.fixture
async def csv_import_env():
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
        primary_provider=FakeDistanceProvider(distance_km=Decimal("12.40"))
    )

    user_ids: list[uuid.UUID] = []
    driver_ids: list[uuid.UUID] = []
    created_order_ids: list[uuid.UUID] = []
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
                existing_settings.country_code = "+91"

            admin = User(
                full_name="CSV Admin",
                email=f"csv-admin-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
            dispatcher = User(
                full_name="CSV Dispatcher",
                email=f"csv-disp-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DISPATCHER,
                is_active=True,
            )
            drv_user = User(
                full_name="CSV Driver",
                email=f"csv-drv-{tag.lower()}@swiftlogistics.com",
                password_hash=hash_password(TEST_PASSWORD),
                role=UserRole.DRIVER,
                is_active=True,
            )
            db.add_all([admin, dispatcher, drv_user])
            await db.flush()
            user_ids.extend([admin.id, dispatcher.id, drv_user.id])

            drv = Driver(
                user_id=drv_user.id,
                licence_no=f"LIC-CSV-{tag}",
                vehicle_type=VehicleType.VAN,
                vehicle_no=f"MH12CV{tag[:4]}",
                status=DriverStatus.AVAILABLE,
                is_verified=True,
            )
            db.add(drv)
            await db.flush()
            driver_ids.append(drv.id)
            await db.commit()

        async def create_existing_order(
            *,
            phone: str,
            pickup: str,
            drop: str,
            category: OrderCategory = OrderCategory.PARCEL,
            weight: Decimal = Decimal("8.00"),
            description: str = "Laptop box",
            status: OrderStatus = OrderStatus.PENDING,
        ) -> Order:
            async with SessionLocal() as db:
                ord_obj = Order(
                    number=f"ORD-CSV-{uuid.uuid4().hex[:10].upper()}",
                    tracking_code=uuid.uuid4().hex,
                    customer_name="Existing Customer",
                    customer_phone=phone,
                    pickup_address=pickup,
                    pickup_lat=Decimal("18.5204000"),
                    pickup_lng=Decimal("73.8567000"),
                    drop_address=drop,
                    drop_lat=Decimal("18.5590000"),
                    drop_lng=Decimal("73.7868000"),
                    category=category,
                    description=description,
                    weight_kg=weight,
                    distance_km=Decimal("12.40"),
                    base_amount=Decimal("5.00"),
                    distance_amount=Decimal("18.60"),
                    weight_amount=Decimal("1.50"),
                    total=Decimal("25.10"),
                    status=status,
                )
                db.add(ord_obj)
                await db.commit()
                await db.refresh(ord_obj)
                created_order_ids.append(ord_obj.id)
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
                "user_ids": user_ids,
                "tag": tag,
                "track_order_ids": created_order_ids,
                "create_existing_order": create_existing_order,
                "session_factory": SessionLocal,
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_distance_service, None)
        async with SessionLocal() as db:
            # Find any orders created by our test users during import
            import_created_ids = list(
                (
                    await db.scalars(
                        select(OrderEvent.order_id).where(
                            OrderEvent.user_id.in_(user_ids)
                        )
                    )
                ).all()
            )
            all_order_ids = list({*created_order_ids, *import_created_ids})
            if all_order_ids:
                await db.execute(
                    delete(OrderEvent).where(OrderEvent.order_id.in_(all_order_ids))
                )
                await db.execute(
                    delete(AuditLog).where(AuditLog.entity_id.in_(all_order_ids))
                )
                await db.execute(delete(Order).where(Order.id.in_(all_order_ids)))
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
async def test_csv_import_rbac_and_file_level_validations(csv_import_env):
    client = csv_import_env["client"]
    tokens = csv_import_env["tokens"]
    tag = csv_import_env["tag"]

    valid_row = (
        f"Rohan Sharma,+9198765{tag[:5].ljust(5, '1') if False else '43210'},"
        "rohan@example.com,FC Road Pune,18.5204,73.8567,"
        "Baner Pune,18.5590,73.7868,parcel,Test docs,8.00,Call arrival"
    )
    sample = _csv_bytes(valid_row)

    # Unauthenticated & Driver blocked (401 / 403)
    assert (
        await client.post(
            "/api/v1/orders/import/preview",
            files={"file": ("orders.csv", sample, "text/csv")},
        )
    ).status_code == 401
    assert (
        await client.post(
            "/api/v1/orders/import/preview",
            headers=_auth_header(tokens["driver"]),
            files={"file": ("orders.csv", sample, "text/csv")},
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/orders/import/confirm",
            headers=_auth_header(tokens["driver"]),
            files={"file": ("orders.csv", sample, "text/csv")},
        )
    ).status_code == 403

    # Wrong extension -> 422
    bad_ext = await client.post(
        "/api/v1/orders/import/preview",
        headers=_auth_header(tokens["admin"]),
        files={"file": ("orders.xlsx", sample, "text/csv")},
    )
    assert bad_ext.status_code == 422

    # Disallowed MIME type / binary payload -> 422
    bad_mime = await client.post(
        "/api/v1/orders/import/preview",
        headers=_auth_header(tokens["admin"]),
        files={"file": ("orders.csv", sample, "application/pdf")},
    )
    assert bad_mime.status_code == 422

    binary_payload = b"%PDF-1.4\x00binary"
    bad_content = await client.post(
        "/api/v1/orders/import/preview",
        headers=_auth_header(tokens["admin"]),
        files={"file": ("orders.csv", binary_payload, "text/csv")},
    )
    assert bad_content.status_code == 422

    # Invalid UTF-8 encoding -> 422
    bad_encoding = await client.post(
        "/api/v1/orders/import/preview",
        headers=_auth_header(tokens["admin"]),
        files={"file": ("orders.csv", b"\xff\xfe\x00\x00", "text/csv")},
    )
    assert bad_encoding.status_code == 422

    # Empty file & headers-only file -> 422
    empty_res = await client.post(
        "/api/v1/orders/import/preview",
        headers=_auth_header(tokens["admin"]),
        files={"file": ("empty.csv", b"   \n", "text/csv")},
    )
    assert empty_res.status_code == 422

    headers_only_bytes = (CSV_HEADER + "\n").encode("utf-8")
    headers_only = await client.post(
        "/api/v1/orders/import/preview",
        headers=_auth_header(tokens["admin"]),
        files={"file": ("headers.csv", headers_only_bytes, "text/csv")},
    )
    assert headers_only.status_code == 422

    # Missing required headers -> 422
    missing_hdr = await client.post(
        "/api/v1/orders/import/preview",
        headers=_auth_header(tokens["admin"]),
        files={
            "file": (
                "bad_hdr.csv",
                b"customer_name,customer_phone\nA,123\n",
                "text/csv",
            )
        },
    )
    assert missing_hdr.status_code == 422

    # File size > 2 MB -> 422
    oversized = b"a" * (order_import_service.MAX_CSV_FILE_BYTES + 64)
    size_res = await client.post(
        "/api/v1/orders/import/preview",
        headers=_auth_header(tokens["admin"]),
        files={"file": ("big.csv", oversized, "text/csv")},
    )
    assert size_res.status_code == 422

    # Row limit > 500 -> 422
    many_rows = [valid_row] * 501
    row_limit_res = await client.post(
        "/api/v1/orders/import/preview",
        headers=_auth_header(tokens["admin"]),
        files={"file": ("many.csv", _csv_bytes(*many_rows), "text/csv")},
    )
    assert row_limit_res.status_code == 422


@pytest.mark.asyncio
async def test_csv_import_preview_validation_duplicates_and_confirm_partial_failures(
    csv_import_env,
):
    client = csv_import_env["client"]
    tokens = csv_import_env["tokens"]
    create_existing_order = csv_import_env["create_existing_order"]
    SessionLocal = csv_import_env["session_factory"]

    unique_suffix = str(uuid.uuid4().int % 90000 + 10000)
    phone_valid_1 = f"+9198761{unique_suffix}"
    phone_valid_2 = f"98762{unique_suffix}"  # local format -> +91...
    phone_existing = f"+9198763{unique_suffix}"

    existing_order = await create_existing_order(
        phone=phone_existing,
        pickup="MG Road Pune",
        drop="Viman Nagar Pune",
        category=OrderCategory.PARCEL,
        weight=Decimal("8.00"),
        description="Existing Electronics",
    )

    row2 = (
        f"Asha Kulkarni,{phone_valid_1},asha@example.com,"
        "FC Road Pune,18.5204,73.8567,Baner Pune,18.5590,73.7868,"
        "parcel,Legal docs,8.00,Deliver safely"
    )
    row3 = (
        f"Asha Kulkarni,{phone_valid_1},asha@example.com,"
        "FC Road Pune,18.5204,73.8567,Baner Pune,18.5590,73.7868,"
        "parcel,Legal docs,8.00,Duplicate in CSV"
    )
    row4 = (
        f"Dup Existing,{phone_existing},,MG Road Pune,18.5204,73.8567,"
        "Viman Nagar Pune,18.5590,73.7868,parcel,Existing Electronics,8.00,"
    )
    row5 = "X,bad-phone,not-an-email,A,0,0,B,18.55,73.78,unknown_cat,D,0,"
    row6 = (
        f"Vikram Joshi,{phone_valid_2},,Kothrud Pune,18.5074,73.8077,"
        "Wakad Pune,18.5987,73.7688,food,Lunch box,3.50,"
    )
    csv_payload = _csv_bytes(row2, row3, row4, row5, row6)

    async with SessionLocal() as db:
        before_count = await db.scalar(select(func.count()).select_from(Order))

    # Preview must NOT create any DB orders
    preview_res = await client.post(
        "/api/v1/orders/import/preview",
        headers=_auth_header(tokens["dispatcher"]),
        files={"file": ("batch.csv", csv_payload, "text/csv")},
    )
    assert preview_res.status_code == 200
    preview = preview_res.json()

    assert preview["total_rows"] == 5
    assert preview["valid_count"] == 2
    assert preview["invalid_count"] == 1
    assert preview["duplicate_count"] == 2
    assert preview["rows"][0]["status"] == "valid"
    assert preview["rows"][0]["subtotal"] == "25.10"
    assert preview["rows"][0]["tax"] == "4.52"
    assert preview["rows"][0]["final_total"] == "29.62"
    assert preview["rows"][1]["status"] == "duplicate"
    assert preview["rows"][1]["duplicate_of"] == "Row 2"
    assert preview["rows"][2]["status"] == "duplicate"
    assert preview["rows"][2]["duplicate_of"] == existing_order.number
    assert preview["rows"][3]["status"] == "invalid"
    assert len(preview["rows"][3]["errors"]) >= 3
    assert preview["rows"][4]["status"] == "valid"
    assert preview["rows"][4]["customer_phone"] == f"+91{phone_valid_2}"

    # SRS /import?dry_run=true alias works cleanly too
    dry_res = await client.post(
        "/api/v1/orders/import?dry_run=true",
        headers=_auth_header(tokens["admin"]),
        files={"file": ("batch.csv", csv_payload, "text/csv")},
    )
    assert dry_res.status_code == 200
    assert dry_res.json()["checksum"] == preview["checksum"]

    async with SessionLocal() as db:
        after_preview_count = await db.scalar(select(func.count()).select_from(Order))
    assert after_preview_count == before_count

    # Mismatched expected_checksum fails -> 422
    mismatch_res = await client.post(
        "/api/v1/orders/import/confirm",
        headers=_auth_header(tokens["dispatcher"]),
        files={"file": ("batch.csv", csv_payload, "text/csv")},
        data={"expected_checksum": "0" * 64},
    )
    assert mismatch_res.status_code == 422

    # Confirm creates only valid non-duplicate orders with OrderEvent + AuditLog
    confirm_res = await client.post(
        "/api/v1/orders/import/confirm",
        headers=_auth_header(tokens["dispatcher"]),
        files={"file": ("batch.csv", csv_payload, "text/csv")},
        data={"expected_checksum": preview["checksum"]},
    )
    assert confirm_res.status_code == 200
    conf = confirm_res.json()

    assert conf["total_rows"] == 5
    assert conf["valid_count"] == 2
    assert conf["invalid_count"] == 1
    assert conf["duplicate_count"] == 2
    assert conf["imported_count"] == 2
    assert conf["failed_count"] == 1
    assert conf["skipped_duplicate_count"] == 2
    assert len(conf["imported_orders"]) == 2
    assert conf["imported_orders"][0]["number"].startswith("ORD-")
    assert conf["imported_orders"][0]["total"] == "25.10"
    assert conf["imported_orders"][1]["number"] != conf["imported_orders"][0]["number"]

    async with SessionLocal() as db:
        after_confirm_count = await db.scalar(select(func.count()).select_from(Order))
        assert after_confirm_count == before_count + 2
        for created in conf["imported_orders"]:
            ord_uuid = uuid.UUID(created["id"])
            ev = await db.scalar(
                select(OrderEvent).where(OrderEvent.order_id == ord_uuid)
            )
            assert ev is not None
            assert ev.new_status == OrderStatus.PENDING
            aud = await db.scalar(
                select(AuditLog).where(
                    AuditLog.entity_id == uuid.UUID(created["id"]),
                    AuditLog.action == "CREATE",
                )
            )
            assert aud is not None


@pytest.mark.asyncio
async def test_csv_import_savepoint_partial_failure_preserves_valid_rows(
    csv_import_env,
    monkeypatch,
):
    client = csv_import_env["client"]
    tokens = csv_import_env["tokens"]
    SessionLocal = csv_import_env["session_factory"]

    unique_suffix = str(uuid.uuid4().int % 90000 + 10000)
    p_row1 = (
        f"First Good,+9198771{unique_suffix},,FC Road Pune,18.5204,73.8567,"
        "Baner Pune,18.5590,73.7868,parcel,Box 1,2.00,"
    )
    p_row2 = (
        f"Second Fails,+9198772{unique_suffix},,FC Road Pune,18.5204,73.8567,"
        "Baner Pune,18.5590,73.7868,parcel,Box 2,3.00,"
    )
    p_row3 = (
        f"Third Good,+9198773{unique_suffix},,FC Road Pune,18.5204,73.8567,"
        "Baner Pune,18.5590,73.7868,parcel,Box 3,4.00,"
    )
    csv_payload = _csv_bytes(p_row1, p_row2, p_row3)

    real_persist = order_import_service.persist_new_order_in_session
    call_counter = {"n": 0}

    async def flaky_persist(*args, **kwargs):
        call_counter["n"] += 1
        if call_counter["n"] == 2:
            raise RuntimeError("Simulated per-row persistence error")
        return await real_persist(*args, **kwargs)

    monkeypatch.setattr(
        order_import_service,
        "persist_new_order_in_session",
        flaky_persist,
    )

    async with SessionLocal() as db:
        before_count = await db.scalar(select(func.count()).select_from(Order))

    res = await client.post(
        "/api/v1/orders/import/confirm",
        headers=_auth_header(tokens["admin"]),
        files={"file": ("partial.csv", csv_payload, "text/csv")},
    )
    assert res.status_code == 200
    body = res.json()

    assert body["total_rows"] == 3
    assert body["imported_count"] == 2
    assert body["failed_count"] == 1
    assert [r["status"] for r in body["row_results"]] == [
        "imported",
        "failed",
        "imported",
    ]

    async with SessionLocal() as db:
        after_count = await db.scalar(select(func.count()).select_from(Order))
    assert after_count == before_count + 2
