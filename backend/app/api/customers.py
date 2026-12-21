from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_roles
from app.database import get_db
from app.models.customer import CustomerPriority, CustomerStatus
from app.models.user import User, UserRole
from app.schemas.customer import (
    CustomerCreateRequest,
    CustomerListResponse,
    CustomerResponse,
    CustomerUpdateRequest,
)
from app.services.customer_service import (
    create_customer,
    get_customer_by_id,
    list_customers,
    update_customer,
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


@router.get("/{customer_id}", response_model=CustomerResponse)
async def get_customer(
    customer_id: UUID,
    _: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await get_customer_by_id(db, customer_id)


@router.post("", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED)
async def create_new_customer(
    payload: CustomerCreateRequest,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await create_customer(db, payload, current_user)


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
