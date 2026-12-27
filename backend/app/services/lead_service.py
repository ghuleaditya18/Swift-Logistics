import math
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.customer import Customer, CustomerPriority, CustomerStatus
from app.models.lead import Lead, LeadStage
from app.models.user import User, UserRole
from app.schemas.lead import (
    LeadActivityCreateRequest,
    LeadCreateRequest,
    LeadListResponse,
    LeadResponse,
    LeadStageChangeRequest,
    LeadStageChangeResponse,
    LeadUpdateRequest,
)
from app.services.audit_service import record_audit_log
from app.services.customer_service import (
    _get_default_country_code,
    _normalize_or_422,
    _validate_owner_exists,
)

OPEN_STAGES = {
    LeadStage.NEW,
    LeadStage.CONTACTED,
    LeadStage.QUALIFIED,
    LeadStage.PROPOSAL,
}

NEXT_STAGE_MAP = {
    LeadStage.NEW: LeadStage.CONTACTED,
    LeadStage.CONTACTED: LeadStage.QUALIFIED,
    LeadStage.QUALIFIED: LeadStage.PROPOSAL,
    LeadStage.PROPOSAL: LeadStage.WON,
}


async def _find_active_customer_by_phone(
    db: AsyncSession, phone: str
) -> Customer | None:
    return (
        await db.execute(
            select(Customer).where(
                Customer.phone == phone,
                Customer.status == CustomerStatus.ACTIVE,
                Customer.merged_into_id.is_(None),
            )
        )
    ).scalar_one_or_none()


async def _to_lead_response(db: AsyncSession, lead: Lead) -> LeadResponse:
    match = await _find_active_customer_by_phone(db, lead.phone)
    data = LeadResponse.model_validate(lead)
    if match is not None:
        data.existing_customer_match = True
        data.matching_customer_id = match.id
    return data


async def create_lead(
    db: AsyncSession,
    payload: LeadCreateRequest,
    current_user: User,
) -> LeadResponse:
    country_code = await _get_default_country_code(db)
    phone = _normalize_or_422(payload.phone, country_code)

    owner_id = payload.owner_id or current_user.id
    await _validate_owner_exists(db, owner_id)

    matching_customer = await _find_active_customer_by_phone(db, phone)

    lead = Lead(
        name=payload.name.strip(),
        phone=phone,
        email=str(payload.email).strip().lower() if payload.email else None,
        source=payload.source,
        need=payload.need.strip() if payload.need else None,
        expected_value=payload.expected_value,
        stage=LeadStage.NEW,
        owner_id=owner_id,
    )
    db.add(lead)
    await db.flush()

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="lead.created",
        entity_type="lead",
        entity_id=lead.id,
        old_values=None,
        new_values={
            "name": lead.name,
            "stage": lead.stage.value,
            "source": lead.source.value,
            "existing_customer_match": matching_customer is not None,
        },
    )
    await db.commit()
    await db.refresh(lead)

    resp = LeadResponse.model_validate(lead)
    if matching_customer is not None:
        resp.existing_customer_match = True
        resp.matching_customer_id = matching_customer.id
    return resp


