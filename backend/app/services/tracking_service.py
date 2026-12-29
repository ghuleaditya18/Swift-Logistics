from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import logging
import re
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.driver import Driver
from app.models.enums import DriverStatus, OrderStatus, UserRole
from app.models.location_point import LocationPoint
from app.models.order import Order
from app.models.order_event import OrderEvent
from app.models.user import User
from app.schemas.tracking import (
    DriverLocationSubmitRequest,
    DriverLocationSubmitResponse,
    LiveMapDriverItem,
    LiveMapOrderSummary,
    LiveMapSnapshotResponse,
    LiveMapSummary,
    LocationPointItem,
    OrderLocationHistoryResponse,
    PublicEtaInfo,
    PublicLocationPoint,
    PublicOrderTrackingResponse,
    PublicTimelineEvent,
    PublicWaypoint,
)
from app.services.drivers_service import is_concurrency_conflict_error
from app.services.eta_service import calculate_approximate_eta, estimate_eta
from app.services.realtime_manager import realtime_manager


logger = logging.getLogger("swift_logistics.tracking")

ACTIVE_JOB_STATUSES = (OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT)
TERMINAL_ORDER_STATUSES = (
    OrderStatus.DELIVERED,
    OrderStatus.FAILED,
    OrderStatus.CANCELLED,
)
DELAYED_LOCATION_SECONDS = 30
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"\+?\d[\d\s\-()]{6,}\d")


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def extract_driver_first_name(
    full_name: str | None,
) -> str | None:
    """Extract only the driver's first name for public tracking privacy."""
    if not full_name:
        return None
    cleaned = full_name.strip()
    if not cleaned:
        return None
    first = cleaned.split()[0].strip()
    return first[:60] if first else None


def _sanitize_public_location_label(address: str | None, fallback: str) -> str:
    """Remove accidental email/phone patterns from displayed pickup/drop labels."""
    if not address:
        return fallback
    sanitized = _EMAIL_RE.sub("", address)
    sanitized = _PHONE_RE.sub("", sanitized)
    sanitized = re.sub(r"\s{2,}", " ", sanitized).strip(" ,;-")
    return sanitized[:200] if sanitized else fallback


def compute_location_freshness(
    last_seen_at: datetime | None,
    *,
    now_utc: datetime | None = None,
    stale_threshold_seconds: int | None = None,
) -> tuple[str, int | None]:
    seen = _as_utc(last_seen_at)
    if seen is None:
        return "no_location", None
    now = now_utc or datetime.now(timezone.utc)
    age = max(0, int((now - seen).total_seconds()))
    stale_limit = stale_threshold_seconds or settings.LOCATION_STALE_SECONDS
    if age >= stale_limit:
        return "stale", age
    if age >= DELAYED_LOCATION_SECONDS:
        return "delayed", age
    return "fresh", age


async def get_order_expiry_timestamp(
    db: AsyncSession,
    order: Order,
) -> datetime | None:
    """Compute public tracking link expiry (7 days after terminal completion).

    - delivered: delivered_at + PUBLIC_TRACKING_EXPIRY_DAYS
    - failed: failed_at + PUBLIC_TRACKING_EXPIRY_DAYS
    - cancelled: latest 'cancelled' OrderEvent.event_at (fallback updated_at)
      + PUBLIC_TRACKING_EXPIRY_DAYS
    - non-terminal (pending, assigned, in_transit): None (does not expire)
    """
    if order.status not in TERMINAL_ORDER_STATUSES:
        return None

    terminal_at: datetime | None = None
    if order.status == OrderStatus.DELIVERED:
        terminal_at = _as_utc(order.delivered_at) or _as_utc(order.updated_at)
    elif order.status == OrderStatus.FAILED:
        terminal_at = _as_utc(order.failed_at) or _as_utc(order.updated_at)
    elif order.status == OrderStatus.CANCELLED:
        cancelled_event_at = await db.scalar(
            select(OrderEvent.event_at)
            .where(
                OrderEvent.order_id == order.id,
                OrderEvent.new_status == OrderStatus.CANCELLED,
            )
            .order_by(OrderEvent.event_at.desc())
            .limit(1)
        )
        terminal_at = _as_utc(cancelled_event_at) or _as_utc(order.updated_at)

    if terminal_at is None:
        return None

    return terminal_at + timedelta(days=settings.PUBLIC_TRACKING_EXPIRY_DAYS)


def _is_order_expired_from_timestamp(
    expires_at: datetime | None,
    *,
    now_utc: datetime | None = None,
) -> bool:
    if expires_at is None:
        return False
    now = now_utc or datetime.now(timezone.utc)
    return now >= _as_utc(expires_at)


async def record_driver_location(
    db: AsyncSession,
    *,
    actor: User,
    payload: DriverLocationSubmitRequest,
) -> DriverLocationSubmitResponse:
    """Persist an authenticated driver's location update and broadcast after commit."""
    if actor.role != UserRole.DRIVER:
        raise HTTPException(
            status_code=403,
            detail="Only drivers can submit live location updates.",
        )
    if not actor.is_active:
        raise HTTPException(
            status_code=403,
            detail="Inactive driver accounts cannot submit location updates.",
        )

    now_utc = datetime.now(timezone.utc)
    recorded_at = now_utc
    if payload.recorded_at is not None:
        client_ts = _as_utc(payload.recorded_at)
        # Reject absurdly future timestamps (>5 min ahead); otherwise clamp to now.
        if client_ts is not None and client_ts > now_utc + timedelta(minutes=5):
            raise HTTPException(
                status_code=422,
                detail="Location timestamp cannot be in the future.",
            )
        if client_ts is not None and client_ts >= now_utc - timedelta(minutes=5):
            recorded_at = client_ts

    lat_dec = Decimal(str(payload.lat)).quantize(Decimal("0.0000001"))
    lng_dec = Decimal(str(payload.lng)).quantize(Decimal("0.0000001"))
    accuracy_dec = (
        Decimal(str(payload.accuracy)).quantize(Decimal("0.01"))
        if payload.accuracy is not None
        else None
    )

    try:
        driver = await db.scalar(
            select(Driver)
            .where(Driver.user_id == actor.id)
            .with_for_update()
        )
        if driver is None:
            raise HTTPException(
                status_code=403,
                detail="Driver profile not found for this account.",
            )

        if payload.order_id is not None:
            order = await db.scalar(
                select(Order)
                .where(Order.id == payload.order_id)
                .with_for_update()
            )
            if order is None:
                raise HTTPException(status_code=404, detail="Order not found.")
            if order.driver_id != driver.id:
                raise HTTPException(
                    status_code=403,
                    detail=(
                        "You do not have permission to submit location "
                        "for this order."
                    ),
                )
            if order.archived_at is not None or order.status not in ACTIVE_JOB_STATUSES:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Location updates are only accepted for active "
                        "assigned or in-transit orders."
                    ),
                )
        else:
            order = await db.scalar(
                select(Order)
                .where(
                    Order.driver_id == driver.id,
                    Order.archived_at.is_(None),
                    Order.status.in_(ACTIVE_JOB_STATUSES),
                )
                .order_by(
                    (Order.status == OrderStatus.IN_TRANSIT).desc(),
                    Order.assigned_at.desc().nulls_last(),
                    Order.created_at.desc(),
                )
                .limit(1)
                .with_for_update()
            )
            if order is None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "No active assigned or in-transit order found "
                        "for this driver."
                    ),
                )

        # Deduplicate repeated frontend submissions (exact timestamp or rapid retry).
        dedupe_window = settings.LOCATION_DEDUPE_SECONDS
        latest_point = await db.scalar(
            select(LocationPoint)
            .where(
                LocationPoint.driver_id == driver.id,
                LocationPoint.order_id == order.id,
            )
            .order_by(LocationPoint.recorded_at.desc())
            .limit(1)
        )

        is_duplicate = False
        if latest_point is not None:
            latest_ts = _as_utc(latest_point.recorded_at)
            same_coords = (
                latest_point.lat == lat_dec and latest_point.lng == lng_dec
            )
            if latest_ts == recorded_at and same_coords:
                is_duplicate = True
            elif (
                dedupe_window > 0
                and latest_ts is not None
                and abs((recorded_at - latest_ts).total_seconds()) <= dedupe_window
                and same_coords
            ):
                is_duplicate = True

        if is_duplicate and latest_point is not None:
            await db.commit()
            return DriverLocationSubmitResponse(
                id=latest_point.id,
                driver_id=driver.id,
                order_id=order.id,
                order_number=order.number,
                order_status=order.status,
                lat=float(latest_point.lat),
                lng=float(latest_point.lng),
                accuracy=(
                    float(latest_point.accuracy)
                    if latest_point.accuracy is not None
                    else None
                ),
                recorded_at=_as_utc(latest_point.recorded_at) or recorded_at,
                deduplicated=True,
            )

        point = LocationPoint(
            driver_id=driver.id,
            order_id=order.id,
            lat=lat_dec,
            lng=lng_dec,
            accuracy=accuracy_dec,
            recorded_at=recorded_at,
        )
        db.add(point)

        # Only advance driver's latest position if this point is not older than current.
        current_last_seen = _as_utc(driver.last_seen_at)
        if current_last_seen is None or recorded_at >= current_last_seen:
            driver.last_lat = lat_dec
            driver.last_lng = lng_dec
            driver.last_seen_at = recorded_at

        await db.flush()

        response_data = DriverLocationSubmitResponse(
            id=point.id,
            driver_id=driver.id,
            order_id=order.id,
            order_number=order.number,
            order_status=order.status,
            lat=float(point.lat),
            lng=float(point.lng),
            accuracy=(
                float(point.accuracy) if point.accuracy is not None else None
            ),
            recorded_at=recorded_at,
            deduplicated=False,
        )

        # Capture values needed for post-commit broadcasts before closing txn.
        driver_display_name = actor.full_name or actor.email.split("@", 1)[0]
        driver_status_val = driver.status.value
        vehicle_type_val = driver.vehicle_type.value
        vehicle_no_val = driver.vehicle_no
        order_tracking_code = order.tracking_code
        order_status_enum = order.status
        drop_lat = order.drop_lat
        drop_lng = order.drop_lng

        await db.commit()

    except HTTPException:
        await db.rollback()
        raise
    except DBAPIError as exc:
        await db.rollback()
        if is_concurrency_conflict_error(exc):
            raise HTTPException(
                status_code=409,
                detail="Location update conflicted with a concurrent operation.",
            ) from exc
        raise
    except Exception:
        await db.rollback()
        raise

    # Broadcast ONLY after the database transaction commits.
    await _broadcast_location_update(
        driver_id=response_data.driver_id,
        driver_display_name=driver_display_name,
        driver_status=driver_status_val,
        vehicle_type=vehicle_type_val,
        vehicle_no=vehicle_no_val,
        order_id=response_data.order_id,
        order_number=response_data.order_number,
        order_status=order_status_enum,
        tracking_code=order_tracking_code,
        lat=response_data.lat,
        lng=response_data.lng,
        accuracy=response_data.accuracy,
        recorded_at=response_data.recorded_at,
        drop_lat=drop_lat,
        drop_lng=drop_lng,
    )

    return response_data


