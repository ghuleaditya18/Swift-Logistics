from __future__ import annotations

from datetime import datetime, timezone
import math
import secrets
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import OrderStatus
from app.models.order import Order
from app.models.order_event import OrderEvent
from app.models.user import User
from app.providers.distance_provider import DistanceService, build_distance_service
from app.schemas.orders import (
    CustomerLookupResponse,
    LocationConfigResponse,
    OrderCreate,
    OrderListResponse,
    OrderQuoteRequest,
    OrderQuoteResponse,
    OrderResponse,
)
from app.schemas.settings import normalize_phone_number
from app.services.audit_service import record_audit_log
from app.services.pricing_service import (
    calculate_order_pricing,
    quote_order_pricing,
)
from app.services.settings_service import get_settings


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
    dist_result = await svc.calculate_distance(
        payload.pickup_lat,
        payload.pickup_lng,
        payload.drop_lat,
        payload.drop_lng,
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
                str(payload.customer_email)
                if payload.customer_email
                else None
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
            reason="Order created.",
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
            description=f"Created order {order.number} ({order.customer_name}).",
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


async def list_orders(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
) -> OrderListResponse:
    total = await db.scalar(select(func.count(Order.id))) or 0
    pages = max(1, math.ceil(total / page_size))

    rows = (
        await db.execute(
            select(Order)
            .order_by(Order.created_at.desc(), Order.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    return OrderListResponse(
        items=[OrderResponse.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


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
