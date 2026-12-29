from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import math
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.driver import Driver
from app.models.enums import DriverStatus, OrderStatus, UserRole, VehicleType
from app.models.order import Order
from app.models.order_event import OrderEvent
from app.models.user import User
from app.providers.distance_provider import EARTH_RADIUS_KM, validate_coordinates
from app.schemas.orders import (
    OrderAssignRequest,
    OrderResponse,
    OrderStatusTransitionResponse,
)
from app.services.audit_service import record_audit_log
from app.services.drivers_service import (
    has_active_order,
    is_concurrency_conflict_error,
    lock_user_and_driver,
    set_driver_availability_status,
)
from app.services.notifications_service import (
    queue_order_notification_in_session,
)
from app.services.tracking_service import broadcast_order_status_changed


FRESH_LOCATION_MAX_AGE = timedelta(minutes=10)
ASSIGNMENT_ALLOWED_ROLES = frozenset({UserRole.ADMIN, UserRole.DISPATCHER})


@dataclass(frozen=True, slots=True)
class AssignedDriverMetadata:
    driver_full_name: str | None
    driver_email: str
    driver_vehicle_type: VehicleType
    driver_vehicle_no: str
    event_reason: str
    assignment_mode: Literal["manual", "automatic"]
    selection_strategy: str


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _haversine_straight_km(
    lat1: Decimal | float,
    lng1: Decimal | float,
    lat2: Decimal | float,
    lng2: Decimal | float,
) -> float:
    """Straight-line Haversine distance in km for deterministic proximity ranking."""
    r_lat1 = math.radians(float(lat1))
    r_lng1 = math.radians(float(lng1))
    r_lat2 = math.radians(float(lat2))
    r_lng2 = math.radians(float(lng2))

    dlat = r_lat2 - r_lat1
    dlng = r_lng2 - r_lng1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(r_lat1) * math.cos(r_lat2) * (math.sin(dlng / 2) ** 2)
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_KM * c


def _has_valid_fresh_location(driver: Driver, now_utc: datetime) -> bool:
    if (
        driver.last_lat is None
        or driver.last_lng is None
        or driver.last_seen_at is None
    ):
        return False

    seen_utc = _as_utc(driver.last_seen_at)
    if now_utc - seen_utc >= FRESH_LOCATION_MAX_AGE:
        return False

    try:
        validate_coordinates(driver.last_lat, driver.last_lng, label="driver")
    except ValueError:
        return False

    return True


def _idle_sort_key(driver: Driver) -> tuple[int, datetime, datetime, str]:
    """Longest-idle ordering: earliest idle_since first; NULL idle_since last.

    Historical drivers created before Phase 1 have idle_since = NULL (unknown
    baseline). Placing known idle_since timestamps ahead of NULL ensures newly
    tracked idle durations take deterministic precedence while still allowing
    legacy drivers to be selected deterministically by created_at, id.
    """
    has_idle = 0 if driver.idle_since is not None else 1
    idle_dt = (
        _as_utc(driver.idle_since)
        if driver.idle_since is not None
        else datetime.max.replace(tzinfo=timezone.utc)
    )
    created_dt = (
        _as_utc(driver.created_at)
        if driver.created_at is not None
        else datetime.max.replace(tzinfo=timezone.utc)
    )
    return (has_idle, idle_dt, created_dt, str(driver.id))


async def _validate_and_apply_locked_driver(
    db: AsyncSession,
    *,
    order: Order,
    driver: Driver,
    driver_user: User | None,
    now_utc: datetime,
    reason: str | None,
    assignment_mode: Literal["manual", "automatic"],
    selection_strategy: str,
    distance_km: float | None = None,
) -> AssignedDriverMetadata:
    if driver_user is None or not driver_user.is_active:
        raise HTTPException(
            status_code=409,
            detail="Selected driver account is inactive.",
        )
    if not driver.is_verified:
        raise HTTPException(
            status_code=409,
            detail="Selected driver is not verified.",
        )
    if driver.status != DriverStatus.AVAILABLE:
        raise HTTPException(
            status_code=409,
            detail=f"Selected driver is currently {driver.status.value}.",
        )

    if await has_active_order(
        db,
        driver.id,
        exclude_order_id=order.id,
    ):
        raise HTTPException(
            status_code=409,
            detail="Selected driver already has an active order.",
        )

    order.status = OrderStatus.ASSIGNED
    order.driver_id = driver.id
    order.assigned_at = now_utc
    set_driver_availability_status(
        driver,
        DriverStatus.BUSY,
        now_utc=now_utc,
        is_active=driver_user.is_active,
    )

    driver_label = driver_user.full_name or driver_user.email
    if reason:
        event_reason = reason
    elif assignment_mode == "automatic":
        if selection_strategy == "nearest_recent_location" and distance_km is not None:
            event_reason = (
                f"Auto-assigned to nearest eligible driver {driver_label} "
                f"({driver.vehicle_no}, {distance_km:.2f} km from pickup)."
            )
        else:
            event_reason = (
                f"Auto-assigned to longest-idle eligible driver {driver_label} "
                f"({driver.vehicle_no})."
            )
    else:
        event_reason = f"Assigned to driver {driver_label} ({driver.vehicle_no})."

    return AssignedDriverMetadata(
        driver_full_name=driver_user.full_name,
        driver_email=driver_user.email,
        driver_vehicle_type=driver.vehicle_type,
        driver_vehicle_no=driver.vehicle_no,
        event_reason=event_reason,
        assignment_mode=assignment_mode,
        selection_strategy=selection_strategy,
    )


