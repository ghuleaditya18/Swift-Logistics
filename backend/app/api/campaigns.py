from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_roles
from app.database import get_db
from app.models.user import User, UserRole
from app.schemas.campaign import (
    CampaignCreateRequest,
    CampaignLaunchResponse,
    CampaignResponse,
    OutboxListResponse,
    OutboxMessageResponse,
    SegmentCreateRequest,
    SegmentPreviewResponse,
    SegmentResponse,
    TemplateCreateRequest,
    TemplateResponse,
    TemplateUpdateRequest,
)
from app.services.campaign_service import (
    create_campaign,
    create_segment,
    create_template,
    launch_campaign,
    list_campaigns,
    list_outbox_messages,
    list_segments,
    list_templates,
    preview_segment,
    retry_outbox_message,
    update_template,
)

router = APIRouter(tags=["Campaigns"])


@router.get("/api/segments", response_model=list[SegmentResponse])
async def read_segments(
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await list_segments(db)


@router.post(
    "/api/segments",
    response_model=SegmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_new_segment(
    payload: SegmentCreateRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await create_segment(db, payload, current_user)


@router.get(
    "/api/segments/{segment_id}/preview",
    response_model=SegmentPreviewResponse,
)
async def read_segment_preview(
    segment_id: UUID,
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await preview_segment(db, segment_id)


@router.get("/api/templates", response_model=list[TemplateResponse])
async def read_templates(
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await list_templates(db)


@router.post(
    "/api/templates",
    response_model=TemplateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_new_template(
    payload: TemplateCreateRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await create_template(db, payload, current_user)


@router.patch("/api/templates/{template_id}", response_model=TemplateResponse)
async def patch_template(
    template_id: UUID,
    payload: TemplateUpdateRequest,
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await update_template(db, template_id, payload)


@router.get("/api/campaigns", response_model=list[CampaignResponse])
async def read_campaigns(
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await list_campaigns(db)


@router.post(
    "/api/campaigns",
    response_model=CampaignResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_new_campaign(
    payload: CampaignCreateRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await create_campaign(db, payload, current_user)


@router.post(
    "/api/campaigns/{campaign_id}/launch",
    response_model=CampaignLaunchResponse,
)
async def launch_existing_campaign(
    campaign_id: UUID,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await launch_campaign(db, campaign_id, current_user)


@router.get("/api/outbox", response_model=OutboxListResponse)
async def read_outbox(
    campaign_id: UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await list_outbox_messages(
        db,
        campaign_id=campaign_id,
        status_filter=status_filter,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/api/outbox/{message_id}/retry", response_model=OutboxMessageResponse
)
async def retry_message(
    message_id: UUID,
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await retry_outbox_message(db, message_id)
