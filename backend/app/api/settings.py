from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_roles
from app.database import get_db
from app.models.user import User, UserRole
from app.schemas.settings import SettingsResponse, SettingsUpdateRequest
from app.services.settings_service import get_settings, update_settings

router = APIRouter(
    prefix="/api/settings",
    tags=["Settings"],
)


@router.get("", response_model=SettingsResponse)
async def read_settings(
    _: User = Depends(require_roles(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    return await get_settings(db)


@router.patch("", response_model=SettingsResponse)
async def patch_settings(
    payload: SettingsUpdateRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    return await update_settings(db, payload, current_user)
