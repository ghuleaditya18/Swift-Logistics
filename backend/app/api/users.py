from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.users import (
    UserCreate,
    UserListItem,
    UserListResponse,
    UserUpdate,
)
from app.services import users_service
from app.services.audit_service import extract_request_metadata

router = APIRouter(
    prefix="/users",
    tags=["User Management"],
)

admin_required = require_roles(UserRole.ADMIN)


# --------------------------------------------------
# GET USERS
# --------------------------------------------------


@router.get(
    "",
    response_model=UserListResponse,
)
async def get_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    search: str | None = Query(None, max_length=255),
    role: UserRole | None = Query(None),
    is_active: bool | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(admin_required),
):
    return await users_service.list_users(
        db=db,
        page=page,
        page_size=page_size,
        search=search,
        role=role,
        is_active=is_active,
    )


# --------------------------------------------------
# CREATE USER
# --------------------------------------------------


@router.post(
    "",
    response_model=UserListItem,
    status_code=201,
)
async def create_user(
    payload: UserCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(admin_required),
):
    ip_address, request_id = extract_request_metadata(request)
    return await users_service.create_user(
        db=db,
        payload=payload,
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )


# --------------------------------------------------
# UPDATE USER
# --------------------------------------------------


@router.patch(
    "/{user_id}",
    response_model=UserListItem,
)
async def update_user(
    user_id: UUID,
    payload: UserUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(admin_required),
):
    updates = payload.model_dump(exclude_unset=True)

    # Prevent an administrator from removing their own access.
    if current_user.id == user_id:

        if updates.get("is_active") is False:
            raise HTTPException(
                status_code=400,
                detail="You cannot deactivate your own account.",
            )

        if "role" in updates and updates["role"] != UserRole.ADMIN:
            raise HTTPException(
                status_code=400,
                detail="You cannot remove your own administrator role.",
            )

    ip_address, request_id = extract_request_metadata(request)
    return await users_service.update_user(
        db=db,
        user_id=user_id,
        payload=payload,
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )


# --------------------------------------------------
# DEACTIVATE USER
# --------------------------------------------------


@router.patch(
    "/{user_id}/deactivate",
)
async def deactivate_user(
    user_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(admin_required),
):
    # Prevent administrators from deactivating themselves.
    if current_user.id == user_id:
        raise HTTPException(
            status_code=400,
            detail="You cannot deactivate your own account.",
        )

    ip_address, request_id = extract_request_metadata(request)
    return await users_service.deactivate_user(
        db=db,
        user_id=user_id,
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )


# --------------------------------------------------
# DELETE USER
# --------------------------------------------------


@router.delete(
    "/{user_id}",
)
async def delete_user(
    user_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(admin_required),
):
    # Prevent administrators from deleting themselves.
    if current_user.id == user_id:
        raise HTTPException(
            status_code=400,
            detail="You cannot delete your own account.",
        )

    ip_address, request_id = extract_request_metadata(request)
    return await users_service.delete_user(
        db=db,
        user_id=user_id,
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )
