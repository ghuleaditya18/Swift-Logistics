from decimal import Decimal
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Request,
    UploadFile,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.enums import OrderStatus, ProofType, UserRole
from app.models.user import User
from app.schemas.driver_jobs import (
    DriverJobActionRequest,
    DriverJobDetailResponse,
    DriverJobReasonRequest,
    DriverJobsResponse,
)
from app.schemas.orders import (
    OrderStatusTransitionResponse,
    OrderStatusUpdateRequest,
)
from app.services import driver_jobs_service, orders_service
from app.services.audit_service import extract_request_metadata


router = APIRouter(
    prefix="/driver",
    tags=["Driver Jobs"],
)

driver_required = require_roles(UserRole.DRIVER)


@router.get("/jobs", response_model=DriverJobsResponse)
async def get_my_driver_jobs(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(driver_required),
):
    return await driver_jobs_service.list_driver_jobs(
        db=db,
        actor=current_user,
    )


@router.get("/jobs/{order_id}", response_model=DriverJobDetailResponse)
async def get_my_driver_job_detail(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(driver_required),
):
    return await driver_jobs_service.get_driver_job_detail(
        db=db,
        order_id=order_id,
        actor=current_user,
    )


@router.post("/jobs/{order_id}/accept", response_model=DriverJobDetailResponse)
async def accept_my_driver_job(
    order_id: UUID,
    request: Request,
    payload: DriverJobActionRequest | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(driver_required),
):
    ip_address, request_id = extract_request_metadata(request)
    return await driver_jobs_service.accept_driver_job(
        db=db,
        order_id=order_id,
        actor=current_user,
        payload=payload,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.post(
    "/jobs/{order_id}/release",
    response_model=OrderStatusTransitionResponse,
)
async def release_my_driver_job(
    order_id: UUID,
    payload: DriverJobReasonRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(driver_required),
):
    ip_address, request_id = extract_request_metadata(request)
    return await orders_service.transition_order_status(
        db=db,
        order_id=order_id,
        payload=OrderStatusUpdateRequest(
            status=OrderStatus.PENDING,
            reason=payload.reason,
            expected_version=payload.expected_version,
        ),
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.post(
    "/jobs/{order_id}/start",
    response_model=OrderStatusTransitionResponse,
)
async def start_my_driver_job_delivery(
    order_id: UUID,
    request: Request,
    payload: DriverJobActionRequest | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(driver_required),
):
    ip_address, request_id = extract_request_metadata(request)
    return await orders_service.transition_order_status(
        db=db,
        order_id=order_id,
        payload=OrderStatusUpdateRequest(
            status=OrderStatus.IN_TRANSIT,
            reason=payload.reason if payload is not None else None,
            expected_version=(
                payload.expected_version if payload is not None else None
            ),
        ),
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.post(
    "/jobs/{order_id}/fail",
    response_model=OrderStatusTransitionResponse,
)
async def fail_my_driver_job_delivery(
    order_id: UUID,
    payload: DriverJobReasonRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(driver_required),
):
    ip_address, request_id = extract_request_metadata(request)
    return await orders_service.transition_order_status(
        db=db,
        order_id=order_id,
        payload=OrderStatusUpdateRequest(
            status=OrderStatus.FAILED,
            reason=payload.reason,
            expected_version=payload.expected_version,
        ),
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.post(
    "/jobs/{order_id}/deliver",
    response_model=OrderStatusTransitionResponse,
)
async def deliver_my_driver_job(
    order_id: UUID,
    request: Request,
    receiver_name: str = Form(...),
    proof_type: ProofType = Form(...),
    proof_file: UploadFile = File(...),
    reason: str | None = Form(default=None),
    lat: Decimal | None = Form(default=None),
    lng: Decimal | None = Form(default=None),
    expected_version: int | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(driver_required),
):
    proof_bytes = await proof_file.read(orders_service.MAX_PROOF_FILE_BYTES + 1)
    ip_address, request_id = extract_request_metadata(request)
    return await orders_service.transition_order_status(
        db=db,
        order_id=order_id,
        payload=OrderStatusUpdateRequest(
            status=OrderStatus.DELIVERED,
            receiver_name=receiver_name,
            proof_type=proof_type,
            reason=reason,
            lat=lat,
            lng=lng,
            expected_version=expected_version,
        ),
        actor=current_user,
        proof_bytes=proof_bytes,
        proof_filename=proof_file.filename,
        proof_content_type=proof_file.content_type,
        ip_address=ip_address,
        request_id=request_id,
    )
