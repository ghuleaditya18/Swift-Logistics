from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_roles
from app.database import get_db
from app.models.user import User, UserRole
from app.schemas.customer_import import (
    ImportJobListResponse,
    ImportJobResponse,
    ImportPreviewResponse,
    ImportStartRequest,
)
from app.services.customer_import_service import (
    create_import_preview,
    get_import_error_file_path,
    get_import_job,
    list_import_jobs,
    prepare_import_start,
    run_import_job,
)

router = APIRouter(
    prefix="/api/customers/imports",
    tags=["Customer Imports"],
)


@router.post("/preview", response_model=ImportPreviewResponse)
async def preview_customer_import(
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    content = await file.read()
    return await create_import_preview(
        db,
        file_name=file.filename,
        content=content,
        actor_user=current_user,
    )


@router.post(
    "/{import_id}/start",
    response_model=ImportJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_customer_import(
    import_id: UUID,
    payload: ImportStartRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    job = await prepare_import_start(
        db,
        import_id=import_id,
        column_mapping=payload.column_mapping,
        actor_user=current_user,
    )
    background_tasks.add_task(run_import_job, job.id, current_user.id)
    return job


@router.get("", response_model=ImportJobListResponse)
async def get_customer_imports(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await list_import_jobs(db, page=page, page_size=page_size)


@router.get("/{import_id}", response_model=ImportJobResponse)
async def get_customer_import(
    import_id: UUID,
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await get_import_job(db, import_id)


@router.get("/{import_id}/errors")
async def download_customer_import_errors(
    import_id: UUID,
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    error_path = await get_import_error_file_path(db, import_id)
    return FileResponse(
        path=error_path,
        media_type="text/csv",
        filename=f"import_{import_id}_errors.csv",
    )
