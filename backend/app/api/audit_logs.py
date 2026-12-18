from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.audit import AuditLogListResponse
from app.services.audit_service import list_audit_logs

router = APIRouter(
    prefix="/api/audit-logs",
    tags=["Audit Logs"],
)


@router.get("", response_model=AuditLogListResponse)
async def get_audit_logs(
    user_id: UUID | None = Query(default=None),
    user_email: str | None = Query(default=None, max_length=255),
    action: str | None = Query(default=None, max_length=50),
    entity_type: str | None = Query(default=None, max_length=100),
    date_from: date | datetime | None = Query(default=None),
    date_to: date | datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await list_audit_logs(
        db,
        actor_user=current_user,
        user_id=user_id,
        user_email=user_email,
        action=action,
        entity_type=entity_type,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
