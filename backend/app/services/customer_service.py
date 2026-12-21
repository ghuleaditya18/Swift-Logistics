import math
from datetime import date, datetime, time, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.models.customer import Customer, CustomerPriority, CustomerStatus
from app.models.customer_details import CustomerTag, Tag
from app.models.system import Setting
from app.models.user import User, UserRole
from app.schemas.customer import (
    CustomerCreateRequest,
    CustomerListItemResponse,
    CustomerListResponse,
    CustomerUpdateRequest,
)
from app.services.audit_service import record_audit_log
from app.utils.phone import normalize_phone_number

CONCURRENCY_CONFLICT_DETAIL = (
    "Customer record was modified by another user. Please refresh and try again."
)
DUPLICATE_PHONE_DETAIL = "A customer with this phone number already exists"

ALLOWED_SORT_FIELDS = {
    "created_at": Customer.created_at,
    "updated_at": Customer.updated_at,
    "name": Customer.name,
    "company": Customer.company,
    "priority": Customer.priority,
    "status": Customer.status,
    "last_contact_at": Customer.last_contact_at,
}


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _try_parse_uuid(value: str) -> UUID | None:
    try:
        return UUID(value)
    except ValueError:
        return None


def _normalize_date_upper_bound(value: date | datetime) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    return datetime.combine(value, time.max, tzinfo=timezone.utc)


