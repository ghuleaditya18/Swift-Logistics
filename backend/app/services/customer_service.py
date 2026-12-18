from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.models.customer import Customer, CustomerStatus
from app.models.system import Setting
from app.models.user import User, UserRole
from app.schemas.customer import CustomerCreateRequest, CustomerUpdateRequest
from app.services.audit_service import record_audit_log
from app.utils.phone import normalize_phone_number

CONCURRENCY_CONFLICT_DETAIL = (
    "Customer record was modified by another user. Please refresh and try again."
)
DUPLICATE_PHONE_DETAIL = "A customer with this phone number already exists"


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
