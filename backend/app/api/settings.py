from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.settings import SettingsResponse, SettingsUpdate
from app.services import settings_service
from app.services.audit_service import extract_request_metadata


router = APIRouter(
    prefix="/settings",
    tags=["Settings"],
)

admin_required = require_roles(UserRole.ADMIN)


@router.get(
    "",
    response_model=SettingsResponse,
)
async def get_settings(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(admin_required),
):
    return await settings_service.get_settings(db=db)


@router.put(
    "",
    response_model=SettingsResponse,
)
async def update_settings(
    payload: SettingsUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(admin_required),
):
    ip_address, request_id = extract_request_metadata(request)
    return await settings_service.update_settings(
        db=db,
        payload=payload,
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )
