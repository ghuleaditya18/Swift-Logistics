from __future__ import annotations

from datetime import datetime, timezone
import math
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import case, func, or_, select, union
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.driver import Driver
from app.models.enums import DriverStatus, OrderStatus, VehicleType
from app.models.order import Order
from app.models.rating import Rating
from app.models.user import User
from app.schemas.drivers import (
    DriverListResponse,
    DriverPerformanceMetrics,
    DriverPerformanceResponse,
    DriverResponse,
    DriverSummary,
    DriverUpdate,
)
from app.services.audit_service import record_audit_log
from app.services.auth_service import revoke_user_refresh_tokens


def _serialize_driver_row(
    driver: Driver,
    user: User,
    *,
    has_active_order: bool,
) -> DriverResponse:
    return DriverResponse(
        id=driver.id,
        user_id=driver.user_id,
        full_name=user.full_name,
        email=user.email,
        is_active=user.is_active,
        vehicle_type=driver.vehicle_type,
        vehicle_no=driver.vehicle_no,
        licence_no=driver.licence_no,
        status=driver.status,
        is_verified=driver.is_verified,
        idle_since=driver.idle_since,
        has_active_order=has_active_order,
        created_at=driver.created_at,
        updated_at=driver.updated_at,
    )


def is_concurrency_conflict_error(exc: Exception) -> bool:
    """Return True for PostgreSQL deadlock (40P01) or serialization failure (40001)."""
    if not isinstance(exc, DBAPIError):
        return False
    pgcode = getattr(exc.orig, "pgcode", None)
    return pgcode in ("40P01", "40001")


async def lock_user_and_driver(
    db: AsyncSession,
    *,
    user_id: UUID | None = None,
    driver_id: UUID | None = None,
    skip_locked: bool = False,
) -> tuple[User | None, Driver | None]:
    """Acquire User then Driver row locks deterministically to prevent deadlocks."""
    if driver_id is not None:
        resolved_user_id = await db.scalar(
            select(Driver.user_id).where(Driver.id == driver_id)
        )
        if resolved_user_id is None:
            return None, None
        user = await db.scalar(
            select(User)
            .where(User.id == resolved_user_id)
            .with_for_update(skip_locked=skip_locked)
        )
        if user is None:
            return None, None
        driver = await db.scalar(
            select(Driver)
            .where(Driver.id == driver_id)
            .with_for_update(skip_locked=skip_locked)
        )
        return user, driver

    if user_id is not None:
        user = await db.scalar(
            select(User)
            .where(User.id == user_id)
            .with_for_update(skip_locked=skip_locked)
        )
        if user is None:
            return None, None
        driver = await db.scalar(
            select(Driver)
            .where(Driver.user_id == user.id)
            .with_for_update(skip_locked=skip_locked)
        )
        return user, driver

    return None, None


async def has_active_order(
    db: AsyncSession,
    driver_id: UUID,
    *,
    exclude_order_id: UUID | None = None,
) -> bool:
    """Return True when the driver holds an assigned or in-transit order."""
    stmt = select(Order.id).where(
        Order.driver_id == driver_id,
        Order.status.in_([OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT]),
    )
    if exclude_order_id is not None:
        stmt = stmt.where(Order.id != exclude_order_id)
    return bool(await db.scalar(stmt.limit(1)))


async def ensure_no_active_order_for_driver(
    db: AsyncSession,
    driver_id: UUID,
    *,
    detail: str,
) -> None:
    """Raise HTTP 409 when a driver has an assigned or in-transit order."""
    if await has_active_order(db, driver_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
        )


def set_driver_availability_status(
    driver: Driver,
    new_status: DriverStatus,
    *,
    now_utc: datetime | None = None,
    is_active: bool = True,
) -> None:
    """Update driver availability status while maintaining inactive and idle rules."""
    effective_status = (
        DriverStatus.OFFLINE
        if not is_active and new_status == DriverStatus.AVAILABLE
        else new_status
    )
    previous_status = driver.status
    driver.status = effective_status
    if effective_status == DriverStatus.AVAILABLE:
        if previous_status != DriverStatus.AVAILABLE:
            driver.idle_since = now_utc or datetime.now(timezone.utc)
    else:
        driver.idle_since = None