async def assign_manual_driver_to_locked_order(
    db: AsyncSession,
    *,
    order: Order,
    driver_id: UUID,
    now_utc: datetime,
    reason: str | None = None,
) -> AssignedDriverMetadata:
    """Lock User -> Driver (Order already locked) and assign manually."""
    driver_user, driver = await lock_user_and_driver(
        db,
        driver_id=driver_id,
    )
    if driver is None:
        raise HTTPException(
            status_code=404,
            detail="Selected driver not found.",
        )
    return await _validate_and_apply_locked_driver(
        db,
        order=order,
        driver=driver,
        driver_user=driver_user,
        now_utc=now_utc,
        reason=reason,
        assignment_mode="manual",
        selection_strategy="manual",
    )


async def _list_ordered_auto_candidates(
    db: AsyncSession,
    *,
    order: Order,
    now_utc: datetime,
) -> list[tuple[UUID, str, float | None]]:
    """Return ordered (driver_id, strategy, distance_km) eligible candidates."""
    active_orders_subq = (
        select(Order.driver_id)
        .where(
            Order.driver_id.is_not(None),
            Order.status.in_([OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT]),
        )
        .subquery()
    )

    candidate_drivers = (
        await db.scalars(
            select(Driver)
            .join(User, Driver.user_id == User.id)
            .outerjoin(
                active_orders_subq,
                Driver.id == active_orders_subq.c.driver_id,
            )
            .where(
                User.is_active.is_(True),
                Driver.is_verified.is_(True),
                Driver.status == DriverStatus.AVAILABLE,
                active_orders_subq.c.driver_id.is_(None),
            )
        )
    ).all()

    fresh_entries: list[
        tuple[float, tuple[int, datetime, datetime, str], Driver]
    ] = []
    fallback_entries: list[
        tuple[tuple[int, datetime, datetime, str], Driver]
    ] = []

    for drv in candidate_drivers:
        idle_key = _idle_sort_key(drv)
        if _has_valid_fresh_location(drv, now_utc):
            dist_km = _haversine_straight_km(
                drv.last_lat,
                drv.last_lng,
                order.pickup_lat,
                order.pickup_lng,
            )
            fresh_entries.append((dist_km, idle_key, drv))
        else:
            fallback_entries.append((idle_key, drv))

    fresh_entries.sort(key=lambda item: (item[0], item[1]))
    fallback_entries.sort(key=lambda item: item[0])

    ordered: list[tuple[UUID, str, float | None]] = [
        (drv.id, "nearest_recent_location", dist_km)
        for dist_km, _, drv in fresh_entries
    ]
    ordered.extend(
        (drv.id, "longest_idle", None)
        for _, drv in fallback_entries
    )
    return ordered


async def assign_automatic_driver_to_locked_order(
    db: AsyncSession,
    *,
    order: Order,
    now_utc: datetime,
    reason: str | None = None,
) -> AssignedDriverMetadata:
    """Select and lock the best eligible driver following Order -> User -> Driver."""
    candidates = await _list_ordered_auto_candidates(
        db,
        order=order,
        now_utc=now_utc,
    )

    for candidate_driver_id, strategy, distance_km in candidates:
        driver_user, driver = await lock_user_and_driver(
            db,
            driver_id=candidate_driver_id,
            skip_locked=True,
        )
        if driver is None or driver_user is None:
            continue

        try:
            return await _validate_and_apply_locked_driver(
                db,
                order=order,
                driver=driver,
                driver_user=driver_user,
                now_utc=now_utc,
                reason=reason,
                assignment_mode="automatic",
                selection_strategy=strategy,
                distance_km=distance_km,
            )
        except HTTPException as exc:
            if exc.status_code == 409:
                # Candidate became unavailable while acquiring locks; try next.
                continue
            raise

    raise HTTPException(
        status_code=409,
        detail="No eligible available driver found for automatic assignment.",
    )


async def assign_driver(
    db: AsyncSession,
    *,
    order_id: UUID,
    payload: OrderAssignRequest,
    actor: User | None = None,
    is_system: bool = False,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> OrderStatusTransitionResponse:
    """Assign a driver (manual or automatic) in one atomic transaction."""
    if not is_system and actor is None:
        raise HTTPException(status_code=401, detail="Authentication required.")

    if (
        not is_system
        and actor is not None
        and actor.role not in ASSIGNMENT_ALLOWED_ROLES
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to assign drivers to orders.",
        )

    try:
        order = await db.scalar(
            select(Order).where(Order.id == order_id).with_for_update()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")

        if order.archived_at is not None:
            raise HTTPException(
                status_code=409,
                detail="Archived orders cannot be assigned.",
            )

        if (
            payload.expected_version is not None
            and order.version != payload.expected_version
        ):
            raise HTTPException(
                status_code=409,
                detail="Order was modified by another request. Refresh and try again.",
            )

        if order.status != OrderStatus.PENDING:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Cannot assign driver to order in '{order.status.value}' status."
                ),
            )

        now_utc = datetime.now(timezone.utc)
        old_snapshot = {
            "status": order.status.value,
            "driver_id": str(order.driver_id) if order.driver_id else None,
            "retry_count": order.retry_count,
            "failure_reason": order.failure_reason,
        }

        if payload.mode == "manual":
            if payload.driver_id is None:
                raise HTTPException(
                    status_code=422,
                    detail="driver_id is required when assignment mode is 'manual'.",
                )
            meta = await assign_manual_driver_to_locked_order(
                db,
                order=order,
                driver_id=payload.driver_id,
                now_utc=now_utc,
                reason=payload.reason,
            )
        else:
            meta = await assign_automatic_driver_to_locked_order(
                db,
                order=order,
                now_utc=now_utc,
                reason=payload.reason,
            )

        order.version += 1

        event = OrderEvent(
            order_id=order.id,
            old_status=OrderStatus.PENDING,
            new_status=OrderStatus.ASSIGNED,
            user_id=actor.id if actor is not None else None,
            reason=meta.event_reason,
            event_at=now_utc,
        )
        db.add(event)
        await db.flush()

        new_snapshot = {
            "status": order.status.value,
            "driver_id": str(order.driver_id) if order.driver_id else None,
            "retry_count": order.retry_count,
            "failure_reason": order.failure_reason,
            "assignment_mode": meta.assignment_mode,
            "selection_strategy": meta.selection_strategy,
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
                f"Order {order.number} status changed from pending to assigned."
            ),
            old_values=old_snapshot,
            new_values=new_snapshot,
            ip_address=ip_address,
            request_id=request_id,
        )

        await queue_order_notification_in_session(
            db,
            order=order,
            event_type=OrderStatus.ASSIGNED.value,
            order_event_id=event.id,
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
            detail="Driver assignment conflicted with an existing active assignment.",
        ) from exc
    except DBAPIError as exc:
        await db.rollback()
        if is_concurrency_conflict_error(exc):
            raise HTTPException(
                status_code=409,
                detail="Driver assignment conflicted with a concurrent operation.",
            ) from exc
        raise
    except Exception:
        await db.rollback()
        raise

    await broadcast_order_status_changed(
        order_id=order.id,
        order_number=order.number,
        tracking_code=order.tracking_code,
        old_status=OrderStatus.PENDING.value,
        new_status=order.status.value,
        driver_id=order.driver_id,
        driver_name=meta.driver_full_name or meta.driver_email.split("@", 1)[0],
        driver_status=DriverStatus.BUSY.value,
        event_at=now_utc,
    )

    base = OrderResponse.model_validate(order).model_copy(
        update={
            "driver_full_name": meta.driver_full_name,
            "driver_email": meta.driver_email,
            "driver_vehicle_type": meta.driver_vehicle_type,
            "driver_vehicle_no": meta.driver_vehicle_no,
        }
    )
    return OrderStatusTransitionResponse(
        **base.model_dump(),
        event_id=event.id,
        assignment_mode=meta.assignment_mode,
        selection_strategy=meta.selection_strategy,
    )