async def list_leads(
    db: AsyncSession,
    *,
    q: str | None = None,
    stage: LeadStage | None = None,
    owner_id: UUID | None = None,
    page: int = 1,
    page_size: int = 20,
) -> LeadListResponse:
    filters = []
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                Lead.name.ilike(pattern),
                Lead.phone.ilike(pattern),
                Lead.email.ilike(pattern),
            )
        )
    if stage is not None:
        filters.append(Lead.stage == stage)
    if owner_id is not None:
        filters.append(Lead.owner_id == owner_id)

    where_clause = and_(*filters) if filters else None

    count_stmt = select(func.count()).select_from(Lead)
    if where_clause is not None:
        count_stmt = count_stmt.where(where_clause)
    total = int(await db.scalar(count_stmt) or 0)
    pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    stmt = (
        select(Lead)
        .order_by(Lead.created_at.desc(), Lead.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    if where_clause is not None:
        stmt = stmt.where(where_clause)

    leads = (await db.execute(stmt)).scalars().all()

    phones = list({lead.phone for lead in leads})
    matches_by_phone: dict[str, UUID] = {}
    if phones:
        rows = (
            await db.execute(
                select(Customer.phone, Customer.id).where(
                    Customer.phone.in_(phones),
                    Customer.status == CustomerStatus.ACTIVE,
                    Customer.merged_into_id.is_(None),
                )
            )
        ).all()
        matches_by_phone = {phone: cid for phone, cid in rows}

    items: list[LeadResponse] = []
    for lead in leads:
        item = LeadResponse.model_validate(lead)
        matched_id = matches_by_phone.get(lead.phone)
        if matched_id is not None:
            item.existing_customer_match = True
            item.matching_customer_id = matched_id
        items.append(item)

    return LeadListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


async def get_lead_by_id(db: AsyncSession, lead_id: UUID) -> LeadResponse:
    lead = await db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    return await _to_lead_response(db, lead)


async def update_lead(
    db: AsyncSession,
    lead_id: UUID,
    payload: LeadUpdateRequest,
    current_user: User,
) -> LeadResponse:
    lead = await db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")

    if payload.name is not None:
        lead.name = payload.name.strip()
    if payload.phone is not None:
        country_code = await _get_default_country_code(db)
        lead.phone = _normalize_or_422(payload.phone, country_code)
    if payload.email is not None:
        lead.email = str(payload.email).strip().lower()
    if payload.source is not None:
        lead.source = payload.source
    if payload.need is not None:
        lead.need = payload.need.strip() or None
    if payload.expected_value is not None:
        lead.expected_value = payload.expected_value
    if payload.proposal_amount is not None:
        lead.proposal_amount = payload.proposal_amount
    if payload.lost_reason is not None:
        lead.lost_reason = payload.lost_reason.strip() or None
    if payload.owner_id is not None:
        await _validate_owner_exists(db, payload.owner_id)
        lead.owner_id = payload.owner_id

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="lead.updated",
        entity_type="lead",
        entity_id=lead.id,
        old_values=None,
        new_values={"stage": lead.stage.value},
    )
    await db.commit()
    await db.refresh(lead)
    return await _to_lead_response(db, lead)


async def add_lead_activity(
    db: AsyncSession,
    lead_id: UUID,
    payload: LeadActivityCreateRequest,
    current_user: User,
) -> Activity:
    lead = await db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")

    activity = Activity(
        lead_id=lead.id,
        user_id=current_user.id,
        type=payload.type,
        title=payload.title.strip(),
        details=payload.details.strip() if payload.details else None,
        happened_at=payload.happened_at or datetime.now(timezone.utc),
    )
    db.add(activity)
    await db.commit()
    await db.refresh(activity)
    return activity


async def transition_lead_stage(
    db: AsyncSession,
    lead_id: UUID,
    payload: LeadStageChangeRequest,
    current_user: User,
) -> LeadStageChangeResponse:
    stmt = select(Lead).where(Lead.id == lead_id).with_for_update()
    lead = (await db.execute(stmt)).scalar_one_or_none()
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")

    current_stage = lead.stage
    target_stage = payload.stage

    if current_stage == LeadStage.WON:
        raise HTTPException(
            status_code=409,
            detail="Lead is already won and cannot change stage",
        )

    if current_stage == target_stage:
        raise HTTPException(
            status_code=409,
            detail=f"Lead is already in '{current_stage.value}' stage",
        )

    # Apply any inline field updates supplied with the transition
    if payload.need is not None:
        lead.need = payload.need.strip() or None
    if payload.expected_value is not None:
        lead.expected_value = payload.expected_value
    if payload.proposal_amount is not None:
        lead.proposal_amount = payload.proposal_amount

    converted_customer_id: UUID | None = None
    linked_existing = False

    try:
        # Rule: lost -> new (Admin/Manager only)
        if current_stage == LeadStage.LOST and target_stage == LeadStage.NEW:
            if current_user.role not in {UserRole.ADMIN, UserRole.MANAGER}:
                raise HTTPException(
                    status_code=403,
                    detail="Only Admin or Manager can reopen a lost lead",
                )
            lead.stage = LeadStage.NEW
            lead.lost_reason = None

        # Rule: any open stage -> lost (lost_reason mandatory)
        elif current_stage in OPEN_STAGES and target_stage == LeadStage.LOST:
            reason = (payload.lost_reason or lead.lost_reason or "").strip()
            if not reason:
                raise HTTPException(
                    status_code=409,
                    detail="Lost reason is required when marking a lead as lost",
                )
            lead.stage = LeadStage.LOST
            lead.lost_reason = reason

        # Rule: sequential forward transitions
        elif NEXT_STAGE_MAP.get(current_stage) == target_stage:
            if target_stage == LeadStage.CONTACTED:
                activity_count = int(
                    await db.scalar(
                        select(func.count())
                        .select_from(Activity)
                        .where(Activity.lead_id == lead.id)
                    )
                    or 0
                )
                if activity_count < 1:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "At least one activity must be logged before "
                            "moving a lead to contacted"
                        ),
                    )
                lead.stage = LeadStage.CONTACTED

            elif target_stage == LeadStage.QUALIFIED:
                if lead.expected_value is None or not (lead.need or "").strip():
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Expected value and need are required before "
                            "moving a lead to qualified"
                        ),
                    )
                lead.stage = LeadStage.QUALIFIED

            elif target_stage == LeadStage.PROPOSAL:
                if lead.proposal_amount is None:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Proposal amount is required before moving "
                            "a lead to proposal"
                        ),
                    )
                lead.stage = LeadStage.PROPOSAL

            elif target_stage == LeadStage.WON:
                existing_customer = await _find_active_customer_by_phone(
                    db, lead.phone
                )
                if existing_customer is not None:
                    customer = existing_customer
                    linked_existing = True
                else:
                    customer = Customer(
                        name=lead.name,
                        phone=lead.phone,
                        email=lead.email,
                        company=None,
                        source=lead.source,
                        status=CustomerStatus.ACTIVE,
                        priority=CustomerPriority.NORMAL,
                        owner_id=lead.owner_id,
                    )
                    db.add(customer)
                    await db.flush()

                lead.customer_id = customer.id
                lead.stage = LeadStage.WON
                converted_customer_id = customer.id

        else:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Invalid stage transition from '{current_stage.value}' "
                    f"to '{target_stage.value}'"
                ),
            )

        await record_audit_log(
            db,
            user_id=current_user.id,
            action="lead.stage_changed",
            entity_type="lead",
            entity_id=lead.id,
            old_values={"stage": current_stage.value},
            new_values={
                "stage": lead.stage.value,
                "converted_customer_id": (
                    str(converted_customer_id) if converted_customer_id else None
                ),
                "linked_existing_customer": linked_existing,
            },
        )
        await db.commit()
    except HTTPException:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        raise

    await db.refresh(lead)
    lead_resp = await _to_lead_response(db, lead)
    return LeadStageChangeResponse(
        lead=lead_resp,
        converted_customer_id=converted_customer_id,
        linked_existing_customer=linked_existing,
    )