def release_driver_from_order(
    driver: Driver,
    driver_user: User | None,
    *,
    now_utc: datetime | None = None,
) -> None:
    """Return active busy driver to available without activating inactive ones."""
    user_active = bool(driver_user is not None and driver_user.is_active)
    if not user_active:
        set_driver_availability_status(
            driver,
            DriverStatus.OFFLINE,
            now_utc=now_utc,
            is_active=False,
        )
        return

    if driver.status == DriverStatus.BUSY:
        set_driver_availability_status(
            driver,
            DriverStatus.AVAILABLE,
            now_utc=now_utc,
            is_active=True,
        )


async def list_drivers(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    search: str | None = None,
    driver_status: DriverStatus | None = None,
    vehicle_type: VehicleType | None = None,
    is_verified: bool | None = None,
    is_active: bool | None = None,
) -> DriverListResponse:
    active_orders_subq = (
        select(Order.driver_id)
        .where(
            Order.driver_id.is_not(None),
            Order.status.in_([OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT]),
        )
        .group_by(Order.driver_id)
        .subquery()
    )

    base_query = (
        select(
            Driver,
            User,
            active_orders_subq.c.driver_id.is_not(None).label("has_active_order"),
        )
        .join(User, Driver.user_id == User.id)
        .outerjoin(active_orders_subq, Driver.id == active_orders_subq.c.driver_id)
    )

    if search:
        term = f"%{search.strip()}%"
        base_query = base_query.where(
            or_(
                User.full_name.ilike(term),
                User.email.ilike(term),
                Driver.vehicle_no.ilike(term),
                Driver.licence_no.ilike(term),
            )
        )

    if driver_status is not None:
        base_query = base_query.where(Driver.status == driver_status)

    if vehicle_type is not None:
        base_query = base_query.where(Driver.vehicle_type == vehicle_type)

    if is_verified is not None:
        base_query = base_query.where(Driver.is_verified.is_(is_verified))

    if is_active is not None:
        base_query = base_query.where(User.is_active.is_(is_active))

    total = await db.scalar(
        select(func.count()).select_from(base_query.subquery())
    ) or 0

    summary_row = (
        await db.execute(
            select(
                func.count(Driver.id).label("total_drivers"),
                func.count(
                    case((Driver.status == DriverStatus.AVAILABLE, 1), else_=None)
                ).label("available"),
                func.count(
                    case((Driver.status == DriverStatus.BUSY, 1), else_=None)
                ).label("busy"),
                func.count(
                    case((Driver.status == DriverStatus.OFFLINE, 1), else_=None)
                ).label("offline"),
                func.count(
                    case((Driver.is_verified.is_(True), 1), else_=None)
                ).label("verified"),
                func.count(
                    case((Driver.is_verified.is_(False), 1), else_=None)
                ).label("unverified"),
            )
        )
    ).mappings().one()

    rows = (
        await db.execute(
            base_query.order_by(
                func.coalesce(User.full_name, User.email).asc(),
                Driver.created_at.desc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    pages = max(1, math.ceil(total / page_size))

    return DriverListResponse(
        items=[
            _serialize_driver_row(driver, user, has_active_order=bool(has_active))
            for driver, user, has_active in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
        summary=DriverSummary(
            total_drivers=summary_row["total_drivers"] or 0,
            available=summary_row["available"] or 0,
            busy=summary_row["busy"] or 0,
            offline=summary_row["offline"] or 0,
            verified=summary_row["verified"] or 0,
            unverified=summary_row["unverified"] or 0,
        ),
    )


async def update_driver(
    db: AsyncSession,
    *,
    driver_id: UUID,
    payload: DriverUpdate,
    actor: User,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> DriverResponse:
    updates = payload.model_dump(exclude_unset=True)

    try:
        user, driver = await lock_user_and_driver(db, driver_id=driver_id)
        if driver is None or user is None:
            raise HTTPException(status_code=404, detail="Driver not found.")

        has_active = await has_active_order(db, driver.id)

        if has_active:
            if updates.get("is_active") is False:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot deactivate a driver with an active order.",
                )
            if updates.get("is_verified") is False:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot unverify a driver with an active order.",
                )
            if updates.get("status") == DriverStatus.AVAILABLE:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Cannot mark driver Available while assigned "
                        "to an active order."
                    ),
                )
            if updates.get("status") == DriverStatus.OFFLINE:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Cannot mark driver Offline while assigned "
                        "to an active order."
                    ),
                )

        if (
            updates.get("status") == DriverStatus.BUSY
            and driver.status != DriverStatus.BUSY
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Driver status 'busy' is managed automatically "
                    "by order assignment."
                ),
            )

        effective_is_active = (
            updates["is_active"]
            if updates.get("is_active") is not None
            else user.is_active
        )
        if (
            not effective_is_active
            and updates.get("status") == DriverStatus.AVAILABLE
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot mark an inactive driver as Available.",
            )

        old_snapshot = {
            "full_name": user.full_name,
            "email": user.email,
            "is_active": user.is_active,
            "licence_no": driver.licence_no,
            "vehicle_type": driver.vehicle_type.value,
            "vehicle_no": driver.vehicle_no,
            "status": driver.status.value,
            "is_verified": driver.is_verified,
        }

        if "full_name" in updates and updates["full_name"] is not None:
            user.full_name = updates["full_name"]
        if updates.get("email") is not None:
            user.email = str(updates["email"]).lower()
        if updates.get("is_active") is not None:
            user.is_active = updates["is_active"]
        if updates.get("licence_no") is not None:
            driver.licence_no = updates["licence_no"]
        if updates.get("vehicle_type") is not None:
            driver.vehicle_type = updates["vehicle_type"]
        if updates.get("vehicle_no") is not None:
            driver.vehicle_no = updates["vehicle_no"]
        if updates.get("status") is not None:
            set_driver_availability_status(
                driver,
                updates["status"],
                is_active=user.is_active,
            )
        elif user.is_active is False:
            set_driver_availability_status(
                driver,
                DriverStatus.OFFLINE,
                is_active=False,
            )
        if updates.get("is_verified") is not None:
            driver.is_verified = updates["is_verified"]

        if user.is_active is False:
            await revoke_user_refresh_tokens(db, user.id)

        new_snapshot = {
            "full_name": user.full_name,
            "email": user.email,
            "is_active": user.is_active,
            "licence_no": driver.licence_no,
            "vehicle_type": driver.vehicle_type.value,
            "vehicle_no": driver.vehicle_no,
            "status": driver.status.value,
            "is_verified": driver.is_verified,
        }

        changed_keys = [
            key
            for key in set(old_snapshot) | set(new_snapshot)
            if old_snapshot.get(key) != new_snapshot.get(key)
        ]

        subject_ref = (
            f"{user.full_name} ({user.email})" if user.full_name else user.email
        )

        non_status_sync_keys = [
            key for key in changed_keys if key != "status" or "status" in updates
        ]

        if non_status_sync_keys == ["is_active"]:
            audit_action = "ACTIVATE" if user.is_active else "DEACTIVATE"
            audit_desc = (
                f"Activated driver {subject_ref}."
                if user.is_active
                else f"Deactivated driver {subject_ref}."
            )
        else:
            audit_action = "UPDATE"
            audit_desc = f"Updated driver {subject_ref}."

        await record_audit_log(
            db,
            actor=actor,
            module="Drivers",
            action=audit_action,
            entity_type="driver",
            entity_id=driver.id,
            description=audit_desc,
            old_values=old_snapshot,
            new_values=new_snapshot,
            ip_address=ip_address,
            request_id=request_id,
        )

        await db.commit()
        await db.refresh(driver)
        await db.refresh(user)
    except HTTPException:
        await db.rollback()
        raise
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or driver licence number already exists.",
        ) from exc
    except DBAPIError as exc:
        await db.rollback()
        if is_concurrency_conflict_error(exc):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Driver update conflicted with a concurrent operation.",
            ) from exc
        raise
    except Exception:
        await db.rollback()
        raise

    if old_snapshot.get("status") != new_snapshot.get("status") or (
        old_snapshot.get("is_active") != new_snapshot.get("is_active")
    ):
        from app.services.tracking_service import broadcast_driver_status_changed

        await broadcast_driver_status_changed(
            driver_id=driver.id,
            driver_name=user.full_name or user.email.split("@", 1)[0],
            status=driver.status.value,
        )

    return _serialize_driver_row(driver, user, has_active_order=has_active)


