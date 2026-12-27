import csv
import io
import math
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import and_, delete, exists, func, or_, select, union, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.orm.exc import StaleDataError

from app.models.activity import Activity, ActivityType
from app.models.campaign import Message
from app.models.complaint import Complaint
from app.models.customer import Customer, CustomerPriority, CustomerStatus
from app.models.customer_details import Address, CustomerTag, Tag
from app.models.follow_up import FollowUp
from app.models.lead import Lead
from app.models.sample_order import SampleOrder
from app.models.system import Setting
from app.models.user import User, UserRole
from app.schemas.customer import (
    ActivityCreateRequest,
    ActivityListResponse,
    ActivityNoteUpdateRequest,
    ActivityResponse,
    CustomerAddressResponse,
    CustomerComplaintResponse,
    CustomerCreateRequest,
    CustomerEraseRequest,
    CustomerEraseResponse,
    CustomerFollowUpResponse,
    CustomerListItemResponse,
    CustomerListResponse,
    CustomerMergeRequest,
    CustomerMergeResponse,
    CustomerProfileResponse,
    CustomerResponse,
    CustomerSampleOrderResponse,
    CustomerUpdateRequest,
    DuplicateCustomerPairListResponse,
    DuplicateCustomerPairResponse,
)
from app.services.audit_service import record_audit_log
from app.utils.phone import normalize_phone_number

CONTACT_ACTIVITY_TYPES = {
    ActivityType.CALL,
    ActivityType.EMAIL,
    ActivityType.MEETING,
}
CANCELLED_ORDER_STATUSES = {"cancelled", "canceled"}
NOTE_EDIT_WINDOW = timedelta(hours=24)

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


def _validate_sort(sort_by: str, sort_order: str):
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
    return sort_column, normalized_order


def _build_customer_list_filters(
    *,
    q: str | None = None,
    status: CustomerStatus | None = None,
    priority: CustomerPriority | None = None,
    tag: str | None = None,
    owner: str | None = None,
    contacted_before: date | datetime | None = None,
):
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
    return where_clause, needs_owner_join


_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe_cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value)
    if text and text.startswith(_FORMULA_PREFIXES):
        return f"'{text}"
    return text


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
    sort_column, normalized_order = _validate_sort(sort_by, sort_order)
    where_clause, needs_owner_join = _build_customer_list_filters(
        q=q,
        status=status,
        priority=priority,
        tag=tag,
        owner=owner,
        contacted_before=contacted_before,
    )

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


async def list_customer_activities(
    db: AsyncSession,
    customer_id: UUID,
    *,
    activity_type: ActivityType | None = None,
    page: int = 1,
    page_size: int = 20,
) -> ActivityListResponse:
    """List a customer's activities newest-first with pagination."""
    await get_customer_by_id(db, customer_id)

    filters = [Activity.customer_id == customer_id]
    if activity_type is not None:
        filters.append(Activity.type == activity_type)
    where_clause = and_(*filters)

    total = int(
        await db.scalar(
            select(func.count()).select_from(Activity).where(where_clause)
        )
        or 0
    )
    pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size

    rows = (
        await db.execute(
            select(Activity, User.email, User.role)
            .outerjoin(User, Activity.user_id == User.id)
            .where(where_clause)
            .order_by(
                Activity.happened_at.desc(),
                Activity.created_at.desc(),
                Activity.id.desc(),
            )
            .offset(offset)
            .limit(page_size)
        )
    ).all()

    items = [
        ActivityResponse(
            id=activity.id,
            customer_id=activity.customer_id,
            user_id=activity.user_id,
            user_email=user_email,
            user_role=user_role.value if isinstance(user_role, UserRole) else user_role,
            type=activity.type,
            title=activity.title,
            details=activity.details,
            happened_at=activity.happened_at,
            created_at=activity.created_at,
            updated_at=activity.updated_at,
        )
        for activity, user_email, user_role in rows
    ]

    return ActivityListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