async def list_customers(
    db: AsyncSession,
    *,
    q: str | None = None,
    status: CustomerStatus | None = None,
    priority: CustomerPriority | None = None,
    tag: str | None = None,
    owner: str | None = None,
    contacted_before: date | datetime | None = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> CustomerListResponse:
    """List customers with pagination, global search, filters, and safe sorting."""
    sort_column = ALLOWED_SORT_FIELDS.get(sort_by)
    if sort_column is None:
        allowed = ", ".join(sorted(ALLOWED_SORT_FIELDS.keys()))
        raise HTTPException(
            status_code=422,
            detail=f"Invalid sort_by field '{sort_by}'. Allowed: {allowed}",
        )

    normalized_order = sort_order.strip().lower()
    if normalized_order not in {"asc", "desc"}:
        raise HTTPException(
            status_code=422,
            detail="Invalid sort_order. Allowed: asc, desc",
        )

    filters = []
    needs_owner_join = False

    if q and q.strip():
        pattern = f"%{_escape_like(q.strip())}%"
        filters.append(
            or_(
                Customer.name.ilike(pattern, escape="\\"),
                Customer.phone.ilike(pattern, escape="\\"),
                Customer.email.ilike(pattern, escape="\\"),
                Customer.company.ilike(pattern, escape="\\"),
            )
        )

    if status is not None:
        filters.append(Customer.status == status)

    if priority is not None:
        filters.append(Customer.priority == priority)

    if tag and tag.strip():
        raw_tag = tag.strip()
        tag_uuid = _try_parse_uuid(raw_tag)
        tag_match = (
            Tag.id == tag_uuid
            if tag_uuid is not None
            else func.lower(Tag.name) == raw_tag.lower()
        )
        filters.append(
            exists(
                select(1)
                .select_from(CustomerTag)
                .join(Tag, Tag.id == CustomerTag.tag_id)
                .where(CustomerTag.customer_id == Customer.id, tag_match)
            )
        )

    if owner and owner.strip():
        raw_owner = owner.strip()
        owner_uuid = _try_parse_uuid(raw_owner)
        if owner_uuid is not None:
            filters.append(Customer.owner_id == owner_uuid)
        else:
            needs_owner_join = True
            owner_pattern = f"%{_escape_like(raw_owner)}%"
            filters.append(User.email.ilike(owner_pattern, escape="\\"))

    if contacted_before is not None:
        bound = _normalize_date_upper_bound(contacted_before)
        filters.append(Customer.last_contact_at <= bound)

    where_clause = and_(*filters) if filters else None

    count_stmt = select(func.count()).select_from(Customer)
    if needs_owner_join:
        count_stmt = count_stmt.outerjoin(User, Customer.owner_id == User.id)
    if where_clause is not None:
        count_stmt = count_stmt.where(where_clause)
    total = int(await db.scalar(count_stmt) or 0)

    pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size

    primary_order = (
        sort_column.asc().nulls_last()
        if normalized_order == "asc"
        else sort_column.desc().nulls_last()
    )

    rows_stmt = (
        select(Customer, User.email)
        .outerjoin(User, Customer.owner_id == User.id)
        .order_by(primary_order, Customer.id.desc())
        .offset(offset)
        .limit(page_size)
    )
    if where_clause is not None:
        rows_stmt = rows_stmt.where(where_clause)

    rows = (await db.execute(rows_stmt)).all()

    customer_ids = [customer.id for customer, _ in rows]
    tags_by_customer: dict[UUID, list[str]] = {}
    if customer_ids:
        tag_rows = (
            await db.execute(
                select(CustomerTag.customer_id, Tag.name)
                .join(Tag, Tag.id == CustomerTag.tag_id)
                .where(CustomerTag.customer_id.in_(customer_ids))
                .order_by(Tag.name.asc())
            )
        ).all()
        for customer_id, tag_name in tag_rows:
            tags_by_customer.setdefault(customer_id, []).append(tag_name)

    items = [
        CustomerListItemResponse(
            id=customer.id,
            name=customer.name,
            phone=customer.phone,
            email=customer.email,
            company=customer.company,
            source=customer.source,
            status=customer.status,
            priority=customer.priority,
            priority_override=customer.priority_override,
            owner_id=customer.owner_id,
            merged_into_id=customer.merged_into_id,
            last_contact_at=customer.last_contact_at,
            opted_out=customer.opted_out,
            version=customer.version,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
            owner_email=owner_email,
            tags=tags_by_customer.get(customer.id, []),
        )
        for customer, owner_email in rows
    ]

    return CustomerListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


async def _get_default_country_code(db: AsyncSession) -> str:
    value = await db.scalar(
        select(Setting.value).where(Setting.key == "regional_settings")
    )
    if isinstance(value, dict):
        code = value.get("default_country_code")
        if isinstance(code, str) and code.strip():
            return code.strip()
    return "+91"


def _normalize_or_422(raw_phone: str, default_country_code: str) -> str:
    try:
        return normalize_phone_number(raw_phone, default_country_code)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


async def _validate_owner_exists(db: AsyncSession, owner_id: UUID) -> None:
    owner = await db.get(User, owner_id)
    if owner is None:
        raise HTTPException(
            status_code=422, detail="Assigned owner user does not exist"
        )


async def _ensure_no_duplicate_active_phone(
    db: AsyncSession,
    normalized_phone: str,
    *,
    exclude_customer_id: UUID | None = None,
) -> None:
    stmt = select(Customer.id).where(
        Customer.phone == normalized_phone,
        Customer.status == CustomerStatus.ACTIVE,
        Customer.merged_into_id.is_(None),
    )
    if exclude_customer_id is not None:
        stmt = stmt.where(Customer.id != exclude_customer_id)

    existing_id = await db.scalar(stmt)
    if existing_id is not None:
        raise HTTPException(status_code=409, detail=DUPLICATE_PHONE_DETAIL)


async def get_customer_by_id(db: AsyncSession, customer_id: UUID) -> Customer:
    """Fetch a single customer by UUID or raise 404."""
    customer = await db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return customer


async def create_customer(
    db: AsyncSession,
    payload: CustomerCreateRequest,
    actor_user: User,
) -> Customer:
    """Normalize phone, enforce RBAC & uniqueness, create customer, and audit log."""
    if actor_user.role == UserRole.AGENT:
        if payload.owner_id is not None and payload.owner_id != actor_user.id:
            raise HTTPException(
                status_code=403,
                detail="Agents cannot assign customers to other users",
            )
        if payload.priority_override:
            raise HTTPException(
                status_code=403,
                detail="Only managers or administrators can override customer priority",
            )
        owner_id: UUID | None = actor_user.id
    else:
        owner_id = payload.owner_id if payload.owner_id is not None else actor_user.id
        if payload.owner_id is not None:
            await _validate_owner_exists(db, payload.owner_id)

    default_cc = await _get_default_country_code(db)
    normalized_phone = _normalize_or_422(payload.phone, default_cc)

    if payload.status == CustomerStatus.ACTIVE:
        await _ensure_no_duplicate_active_phone(db, normalized_phone)

    customer = Customer(
        id=uuid4(),
        name=payload.name,
        phone=normalized_phone,
        email=payload.email,
        company=payload.company,
        source=payload.source,
        status=payload.status,
        priority=payload.priority,
        priority_override=payload.priority_override,
        owner_id=owner_id,
        opted_out=payload.opted_out,
        version=1,
    )
    db.add(customer)

    await record_audit_log(
        db,
        user_id=actor_user.id,
        action="customer.created",
        entity_type="customer",
        entity_id=customer.id,
        old_values=None,
        new_values={
            "name": customer.name,
            "phone": customer.phone,
            "email": customer.email,
            "company": customer.company,
            "source": customer.source.value,
            "status": customer.status.value,
            "priority": customer.priority.value,
            "priority_override": customer.priority_override,
            "owner_id": customer.owner_id,
            "opted_out": customer.opted_out,
        },
    )

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=DUPLICATE_PHONE_DETAIL) from exc

    await db.refresh(customer)
    return customer


async def update_customer(
    db: AsyncSession,
    customer_id: UUID,
    payload: CustomerUpdateRequest,
    actor_user: User,
) -> Customer:
    """Update customer with OCC version check, phone normalization, and audit log."""
    customer = await get_customer_by_id(db, customer_id)

    if actor_user.role == UserRole.AGENT:
        if customer.owner_id is not None and customer.owner_id != actor_user.id:
            raise HTTPException(
                status_code=403,
                detail="Agents can only update customers assigned to them",
            )
        if (
            "owner_id" in payload.model_fields_set
            and payload.owner_id != actor_user.id
        ):
            raise HTTPException(
                status_code=403,
                detail="Agents cannot reassign customer ownership",
            )
        if (
            "priority_override" in payload.model_fields_set
            and payload.priority_override is not None
            and payload.priority_override != customer.priority_override
        ):
            raise HTTPException(
                status_code=403,
                detail="Only managers or administrators can override customer priority",
            )

    if customer.version != payload.version:
        raise HTTPException(status_code=409, detail=CONCURRENCY_CONFLICT_DETAIL)

    fields_set = payload.model_fields_set
    old_changes: dict = {}
    new_changes: dict = {}

    if "phone" in fields_set:
        if payload.phone is None:
            raise HTTPException(status_code=422, detail="Phone number cannot be null")
        default_cc = await _get_default_country_code(db)
        next_phone = _normalize_or_422(payload.phone, default_cc)
    else:
        next_phone = customer.phone

    next_status = (
        payload.status
        if "status" in fields_set and payload.status is not None
        else customer.status
    )
    if (
        next_status == CustomerStatus.ACTIVE
        and customer.merged_into_id is None
        and (next_phone != customer.phone or customer.status != CustomerStatus.ACTIVE)
    ):
        await _ensure_no_duplicate_active_phone(
            db, next_phone, exclude_customer_id=customer.id
        )

    if (
        "owner_id" in fields_set
        and payload.owner_id is not None
        and payload.owner_id != customer.owner_id
    ):
        await _validate_owner_exists(db, payload.owner_id)

    nullable_fields = {"email", "company", "owner_id"}
    updatable_fields = (
        "name",
        "email",
        "company",
        "source",
        "status",
        "priority",
        "priority_override",
        "owner_id",
        "opted_out",
    )

    if next_phone != customer.phone:
        old_changes["phone"] = customer.phone
        new_changes["phone"] = next_phone
        customer.phone = next_phone

    for field in updatable_fields:
        if field not in fields_set:
            continue
        incoming = getattr(payload, field)
        if incoming is None and field not in nullable_fields:
            raise HTTPException(
                status_code=422, detail=f"Field '{field}' cannot be null"
            )
        current = getattr(customer, field)
        if incoming != current:
            old_changes[field] = current
            new_changes[field] = incoming
            setattr(customer, field, incoming)

    if not old_changes and not new_changes:
        return customer

    await record_audit_log(
        db,
        user_id=actor_user.id,
        action="customer.updated",
        entity_type="customer",
        entity_id=customer.id,
        old_values=old_changes,
        new_values=new_changes,
    )

    try:
        await db.commit()
    except StaleDataError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail=CONCURRENCY_CONFLICT_DETAIL
        ) from exc
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=DUPLICATE_PHONE_DETAIL) from exc

    await db.refresh(customer)
    return customer