async def get_driver_performance(
    db: AsyncSession,
    *,
    driver_id: UUID,
) -> DriverPerformanceResponse:
    """Compute DR-5 performance metrics for a driver using SQL aggregation.

    Failed-order attribution deduplicates by distinct order ID across:
      1. Current orders still in `failed` status assigned to this driver.
      2. Historical `failed -> pending` retry transitions recorded in
         `audit_log` where `old_values.driver_id` matches this driver.
    """
    exists_id = await db.scalar(
        select(Driver.id).where(Driver.id == driver_id).limit(1)
    )
    if exists_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Driver not found.",
        )

    driver_id_str = str(driver_id)

    current_failed_q = select(Order.id.label("order_id")).where(
        Order.driver_id == driver_id,
        Order.status == OrderStatus.FAILED,
    )
    historical_failed_q = (
        select(Order.id.label("order_id"))
        .join(AuditLog, AuditLog.entity_id == Order.id)
        .where(
            AuditLog.entity_type == "order",
            AuditLog.action == "STATUS_CHANGE",
            AuditLog.old_values["status"].astext == OrderStatus.FAILED.value,
            AuditLog.old_values["driver_id"].astext == driver_id_str,
        )
    )
    failed_orders_subq = union(current_failed_q, historical_failed_q).subquery()

    delivered_orders_sq = (
        select(func.count(func.distinct(Order.id)))
        .where(
            Order.driver_id == driver_id,
            Order.status == OrderStatus.DELIVERED,
        )
        .scalar_subquery()
    )

    avg_delivery_minutes_sq = (
        select(
            func.avg(
                func.extract("epoch", Order.delivered_at - Order.picked_up_at)
                / 60.0
            )
        )
        .where(
            Order.driver_id == driver_id,
            Order.status == OrderStatus.DELIVERED,
            Order.picked_up_at.is_not(None),
            Order.delivered_at.is_not(None),
            Order.delivered_at >= Order.picked_up_at,
        )
        .scalar_subquery()
    )

    avg_rating_sq = (
        select(func.avg(Rating.rating))
        .join(Order, Order.id == Rating.order_id)
        .where(
            Order.driver_id == driver_id,
            Order.status == OrderStatus.DELIVERED,
            Rating.rating.between(1, 5),
        )
        .scalar_subquery()
    )

    failed_count_sq = (
        select(func.count())
        .select_from(failed_orders_subq)
        .scalar_subquery()
    )

    row = (
        await db.execute(
            select(
                delivered_orders_sq.label("delivered_orders"),
                avg_delivery_minutes_sq.label("avg_delivery_minutes"),
                avg_rating_sq.label("avg_rating"),
                failed_count_sq.label("failed_orders"),
            )
        )
    ).mappings().one()

    delivered_orders = int(row["delivered_orders"] or 0)
    failed_orders = int(row["failed_orders"] or 0)
    completed_outcomes = delivered_orders + failed_orders

    success_rate = (
        round((delivered_orders / completed_outcomes) * 100.0, 2)
        if completed_outcomes > 0
        else None
    )
    average_rating = (
        round(float(row["avg_rating"]), 2)
        if row["avg_rating"] is not None
        else None
    )
    average_delivery_time_minutes = (
        round(float(row["avg_delivery_minutes"]), 2)
        if row["avg_delivery_minutes"] is not None
        else None
    )

    return DriverPerformanceResponse(
        driver_id=driver_id,
        performance=DriverPerformanceMetrics(
            delivered_orders=delivered_orders,
            failed_orders=failed_orders,
            success_rate=success_rate,
            average_rating=average_rating,
            average_delivery_time_minutes=average_delivery_time_minutes,
        ),
    )