async def _broadcast_location_update(
    *,
    driver_id: UUID,
    driver_display_name: str,
    driver_status: str,
    vehicle_type: str,
    vehicle_no: str,
    order_id: UUID,
    order_number: str,
    order_status: OrderStatus,
    tracking_code: str,
    lat: float,
    lng: float,
    accuracy: float | None,
    recorded_at: datetime,
    drop_lat: Decimal | float | None,
    drop_lng: Decimal | float | None,
) -> None:
    try:
        recorded_iso = recorded_at.astimezone(timezone.utc).isoformat()
        staff_payload = {
            "order_id": str(order_id),
            "order_number": order_number,
            "order_status": order_status.value,
            "driver_id": str(driver_id),
            "driver_name": driver_display_name,
            "driver_status": driver_status,
            "vehicle_type": vehicle_type,
            "vehicle_no": vehicle_no,
            "lat": lat,
            "lng": lng,
            "accuracy": accuracy,
            "recorded_at": recorded_iso,
        }
        await realtime_manager.broadcast_staff(
            "driver.location_updated",
            staff_payload,
        )

        # Public channel receives driver coordinates ONLY while in transit.
        if order_status == OrderStatus.IN_TRANSIT:
            eta_est = calculate_approximate_eta(
                lat,
                lng,
                drop_lat,
                drop_lng,
                now_utc=recorded_at,
            )
            public_payload: dict[str, Any] = {
                "tracking_code": tracking_code,
                "status": order_status.value,
                "driver_location": {
                    "lat": lat,
                    "lng": lng,
                    "accuracy": accuracy,
                    "recorded_at": recorded_iso,
                },
                "eta": (
                    {
                        "distance_km": eta_est.distance_km,
                        "estimated_minutes": eta_est.estimated_minutes,
                        "estimated_arrival_at": (
                            eta_est.estimated_arrival_at.isoformat()
                        ),
                        "method": eta_est.method,
                        "is_approximate": eta_est.is_approximate,
                        "label": eta_est.label,
                    }
                    if eta_est is not None
                    else None
                ),
                "last_updated_at": recorded_iso,
            }
            await realtime_manager.broadcast_public(
                tracking_code,
                "driver.location_updated",
                public_payload,
            )
    except Exception:
        logger.exception("broadcast_location_update_failed order_id=%s", order_id)


