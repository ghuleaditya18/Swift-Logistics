from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.notifications import (
    NotificationChannel,
    NotificationItem,
    NotificationListResponse,
    NotificationResendRequest,
    NotificationStatus,
)
from app.services import notifications_service


router = APIRouter(
    prefix="/notifications",
    tags=["Notifications"],
)

staff_required = require_roles(UserRole.ADMIN, UserRole.DISPATCHER)


@router.get("", response_model=NotificationListResponse)
async def list_notifications(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: NotificationStatus | None = Query(None),
    channel: NotificationChannel | None = Query(None),
    search: str | None = Query(None, max_length=255),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    return await notifications_service.list_notifications(
        db,
        page=page,
        page_size=page_size,
        status=status,
        channel=channel,
        search=search,
    )


@router.get("/{notification_id}", response_model=NotificationItem)
async def get_notification(
    notification_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    return await notifications_service.get_notification(
        db,
        notification_id=notification_id,
    )


@router.post("/{notification_id}/resend", response_model=NotificationItem)
async def resend_notification(
    notification_id: UUID,
    request: Request,
    payload: NotificationResendRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    ip_address = request.client.host if request.client else None
    request_id = request.headers.get("X-Request-ID")
    return await notifications_service.resend_notification(
        db,
        notification_id=notification_id,
        actor=current_user,
        reason=payload.reason if payload is not None else None,
        ip_address=ip_address,
        request_id=request_id,
    )
