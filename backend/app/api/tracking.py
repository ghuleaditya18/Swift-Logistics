from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.tracking import (
    DriverLocationSubmitRequest,
    DriverLocationSubmitResponse,
    LiveMapSnapshotResponse,
    OrderLocationHistoryResponse,
    PublicOrderTrackingResponse,
)
from app.services import tracking_service
from app.services.rate_limiter import public_tracking_rate_limiter


router = APIRouter(tags=["Live Tracking"])

driver_required = require_roles(UserRole.DRIVER)
staff_required = require_roles(UserRole.ADMIN, UserRole.DISPATCHER)


@router.post(
    "/driver/location",
    response_model=DriverLocationSubmitResponse,
)
async def submit_driver_location(
    payload: DriverLocationSubmitRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(driver_required),
):
    return await tracking_service.record_driver_location(
        db=db,
        actor=current_user,
        payload=payload,
    )


@router.get(
    "/live-map/snapshot",
    response_model=LiveMapSnapshotResponse,
)
async def get_live_map_snapshot(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    return await tracking_service.get_live_map_snapshot(db=db)


@router.get(
    "/orders/{order_id}/locations",
    response_model=OrderLocationHistoryResponse,
)
async def get_order_locations(
    order_id: UUID,
    limit: int = Query(500, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    return await tracking_service.get_order_location_history(
        db=db,
        order_id=order_id,
        limit=limit,
    )


@router.get(
    "/public/track/{code}",
    response_model=PublicOrderTrackingResponse,
)
async def get_public_order_tracking(
    code: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    await public_tracking_rate_limiter.enforce(request)
    return await tracking_service.get_public_tracking_payload(
        db=db,
        code=code,
        use_external_eta=True,
    )
