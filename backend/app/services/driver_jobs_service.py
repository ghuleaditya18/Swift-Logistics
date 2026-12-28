from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import case, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.driver import Driver
from app.models.enums import OrderStatus, UserRole
from app.models.order import Order
from app.models.order_event import OrderEvent
from app.models.user import User
from app.schemas.driver_jobs import (
    DriverJobActionRequest,
    DriverJobDetailResponse,
    DriverJobItem,
    DriverJobsResponse,
    DriverProfileSummary,
)
from app.services.audit_service import record_audit_log
from app.services.drivers_service import is_concurrency_conflict_error
from app.services.orders_service import _fetch_order_event_items


ACTIVE_DRIVER_JOB_STATUSES = (
    OrderStatus.ASSIGNED,
    OrderStatus.IN_TRANSIT,
)


async def _get_authenticated_driver_profile(
    db: AsyncSession,
    *,
    actor: User,
) -> tuple[Driver | None, DriverProfileSummary | None]:
    if actor.role != UserRole.DRIVER:
        raise HTTPException(
            status_code=403,
            detail="Only drivers can access driver job endpoints.",
        )

    row = (
        await db.execute(
            select(Driver, User)
            .join(User, Driver.user_id == User.id)
            .where(Driver.user_id == actor.id)
            .limit(1)
        )
    ).first()

    if row is None:
        return None, None

    driver, user = row
    profile = DriverProfileSummary(
        id=driver.id,
        user_id=driver.user_id,
        full_name=user.full_name,
        email=user.email,
        vehicle_type=driver.vehicle_type,
        vehicle_no=driver.vehicle_no,
        licence_no=driver.licence_no,
        status=driver.status,
        is_verified=driver.is_verified,
    )
    return driver, profile


async def list_driver_jobs(
    db: AsyncSession,
    *,
    actor: User,
) -> DriverJobsResponse:
    driver, profile = await _get_authenticated_driver_profile(db, actor=actor)
    if driver is None:
        return DriverJobsResponse(driver=None, items=[], total=0)

    status_priority = case(
        (Order.status == OrderStatus.IN_TRANSIT, 0),
        else_=1,
    )

    orders = (
        await db.scalars(
            select(Order)
            .where(
                Order.driver_id == driver.id,
                Order.archived_at.is_(None),
                Order.status.in_(ACTIVE_DRIVER_JOB_STATUSES),
            )
            .order_by(
                status_priority.asc(),
                Order.assigned_at.asc().nulls_last(),
                Order.created_at.asc(),
            )
        )
    ).all()

    items = [DriverJobItem.model_validate(ord_obj) for ord_obj in orders]
    return DriverJobsResponse(
        driver=profile,
        items=items,
        total=len(items),
    )


async def get_driver_job_detail(
    db: AsyncSession,
    *,
    order_id: UUID,
    actor: User,
) -> DriverJobDetailResponse:
    driver, profile = await _get_authenticated_driver_profile(db, actor=actor)
    order = await db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")

    if driver is None or order.driver_id != driver.id:
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to access this job.",
        )

    events = await _fetch_order_event_items(db, order_id=order.id)
    base = DriverJobItem.model_validate(order)
    return DriverJobDetailResponse(
        **base.model_dump(),
        driver=profile,
        events=events,
    )


async def accept_driver_job(
    db: AsyncSession,
    *,
    order_id: UUID,
    actor: User,
    payload: DriverJobActionRequest | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> DriverJobDetailResponse:
    driver, profile = await _get_authenticated_driver_profile(db, actor=actor)
    if driver is None:
        raise HTTPException(
            status_code=403,
            detail="Driver profile not found for this account.",
        )

    try:
        order = await db.scalar(
            select(Order).where(Order.id == order_id).with_for_update()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")

        if order.driver_id != driver.id:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to accept this job.",
            )

        if order.archived_at is not None:
            raise HTTPException(
                status_code=409,
                detail="Archived orders cannot be accepted.",
            )

        if (
            payload is not None
            and payload.expected_version is not None
            and order.version != payload.expected_version
        ):
            raise HTTPException(
                status_code=409,
                detail="Order was modified by another request. Refresh and try again.",
            )

        if order.status != OrderStatus.ASSIGNED:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Only assigned jobs can be accepted "
                    f"(current status: '{order.status.value}')."
                ),
            )

        if order.accepted_at is not None:
            raise HTTPException(
                status_code=409,
                detail="This job has already been accepted.",
            )

        now_utc = datetime.now(timezone.utc)
        order.accepted_at = now_utc
        order.version += 1

        event_reason = (
            payload.reason
            if payload is not None and payload.reason
            else "Job accepted by driver."
        )
        event = OrderEvent(
            order_id=order.id,
            old_status=OrderStatus.ASSIGNED,
            new_status=OrderStatus.ASSIGNED,
            user_id=actor.id,
            reason=event_reason,
            event_at=now_utc,
        )
        db.add(event)
        await db.flush()

        await record_audit_log(
            db,
            actor=actor,
            module="Orders",
            action="ACCEPT",
            entity_type="order",
            entity_id=order.id,
            description=f"Driver accepted assigned order {order.number}.",
            old_values={"accepted_at": None},
            new_values={"accepted_at": now_utc.isoformat()},
            ip_address=ip_address,
            request_id=request_id,
        )

        await db.commit()
        await db.refresh(order)

    except HTTPException:
        await db.rollback()
        raise
    except DBAPIError as exc:
        await db.rollback()
        if is_concurrency_conflict_error(exc):
            raise HTTPException(
                status_code=409,
                detail="Job acceptance conflicted with a concurrent update.",
            ) from exc
        raise
    except Exception:
        await db.rollback()
        raise

    events = await _fetch_order_event_items(db, order_id=order.id)
    base = DriverJobItem.model_validate(order)
    return DriverJobDetailResponse(
        **base.model_dump(),
        driver=profile,
        events=events,
    )
