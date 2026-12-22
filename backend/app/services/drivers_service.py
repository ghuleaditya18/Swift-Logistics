from __future__ import annotations

import math
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.driver import Driver
from app.models.enums import DriverStatus, OrderStatus, VehicleType
from app.models.order import Order
from app.models.user import User
from app.schemas.drivers import (
    DriverListResponse,
    DriverResponse,
    DriverSummary,
    DriverUpdate,
)
from app.services.audit_service import record_audit_log
from app.services.users_service import revoke_user_refresh_tokens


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
        has_active_order=has_active_order,
        created_at=driver.created_at,
        updated_at=driver.updated_at,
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
    row = (
        await db.execute(
            select(Driver, User)
            .join(User, Driver.user_id == User.id)
            .where(Driver.id == driver_id)
            .with_for_update()
        )
    ).one_or_none()

    if row is None:
        raise HTTPException(status_code=404, detail="Driver not found.")

    driver, user = row

    has_active = bool(
        await db.scalar(
            select(Order.id)
            .where(
                Order.driver_id == driver.id,
                Order.status.in_([OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT]),
            )
            .limit(1)
        )
    )

    updates = payload.model_dump(exclude_unset=True)

    if has_active:
        if updates.get("is_active") is False:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot deactivate a driver with an active order.",
            )
        if updates.get("status") == DriverStatus.AVAILABLE:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Cannot mark driver Available while assigned "
                    "to an active order."
                ),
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

    try:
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
            driver.status = updates["status"]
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

        subject_ref = (
            f"{user.full_name} ({user.email})" if user.full_name else user.email
        )

        await record_audit_log(
            db,
            actor=actor,
            module="Drivers",
            action="UPDATE",
            entity_type="driver",
            entity_id=driver.id,
            description=f"Updated driver {subject_ref}.",
            old_values=old_snapshot,
            new_values=new_snapshot,
            ip_address=ip_address,
            request_id=request_id,
        )

        await db.commit()
        await db.refresh(driver)
        await db.refresh(user)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or driver licence number already exists.",
        ) from exc
    except Exception:
        await db.rollback()
        raise

    return _serialize_driver_row(driver, user, has_active_order=has_active)
