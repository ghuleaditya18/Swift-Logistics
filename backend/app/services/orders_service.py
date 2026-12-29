from __future__ import annotations

from datetime import date, datetime, time, timezone
from decimal import Decimal, ROUND_HALF_UP
import math
from pathlib import Path
import re
import secrets
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.config import settings
from app.models.driver import Driver
from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    ProofType,
    UserRole,
)
from app.models.invoice import Invoice
from app.models.order import Order
from app.models.order_event import OrderEvent
from app.models.proof import Proof
from app.models.user import User
from app.providers.distance_provider import (
    DistanceService,
    VehicleSpecs,
    build_distance_service,
    select_routing_profile,
    validate_coordinates,
)
from app.schemas.orders import (
    CustomerLookupResponse,
    DriverOptionItem,
    DriverOptionsResponse,
    LocationConfigResponse,
    OrderArchiveRequest,
    OrderBulkArchiveRequest,
    OrderBulkArchiveResponse,
    OrderCreate,
    OrderDetailResponse,
    OrderDriverDetail,
    OrderEventItem,
    OrderEventsResponse,
    OrderInvoiceDetail,
    OrderListResponse,
    OrderPricingBreakdown,
    OrderProofDetail,
    OrderQuoteRequest,
    OrderQuoteResponse,
    OrderResponse,
    OrderStatusTransitionResponse,
    OrderStatusUpdateRequest,
    OrderUpdate,
)
from app.schemas.settings import normalize_phone_number
from app.services.assignment_service import assign_manual_driver_to_locked_order
from app.services.audit_service import record_audit_log
from app.services.drivers_service import (
    is_concurrency_conflict_error,
    lock_user_and_driver,
    release_driver_from_order,
    set_driver_availability_status,
)
from app.services.notifications_service import (
    NOTIFIABLE_ORDER_EVENTS,
    queue_order_notification_in_session,
)
from app.services.pricing_service import (
    calculate_order_pricing,
    quote_order_pricing,
)
from app.services.settings_service import get_settings
from app.services.tracking_service import broadcast_order_status_changed


ORDER_SORT_COLUMNS = {
    "created_at": Order.created_at,
    "number": Order.number,
    "customer_name": Order.customer_name,
    "status": Order.status,
    "total": Order.total,
    "weight_kg": Order.weight_kg,
    "distance_km": Order.distance_km,
    "category": Order.category,
    "updated_at": Order.updated_at,
    "archived_at": Order.archived_at,
}

ALLOWED_STATUS_TRANSITIONS: dict[tuple[OrderStatus, OrderStatus], dict[str, object]] = {
    (OrderStatus.PENDING, OrderStatus.ASSIGNED): {
        "roles": frozenset({UserRole.ADMIN, UserRole.DISPATCHER}),
        "allow_system": True,
    },
    (OrderStatus.ASSIGNED, OrderStatus.PENDING): {
        "roles": frozenset({UserRole.ADMIN, UserRole.DISPATCHER, UserRole.DRIVER}),
        "allow_system": False,
    },
    (OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT): {
        "roles": frozenset({UserRole.ADMIN, UserRole.DRIVER}),
        "allow_system": False,
    },
    (OrderStatus.IN_TRANSIT, OrderStatus.DELIVERED): {
        "roles": frozenset({UserRole.ADMIN, UserRole.DRIVER}),
        "allow_system": False,
    },
    (OrderStatus.IN_TRANSIT, OrderStatus.FAILED): {
        "roles": frozenset({UserRole.ADMIN, UserRole.DRIVER}),
        "allow_system": True,
    },
    (OrderStatus.FAILED, OrderStatus.PENDING): {
        "roles": frozenset({UserRole.ADMIN, UserRole.DISPATCHER}),
        "allow_system": True,
    },
    (OrderStatus.PENDING, OrderStatus.CANCELLED): {
        "roles": frozenset({UserRole.ADMIN, UserRole.DISPATCHER}),
        "allow_system": False,
    },
    (OrderStatus.ASSIGNED, OrderStatus.CANCELLED): {
        "roles": frozenset({UserRole.ADMIN, UserRole.DISPATCHER}),
        "allow_system": False,
    },
}

MAX_RETRY_COUNT = 3
MAX_PROOF_FILE_BYTES = 5 * 1024 * 1024
ALLOWED_PROOF_EXTENSIONS = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
ALLOWED_PROOF_CONTENT_TYPES = frozenset(ALLOWED_PROOF_EXTENSIONS.values())
PNG_MAGIC_HEADER = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC_PREFIX = b"\xff\xd8\xff"
MONEY_QUANT = Decimal("0.01")
TAX_RATE_QUANT = Decimal("0.0001")


def _resolve_order_date_str(time_zone: str) -> str:
    now_utc = datetime.now(timezone.utc)
    try:
        local_now = now_utc.astimezone(ZoneInfo(time_zone))
    except ZoneInfoNotFoundError:
        local_now = now_utc
    return local_now.strftime("%Y%m%d")


async def generate_order_number(
    db: AsyncSession,
    *,
    time_zone: str,
) -> str:
    """Generate concurrency-safe ORD-YYYYMMDD-NNNN using pg_advisory_xact_lock."""
    date_str = _resolve_order_date_str(time_zone)
    lock_key = int(date_str)
    await db.execute(select(func.pg_advisory_xact_lock(lock_key)))

    prefix = f"ORD-{date_str}-"
    latest = await db.scalar(
        select(Order.number)
        .where(Order.number.like(f"{prefix}%"))
        .order_by(Order.number.desc())
        .limit(1)
    )

    next_seq = 1
    if latest:
        suffix = latest.rsplit("-", 1)[-1]
        if suffix.isdigit():
            next_seq = int(suffix) + 1

    return f"{prefix}{next_seq:04d}"


async def generate_invoice_number(
    db: AsyncSession,
    *,
    time_zone: str,
) -> str:
    """Generate concurrency-safe INV-YYYYMMDD-NNNN using pg_advisory_xact_lock."""
    date_str = _resolve_order_date_str(time_zone)
    lock_key = int(f"2{date_str}")
    await db.execute(select(func.pg_advisory_xact_lock(lock_key)))

    prefix = f"INV-{date_str}-"
    latest = await db.scalar(
        select(Invoice.number)
        .where(Invoice.number.like(f"{prefix}%"))
        .order_by(Invoice.number.desc())
        .limit(1)
    )

    next_seq = 1
    if latest:
        suffix = latest.rsplit("-", 1)[-1]
        if suffix.isdigit():
            next_seq = int(suffix) + 1

    return f"{prefix}{next_seq:04d}"


async def generate_unique_tracking_code(db: AsyncSession) -> str:
    for _ in range(5):
        candidate = secrets.token_urlsafe(16)
        exists = await db.scalar(
            select(Order.id).where(Order.tracking_code == candidate).limit(1)
        )
        if exists is None:
            return candidate
    raise HTTPException(
        status_code=500,
        detail="Unable to generate unique tracking code.",
    )


