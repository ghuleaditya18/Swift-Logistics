from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.audit_log import AuditLogListResponse
from app.services import audit_service


router = APIRouter(
    tags=["Audit Log"],
)

admin_required = require_roles(UserRole.ADMIN)


@router.get(
    "/audit-logs",
    response_model=AuditLogListResponse,
)
@router.get(
    "/audit-log",
    response_model=AuditLogListResponse,
    include_in_schema=False,
)
async def get_audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    action: str | None = Query(None, max_length=30),
    module: str | None = Query(None, max_length=50),
    entity_type: str | None = Query(None, max_length=50),
    user_id: UUID | None = Query(None),
    days: int | None = Query(None, ge=1, le=3650),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    search: str | None = Query(None, max_length=255),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(admin_required),
):
    return await audit_service.list_audit_logs(
        db=db,
        page=page,
        page_size=page_size,
        action=action,
        module=module,
        entity_type=entity_type,
        user_id=user_id,
        days=days,
        from_date=from_date,
        to_date=to_date,
        search=search,
    )