async def create_customer_activity(
    db: AsyncSession,
    customer_id: UUID,
    payload: ActivityCreateRequest,
    actor_user: User,
) -> ActivityResponse:
    """Create a customer activity and update last_contact_at for contact types."""
    customer = await get_customer_by_id(db, customer_id)

    now = datetime.now(timezone.utc)
    happened_at = payload.happened_at or now
    if happened_at.tzinfo is None:
        happened_at = happened_at.replace(tzinfo=timezone.utc)

    activity = Activity(
        id=uuid4(),
        customer_id=customer.id,
        lead_id=None,
        user_id=actor_user.id,
        type=payload.type,
        title=payload.title,
        details=payload.details,
        happened_at=happened_at,
    )
    db.add(activity)

    # Only actual customer contact events update last_contact_at
    if payload.type in CONTACT_ACTIVITY_TYPES:
        if customer.last_contact_at is None or happened_at > customer.last_contact_at:
            customer.last_contact_at = happened_at

    await record_audit_log(
        db,
        user_id=actor_user.id,
        action="activity.created",
        entity_type="activity",
        entity_id=activity.id,
        old_values=None,
        new_values={
            "customer_id": customer.id,
            "type": activity.type.value,
            "title": activity.title,
            "happened_at": happened_at,
        },
    )

    await db.commit()
    await db.refresh(activity)

    return ActivityResponse(
        id=activity.id,
        customer_id=activity.customer_id,
        user_id=activity.user_id,
        user_email=actor_user.email,
        user_role=actor_user.role.value,
        type=activity.type,
        title=activity.title,
        details=activity.details,
        happened_at=activity.happened_at,
        created_at=activity.created_at,
        updated_at=activity.updated_at,
    )


async def update_customer_note(
    db: AsyncSession,
    customer_id: UUID,
    activity_id: UUID,
    payload: ActivityNoteUpdateRequest,
    actor_user: User,
) -> ActivityResponse:
    """Allow the author of a note activity to edit it within 24 hours."""
    await get_customer_by_id(db, customer_id)

    activity = await db.scalar(
        select(Activity).where(
            Activity.id == activity_id,
            Activity.customer_id == customer_id,
        )
    )
    if activity is None:
        raise HTTPException(status_code=404, detail="Activity not found")

    if activity.type != ActivityType.NOTE:
        raise HTTPException(
            status_code=400, detail="Only note activities can be edited"
        )

    if activity.user_id != actor_user.id:
        raise HTTPException(
            status_code=403, detail="Only the author can edit this note"
        )

    created_at = activity.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    if datetime.now(timezone.utc) - created_at > NOTE_EDIT_WINDOW:
        raise HTTPException(
            status_code=403,
            detail="Notes can only be edited within 24 hours of creation",
        )

    fields_set = payload.model_fields_set
    old_changes: dict = {}
    new_changes: dict = {}

    if "title" in fields_set:
        if payload.title is None:
            raise HTTPException(status_code=422, detail="Title cannot be null")
        if payload.title != activity.title:
            old_changes["title"] = activity.title
            new_changes["title"] = payload.title
            activity.title = payload.title

    if "details" in fields_set and payload.details != activity.details:
        old_changes["details"] = activity.details
        new_changes["details"] = payload.details
        activity.details = payload.details

    if old_changes or new_changes:
        await record_audit_log(
            db,
            user_id=actor_user.id,
            action="activity.updated",
            entity_type="activity",
            entity_id=activity.id,
            old_values=old_changes,
            new_values=new_changes,
        )
        await db.commit()
        await db.refresh(activity)

    return ActivityResponse(
        id=activity.id,
        customer_id=activity.customer_id,
        user_id=activity.user_id,
        user_email=actor_user.email,
        user_role=actor_user.role.value,
        type=activity.type,
        title=activity.title,
        details=activity.details,
        happened_at=activity.happened_at,
        created_at=activity.created_at,
        updated_at=activity.updated_at,
    )