async def get_order_quote(
    db: AsyncSession,
    *,
    payload: OrderQuoteRequest,
    distance_service: DistanceService | None = None,
) -> OrderQuoteResponse:
    svc = distance_service or build_distance_service()
    profile = select_routing_profile(
        None,
        default_mode=settings.GEOAPIFY_ROUTING_MODE,
    )
    dist_result = await svc.calculate_distance(
        payload.pickup_lat,
        payload.pickup_lng,
        payload.drop_lat,
        payload.drop_lng,
        routing_mode=profile.mode,
    )
    pricing = await quote_order_pricing(
        db,
        distance_km=dist_result.distance_km,
        weight_kg=payload.weight_kg,
    )
    return OrderQuoteResponse(
        distance_km=pricing.distance_km,
        distance_source=dist_result.source,
        provider_name=dist_result.provider_name,
        fallback_used=dist_result.fallback_used,
        duration_seconds=dist_result.duration_seconds,
        route_geometry=dist_result.route_geometry,
        routing_mode=dist_result.routing_mode,
        traffic_model=dist_result.traffic_model,
        travel_time_label=(
            profile.label if dist_result.duration_seconds is not None else None
        ),
        currency_code=pricing.currency_code,
        base_amount=pricing.base_amount,
        rate_per_km=pricing.rate_per_km,
        distance_amount=pricing.distance_amount,
        free_weight_kg=pricing.free_weight_kg,
        weight_kg=pricing.weight_kg,
        rate_per_kg=pricing.rate_per_kg,
        weight_amount=pricing.weight_amount,
        subtotal=pricing.subtotal,
        tax_rate=pricing.tax_rate,
        tax=pricing.tax,
        final_total=pricing.final_total,
    )


async def estimate_order_travel_eta(
    order: Order,
    *,
    driver: Driver | None = None,
    vehicle_specs: VehicleSpecs | None = None,
    distance_service: DistanceService | None = None,
) -> dict[str, object]:
    """Recalculate ETA using vehicle-aware routing without mutating frozen pricing."""
    svc = distance_service or build_distance_service()
    profile = select_routing_profile(
        driver.vehicle_type if driver is not None else None,
        vehicle_specs=vehicle_specs,
        default_mode=settings.GEOAPIFY_ROUTING_MODE,
    )
    dist_result = await svc.calculate_distance(
        order.pickup_lat,
        order.pickup_lng,
        order.drop_lat,
        order.drop_lng,
        routing_mode=profile.mode,
    )
    return {
        "order_id": order.id,
        "duration_seconds": dist_result.duration_seconds,
        "routing_mode": dist_result.routing_mode or profile.mode,
        "traffic_model": dist_result.traffic_model,
        "travel_time_label": profile.label,
        "specs_verified": profile.specs_verified,
        "notes": profile.notes,
        "fallback_used": dist_result.fallback_used,
    }


async def persist_new_order_in_session(
    db: AsyncSession,
    *,
    payload: OrderCreate,
    normalized_phone: str,
    pricing,
    settings_row,
    actor: User,
    event_reason: str = "Order created.",
    audit_description_prefix: str = "Created order",
    ip_address: str | None = None,
    request_id: str | None = None,
) -> Order:
    """Insert Order, initial OrderEvent, and AuditLog within current transaction."""
    order_number = await generate_order_number(
        db,
        time_zone=settings_row.time_zone,
    )
    tracking_code = await generate_unique_tracking_code(db)
    now_utc = datetime.now(timezone.utc)

    order = Order(
        number=order_number,
        tracking_code=tracking_code,
        customer_name=payload.customer_name,
        customer_phone=normalized_phone,
        customer_email=(
            str(payload.customer_email) if payload.customer_email else None
        ),
        pickup_address=payload.pickup_address,
        pickup_lat=payload.pickup_lat,
        pickup_lng=payload.pickup_lng,
        drop_address=payload.drop_address,
        drop_lat=payload.drop_lat,
        drop_lng=payload.drop_lng,
        category=payload.category,
        description=payload.description,
        weight_kg=pricing.weight_kg,
        instructions=payload.instructions,
        distance_km=pricing.distance_km,
        base_amount=pricing.base_amount,
        distance_amount=pricing.distance_amount,
        weight_amount=pricing.weight_amount,
        total=pricing.subtotal,
        status=OrderStatus.PENDING,
    )
    db.add(order)
    await db.flush()

    initial_event = OrderEvent(
        order_id=order.id,
        old_status=None,
        new_status=OrderStatus.PENDING,
        user_id=actor.id,
        reason=event_reason,
        event_at=now_utc,
    )
    db.add(initial_event)

    await record_audit_log(
        db,
        actor=actor,
        module="Orders",
        action="CREATE",
        entity_type="order",
        entity_id=order.id,
        description=(
            f"{audit_description_prefix} {order.number} ({order.customer_name})."
        ),
        old_values=None,
        new_values={
            "number": order.number,
            "customer_name": order.customer_name,
            "customer_phone": order.customer_phone,
            "category": order.category.value,
            "weight_kg": str(order.weight_kg),
            "distance_km": str(order.distance_km),
            "total": str(order.total),
            "status": order.status.value,
        },
        ip_address=ip_address,
        request_id=request_id,
    )

    return order


