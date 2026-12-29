from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_roles
from app.database import get_db
from app.models.complaint import Attachment, ComplaintStatus, ComplaintUrgency
from app.models.user import User, UserRole
from app.schemas.complaint import (
    ComplaintAttachmentResponse,
    ComplaintCommentCreateRequest,
    ComplaintCommentResponse,
    ComplaintCreateRequest,
    ComplaintDetailResponse,
    ComplaintListResponse,
    ComplaintResponse,
    ComplaintUpdateRequest,
    SlaCheckResponse,
)
from app.services.complaint_service import (
    ATTACHMENTS_DIR,
    add_complaint_attachment,
    add_complaint_comment,
    check_and_escalate_sla,
    create_complaint,
    delete_complaint_attachment,
    get_complaint_detail,
    list_complaints,
    update_complaint,
)

router = APIRouter(
    prefix="/api/complaints",
    tags=["Complaints"],
)


@router.get("", response_model=ComplaintListResponse)
async def read_complaints(
    q: str | None = Query(default=None, max_length=255),
    status_filter: ComplaintStatus | None = Query(default=None, alias="status"),
    urgency: ComplaintUrgency | None = Query(default=None),
    breached: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await list_complaints(
        db,
        q=q,
        status=status_filter,
        urgency=urgency,
        breached=breached,
        page=page,
        page_size=page_size,
    )


@router.post(
    "", response_model=ComplaintResponse, status_code=status.HTTP_201_CREATED
)
async def create_new_complaint(
    payload: ComplaintCreateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await create_complaint(db, payload, current_user)


@router.post("/sla-check", response_model=SlaCheckResponse)
async def trigger_sla_check(
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await check_and_escalate_sla(db)


@router.get("/{complaint_id}", response_model=ComplaintDetailResponse)
async def read_complaint(
    complaint_id: UUID,
    _: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await get_complaint_detail(db, complaint_id)


@router.patch("/{complaint_id}", response_model=ComplaintResponse)
async def patch_complaint(
    complaint_id: UUID,
    payload: ComplaintUpdateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await update_complaint(db, complaint_id, payload, current_user)


@router.post(
    "/{complaint_id}/comments",
    response_model=ComplaintCommentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_comment(
    complaint_id: UUID,
    payload: ComplaintCommentCreateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await add_complaint_comment(db, complaint_id, payload, current_user)


@router.post(
    "/{complaint_id}/attachments",
    response_model=ComplaintAttachmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_attachment(
    complaint_id: UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await add_complaint_attachment(db, complaint_id, file, current_user)


@router.get("/{complaint_id}/attachments/{attachment_id}")
async def download_attachment(
    complaint_id: UUID,
    attachment_id: UUID,
    _: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    att = await db.get(Attachment, attachment_id)
    if att is None or att.complaint_id != complaint_id:
        raise HTTPException(status_code=404, detail="Attachment not found")
    path = (ATTACHMENTS_DIR / att.file_path).resolve()
    if path.parent != ATTACHMENTS_DIR.resolve() or not path.exists():
        raise HTTPException(status_code=404, detail="Attachment file missing")
    return FileResponse(
        path, media_type=att.content_type, filename=att.file_name
    )


@router.delete(
    "/{complaint_id}/attachments/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_attachment(
    complaint_id: UUID,
    attachment_id: UUID,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    await delete_complaint_attachment(
        db, complaint_id, attachment_id, current_user
    )
