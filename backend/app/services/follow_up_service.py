import math
from datetime import datetime, time, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.follow_up import FollowUp
from app.models.lead import Lead
from app.models.user import User
from app.schemas.follow_up import (
    FollowUpCompleteRequest,
    FollowUpCreateRequest,
    FollowUpListResponse,
    FollowUpResponse,
    FollowUpUpdateRequest,
    FollowUpView,
)
from app.services.audit_service import record_audit_log
from app.services.customer_service import _validate_owner_exists


def _ensure_tz_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_response(
    fu: FollowUp,
    *,
    owner_email: str | None = None,
    target_name: str | None = None,
) -> FollowUpResponse:
    return FollowUpResponse(
        id=fu.id,
        customer_id=fu.customer_id,
        lead_id=fu.lead_id,
        owner_id=fu.owner_id,
        owner_email=owner_email,
        target_name=target_name,
        type=fu.type,
        due_at=fu.due_at,
        done_at=fu.done_at,
        outcome=fu.outcome,
        created_at=fu.created_at,
        updated_at=fu.updated_at,
    )


async def _load_response(db: AsyncSession, fu: FollowUp) -> FollowUpResponse:
    owner_email = await db.scalar(
        select(User.email).where(User.id == fu.owner_id)
    )
    target_name: str | None = None
    if fu.customer_id is not None:
        target_name = await db.scalar(
            select(Customer.name).where(Customer.id == fu.customer_id)
        )
    elif fu.lead_id is not None:
        target_name = await db.scalar(
            select(Lead.name).where(Lead.id == fu.lead_id)
        )
    return _to_response(fu, owner_email=owner_email, target_name=target_name)


async def create_follow_up(
    db: AsyncSession,
    payload: FollowUpCreateRequest,
    current_user: User,
) -> FollowUpResponse:
    if payload.customer_id is not None:
        exists_customer = await db.get(Customer, payload.customer_id)
        if exists_customer is None:
            raise HTTPException(status_code=404, detail="Customer not found")

    if payload.lead_id is not None:
        exists_lead = await db.get(Lead, payload.lead_id)
        if exists_lead is None:
            raise HTTPException(status_code=404, detail="Lead not found")

    owner_id = payload.owner_id or current_user.id
    await _validate_owner_exists(db, owner_id)

    due_at = _ensure_tz_aware(payload.due_at)
    follow_up = FollowUp(
        customer_id=payload.customer_id,
        lead_id=payload.lead_id,
        owner_id=owner_id,
        type=payload.type.strip(),
        due_at=due_at,
        outcome=payload.outcome.strip() if payload.outcome else None,
    )
    db.add(follow_up)
    await db.flush()

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="follow_up.created",
        entity_type="follow_up",
        entity_id=follow_up.id,
        old_values=None,
        new_values={
            "type": follow_up.type,
            "due_at": follow_up.due_at.isoformat(),
            "customer_id": (
                str(follow_up.customer_id) if follow_up.customer_id else None
            ),
            "lead_id": str(follow_up.lead_id) if follow_up.lead_id else None,
            "owner_id": str(follow_up.owner_id),
        },
    )
    await db.commit()
    await db.refresh(follow_up)
    return await _load_response(db, follow_up)


async def list_follow_ups(
    db: AsyncSession,
    *,
    view: FollowUpView = FollowUpView.ALL,
    owner_id: UUID | None = None,
    customer_id: UUID | None = None,
    lead_id: UUID | None = None,
    page: int = 1,
    page_size: int = 20,
) -> FollowUpListResponse:
    now = datetime.now(timezone.utc)
    today_start = datetime.combine(now.date(), time.min, tzinfo=timezone.utc)
    today_end = datetime.combine(now.date(), time.max, tzinfo=timezone.utc)

    filters = []
    if view == FollowUpView.OVERDUE:
        filters.extend(
            [FollowUp.done_at.is_(None), FollowUp.due_at < today_start]
        )
    elif view == FollowUpView.TODAY:
        filters.extend(
            [
                FollowUp.done_at.is_(None),
                FollowUp.due_at >= today_start,
                FollowUp.due_at <= today_end,
            ]
        )
    elif view == FollowUpView.UPCOMING:
        filters.extend(
            [FollowUp.done_at.is_(None), FollowUp.due_at > today_end]
        )
    elif view == FollowUpView.COMPLETED:
        filters.append(FollowUp.done_at.is_not(None))

    if owner_id is not None:
        filters.append(FollowUp.owner_id == owner_id)
    if customer_id is not None:
        filters.append(FollowUp.customer_id == customer_id)
    if lead_id is not None:
        filters.append(FollowUp.lead_id == lead_id)

    where_clause = and_(*filters) if filters else None

    count_stmt = select(func.count()).select_from(FollowUp)
    if where_clause is not None:
        count_stmt = count_stmt.where(where_clause)
    total = int(await db.scalar(count_stmt) or 0)
    pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    order_by = (
        (FollowUp.done_at.desc(), FollowUp.id.desc())
        if view == FollowUpView.COMPLETED
        else (FollowUp.due_at.asc(), FollowUp.id.desc())
    )

    stmt = (
        select(FollowUp, User.email, Customer.name, Lead.name)
        .outerjoin(User, FollowUp.owner_id == User.id)
        .outerjoin(Customer, FollowUp.customer_id == Customer.id)
        .outerjoin(Lead, FollowUp.lead_id == Lead.id)
        .order_by(*order_by)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    if where_clause is not None:
        stmt = stmt.where(where_clause)

    rows = (await db.execute(stmt)).all()
    items = [
        _to_response(
            fu,
            owner_email=owner_email,
            target_name=customer_name or lead_name,
        )
        for fu, owner_email, customer_name, lead_name in rows
    ]

    return FollowUpListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


async def get_follow_up_by_id(
    db: AsyncSession, follow_up_id: UUID
) -> FollowUpResponse:
    fu = await db.get(FollowUp, follow_up_id)
    if fu is None:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    return await _load_response(db, fu)


async def update_follow_up(
    db: AsyncSession,
    follow_up_id: UUID,
    payload: FollowUpUpdateRequest,
    current_user: User,
) -> FollowUpResponse:
    fu = await db.get(FollowUp, follow_up_id)
    if fu is None:
        raise HTTPException(status_code=404, detail="Follow-up not found")

    old_values = {
        "type": fu.type,
        "due_at": fu.due_at.isoformat(),
        "owner_id": str(fu.owner_id),
        "outcome": fu.outcome,
    }

    if payload.type is not None:
        fu.type = payload.type.strip()
    if payload.due_at is not None:
        fu.due_at = _ensure_tz_aware(payload.due_at)
    if payload.owner_id is not None:
        await _validate_owner_exists(db, payload.owner_id)
        fu.owner_id = payload.owner_id
    if payload.outcome is not None:
        fu.outcome = payload.outcome.strip() or None

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="follow_up.updated",
        entity_type="follow_up",
        entity_id=fu.id,
        old_values=old_values,
        new_values={
            "type": fu.type,
            "due_at": fu.due_at.isoformat(),
            "owner_id": str(fu.owner_id),
            "outcome": fu.outcome,
        },
    )
    await db.commit()
    await db.refresh(fu)
    return await _load_response(db, fu)


async def complete_follow_up(
    db: AsyncSession,
    follow_up_id: UUID,
    payload: FollowUpCompleteRequest,
    current_user: User,
) -> FollowUpResponse:
    fu = await db.get(FollowUp, follow_up_id)
    if fu is None:
        raise HTTPException(status_code=404, detail="Follow-up not found")

    if fu.done_at is not None:
        raise HTTPException(
            status_code=409,
            detail="Follow-up is already completed",
        )

    fu.done_at = datetime.now(timezone.utc)
    if payload.outcome is not None:
        fu.outcome = payload.outcome.strip() or None

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="follow_up.completed",
        entity_type="follow_up",
        entity_id=fu.id,
        old_values={"done_at": None},
        new_values={
            "done_at": fu.done_at.isoformat(),
            "outcome": fu.outcome,
        },
    )
    await db.commit()
    await db.refresh(fu)
    return await _load_response(db, fu)