async def create_order(
    db: AsyncSession,
    *,
    payload: OrderCreate,
    actor: User,
    distance_service: DistanceService | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> OrderResponse:
    settings_row = await get_settings(db)

    try:
        normalized_phone = normalize_phone_number(
            payload.customer_phone,
            default_country_code=settings_row.country_code,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not normalized_phone:
        raise HTTPException(
            status_code=422,
            detail="Customer phone number is required.",
        )

    svc = distance_service or build_distance_service()
    dist_result = await svc.calculate_distance(
        payload.pickup_lat,
        payload.pickup_lng,
        payload.drop_lat,
        payload.drop_lng,
    )

    pricing = calculate_order_pricing(
        distance_km=dist_result.distance_km,
        weight_kg=payload.weight_kg,
        settings_row=settings_row,
    )

    try:
        order = await persist_new_order_in_session(
            db,
            payload=payload,
            normalized_phone=normalized_phone,
            pricing=pricing,
            settings_row=settings_row,
            actor=actor,
            ip_address=ip_address,
            request_id=request_id,
        )
        await db.commit()
        await db.refresh(order)

    except HTTPException:
        await db.rollback()
        raise
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Order creation conflicted with an existing record.",
        ) from exc
    except Exception:
        await db.rollback()
        raise

    response = OrderResponse.model_validate(order)
    return response.model_copy(
        update={
            "tax_rate": pricing.tax_rate,
            "tax": pricing.tax,
            "final_total": pricing.final_total,
        }
    )


async def lookup_customer_by_phone(
    db: AsyncSession,
    *,
    raw_phone: str,
) -> CustomerLookupResponse:
    settings_row = await get_settings(db)
    try:
        normalized_phone = normalize_phone_number(
            raw_phone,
            default_country_code=settings_row.country_code,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not normalized_phone:
        raise HTTPException(
            status_code=422,
            detail="Phone number is required for customer lookup.",
        )

    latest_order = await db.scalar(
        select(Order)
        .where(Order.customer_phone == normalized_phone)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .limit(1)
    )

    if latest_order is None:
        return CustomerLookupResponse(
            found=False,
            customer_phone=normalized_phone,
        )

    return CustomerLookupResponse(
        found=True,
        customer_phone=latest_order.customer_phone,
        customer_name=latest_order.customer_name,
        customer_email=latest_order.customer_email,
        pickup_address=latest_order.pickup_address,
        pickup_lat=latest_order.pickup_lat,
        pickup_lng=latest_order.pickup_lng,
        drop_address=latest_order.drop_address,
        drop_lat=latest_order.drop_lat,
        drop_lng=latest_order.drop_lng,
    )


def _serialize_order_row(
    order: Order,
    *,
    driver_full_name: str | None = None,
    driver_email: str | None = None,
    driver_vehicle_type=None,
    driver_vehicle_no: str | None = None,
    archived_by_full_name: str | None = None,
    archived_by_email: str | None = None,
) -> OrderResponse:
    return OrderResponse.model_validate(order).model_copy(
        update={
            "driver_full_name": driver_full_name,
            "driver_email": driver_email,
            "driver_vehicle_type": driver_vehicle_type,
            "driver_vehicle_no": driver_vehicle_no,
            "archived_by_full_name": archived_by_full_name,
            "archived_by_email": archived_by_email,
        }
    )


async def list_orders(
    db: AsyncSession,
    *,
    actor: User | None = None,
    page: int = 1,
    page_size: int = 20,
    q: str | None = None,
    status: OrderStatus | None = None,
    driver_id: uuid.UUID | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    category: OrderCategory | None = None,
    archived: bool = False,
    sort_by: str = "created_at",
    sort_order: str = "desc",
) -> OrderListResponse:
    if sort_by not in ORDER_SORT_COLUMNS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid sort field '{sort_by}'.",
        )

    if sort_order not in ("asc", "desc"):
        raise HTTPException(
            status_code=422,
            detail="sort_order must be 'asc' or 'desc'.",
        )

    if from_date is not None and to_date is not None and from_date > to_date:
        raise HTTPException(
            status_code=422,
            detail="from_date cannot be after to_date.",
        )

    filters = []

    if actor is not None and actor.role == UserRole.DRIVER:
        if archived:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to view archived orders.",
            )
        actor_driver_id = await db.scalar(
            select(Driver.id).where(Driver.user_id == actor.id).limit(1)
        )
        if driver_id is not None and (
            actor_driver_id is None or driver_id != actor_driver_id
        ):
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to view another driver's orders.",
            )
        if actor_driver_id is None:
            return OrderListResponse(
                items=[],
                total=0,
                page=page,
                page_size=page_size,
                pages=1,
            )
        filters.append(Order.driver_id == actor_driver_id)
    elif actor is not None and actor.role not in (
        UserRole.ADMIN,
        UserRole.DISPATCHER,
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to view orders.",
        )
    elif driver_id is not None:
        filters.append(Order.driver_id == driver_id)

    if archived:
        filters.append(Order.archived_at.is_not(None))
    else:
        filters.append(Order.archived_at.is_(None))

    if q and q.strip():
        clean_q = q.strip()
        term = f"%{clean_q}%"
        search_clauses = [
            Order.number.ilike(term),
            Order.customer_name.ilike(term),
            Order.customer_phone.ilike(term),
        ]
        if not re.search(r"[A-Za-z]", clean_q):
            digits_only = re.sub(r"\D", "", clean_q)
            if len(digits_only) >= 4 and digits_only != clean_q:
                search_clauses.append(
                    Order.customer_phone.ilike(f"%{digits_only}%")
                )
        filters.append(or_(*search_clauses))

    if status is not None:
        filters.append(Order.status == status)

    if category is not None:
        filters.append(Order.category == category)

    if from_date is not None:
        start_dt = datetime.combine(from_date, time.min, tzinfo=timezone.utc)
        filters.append(Order.created_at >= start_dt)

    if to_date is not None:
        end_dt = datetime.combine(to_date, time.max, tzinfo=timezone.utc)
        filters.append(Order.created_at <= end_dt)

    count_stmt = select(func.count(Order.id))
    if filters:
        count_stmt = count_stmt.where(*filters)
    total = await db.scalar(count_stmt) or 0
    pages = max(1, math.ceil(total / page_size))

    sort_col = ORDER_SORT_COLUMNS[sort_by]
    primary_sort = sort_col.asc() if sort_order == "asc" else sort_col.desc()
    tie_breaker = Order.id.asc() if sort_order == "asc" else Order.id.desc()

    driver_user_alias = aliased(User)
    archiver_user_alias = aliased(User)

    rows_stmt = (
        select(
            Order,
            driver_user_alias.full_name.label("driver_full_name"),
            driver_user_alias.email.label("driver_email"),
            Driver.vehicle_type.label("driver_vehicle_type"),
            Driver.vehicle_no.label("driver_vehicle_no"),
            archiver_user_alias.full_name.label("archived_by_full_name"),
            archiver_user_alias.email.label("archived_by_email"),
        )
        .outerjoin(Driver, Order.driver_id == Driver.id)
        .outerjoin(driver_user_alias, Driver.user_id == driver_user_alias.id)
        .outerjoin(
            archiver_user_alias,
            Order.archived_by_id == archiver_user_alias.id,
        )
    )
    if filters:
        rows_stmt = rows_stmt.where(*filters)

    rows_stmt = (
        rows_stmt.order_by(primary_sort, tie_breaker)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    result = await db.execute(rows_stmt)
    items = [
        _serialize_order_row(
            order_row,
            driver_full_name=driver_full_name,
            driver_email=driver_email,
            driver_vehicle_type=driver_vehicle_type,
            driver_vehicle_no=driver_vehicle_no,
            archived_by_full_name=archived_by_full_name,
            archived_by_email=archived_by_email,
        )
        for (
            order_row,
            driver_full_name,
            driver_email,
            driver_vehicle_type,
            driver_vehicle_no,
            archived_by_full_name,
            archived_by_email,
        ) in result.all()
    ]

    return OrderListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


async def list_driver_options(
    db: AsyncSession,
    *,
    only_assignable: bool = False,
    include_inactive: bool = False,
) -> DriverOptionsResponse:
    active_orders_subq = (
        select(Order.driver_id)
        .where(
            Order.driver_id.is_not(None),
            Order.status.in_([OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT]),
        )
        .group_by(Order.driver_id)
        .subquery()
    )

    stmt = (
        select(
            Driver,
            User.full_name.label("user_full_name"),
            User.email.label("user_email"),
            User.is_active.label("user_is_active"),
            active_orders_subq.c.driver_id.is_not(None).label("has_active_order"),
        )
        .join(User, Driver.user_id == User.id)
        .outerjoin(active_orders_subq, Driver.id == active_orders_subq.c.driver_id)
        .order_by(func.coalesce(User.full_name, User.email).asc())
    )

    if only_assignable:
        stmt = stmt.where(
            User.is_active.is_(True),
            Driver.is_verified.is_(True),
            Driver.status == DriverStatus.AVAILABLE,
            active_orders_subq.c.driver_id.is_(None),
        )
    elif not include_inactive:
        stmt = stmt.where(User.is_active.is_(True))

    rows = (await db.execute(stmt)).all()
    return DriverOptionsResponse(
        items=[
            DriverOptionItem(
                id=driver.id,
                user_id=driver.user_id,
                full_name=user_full_name,
                email=user_email,
                is_active=bool(user_is_active),
                licence_no=driver.licence_no,
                vehicle_type=driver.vehicle_type,
                vehicle_no=driver.vehicle_no,
                status=driver.status,
                is_verified=driver.is_verified,
                has_active_order=bool(has_active),
            )
            for driver, user_full_name, user_email, user_is_active, has_active in rows
        ]
    )


def _round_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def _get_proof_upload_dir() -> Path:
    upload_dir = Path(settings.PROOF_UPLOAD_DIR)
    if not upload_dir.is_absolute():
        upload_dir = Path(__file__).resolve().parents[2] / upload_dir
    return upload_dir


def _detect_proof_image_format(proof_bytes: bytes) -> tuple[str, str]:
    """Inspect file magic bytes to verify genuine PNG or JPEG content."""
    if (
        len(proof_bytes) >= 24
        and proof_bytes.startswith(PNG_MAGIC_HEADER)
        and proof_bytes[12:16] == b"IHDR"
    ):
        return ".png", "image/png"

    if len(proof_bytes) >= 4 and proof_bytes.startswith(JPEG_MAGIC_PREFIX):
        return ".jpg", "image/jpeg"

    raise HTTPException(
        status_code=422,
        detail="Proof file must be a valid JPEG or PNG image.",
    )


def _store_proof_file(
    *,
    order_id: uuid.UUID,
    proof_type: ProofType,
    proof_bytes: bytes | None,
    proof_filename: str | None,
    proof_content_type: str | None,
) -> Path:
    if not proof_bytes:
        raise HTTPException(
            status_code=422,
            detail="Delivery proof photo or signature file is required.",
        )

    if len(proof_bytes) > MAX_PROOF_FILE_BYTES:
        raise HTTPException(
            status_code=422,
            detail="Proof file size cannot exceed 5 MB.",
        )

    detected_ext, detected_mime = _detect_proof_image_format(proof_bytes)

    if proof_type == ProofType.SIGNATURE and detected_mime != "image/png":
        raise HTTPException(
            status_code=422,
            detail="Drawn signature proof must be a valid PNG image.",
        )

    ext = Path(proof_filename or "").suffix.lower()
    if ext:
        expected_mime_for_ext = ALLOWED_PROOF_EXTENSIONS.get(ext)
        if expected_mime_for_ext is None:
            raise HTTPException(
                status_code=422,
                detail="Proof file must be a JPEG or PNG image.",
            )
        if expected_mime_for_ext != detected_mime:
            raise HTTPException(
                status_code=422,
                detail="Proof file extension does not match its image content.",
            )

    clean_ct = (proof_content_type or "").split(";")[0].strip().lower()
    if clean_ct and clean_ct != "application/octet-stream":
        if clean_ct not in ALLOWED_PROOF_CONTENT_TYPES:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Proof file must have an image/jpeg or image/png content type."
                ),
            )
        if clean_ct != detected_mime:
            raise HTTPException(
                status_code=422,
                detail="Proof file content type does not match its image content.",
            )

    upload_dir = _get_proof_upload_dir().resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)

    target_name = f"{order_id}_{uuid.uuid4().hex}{detected_ext}"
    target_path = (upload_dir / target_name).resolve()
    if not target_path.is_relative_to(upload_dir):
        raise HTTPException(
            status_code=400,
            detail="Invalid proof storage path.",
        )

    target_path.write_bytes(proof_bytes)
    return target_path


async def get_order_proof_file(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    actor: User,
) -> tuple[Path, str, str]:
    """Return (file_path, media_type, download_name) strictly for staff."""
    if actor.role not in (UserRole.ADMIN, UserRole.DISPATCHER):
        raise HTTPException(
            status_code=403,
            detail="Only staff members can view proof of delivery files.",
        )

    row = (
        await db.execute(
            select(Order, Proof)
            .outerjoin(Proof, Proof.order_id == Order.id)
            .where(Order.id == order_id)
        )
    ).first()

    if row is None:
        raise HTTPException(status_code=404, detail="Order not found.")

    order, proof = row
    if proof is None or not proof.file_path:
        raise HTTPException(
            status_code=404,
            detail="Proof of delivery not found for this order.",
        )

    upload_dir = _get_proof_upload_dir().resolve()
    candidate = Path(proof.file_path)
    resolved_path = (
        candidate.resolve()
        if candidate.is_absolute()
        else (upload_dir / candidate).resolve()
    )

    if not resolved_path.is_relative_to(upload_dir):
        raise HTTPException(
            status_code=403,
            detail="Invalid proof file location.",
        )

    if not resolved_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Proof file is no longer available in storage.",
        )

    raw_head = resolved_path.read_bytes()[:32]
    detected_ext, detected_mime = _detect_proof_image_format(raw_head)
    download_name = f"proof-{order.number}{detected_ext}"
    return resolved_path, detected_mime, download_name


async def transition_order_status(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    payload: OrderStatusUpdateRequest,
    actor: User | None = None,
    is_system: bool = False,
    proof_bytes: bytes | None = None,
    proof_filename: str | None = None,
    proof_content_type: str | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> OrderStatusTransitionResponse:
    if not is_system and actor is None:
        raise HTTPException(status_code=401, detail="Authentication required.")

    written_proof_path: Path | None = None
    invoice_number: str | None = None
    proof_id: uuid.UUID | None = None
    driver_full_name: str | None = None
    driver_email: str | None = None
    driver_vehicle_type = None
    driver_vehicle_no: str | None = None
    affected_driver_id: uuid.UUID | None = None
    affected_driver_name: str | None = None
    affected_driver_status: str | None = None
    assignment_mode = None
    selection_strategy = None

    try:
        order = await db.scalar(
            select(Order).where(Order.id == order_id).with_for_update()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")

        if order.archived_at is not None:
            raise HTTPException(
                status_code=409,
                detail="Archived orders cannot change status.",
            )

        if (
            payload.expected_version is not None
            and order.version != payload.expected_version
        ):
            raise HTTPException(
                status_code=409,
                detail="Order was modified by another request. Refresh and try again.",
            )

        if not is_system and actor is not None and actor.role == UserRole.DRIVER:
            actor_driver_id = await db.scalar(
                select(Driver.id).where(Driver.user_id == actor.id).limit(1)
            )
            if actor_driver_id is None or order.driver_id != actor_driver_id:
                raise HTTPException(
                    status_code=403,
                    detail="You do not have permission to access or modify this order.",
                )

        old_status = order.status
        new_status = payload.status
        transition_rule = ALLOWED_STATUS_TRANSITIONS.get((old_status, new_status))

        if transition_rule is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Cannot transition order from '{old_status.value}' "
                    f"to '{new_status.value}'."
                ),
            )

        if is_system:
            if not transition_rule["allow_system"]:
                raise HTTPException(
                    status_code=403,
                    detail="System actor is not permitted for this transition.",
                )
        elif actor is not None and actor.role not in transition_rule["roles"]:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to perform this status transition.",
            )

        now_utc = datetime.now(timezone.utc)
        old_snapshot = {
            "status": old_status.value,
            "driver_id": str(order.driver_id) if order.driver_id else None,
            "retry_count": order.retry_count,
            "failure_reason": order.failure_reason,
        }

        event_reason = payload.reason

        if (old_status, new_status) == (OrderStatus.PENDING, OrderStatus.ASSIGNED):
            if payload.driver_id is None:
                raise HTTPException(
                    status_code=422,
                    detail="driver_id is required when assigning an order.",
                )

            meta = await assign_manual_driver_to_locked_order(
                db,
                order=order,
                driver_id=payload.driver_id,
                now_utc=now_utc,
                reason=payload.reason,
            )
            driver_full_name = meta.driver_full_name
            driver_email = meta.driver_email
            driver_vehicle_type = meta.driver_vehicle_type
            driver_vehicle_no = meta.driver_vehicle_no
            event_reason = meta.event_reason
            assignment_mode = meta.assignment_mode
            selection_strategy = meta.selection_strategy

        elif (old_status, new_status) == (OrderStatus.ASSIGNED, OrderStatus.PENDING):
            if not payload.reason:
                raise HTTPException(
                    status_code=422,
                    detail="A reason is required to unassign an order.",
                )
            if order.driver_id is not None:
                driver_user, driver = await lock_user_and_driver(
                    db,
                    driver_id=order.driver_id,
                )
                if driver is not None:
                    release_driver_from_order(
                        driver,
                        driver_user,
                        now_utc=now_utc,
                    )
                    affected_driver_id = driver.id
                    affected_driver_name = (
                        (driver_user.full_name or driver_user.email.split("@", 1)[0])
                        if driver_user is not None
                        else None
                    )
                    affected_driver_status = driver.status.value
            order.status = OrderStatus.PENDING
            order.driver_id = None
            order.assigned_at = None
            order.accepted_at = None

        elif (old_status, new_status) == (
            OrderStatus.ASSIGNED,
            OrderStatus.IN_TRANSIT,
        ):
            if order.driver_id is not None:
                driver_user, driver = await lock_user_and_driver(
                    db,
                    driver_id=order.driver_id,
                )
                if driver is not None and driver_user is not None:
                    if driver_user.is_active:
                        set_driver_availability_status(
                            driver,
                            DriverStatus.BUSY,
                            now_utc=now_utc,
                            is_active=True,
                        )
                    affected_driver_id = driver.id
                    affected_driver_name = (
                        driver_user.full_name or driver_user.email.split("@", 1)[0]
                    )
                    affected_driver_status = driver.status.value
            order.status = OrderStatus.IN_TRANSIT
            order.picked_up_at = now_utc
            event_reason = payload.reason or "Order picked up and in transit."

        elif (old_status, new_status) == (
            OrderStatus.IN_TRANSIT,
            OrderStatus.DELIVERED,
        ):
            receiver = (payload.receiver_name or "").strip()
            if len(receiver) < 2 or len(receiver) > 120:
                raise HTTPException(
                    status_code=422,
                    detail="Receiver name must be between 2 and 120 characters.",
                )
            if payload.proof_type is None:
                raise HTTPException(
                    status_code=422,
                    detail="Proof type ('photo' or 'signature') is required.",
                )

            if (payload.lat is None) != (payload.lng is None):
                raise HTTPException(
                    status_code=422,
                    detail=(
                        "Both delivery latitude and longitude "
                        "must be provided together."
                    ),
                )
            if payload.lat is not None and payload.lng is not None:
                try:
                    validate_coordinates(payload.lat, payload.lng, label="delivery")
                except ValueError as exc:
                    raise HTTPException(status_code=422, detail=str(exc)) from exc

            existing_proof = await db.scalar(
                select(Proof.id).where(Proof.order_id == order.id).limit(1)
            )
            existing_invoice = await db.scalar(
                select(Invoice.id).where(Invoice.order_id == order.id).limit(1)
            )
            if existing_proof is not None or existing_invoice is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Delivery proof or invoice already exists for this order.",
                )

            written_proof_path = _store_proof_file(
                order_id=order.id,
                proof_type=payload.proof_type,
                proof_bytes=proof_bytes,
                proof_filename=proof_filename,
                proof_content_type=proof_content_type,
            )

            proof = Proof(
                order_id=order.id,
                receiver_name=receiver,
                file_path=str(written_proof_path),
                proof_type=payload.proof_type,
                lat=payload.lat,
                lng=payload.lng,
                delivered_at=now_utc,
            )
            db.add(proof)
            await db.flush()
            proof_id = proof.id

            settings_row = await get_settings(db)
            invoice_number = await generate_invoice_number(
                db,
                time_zone=settings_row.time_zone,
            )
            subtotal = _round_money(Decimal(order.total))
            tax_rate = Decimal(settings_row.tax_rate).quantize(
                TAX_RATE_QUANT, rounding=ROUND_HALF_UP
            )
            tax = _round_money(subtotal * tax_rate)
            final_total = _round_money(subtotal + tax)

            invoice = Invoice(
                number=invoice_number,
                order_id=order.id,
                subtotal=subtotal,
                tax_rate=tax_rate,
                tax=tax,
                total=final_total,
            )
            db.add(invoice)

            if order.driver_id is not None:
                driver_user, driver = await lock_user_and_driver(
                    db,
                    driver_id=order.driver_id,
                )
                if driver is not None:
                    release_driver_from_order(
                        driver,
                        driver_user,
                        now_utc=now_utc,
                    )
                    affected_driver_id = driver.id
                    affected_driver_name = (
                        (driver_user.full_name or driver_user.email.split("@", 1)[0])
                        if driver_user is not None
                        else None
                    )
                    affected_driver_status = driver.status.value

            order.status = OrderStatus.DELIVERED
            order.delivered_at = now_utc
            event_reason = payload.reason or f"Delivered to {receiver}."

        elif (old_status, new_status) == (
            OrderStatus.IN_TRANSIT,
            OrderStatus.FAILED,
        ):
            if not payload.reason:
                raise HTTPException(
                    status_code=422,
                    detail="Failure reason is required.",
                )
            if order.driver_id is not None:
                driver_user, driver = await lock_user_and_driver(
                    db,
                    driver_id=order.driver_id,
                )
                if driver is not None:
                    release_driver_from_order(
                        driver,
                        driver_user,
                        now_utc=now_utc,
                    )
                    affected_driver_id = driver.id
                    affected_driver_name = (
                        (driver_user.full_name or driver_user.email.split("@", 1)[0])
                        if driver_user is not None
                        else None
                    )
                    affected_driver_status = driver.status.value
            order.status = OrderStatus.FAILED
            order.failure_reason = payload.reason
            order.failed_at = now_utc

        elif (old_status, new_status) == (
            OrderStatus.FAILED,
            OrderStatus.PENDING,
        ):
            if order.retry_count >= MAX_RETRY_COUNT:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Maximum retry limit ({MAX_RETRY_COUNT}) reached "
                        "for this order."
                    ),
                )
            order.retry_count += 1
            order.status = OrderStatus.PENDING
            order.driver_id = None
            order.assigned_at = None
            order.accepted_at = None
            order.picked_up_at = None
            order.failed_at = None
            event_reason = (
                payload.reason
                or f"Order queued for retry #{order.retry_count}."
            )

        elif (old_status, new_status) == (
            OrderStatus.PENDING,
            OrderStatus.CANCELLED,
        ):
            if not payload.reason:
                raise HTTPException(
                    status_code=422,
                    detail="Cancellation reason is required.",
                )
            order.status = OrderStatus.CANCELLED

        elif (old_status, new_status) == (
            OrderStatus.ASSIGNED,
            OrderStatus.CANCELLED,
        ):
            if not payload.reason:
                raise HTTPException(
                    status_code=422,
                    detail="Cancellation reason is required.",
                )
            if order.driver_id is not None:
                driver_user, driver = await lock_user_and_driver(
                    db,
                    driver_id=order.driver_id,
                )
                if driver is not None:
                    release_driver_from_order(
                        driver,
                        driver_user,
                        now_utc=now_utc,
                    )
                    affected_driver_id = driver.id
                    affected_driver_name = (
                        (driver_user.full_name or driver_user.email.split("@", 1)[0])
                        if driver_user is not None
                        else None
                    )
                    affected_driver_status = driver.status.value
            order.accepted_at = None
            order.status = OrderStatus.CANCELLED

        order.version += 1

        event = OrderEvent(
            order_id=order.id,
            old_status=old_status,
            new_status=new_status,
            user_id=actor.id if actor is not None else None,
            reason=event_reason,
            event_at=now_utc,
        )
        db.add(event)
        await db.flush()

        new_snapshot = {
            "status": order.status.value,
            "driver_id": str(order.driver_id) if order.driver_id else None,
            "retry_count": order.retry_count,
            "failure_reason": order.failure_reason,
        }
        await record_audit_log(
            db,
            actor=actor,
            actor_role="system" if is_system and actor is None else None,
            module="Orders",
            action="STATUS_CHANGE",
            entity_type="order",
            entity_id=order.id,
            description=(
                f"Order {order.number} status changed from "
                f"{old_status.value} to {new_status.value}."
            ),
            old_values=old_snapshot,
            new_values=new_snapshot,
            ip_address=ip_address,
            request_id=request_id,
        )

        if new_status.value in NOTIFIABLE_ORDER_EVENTS:
            await queue_order_notification_in_session(
                db,
                order=order,
                event_type=new_status.value,
                order_event_id=event.id,
            )

        if order.driver_id is not None and driver_email is None:
            drv_row = (
                await db.execute(
                    select(
                        User.full_name,
                        User.email,
                        Driver.vehicle_type,
                        Driver.vehicle_no,
                    )
                    .join(User, Driver.user_id == User.id)
                    .where(Driver.id == order.driver_id)
                )
            ).one_or_none()
            if drv_row is not None:
                (
                    driver_full_name,
                    driver_email,
                    driver_vehicle_type,
                    driver_vehicle_no,
                ) = drv_row

        await db.commit()
        await db.refresh(order)

    except HTTPException:
        await db.rollback()
        if written_proof_path is not None:
            written_proof_path.unlink(missing_ok=True)
        raise
    except IntegrityError as exc:
        await db.rollback()
        if written_proof_path is not None:
            written_proof_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=409,
            detail="Order status update conflicted with an existing record.",
        ) from exc
    except DBAPIError as exc:
        await db.rollback()
        if written_proof_path is not None:
            written_proof_path.unlink(missing_ok=True)
        if is_concurrency_conflict_error(exc):
            raise HTTPException(
                status_code=409,
                detail="Order status update conflicted with a concurrent operation.",
            ) from exc
        raise
    except Exception:
        await db.rollback()
        if written_proof_path is not None:
            written_proof_path.unlink(missing_ok=True)
        raise

    broadcast_drv_id = affected_driver_id or order.driver_id
    broadcast_drv_name = affected_driver_name or (
        driver_full_name
        or (driver_email.split("@", 1)[0] if driver_email else None)
    )
    broadcast_drv_status = affected_driver_status
    if (
        (old_status, new_status) == (OrderStatus.PENDING, OrderStatus.ASSIGNED)
        and broadcast_drv_id is not None
    ):
        broadcast_drv_status = DriverStatus.BUSY.value

    await broadcast_order_status_changed(
        order_id=order.id,
        order_number=order.number,
        tracking_code=order.tracking_code,
        old_status=old_status.value,
        new_status=new_status.value,
        driver_id=broadcast_drv_id,
        driver_name=broadcast_drv_name,
        driver_status=broadcast_drv_status,
        event_at=now_utc,
    )

    base = _serialize_order_row(
        order,
        driver_full_name=driver_full_name,
        driver_email=driver_email,
        driver_vehicle_type=driver_vehicle_type,
        driver_vehicle_no=driver_vehicle_no,
    )
    return OrderStatusTransitionResponse(
        **base.model_dump(),
        invoice_number=invoice_number,
        proof_id=proof_id,
        event_id=event.id,
        assignment_mode=assignment_mode,
        selection_strategy=selection_strategy,
    )


async def _fetch_order_event_items(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
) -> list[OrderEventItem]:
    rows = (
        await db.execute(
            select(
                OrderEvent,
                User.full_name.label("actor_full_name"),
                User.email.label("actor_email"),
                User.role.label("actor_role"),
            )
            .outerjoin(User, OrderEvent.user_id == User.id)
            .where(OrderEvent.order_id == order_id)
            .order_by(
                OrderEvent.event_at.asc(),
                OrderEvent.created_at.asc(),
                OrderEvent.id.asc(),
            )
        )
    ).all()

    return [
        OrderEventItem(
            id=ev.id,
            order_id=ev.order_id,
            old_status=ev.old_status,
            new_status=ev.new_status,
            user_id=ev.user_id,
            actor_full_name=actor_full_name,
            actor_email=actor_email,
            actor_role=(
                actor_role.value if actor_role is not None else None
            ),
            reason=ev.reason,
            event_at=ev.event_at,
            created_at=ev.created_at,
        )
        for ev, actor_full_name, actor_email, actor_role in rows
    ]


async def get_order_detail(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    actor: User,
) -> OrderDetailResponse:
    """Return full order details, pricing/invoice, proof, driver, and history."""
    driver_user = aliased(User)
    archived_by_user = aliased(User)

    row = (
        await db.execute(
            select(
                Order,
                Driver,
                driver_user.full_name.label("driver_full_name"),
                driver_user.email.label("driver_email"),
                archived_by_user.full_name.label("archived_by_full_name"),
                archived_by_user.email.label("archived_by_email"),
                Invoice,
                Proof,
            )
            .outerjoin(Driver, Order.driver_id == Driver.id)
            .outerjoin(driver_user, Driver.user_id == driver_user.id)
            .outerjoin(archived_by_user, Order.archived_by_id == archived_by_user.id)
            .outerjoin(Invoice, Invoice.order_id == Order.id)
            .outerjoin(Proof, Proof.order_id == Order.id)
            .where(Order.id == order_id)
        )
    ).first()

    if row is None:
        raise HTTPException(status_code=404, detail="Order not found.")

    (
        order,
        driver,
        driver_full_name,
        driver_email,
        archived_by_full_name,
        archived_by_email,
        invoice,
        proof,
    ) = row

    if actor.role == UserRole.DRIVER:
        actor_driver_id = await db.scalar(
            select(Driver.id).where(Driver.user_id == actor.id).limit(1)
        )
        if actor_driver_id is None or order.driver_id != actor_driver_id:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to view this order.",
            )
    elif actor.role not in (UserRole.ADMIN, UserRole.DISPATCHER):
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to view order details.",
        )

    settings_row = await get_settings(db)
    events = await _fetch_order_event_items(db, order_id=order.id)

    base_amount = _round_money(Decimal(order.base_amount))
    distance_amount = _round_money(Decimal(order.distance_amount))
    weight_amount = _round_money(Decimal(order.weight_amount))

    if invoice is not None:
        subtotal = _round_money(Decimal(invoice.subtotal))
        tax_rate = Decimal(invoice.tax_rate).quantize(
            TAX_RATE_QUANT, rounding=ROUND_HALF_UP
        )
        tax_amount = _round_money(Decimal(invoice.tax))
        final_total = _round_money(Decimal(invoice.total))
        is_estimate = False
        pricing_source = "invoice"
    else:
        subtotal = _round_money(Decimal(order.total))
        tax_rate = Decimal(settings_row.tax_rate).quantize(
            TAX_RATE_QUANT, rounding=ROUND_HALF_UP
        )
        tax_amount = _round_money(subtotal * tax_rate)
        final_total = _round_money(subtotal + tax_amount)
        is_estimate = True
        pricing_source = "estimated_from_settings"

    pricing_detail = OrderPricingBreakdown(
        currency_code=settings_row.currency_code,
        distance_km=Decimal(order.distance_km).quantize(
            MONEY_QUANT, rounding=ROUND_HALF_UP
        ),
        base_amount=base_amount,
        distance_amount=distance_amount,
        weight_kg=Decimal(order.weight_kg).quantize(
            MONEY_QUANT, rounding=ROUND_HALF_UP
        ),
        weight_amount=weight_amount,
        subtotal=subtotal,
        tax_rate=tax_rate,
        tax_amount=tax_amount,
        final_total=final_total,
        is_estimate=is_estimate,
        pricing_source=pricing_source,
    )

    driver_detail: OrderDriverDetail | None = None
    if driver is not None and driver_email is not None:
        driver_detail = OrderDriverDetail(
            id=driver.id,
            user_id=driver.user_id,
            full_name=driver_full_name,
            email=driver_email,
            vehicle_type=driver.vehicle_type,
            vehicle_no=driver.vehicle_no,
            licence_no=driver.licence_no,
            status=driver.status,
            is_verified=driver.is_verified,
        )

    proof_detail: OrderProofDetail | None = None
    if proof is not None:
        ext = Path(proof.file_path).suffix.lstrip(".").lower() or None
        proof_detail = OrderProofDetail(
            id=proof.id,
            receiver_name=proof.receiver_name,
            proof_type=proof.proof_type,
            lat=proof.lat,
            lng=proof.lng,
            delivered_at=proof.delivered_at,
            created_at=proof.created_at,
            has_file=bool(proof.file_path),
            file_extension=ext,
        )

    invoice_detail: OrderInvoiceDetail | None = None
    if invoice is not None:
        invoice_detail = OrderInvoiceDetail(
            id=invoice.id,
            number=invoice.number,
            subtotal=_round_money(Decimal(invoice.subtotal)),
            tax_rate=Decimal(invoice.tax_rate).quantize(
                TAX_RATE_QUANT, rounding=ROUND_HALF_UP
            ),
            tax=_round_money(Decimal(invoice.tax)),
            total=_round_money(Decimal(invoice.total)),
            paid_at=invoice.paid_at,
            method=invoice.method,
            reference=invoice.reference,
            created_at=invoice.created_at,
        )

    base_response = _serialize_order_row(
        order,
        driver_full_name=driver_full_name,
        driver_email=driver_email,
        driver_vehicle_type=driver.vehicle_type if driver is not None else None,
        driver_vehicle_no=driver.vehicle_no if driver is not None else None,
        archived_by_full_name=archived_by_full_name,
        archived_by_email=archived_by_email,
    )

    return OrderDetailResponse(
        **base_response.model_dump(
            exclude={"tax_rate", "tax", "final_total"}
        ),
        tax_rate=tax_rate,
        tax=tax_amount,
        final_total=final_total,
        driver=driver_detail,
        pricing=pricing_detail,
        proof=proof_detail,
        invoice=invoice_detail,
        events=events,
    )


async def list_order_events(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    actor: User,
) -> OrderEventsResponse:
    order = await db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")

    if actor.role == UserRole.DRIVER:
        actor_driver_id = await db.scalar(
            select(Driver.id).where(Driver.user_id == actor.id).limit(1)
        )
        if actor_driver_id is None or order.driver_id != actor_driver_id:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to view this order's history.",
            )
    elif actor.role not in (UserRole.ADMIN, UserRole.DISPATCHER):
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to view order history.",
        )

    items = await _fetch_order_event_items(db, order_id=order.id)

    return OrderEventsResponse(
        order_id=order.id,
        order_number=order.number,
        current_status=order.status,
        items=items,
    )


async def update_order(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    payload: OrderUpdate,
    actor: User,
    distance_service: DistanceService | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> OrderResponse:
    """Update a Pending order with optimistic concurrency & server-side pricing."""
    try:
        order = await db.scalar(
            select(Order).where(Order.id == order_id).with_for_update()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")

        if order.archived_at is not None:
            raise HTTPException(
                status_code=409,
                detail="Archived orders cannot be edited.",
            )

        if order.status != OrderStatus.PENDING:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Only pending orders can be edited "
                    f"(current status: {order.status.value})."
                ),
            )

        if order.version != payload.expected_version:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Order was modified by another request. "
                    "Refresh and try again."
                ),
            )

        settings_row = await get_settings(db)
        fields_set = payload.model_fields_set

        old_snapshot = {
            "customer_name": order.customer_name,
            "customer_phone": order.customer_phone,
            "customer_email": order.customer_email,
            "pickup_address": order.pickup_address,
            "pickup_lat": str(order.pickup_lat),
            "pickup_lng": str(order.pickup_lng),
            "drop_address": order.drop_address,
            "drop_lat": str(order.drop_lat),
            "drop_lng": str(order.drop_lng),
            "category": order.category.value,
            "description": order.description,
            "weight_kg": str(order.weight_kg),
            "instructions": order.instructions,
            "distance_km": str(order.distance_km),
            "total": str(order.total),
        }

        if "customer_name" in fields_set and payload.customer_name is not None:
            order.customer_name = payload.customer_name

        if "customer_phone" in fields_set and payload.customer_phone is not None:
            try:
                normalized_phone = normalize_phone_number(
                    payload.customer_phone,
                    default_country_code=settings_row.country_code,
                )
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            if not normalized_phone:
                raise HTTPException(
                    status_code=422,
                    detail="Customer phone number is required.",
                )
            order.customer_phone = normalized_phone

        if "customer_email" in fields_set:
            order.customer_email = payload.customer_email

        if "pickup_address" in fields_set and payload.pickup_address is not None:
            order.pickup_address = payload.pickup_address

        if "drop_address" in fields_set and payload.drop_address is not None:
            order.drop_address = payload.drop_address

        if "category" in fields_set and payload.category is not None:
            order.category = payload.category

        if "description" in fields_set and payload.description is not None:
            order.description = payload.description

        if "instructions" in fields_set:
            order.instructions = payload.instructions

        coords_changed = False
        new_pickup_lat = order.pickup_lat
        new_pickup_lng = order.pickup_lng
        new_drop_lat = order.drop_lat
        new_drop_lng = order.drop_lng

        if payload.pickup_lat is not None and payload.pickup_lng is not None:
            if (
                payload.pickup_lat != order.pickup_lat
                or payload.pickup_lng != order.pickup_lng
            ):
                coords_changed = True
                new_pickup_lat = payload.pickup_lat
                new_pickup_lng = payload.pickup_lng

        if payload.drop_lat is not None and payload.drop_lng is not None:
            if (
                payload.drop_lat != order.drop_lat
                or payload.drop_lng != order.drop_lng
            ):
                coords_changed = True
                new_drop_lat = payload.drop_lat
                new_drop_lng = payload.drop_lng

        weight_changed = (
            payload.weight_kg is not None
            and payload.weight_kg != order.weight_kg
        )
        effective_weight = (
            payload.weight_kg
            if payload.weight_kg is not None
            else order.weight_kg
        )

        effective_distance_km = order.distance_km
        if coords_changed:
            svc = distance_service or build_distance_service()
            dist_result = await svc.calculate_distance(
                new_pickup_lat,
                new_pickup_lng,
                new_drop_lat,
                new_drop_lng,
            )
            effective_distance_km = dist_result.distance_km
            order.pickup_lat = new_pickup_lat
            order.pickup_lng = new_pickup_lng
            order.drop_lat = new_drop_lat
            order.drop_lng = new_drop_lng

        pricing = None
        if coords_changed or weight_changed:
            pricing = calculate_order_pricing(
                distance_km=effective_distance_km,
                weight_kg=effective_weight,
                settings_row=settings_row,
            )
            order.weight_kg = pricing.weight_kg
            order.distance_km = pricing.distance_km
            order.base_amount = pricing.base_amount
            order.distance_amount = pricing.distance_amount
            order.weight_amount = pricing.weight_amount
            order.total = pricing.subtotal

        new_snapshot = {
            "customer_name": order.customer_name,
            "customer_phone": order.customer_phone,
            "customer_email": order.customer_email,
            "pickup_address": order.pickup_address,
            "pickup_lat": str(order.pickup_lat),
            "pickup_lng": str(order.pickup_lng),
            "drop_address": order.drop_address,
            "drop_lat": str(order.drop_lat),
            "drop_lng": str(order.drop_lng),
            "category": order.category.value,
            "description": order.description,
            "weight_kg": str(order.weight_kg),
            "instructions": order.instructions,
            "distance_km": str(order.distance_km),
            "total": str(order.total),
        }

        if new_snapshot != old_snapshot:
            order.version += 1
            await record_audit_log(
                db,
                actor=actor,
                module="Orders",
                action="UPDATE",
                entity_type="order",
                entity_id=order.id,
                description=f"Edited pending order {order.number}.",
                old_values=old_snapshot,
                new_values=new_snapshot,
                ip_address=ip_address,
                request_id=request_id,
            )

        await db.commit()
        await db.refresh(order)

    except HTTPException:
        await db.rollback()
        raise
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Order update conflicted with an existing record.",
        ) from exc
    except Exception:
        await db.rollback()
        raise

    if pricing is None:
        pricing = calculate_order_pricing(
            distance_km=order.distance_km,
            weight_kg=order.weight_kg,
            settings_row=settings_row,
        )

    return _serialize_order_row(order).model_copy(
        update={
            "tax_rate": pricing.tax_rate,
            "tax": pricing.tax,
            "final_total": pricing.final_total,
        }
    )


async def archive_order(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    payload: OrderArchiveRequest | None = None,
    actor: User,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> OrderResponse:
    """Soft-archive a single Cancelled order without deleting any history."""
    try:
        order = await db.scalar(
            select(Order).where(Order.id == order_id).with_for_update()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")

        if order.archived_at is not None:
            raise HTTPException(
                status_code=409,
                detail="Order is already archived.",
            )

        if order.status != OrderStatus.CANCELLED:
            raise HTTPException(
                status_code=409,
                detail="Only cancelled orders can be archived.",
            )

        now_utc = datetime.now(timezone.utc)
        reason = payload.archive_reason if payload is not None else None

        order.archived_at = now_utc
        order.archived_by_id = actor.id
        order.archive_reason = reason
        order.version += 1

        await record_audit_log(
            db,
            actor=actor,
            module="Orders",
            action="ARCHIVE",
            entity_type="order",
            entity_id=order.id,
            description=f"Archived cancelled order {order.number}.",
            old_values={"archived_at": None, "archived_by_id": None},
            new_values={
                "archived_at": now_utc.isoformat(),
                "archived_by_id": str(actor.id),
                "archive_reason": reason,
            },
            ip_address=ip_address,
            request_id=request_id,
        )

        await db.commit()
        await db.refresh(order)
    except HTTPException:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        raise

    return _serialize_order_row(
        order,
        archived_by_full_name=actor.full_name,
        archived_by_email=actor.email,
    )


async def bulk_archive_orders(
    db: AsyncSession,
    *,
    payload: OrderBulkArchiveRequest,
    actor: User,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> OrderBulkArchiveResponse:
    """All-or-nothing transactional bulk archive for up to 100 Cancelled orders."""
    try:
        rows = (
            await db.execute(
                select(Order)
                .where(Order.id.in_(payload.order_ids))
                .order_by(Order.id.asc())
                .with_for_update()
            )
        ).scalars().all()

        if len(rows) != len(payload.order_ids):
            raise HTTPException(
                status_code=404,
                detail="One or more selected orders were not found.",
            )

        for order in rows:
            if order.archived_at is not None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Order {order.number} is already archived. "
                        "No orders were archived."
                    ),
                )
            if order.status != OrderStatus.CANCELLED:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Order {order.number} has status '{order.status.value}'. "
                        "Only cancelled orders can be archived."
                    ),
                )

        now_utc = datetime.now(timezone.utc)
        reason = payload.archive_reason
        orders_by_id = {order.id: order for order in rows}
        ordered_rows = [orders_by_id[oid] for oid in payload.order_ids]

        for order in ordered_rows:
            order.archived_at = now_utc
            order.archived_by_id = actor.id
            order.archive_reason = reason
            order.version += 1

            await record_audit_log(
                db,
                actor=actor,
                module="Orders",
                action="ARCHIVE",
                entity_type="order",
                entity_id=order.id,
                description=f"Bulk archived cancelled order {order.number}.",
                old_values={"archived_at": None, "archived_by_id": None},
                new_values={
                    "archived_at": now_utc.isoformat(),
                    "archived_by_id": str(actor.id),
                    "archive_reason": reason,
                    "bulk": True,
                },
                ip_address=ip_address,
                request_id=request_id,
            )

        await db.commit()
    except HTTPException:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        raise

    return OrderBulkArchiveResponse(
        archived_count=len(ordered_rows),
        archived_order_ids=[order.id for order in ordered_rows],
        archived_at=now_utc,
    )


async def restore_order(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    actor: User,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> OrderResponse:
    """Restore an archived order to active listing while keeping Cancelled status."""
    try:
        order = await db.scalar(
            select(Order).where(Order.id == order_id).with_for_update()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")

        if order.archived_at is None:
            raise HTTPException(
                status_code=409,
                detail="Order is not archived.",
            )

        old_snapshot = {
            "archived_at": order.archived_at.isoformat(),
            "archived_by_id": (
                str(order.archived_by_id) if order.archived_by_id else None
            ),
            "archive_reason": order.archive_reason,
        }

        order.archived_at = None
        order.archived_by_id = None
        order.archive_reason = None
        order.version += 1

        await record_audit_log(
            db,
            actor=actor,
            module="Orders",
            action="RESTORE",
            entity_type="order",
            entity_id=order.id,
            description=(
                f"Restored archived order {order.number} to active listing "
                f"(status remains {order.status.value})."
            ),
            old_values=old_snapshot,
            new_values={
                "archived_at": None,
                "archived_by_id": None,
                "archive_reason": None,
                "status": order.status.value,
            },
            ip_address=ip_address,
            request_id=request_id,
        )

        await db.commit()
        await db.refresh(order)
    except HTTPException:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        raise

    return _serialize_order_row(order)


COUNTRY_CALLING_TO_REGION_MAP: dict[str, list[str]] = {
    "+1": ["us", "ca"],
    "+44": ["gb"],
    "+61": ["au"],
    "+65": ["sg"],
    "+91": ["in"],
    "+971": ["ae"],
    "+49": ["de"],
    "+33": ["fr"],
    "+81": ["jp"],
}


async def get_location_config(db: AsyncSession) -> LocationConfigResponse:
    """Return non-sensitive regional restriction config from Settings."""
    settings_row = await get_settings(db)
    code = (settings_row.country_code or "+91").strip()
    region_codes = COUNTRY_CALLING_TO_REGION_MAP.get(code, [])
    return LocationConfigResponse(country_code=code, region_codes=region_codes)
