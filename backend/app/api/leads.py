from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_roles
from app.database import get_db
from app.models.lead import LeadStage
from app.models.user import User, UserRole
from app.schemas.lead import (
    LeadActivityCreateRequest,
    LeadActivityResponse,
    LeadCreateRequest,
    LeadListResponse,
    LeadResponse,
    LeadStageChangeRequest,
    LeadStageChangeResponse,
    LeadUpdateRequest,
)
from app.services.lead_service import (
    add_lead_activity,
    create_lead,
    get_lead_by_id,
    list_leads,
    transition_lead_stage,
    update_lead,
)

router = APIRouter(
    prefix="/api/leads",
    tags=["Leads"],
)


@router.get("", response_model=LeadListResponse)
async def read_leads(
    q: str | None = Query(default=None, max_length=255),
    stage: LeadStage | None = Query(default=None),
    owner_id: UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await list_leads(
        db,
        q=q,
        stage=stage,
        owner_id=owner_id,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=LeadResponse, status_code=status.HTTP_201_CREATED)
async def create_new_lead(
    payload: LeadCreateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await create_lead(db, payload, current_user)


@router.get("/{lead_id}", response_model=LeadResponse)
async def read_lead(
    lead_id: UUID,
    _: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await get_lead_by_id(db, lead_id)


@router.patch("/{lead_id}", response_model=LeadResponse)
async def patch_lead(
    lead_id: UUID,
    payload: LeadUpdateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await update_lead(db, lead_id, payload, current_user)


@router.post(
    "/{lead_id}/activities",
    response_model=LeadActivityResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_lead_activity(
    lead_id: UUID,
    payload: LeadActivityCreateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await add_lead_activity(db, lead_id, payload, current_user)


@router.post("/{lead_id}/stage", response_model=LeadStageChangeResponse)
async def change_lead_stage(
    lead_id: UUID,
    payload: LeadStageChangeRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await transition_lead_stage(db, lead_id, payload, current_user)
