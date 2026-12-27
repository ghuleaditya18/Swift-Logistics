from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_roles
from app.database import get_db
from app.models.activity import ActivityType
from app.models.customer import CustomerPriority, CustomerStatus
from app.models.user import User, UserRole
from app.schemas.customer import (
    ActivityCreateRequest,
    ActivityListResponse,
    ActivityNoteUpdateRequest,
    ActivityResponse,
    CustomerCreateRequest,
    CustomerEraseRequest,
    CustomerEraseResponse,
    CustomerListResponse,
    CustomerMergeRequest,
    CustomerMergeResponse,
    CustomerProfileResponse,
    CustomerResponse,
    CustomerUpdateRequest,
    DuplicateCustomerPairListResponse,
)
from app.services.customer_service import (
    create_customer,
    create_customer_activity,
    erase_customer,
    export_customers_csv,
    find_duplicate_customers,
    get_customer_by_id,
    get_customer_profile,
    list_customer_activities,
    list_customers,
    merge_customers,
    update_customer,
    update_customer_note,
)

router = APIRouter(
    prefix="/api/customers",
    tags=["Customers"],
)


@router.get("", response_model=CustomerListResponse)
async def get_customers(
    q: str | None = Query(default=None, max_length=255),
    status_filter: CustomerStatus | None = Query(default=None, alias="status"),
    priority: CustomerPriority | None = Query(default=None),
    tag: str | None = Query(default=None, max_length=100),
    owner: str | None = Query(default=None, max_length=255),
    contacted_before: date | datetime | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await list_customers(
        db,
        q=q,
        status=status_filter,
        priority=priority,
        tag=tag,
        owner=owner,
        contacted_before=contacted_before,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get("/export")
async def export_customers(
    q: str | None = Query(default=None, max_length=255),
    status_filter: CustomerStatus | None = Query(default=None, alias="status"),
    priority: CustomerPriority | None = Query(default=None),
    tag: str | None = Query(default=None, max_length=100),
    owner: str | None = Query(default=None, max_length=255),
    contacted_before: date | datetime | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc"),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    csv_content, row_count = await export_customers_csv(
        db,
        current_user=current_user,
        q=q,
        status=status_filter,
        priority=priority,
        tag=tag,
        owner=owner,
        contacted_before=contacted_before,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return Response(
        content=csv_content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="customers_export.csv"',
            "X-Export-Row-Count": str(row_count),
        },
    )


@router.get("/duplicates", response_model=DuplicateCustomerPairListResponse)
async def get_duplicate_customers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await find_duplicate_customers(db, page=page, page_size=page_size)


@router.post("/merge", response_model=CustomerMergeResponse)
async def merge_two_customers(
    payload: CustomerMergeRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await merge_customers(db, payload, current_user)


@router.get("/{customer_id}", response_model=CustomerResponse)
async def get_customer(
    customer_id: UUID,
    _: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await get_customer_by_id(db, customer_id)


@router.get("/{customer_id}/profile", response_model=CustomerProfileResponse)
async def read_customer_profile(
    customer_id: UUID,
    _: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await get_customer_profile(db, customer_id)


@router.get(
    "/{customer_id}/activities", response_model=ActivityListResponse
)
async def read_customer_activities(
    customer_id: UUID,
    activity_type: ActivityType | None = Query(default=None, alias="type"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await list_customer_activities(
        db,
        customer_id,
        activity_type=activity_type,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/{customer_id}/activities",
    response_model=ActivityResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_customer_activity(
    customer_id: UUID,
    payload: ActivityCreateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await create_customer_activity(db, customer_id, payload, current_user)


@router.patch(
    "/{customer_id}/activities/{activity_id}",
    response_model=ActivityResponse,
)
async def patch_customer_note(
    customer_id: UUID,
    activity_id: UUID,
    payload: ActivityNoteUpdateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await update_customer_note(
        db, customer_id, activity_id, payload, current_user
    )


@router.post("", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED)
async def create_new_customer(
    payload: CustomerCreateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await create_customer(db, payload, current_user)


@router.post("/{customer_id}/erase", response_model=CustomerEraseResponse)
async def erase_customer_pii(
    customer_id: UUID,
    payload: CustomerEraseRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await erase_customer(db, customer_id, payload, current_user)


@router.patch("/{customer_id}", response_model=CustomerResponse)
async def patch_customer(
    customer_id: UUID,
    payload: CustomerUpdateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await update_customer(db, customer_id, payload, current_user)
