from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.enums import DriverStatus, UserRole, VehicleType
from app.models.user import User
from app.schemas.drivers import (
    DriverListResponse,
    DriverPerformanceResponse,
    DriverResponse,
    DriverUpdate,
)
from app.services import drivers_service
from app.services.audit_service import extract_request_metadata

router = APIRouter(
    prefix="/drivers",
    tags=["Driver Management"],
)

staff_required = require_roles(UserRole.ADMIN, UserRole.DISPATCHER)
admin_required = require_roles(UserRole.ADMIN)


@router.get("", response_model=DriverListResponse)
async def get_drivers(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = Query(None, max_length=255),
    status: DriverStatus | None = Query(None),
    vehicle_type: VehicleType | None = Query(None),
    is_verified: bool | None = Query(None),
    is_active: bool | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    return await drivers_service.list_drivers(
        db=db,
        page=page,
        page_size=page_size,
        search=search,
        driver_status=status,
        vehicle_type=vehicle_type,
        is_verified=is_verified,
        is_active=is_active,
    )


@router.get("/{driver_id}/performance", response_model=DriverPerformanceResponse)
async def get_driver_performance(
    driver_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    return await drivers_service.get_driver_performance(
        db=db,
        driver_id=driver_id,
    )


@router.patch("/{driver_id}", response_model=DriverResponse)
async def patch_driver(
    driver_id: UUID,
    payload: DriverUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(admin_required),
):
    ip_address, request_id = extract_request_metadata(request)
    return await drivers_service.update_driver(
        db=db,
        driver_id=driver_id,
        payload=payload,
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )
