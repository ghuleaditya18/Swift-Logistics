from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_roles
from app.database import get_db
from app.models.user import User, UserRole
from app.schemas.follow_up import (
    FollowUpCompleteRequest,
    FollowUpCreateRequest,
    FollowUpListResponse,
    FollowUpResponse,
    FollowUpUpdateRequest,
    FollowUpView,
)
from app.services.follow_up_service import (
    complete_follow_up,
    create_follow_up,
    get_follow_up_by_id,
    list_follow_ups,
    update_follow_up,
)

router = APIRouter(
    prefix="/api/follow-ups",
    tags=["Follow-ups"],
)


@router.get("", response_model=FollowUpListResponse)
async def read_follow_ups(
    view: FollowUpView = Query(default=FollowUpView.ALL),
    owner_id: UUID | None = Query(default=None),
    customer_id: UUID | None = Query(default=None),
    lead_id: UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await list_follow_ups(
        db,
        view=view,
        owner_id=owner_id,
        customer_id=customer_id,
        lead_id=lead_id,
        page=page,
        page_size=page_size,
    )


@router.post(
    "", response_model=FollowUpResponse, status_code=status.HTTP_201_CREATED
)
async def create_new_follow_up(
    payload: FollowUpCreateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await create_follow_up(db, payload, current_user)


@router.get("/{follow_up_id}", response_model=FollowUpResponse)
async def read_follow_up(
    follow_up_id: UUID,
    _: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await get_follow_up_by_id(db, follow_up_id)


@router.patch("/{follow_up_id}", response_model=FollowUpResponse)
async def patch_follow_up(
    follow_up_id: UUID,
    payload: FollowUpUpdateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await update_follow_up(db, follow_up_id, payload, current_user)


@router.post("/{follow_up_id}/complete", response_model=FollowUpResponse)
async def mark_follow_up_complete(
    follow_up_id: UUID,
    payload: FollowUpCompleteRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await complete_follow_up(db, follow_up_id, payload, current_user)