async def broadcast_order_status_changed(
    *,
    order_id: UUID,
    order_number: str,
    tracking_code: str,
    old_status: str | None,
    new_status: str,
    driver_id: UUID | None = None,
    driver_name: str | None = None,
    driver_status: str | None = None,
    event_at: datetime | None = None,
) -> None:
    """Publish order status updates to staff and the order's public channel."""
    try:
        ts = (_as_utc(event_at) or datetime.now(timezone.utc)).isoformat()
        await realtime_manager.broadcast_staff(
            "order.status_changed",
            {
                "order_id": str(order_id),
                "order_number": order_number,
                "old_status": old_status,
                "status": new_status,
                "driver_id": str(driver_id) if driver_id else None,
                "driver_name": driver_name,
                "event_at": ts,
            },
        )
        if driver_id is not None and driver_status is not None:
            await realtime_manager.broadcast_staff(
                "driver.status_changed",
                {
                    "driver_id": str(driver_id),
                    "driver_name": driver_name,
                    "status": driver_status,
                    "order_id": str(order_id),
                    "order_number": order_number,
                    "event_at": ts,
                },
            )
        await realtime_manager.broadcast_public(
            tracking_code,
            "order.status_changed",
            {
                "tracking_code": tracking_code,
                "order_number": order_number,
                "status": new_status,
                "driver_first_name": extract_driver_first_name(driver_name),
                "event_at": ts,
                "last_updated_at": ts,
            },
        )
    except Exception:
        logger.exception("broadcast_order_status_failed order_id=%s", order_id)


async def broadcast_driver_status_changed(
    *,
    driver_id: UUID,
    driver_name: str | None,
    status: str,
    event_at: datetime | None = None,
) -> None:
    """Publish committed driver status changes strictly to staff clients."""
    try:
        ts = (_as_utc(event_at) or datetime.now(timezone.utc)).isoformat()
        await realtime_manager.broadcast_staff(
            "driver.status_changed",
            {
                "driver_id": str(driver_id),
                "driver_name": driver_name,
                "status": status,
                "event_at": ts,
            },
        )
    except Exception:
        logger.exception("broadcast_driver_status_failed driver_id=%s", driver_id)


async def get_live_map_snapshot(db: AsyncSession) -> LiveMapSnapshotResponse:
    """Return latest known positions and active job metadata for staff live map."""
    now_utc = datetime.now(timezone.utc)
    stale_threshold = settings.LOCATION_STALE_SECONDS

    active_orders = (
        await db.scalars(
            select(Order).where(
                Order.driver_id.is_not(None),
                Order.archived_at.is_(None),
                Order.status.in_(ACTIVE_JOB_STATUSES),
            )
        )
    ).all()
    order_by_driver: dict[UUID, Order] = {
        ord_obj.driver_id: ord_obj
        for ord_obj in active_orders
        if ord_obj.driver_id is not None
    }

    rows = (
        await db.execute(
            select(Driver, User)
            .join(User, Driver.user_id == User.id)
            .where(
                User.is_active.is_(True),
            )
            .order_by(func.coalesce(User.full_name, User.email).asc())
        )
    ).all()

    driver_ids = [drv.id for drv, _ in rows]
    accuracy_by_driver: dict[UUID, float | None] = {}
    if driver_ids:
        latest_points_subq = (
            select(
                LocationPoint.driver_id,
                LocationPoint.accuracy,
                func.row_number()
                .over(
                    partition_by=LocationPoint.driver_id,
                    order_by=LocationPoint.recorded_at.desc(),
                )
                .label("rn"),
            )
            .where(LocationPoint.driver_id.in_(driver_ids))
            .subquery()
        )
        acc_rows = (
            await db.execute(
                select(
                    latest_points_subq.c.driver_id,
                    latest_points_subq.c.accuracy,
                ).where(latest_points_subq.c.rn == 1)
            )
        ).all()
        accuracy_by_driver = {
            drv_id: float(acc) if acc is not None else None
            for drv_id, acc in acc_rows
        }

    items: list[LiveMapDriverItem] = []
    with_location = 0
    active_jobs = 0
    in_transit = 0
    stale_locations = 0
    no_location = 0

    for driver, user in rows:
        active_ord = order_by_driver.get(driver.id)
        is_relevant = (
            driver.status in (DriverStatus.AVAILABLE, DriverStatus.BUSY)
            or active_ord is not None
            or driver.last_lat is not None
        )
        if not is_relevant:
            continue

        freshness, age_seconds = compute_location_freshness(
            driver.last_seen_at,
            now_utc=now_utc,
            stale_threshold_seconds=stale_threshold,
        )
        has_coords = driver.last_lat is not None and driver.last_lng is not None
        if not has_coords:
            freshness = "no_location"
            age_seconds = None
            no_location += 1
        else:
            with_location += 1
            if freshness == "stale":
                stale_locations += 1

        order_summary: LiveMapOrderSummary | None = None
        if active_ord is not None:
            active_jobs += 1
            if active_ord.status == OrderStatus.IN_TRANSIT:
                in_transit += 1
            order_summary = LiveMapOrderSummary(
                id=active_ord.id,
                number=active_ord.number,
                tracking_code=active_ord.tracking_code,
                status=active_ord.status,
                pickup_address=active_ord.pickup_address,
                pickup_lat=float(active_ord.pickup_lat),
                pickup_lng=float(active_ord.pickup_lng),
                drop_address=active_ord.drop_address,
                drop_lat=float(active_ord.drop_lat),
                drop_lng=float(active_ord.drop_lng),
                assigned_at=_as_utc(active_ord.assigned_at),
                picked_up_at=_as_utc(active_ord.picked_up_at),
            )

        items.append(
            LiveMapDriverItem(
                driver_id=driver.id,
                driver_name=user.full_name or user.email.split("@", 1)[0],
                vehicle_type=driver.vehicle_type,
                vehicle_no=driver.vehicle_no,
                status=driver.status,
                is_verified=driver.is_verified,
                lat=float(driver.last_lat) if has_coords else None,
                lng=float(driver.last_lng) if has_coords else None,
                accuracy=accuracy_by_driver.get(driver.id) if has_coords else None,
                last_seen_at=_as_utc(driver.last_seen_at) if has_coords else None,
                freshness=freshness,
                age_seconds=age_seconds,
                active_order=order_summary,
            )
        )

    return LiveMapSnapshotResponse(
        generated_at=now_utc,
        stale_threshold_seconds=stale_threshold,
        summary=LiveMapSummary(
            total_drivers=len(items),
            with_location=with_location,
            active_jobs=active_jobs,
            in_transit=in_transit,
            stale_locations=stale_locations,
            no_location=no_location,
        ),
        items=items,
    )


async def get_order_location_history(
    db: AsyncSession,
    *,
    order_id: UUID,
    limit: int = 500,
) -> OrderLocationHistoryResponse:
    """Return historical location points for an order (staff only)."""
    order = await db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")

    points = (
        await db.scalars(
            select(LocationPoint)
            .where(LocationPoint.order_id == order_id)
            .order_by(LocationPoint.recorded_at.asc())
            .limit(limit)
        )
    ).all()

    items = [
        LocationPointItem(
            id=pt.id,
            driver_id=pt.driver_id,
            order_id=pt.order_id,
            lat=float(pt.lat),
            lng=float(pt.lng),
            accuracy=float(pt.accuracy) if pt.accuracy is not None else None,
            recorded_at=_as_utc(pt.recorded_at) or pt.recorded_at,
        )
        for pt in points
    ]
    return OrderLocationHistoryResponse(
        order_id=order.id,
        order_number=order.number,
        items=items,
        total=len(items),
    )


async def resolve_public_tracking_order(
    db: AsyncSession,
    *,
    code: str,
    now_utc: datetime | None = None,
) -> tuple[Order, datetime | None, bool]:
    """Look up order by tracking code and return (order, expires_at, is_expired)."""
    clean_code = (code or "").strip()
    if not clean_code or len(clean_code) < 16 or len(clean_code) > 64:
        return None, None, False  # type: ignore[return-value]

    order = await db.scalar(
        select(Order).where(Order.tracking_code == clean_code).limit(1)
    )
    if order is None:
        return None, None, False  # type: ignore[return-value]

    expires_at = await get_order_expiry_timestamp(db, order)
    expired = _is_order_expired_from_timestamp(expires_at, now_utc=now_utc)
    return order, expires_at, expired


async def get_public_tracking_payload(
    db: AsyncSession,
    *,
    code: str,
    use_external_eta: bool = True,
) -> PublicOrderTrackingResponse:
    """Build privacy-restricted public tracking payload or raise 404/410."""
    now_utc = datetime.now(timezone.utc)
    order, expires_at, is_expired = await resolve_public_tracking_order(
        db,
        code=code,
        now_utc=now_utc,
    )
    if order is None:
        raise HTTPException(
            status_code=404,
            detail="Tracking link not found.",
        )
    if is_expired:
        raise HTTPException(
            status_code=410,
            detail=(
                "This tracking link has expired. Tracking links remain active "
                f"for {settings.PUBLIC_TRACKING_EXPIRY_DAYS} days after "
                "order completion."
            ),
        )

    driver_first_name: str | None = None
    driver_location: PublicLocationPoint | None = None
    eta_info: PublicEtaInfo | None = None
    last_updated_at = _as_utc(order.updated_at) or now_utc

    if order.driver_id is not None and order.status in (
        OrderStatus.ASSIGNED,
        OrderStatus.IN_TRANSIT,
        OrderStatus.DELIVERED,
    ):
        drv_row = (
            await db.execute(
                select(Driver, User)
                .join(User, Driver.user_id == User.id)
                .where(Driver.id == order.driver_id)
                .limit(1)
            )
        ).first()
        if drv_row is not None:
            driver, driver_user = drv_row
            driver_first_name = extract_driver_first_name(driver_user.full_name)

            # Driver live coordinates are exposed ONLY while order is in transit.
            if (
                order.status == OrderStatus.IN_TRANSIT
                and driver.last_lat is not None
                and driver.last_lng is not None
                and driver.last_seen_at is not None
            ):
                seen_utc = _as_utc(driver.last_seen_at) or now_utc
                latest_pt_acc = await db.scalar(
                    select(LocationPoint.accuracy)
                    .where(
                        LocationPoint.order_id == order.id,
                        LocationPoint.driver_id == driver.id,
                    )
                    .order_by(LocationPoint.recorded_at.desc())
                    .limit(1)
                )
                driver_location = PublicLocationPoint(
                    lat=float(driver.last_lat),
                    lng=float(driver.last_lng),
                    accuracy=(
                        float(latest_pt_acc)
                        if latest_pt_acc is not None
                        else None
                    ),
                    recorded_at=seen_utc,
                )
                if seen_utc > last_updated_at:
                    last_updated_at = seen_utc

                eta_est = await estimate_eta(
                    driver.last_lat,
                    driver.last_lng,
                    order.drop_lat,
                    order.drop_lng,
                    use_external_provider=use_external_eta,
                    now_utc=now_utc,
                )
                if eta_est is not None:
                    eta_info = PublicEtaInfo(
                        distance_km=eta_est.distance_km,
                        estimated_minutes=eta_est.estimated_minutes,
                        estimated_arrival_at=eta_est.estimated_arrival_at,
                        method=eta_est.method,
                        is_approximate=eta_est.is_approximate,
                        label=eta_est.label,
                    )

    # Minimal status timeline — strictly status + timestamp (no reasons, notes, actors).
    raw_events = (
        await db.execute(
            select(OrderEvent.old_status, OrderEvent.new_status, OrderEvent.event_at)
            .where(OrderEvent.order_id == order.id)
            .order_by(OrderEvent.event_at.asc())
        )
    ).all()

    timeline: list[PublicTimelineEvent] = []
    for old_st, new_st, ev_at in raw_events:
        if old_st is not None and old_st == new_st:
            # Skip internal acknowledgement updates like ASSIGNED->ASSIGNED accept.
            continue
        ts = _as_utc(ev_at) or now_utc
        timeline.append(PublicTimelineEvent(status=new_st, event_at=ts))
        if ts > last_updated_at:
            last_updated_at = ts

    return PublicOrderTrackingResponse(
        tracking_code=order.tracking_code,
        order_number=order.number,
        status=order.status,
        driver_first_name=driver_first_name,
        driver_location=driver_location,
        pickup=PublicWaypoint(
            label=_sanitize_public_location_label(
                order.pickup_address,
                "Pickup Location",
            ),
            lat=float(order.pickup_lat),
            lng=float(order.pickup_lng),
        ),
        drop=PublicWaypoint(
            label=_sanitize_public_location_label(
                order.drop_address,
                "Delivery Location",
            ),
            lat=float(order.drop_lat),
            lng=float(order.drop_lng),
        ),
        eta=eta_info,
        timeline=timeline,
        last_updated_at=last_updated_at,
        expires_at=expires_at,
        is_expired=False,
    )


async def cleanup_expired_location_points(
    db: AsyncSession,
    *,
    retention_days: int | None = None,
    batch_size: int | None = None,
) -> int:
    """Delete location_points older than retention_days in bounded batches."""
    days = (
        retention_days
        if retention_days is not None
        else settings.LOCATION_RETENTION_DAYS
    )
    limit = (
        batch_size
        if batch_size is not None
        else settings.WORKER_LOCATION_CLEANUP_BATCH_SIZE
    )
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    total_deleted = 0

    while True:
        ids_subq = (
            select(LocationPoint.id)
            .where(LocationPoint.recorded_at < cutoff)
            .order_by(LocationPoint.recorded_at.asc())
            .limit(limit)
        )
        result = await db.execute(
            delete(LocationPoint).where(LocationPoint.id.in_(ids_subq))
        )
        deleted_now = result.rowcount or 0
        await db.commit()
        total_deleted += deleted_now
        if deleted_now < limit:
            break

    return total_deleted