async def get_customer_profile(
    db: AsyncSession, customer_id: UUID
) -> CustomerProfileResponse:
    """Return full customer profile: details, addresses, tags, follow-ups, etc."""
    row = (
        await db.execute(
            select(Customer, User.email)
            .outerjoin(User, Customer.owner_id == User.id)
            .where(Customer.id == customer_id)
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    customer, owner_email = row

    tags = (
        (
            await db.execute(
                select(Tag.name)
                .join(CustomerTag, Tag.id == CustomerTag.tag_id)
                .where(CustomerTag.customer_id == customer.id)
                .order_by(Tag.name.asc())
            )
        )
        .scalars()
        .all()
    )

    addresses = (
        (
            await db.execute(
                select(Address)
                .where(Address.customer_id == customer.id)
                .order_by(Address.is_primary.desc(), Address.created_at.asc())
            )
        )
        .scalars()
        .all()
    )

    follow_up_rows = (
        await db.execute(
            select(FollowUp, User.email)
            .outerjoin(User, FollowUp.owner_id == User.id)
            .where(FollowUp.customer_id == customer.id)
            .order_by(FollowUp.due_at.asc(), FollowUp.created_at.desc())
        )
    ).all()

    complaint_rows = (
        await db.execute(
            select(Complaint, User.email)
            .outerjoin(User, Complaint.owner_id == User.id)
            .where(Complaint.customer_id == customer.id)
            .order_by(Complaint.created_at.desc())
        )
    ).all()

    # SampleOrder links via customer_id (with fallback for unlinked non-erased rows)
    if customer.phone != ERASED_LITERAL:
        order_filter = or_(
            SampleOrder.customer_id == customer.id,
            and_(
                SampleOrder.customer_id.is_(None),
                SampleOrder.customer_phone == customer.phone,
            ),
        )
    else:
        order_filter = SampleOrder.customer_id == customer.id

    sample_orders = (
        (
            await db.execute(
                select(SampleOrder)
                .where(order_filter)
                .order_by(SampleOrder.date.desc(), SampleOrder.created_at.desc())
            )
        )
        .scalars()
        .all()
    )

    total_sample_order_value = sum(
        (
            order.amount
            for order in sample_orders
            if (order.status or "").strip().lower() not in CANCELLED_ORDER_STATUSES
        ),
        Decimal("0.00"),
    )

    activities = await list_customer_activities(
        db, customer.id, page=1, page_size=20
    )

    return CustomerProfileResponse(
        customer=CustomerListItemResponse(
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
            tags=list(tags),
        ),
        addresses=[
            CustomerAddressResponse.model_validate(addr) for addr in addresses
        ],
        follow_ups=[
            CustomerFollowUpResponse(
                id=fu.id,
                type=fu.type,
                due_at=fu.due_at,
                done_at=fu.done_at,
                outcome=fu.outcome,
                owner_id=fu.owner_id,
                owner_email=fu_owner_email,
            )
            for fu, fu_owner_email in follow_up_rows
        ],
        complaints=[
            CustomerComplaintResponse(
                id=comp.id,
                number=comp.number,
                order_number=comp.order_number,
                category=comp.category,
                description=comp.description,
                urgency=comp.urgency,
                status=comp.status,
                owner_id=comp.owner_id,
                owner_email=comp_owner_email,
                first_response_due=comp.first_response_due,
                resolve_due=comp.resolve_due,
                breached=comp.breached,
                created_at=comp.created_at,
            )
            for comp, comp_owner_email in complaint_rows
        ],
        sample_orders=[
            CustomerSampleOrderResponse.model_validate(order)
            for order in sample_orders
        ],
        total_sample_order_value=total_sample_order_value,
        activities=activities,
    )


async def find_duplicate_customers(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
) -> DuplicateCustomerPairListResponse:
    """Identify non-merged duplicate pairs using O(N) GROUP BY CTEs and UNION."""
    dup_emails = (
        select(func.lower(Customer.email).label("match_key"))
        .where(
            Customer.merged_into_id.is_(None),
            Customer.phone != "erased",
            Customer.email.is_not(None),
            Customer.email != "",
            func.lower(Customer.email) != "erased",
        )
        .group_by(func.lower(Customer.email))
        .having(func.count() > 1)
        .cte("dup_emails")
    )

    dup_names = (
        select(func.lower(func.trim(Customer.name)).label("match_key"))
        .where(
            Customer.merged_into_id.is_(None),
            Customer.phone != "erased",
            func.lower(func.trim(Customer.name)) != "erased",
        )
        .group_by(func.lower(func.trim(Customer.name)))
        .having(func.count() > 1)
        .cte("dup_names")
    )

    e1 = aliased(Customer)
    e2 = aliased(Customer)
    email_pairs = (
        select(
            e1.id.label("a_id"),
            e2.id.label("b_id"),
            e1.created_at.label("a_created_at"),
        )
        .join(dup_emails, func.lower(e1.email) == dup_emails.c.match_key)
        .join(
            e2,
            and_(
                func.lower(e2.email) == dup_emails.c.match_key,
                e1.id < e2.id,
            ),
        )
        .where(
            e1.merged_into_id.is_(None),
            e2.merged_into_id.is_(None),
            e1.phone != "erased",
            e2.phone != "erased",
        )
    )

    n1 = aliased(Customer)
    n2 = aliased(Customer)
    name_pairs = (
        select(
            n1.id.label("a_id"),
            n2.id.label("b_id"),
            n1.created_at.label("a_created_at"),
        )
        .join(dup_names, func.lower(func.trim(n1.name)) == dup_names.c.match_key)
        .join(
            n2,
            and_(
                func.lower(func.trim(n2.name)) == dup_names.c.match_key,
                n1.id < n2.id,
            ),
        )
        .where(
            n1.merged_into_id.is_(None),
            n2.merged_into_id.is_(None),
            n1.phone != "erased",
            n2.phone != "erased",
        )
    )

    all_pairs = union(email_pairs, name_pairs).cte("all_pairs")

    total = int(
        await db.scalar(select(func.count()).select_from(all_pairs)) or 0
    )
    pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size

    pair_rows = (
        await db.execute(
            select(all_pairs.c.a_id, all_pairs.c.b_id)
            .order_by(
                all_pairs.c.a_created_at.desc(),
                all_pairs.c.a_id.asc(),
                all_pairs.c.b_id.asc(),
            )
            .offset(offset)
            .limit(page_size)
        )
    ).all()

    customer_ids = list({cid for pair in pair_rows for cid in pair})
    customers_by_id: dict[UUID, Customer] = {}
    if customer_ids:
        cust_rows = (
            await db.execute(select(Customer).where(Customer.id.in_(customer_ids)))
        ).scalars().all()
        customers_by_id = {c.id: c for c in cust_rows}

    items: list[DuplicateCustomerPairResponse] = []
    for a_id, b_id in pair_rows:
        cust_a = customers_by_id.get(a_id)
        cust_b = customers_by_id.get(b_id)
        if cust_a is None or cust_b is None:
            continue
        reasons: list[str] = []
        if (
            cust_a.email
            and cust_b.email
            and cust_a.email.strip().lower() == cust_b.email.strip().lower()
        ):
            reasons.append("email")
        if cust_a.name.strip().lower() == cust_b.name.strip().lower():
            reasons.append("name")
        items.append(
            DuplicateCustomerPairResponse(
                customer_a=CustomerResponse.model_validate(cust_a),
                customer_b=CustomerResponse.model_validate(cust_b),
                match_reasons=reasons,
            )
        )

    return DuplicateCustomerPairListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


async def merge_customers(
    db: AsyncSession,
    payload: CustomerMergeRequest,
    actor_user: User,
) -> CustomerMergeResponse:
    """Atomically merge source customer history into target customer."""
    source_id = payload.source_customer_id
    target_id = payload.target_customer_id

    if source_id == target_id:
        raise HTTPException(
            status_code=400, detail="Cannot merge a customer into itself"
        )

    # Lock both rows in deterministic UUID order to prevent deadlocks
    locked_rows = (
        (
            await db.execute(
                select(Customer)
                .where(Customer.id.in_([source_id, target_id]))
                .order_by(Customer.id.asc())
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    by_id = {row.id: row for row in locked_rows}
    source = by_id.get(source_id)
    target = by_id.get(target_id)

    if source is None:
        raise HTTPException(status_code=404, detail="Source customer not found")
    if target is None:
        raise HTTPException(status_code=404, detail="Target customer not found")

    if source.merged_into_id is not None:
        raise HTTPException(
            status_code=409, detail="Source customer is already merged"
        )
    if target.merged_into_id is not None:
        raise HTTPException(
            status_code=409, detail="Target customer is already merged"
        )

    if payload.source_version is not None and source.version != payload.source_version:
        raise HTTPException(status_code=409, detail=CONCURRENCY_CONFLICT_DETAIL)
    if payload.target_version is not None and target.version != payload.target_version:
        raise HTTPException(status_code=409, detail=CONCURRENCY_CONFLICT_DETAIL)

    try:
        counts: dict[str, int] = {}

        # 1. Activities
        act_res = await db.execute(
            update(Activity)
            .where(Activity.customer_id == source_id)
            .values(customer_id=target_id)
        )
        counts["activities"] = int(act_res.rowcount or 0)

        # 2. Follow-ups
        fu_res = await db.execute(
            update(FollowUp)
            .where(FollowUp.customer_id == source_id)
            .values(customer_id=target_id)
        )
        counts["follow_ups"] = int(fu_res.rowcount or 0)

        # 3. Complaints
        comp_res = await db.execute(
            update(Complaint)
            .where(Complaint.customer_id == source_id)
            .values(customer_id=target_id)
        )
        counts["complaints"] = int(comp_res.rowcount or 0)

        # 4. Addresses (prevent multiple primary addresses on target)
        target_has_primary = await db.scalar(
            select(Address.id)
            .where(Address.customer_id == target_id, Address.is_primary.is_(True))
            .limit(1)
        )
        if target_has_primary is not None:
            addr_res = await db.execute(
                update(Address)
                .where(Address.customer_id == source_id)
                .values(customer_id=target_id, is_primary=False)
            )
        else:
            addr_res = await db.execute(
                update(Address)
                .where(Address.customer_id == source_id)
                .values(customer_id=target_id)
            )
        counts["addresses"] = int(addr_res.rowcount or 0)

        # 5. Customer tags (handle uq_customer_tag conflicts)
        target_tag_ids = set(
            (
                await db.execute(
                    select(CustomerTag.tag_id).where(
                        CustomerTag.customer_id == target_id
                    )
                )
            )
            .scalars()
            .all()
        )
        if target_tag_ids:
            await db.execute(
                delete(CustomerTag).where(
                    CustomerTag.customer_id == source_id,
                    CustomerTag.tag_id.in_(target_tag_ids),
                )
            )
        tag_res = await db.execute(
            update(CustomerTag)
            .where(CustomerTag.customer_id == source_id)
            .values(customer_id=target_id)
        )
        counts["customer_tags"] = int(tag_res.rowcount or 0)

        # 6. Leads
        lead_res = await db.execute(
            update(Lead)
            .where(Lead.customer_id == source_id)
            .values(customer_id=target_id)
        )
        counts["leads"] = int(lead_res.rowcount or 0)

        # 7. Campaign messages (handle uq_campaign_customer_message conflicts)
        target_campaign_ids = set(
            (
                await db.execute(
                    select(Message.campaign_id).where(
                        Message.customer_id == target_id
                    )
                )
            )
            .scalars()
            .all()
        )
        if target_campaign_ids:
            await db.execute(
                delete(Message).where(
                    Message.customer_id == source_id,
                    Message.campaign_id.in_(target_campaign_ids),
                )
            )
        msg_res = await db.execute(
            update(Message)
            .where(Message.customer_id == source_id)
            .values(customer_id=target_id)
        )
        counts["messages"] = int(msg_res.rowcount or 0)

        # 8. Previously merged customer references (avoid merge chains)
        prev_res = await db.execute(
            update(Customer)
            .where(Customer.merged_into_id == source_id)
            .values(merged_into_id=target_id)
        )
        counts["merged_children"] = int(prev_res.rowcount or 0)

        # 9. Sample orders (reassign customer_id and keep customer_phone in sync)
        order_match = or_(
            SampleOrder.customer_id == source.id,
            and_(
                SampleOrder.customer_id.is_(None),
                SampleOrder.customer_phone == source.phone,
            ),
        )
        ord_res = await db.execute(
            update(SampleOrder)
            .where(order_match)
            .values(customer_id=target.id, customer_phone=target.phone)
        )
        counts["sample_orders"] = int(ord_res.rowcount or 0)

        # 10. Backfill blank target fields and keep latest contact timestamp
        if not target.email and source.email:
            target.email = source.email
        if not target.company and source.company:
            target.company = source.company
        if source.last_contact_at and (
            target.last_contact_at is None
            or source.last_contact_at > target.last_contact_at
        ):
            target.last_contact_at = source.last_contact_at

        # 11. Preserve source as inactive merged record
        source_phone = source.phone
        source.merged_into_id = target.id
        source.status = CustomerStatus.INACTIVE

        # 12. Audit log identifying both customer IDs and reassigned counts
        await record_audit_log(
            db,
            user_id=actor_user.id,
            action="customer.merged",
            entity_type="customer",
            entity_id=target.id,
            old_values={
                "source_customer_id": source.id,
                "target_customer_id": target.id,
                "source_phone": source_phone,
                "target_phone": target.phone,
            },
            new_values={
                "source_customer_id": source.id,
                "target_customer_id": target.id,
                "reassigned_counts": counts,
            },
        )

        await db.commit()
    except HTTPException:
        await db.rollback()
        raise
    except (IntegrityError, StaleDataError) as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail=CONCURRENCY_CONFLICT_DETAIL
        ) from exc
    except Exception:
        await db.rollback()
        raise

    await db.refresh(target)
    return CustomerMergeResponse(
        source_customer_id=source_id,
        target_customer=CustomerResponse.model_validate(target),
        reassigned_counts=counts,
    )


ERASED_LITERAL = "erased"

EXPORT_CSV_HEADERS = [
    "id",
    "name",
    "phone",
    "email",
    "company",
    "source",
    "status",
    "priority",
    "owner_email",
    "tags",
    "last_contact_at",
    "created_at",
]


async def export_customers_csv(
    db: AsyncSession,
    *,
    current_user: User,
    q: str | None = None,
    status: CustomerStatus | None = None,
    priority: CustomerPriority | None = None,
    tag: str | None = None,
    owner: str | None = None,
    contacted_before: date | datetime | None = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
) -> tuple[str, int]:
    """Export filtered customers as a formula-safe CSV and record an audit log."""
    sort_column, normalized_order = _validate_sort(sort_by, sort_order)
    where_clause, _ = _build_customer_list_filters(
        q=q,
        status=status,
        priority=priority,
        tag=tag,
        owner=owner,
        contacted_before=contacted_before,
    )

    primary_order = (
        sort_column.asc().nulls_last()
        if normalized_order == "asc"
        else sort_column.desc().nulls_last()
    )

    rows_stmt = (
        select(Customer, User.email)
        .outerjoin(User, Customer.owner_id == User.id)
        .order_by(primary_order, Customer.id.desc())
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

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(EXPORT_CSV_HEADERS)

    for customer, owner_email in rows:
        tag_list = ", ".join(tags_by_customer.get(customer.id, []))
        writer.writerow(
            [
                _csv_safe_cell(customer.id),
                _csv_safe_cell(customer.name),
                _csv_safe_cell(customer.phone),
                _csv_safe_cell(customer.email),
                _csv_safe_cell(customer.company),
                _csv_safe_cell(customer.source.value if customer.source else ""),
                _csv_safe_cell(customer.status.value if customer.status else ""),
                _csv_safe_cell(customer.priority.value if customer.priority else ""),
                _csv_safe_cell(owner_email),
                _csv_safe_cell(tag_list),
                _csv_safe_cell(
                    customer.last_contact_at.isoformat()
                    if customer.last_contact_at
                    else ""
                ),
                _csv_safe_cell(
                    customer.created_at.isoformat() if customer.created_at else ""
                ),
            ]
        )

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="customer.exported",
        entity_type="customer",
        entity_id=None,
        old_values=None,
        new_values={
            "row_count": len(rows),
            "filters": {
                "q": q.strip() if q and q.strip() else None,
                "status": status.value if status else None,
                "priority": priority.value if priority else None,
                "tag": tag.strip() if tag and tag.strip() else None,
                "owner": owner.strip() if owner and owner.strip() else None,
                "contacted_before": (
                    contacted_before.isoformat() if contacted_before else None
                ),
                "sort_by": sort_by,
                "sort_order": normalized_order,
            },
        },
    )
    await db.commit()

    return buffer.getvalue(), len(rows)


async def erase_customer(
    db: AsyncSession,
    customer_id: UUID,
    payload: CustomerEraseRequest,
    current_user: User,
) -> CustomerEraseResponse:
    """Anonymize personal data for a customer without hard-deleting history."""
    stmt = (
        select(Customer)
        .where(Customer.id == customer_id)
        .with_for_update()
    )
    customer = (await db.execute(stmt)).scalar_one_or_none()
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    if payload.version is not None and customer.version != payload.version:
        raise HTTPException(status_code=409, detail=CONCURRENCY_CONFLICT_DETAIL)

    already_erased = (
        customer.name == ERASED_LITERAL
        and customer.phone == ERASED_LITERAL
        and customer.email == ERASED_LITERAL
        and customer.company == ERASED_LITERAL
        and customer.status == CustomerStatus.INACTIVE
    )
    if already_erased:
        return CustomerEraseResponse(
            customer=CustomerResponse.model_validate(customer),
            erased_counts={
                "addresses": 0,
                "leads": 0,
                "messages": 0,
                "sample_orders": 0,
            },
            already_erased=True,
        )

    original_phone = customer.phone

    try:
        customer.name = ERASED_LITERAL
        customer.phone = ERASED_LITERAL
        customer.email = ERASED_LITERAL
        customer.company = ERASED_LITERAL
        customer.status = CustomerStatus.INACTIVE
        customer.opted_out = True

        addr_result = await db.execute(
            update(Address)
            .where(Address.customer_id == customer.id)
            .values(
                address_line_1=ERASED_LITERAL,
                address_line_2=ERASED_LITERAL,
                city=ERASED_LITERAL,
                state=ERASED_LITERAL,
                postal_code=ERASED_LITERAL,
            )
        )

        lead_result = await db.execute(
            update(Lead)
            .where(Lead.customer_id == customer.id)
            .values(
                name=ERASED_LITERAL,
                phone=ERASED_LITERAL,
                email=ERASED_LITERAL,
            )
        )

        msg_result = await db.execute(
            update(Message)
            .where(Message.customer_id == customer.id)
            .values(recipient=ERASED_LITERAL)
        )

        order_match = (
            or_(
                SampleOrder.customer_id == customer.id,
                and_(
                    SampleOrder.customer_id.is_(None),
                    SampleOrder.customer_phone == original_phone,
                ),
            )
            if original_phone and original_phone != ERASED_LITERAL
            else SampleOrder.customer_id == customer.id
        )
        order_result = await db.execute(
            update(SampleOrder)
            .where(order_match)
            .values(customer_id=customer.id, customer_phone=ERASED_LITERAL)
        )
        order_count = int(order_result.rowcount or 0)

        erased_counts = {
            "addresses": int(addr_result.rowcount or 0),
            "leads": int(lead_result.rowcount or 0),
            "messages": int(msg_result.rowcount or 0),
            "sample_orders": order_count,
        }

        await record_audit_log(
            db,
            user_id=current_user.id,
            action="customer.erased",
            entity_type="customer",
            entity_id=customer.id,
            old_values={
                "erased_fields": ["name", "phone", "email", "company"],
                "pii_redacted": True,
            },
            new_values={
                "name": ERASED_LITERAL,
                "phone": ERASED_LITERAL,
                "email": ERASED_LITERAL,
                "company": ERASED_LITERAL,
                "status": CustomerStatus.INACTIVE.value,
                "erased_counts": erased_counts,
            },
        )

        await db.commit()
    except (IntegrityError, StaleDataError) as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail=CONCURRENCY_CONFLICT_DETAIL
        ) from exc
    except Exception:
        await db.rollback()
        raise

    await db.refresh(customer)
    return CustomerEraseResponse(
        customer=CustomerResponse.model_validate(customer),
        erased_counts=erased_counts,
        already_erased=False,
    )
