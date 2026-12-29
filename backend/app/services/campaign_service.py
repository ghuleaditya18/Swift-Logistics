import math
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.campaign import Campaign, Message, Segment, Template
from app.models.customer import Customer, CustomerPriority, CustomerStatus
from app.models.user import User
from app.schemas.campaign import (
    CampaignCreateRequest,
    CampaignLaunchResponse,
    CampaignResponse,
    OutboxListResponse,
    OutboxMessageResponse,
    SegmentCreateRequest,
    SegmentPreviewCustomer,
    SegmentPreviewResponse,
    SegmentResponse,
    TemplateCreateRequest,
    TemplateResponse,
    TemplateUpdateRequest,
)
from app.services.audit_service import record_audit_log


def _build_segment_filters(filters_dict: dict) -> list:
    clauses = [
        Customer.merged_into_id.is_(None),
        Customer.opted_out.is_(False),
        Customer.phone != "erased",
    ]
    status_val = filters_dict.get("status")
    if status_val:
        try:
            clauses.append(Customer.status == CustomerStatus(status_val))
        except ValueError:
            pass
    priority_val = filters_dict.get("priority")
    if priority_val:
        try:
            clauses.append(Customer.priority == CustomerPriority(priority_val))
        except ValueError:
            pass
    q = filters_dict.get("q")
    if q and isinstance(q, str) and q.strip():
        clauses.append(Customer.name.ilike(f"%{q.strip()}%"))
    return clauses


async def create_segment(
    db: AsyncSession, payload: SegmentCreateRequest, current_user: User
) -> SegmentResponse:
    seg = Segment(
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        filters=payload.filters or {},
        created_by=current_user.id,
    )
    db.add(seg)
    try:
        await db.commit()
    except Exception as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail="Segment name already exists."
        ) from exc
    await db.refresh(seg)
    return SegmentResponse.model_validate(seg)


async def list_segments(db: AsyncSession) -> list[SegmentResponse]:
    rows = (
        (await db.execute(select(Segment).order_by(Segment.created_at.desc())))
        .scalars()
        .all()
    )
    return [SegmentResponse.model_validate(r) for r in rows]


async def preview_segment(
    db: AsyncSession, segment_id: UUID
) -> SegmentPreviewResponse:
    seg = await db.get(Segment, segment_id)
    if seg is None:
        raise HTTPException(status_code=404, detail="Segment not found")

    clauses = _build_segment_filters(seg.filters or {})
    total = int(
        await db.scalar(
            select(func.count()).select_from(Customer).where(and_(*clauses))
        )
        or 0
    )
    sample = (
        (
            await db.execute(
                select(Customer)
                .where(and_(*clauses))
                .order_by(Customer.created_at.desc())
                .limit(10)
            )
        )
        .scalars()
        .all()
    )
    return SegmentPreviewResponse(
        segment_id=seg.id,
        total_matching=total,
        sample_customers=[
            SegmentPreviewCustomer(
                id=c.id,
                name=c.name,
                phone=c.phone,
                email=c.email,
                status=c.status.value,
                priority=c.priority.value,
            )
            for c in sample
        ],
    )


async def create_template(
    db: AsyncSession, payload: TemplateCreateRequest, current_user: User
) -> TemplateResponse:
    tpl = Template(
        name=payload.name.strip(),
        channel=payload.channel,
        subject=payload.subject.strip() if payload.subject else None,
        body=payload.body,
        created_by=current_user.id,
    )
    db.add(tpl)
    try:
        await db.commit()
    except Exception as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail="Template name already exists."
        ) from exc
    await db.refresh(tpl)
    return TemplateResponse.model_validate(tpl)


async def list_templates(db: AsyncSession) -> list[TemplateResponse]:
    rows = (
        (await db.execute(select(Template).order_by(Template.created_at.desc())))
        .scalars()
        .all()
    )
    return [TemplateResponse.model_validate(r) for r in rows]


async def update_template(
    db: AsyncSession, template_id: UUID, payload: TemplateUpdateRequest
) -> TemplateResponse:
    tpl = await db.get(Template, template_id)
    if tpl is None:
        raise HTTPException(status_code=404, detail="Template not found")
    if payload.subject is not None:
        tpl.subject = payload.subject.strip() or None
    if payload.body is not None:
        tpl.body = payload.body
    await db.commit()
    await db.refresh(tpl)
    return TemplateResponse.model_validate(tpl)


async def create_campaign(
    db: AsyncSession, payload: CampaignCreateRequest, current_user: User
) -> CampaignResponse:
    if await db.get(Segment, payload.segment_id) is None:
        raise HTTPException(status_code=404, detail="Segment not found")
    if await db.get(Template, payload.template_id) is None:
        raise HTTPException(status_code=404, detail="Template not found")

    camp = Campaign(
        name=payload.name.strip(),
        segment_id=payload.segment_id,
        template_id=payload.template_id,
        status="draft",
        created_by=current_user.id,
    )
    db.add(camp)
    await db.commit()
    await db.refresh(camp)
    return CampaignResponse.model_validate(camp)


async def list_campaigns(db: AsyncSession) -> list[CampaignResponse]:
    rows = (
        (await db.execute(select(Campaign).order_by(Campaign.created_at.desc())))
        .scalars()
        .all()
    )
    return [CampaignResponse.model_validate(r) for r in rows]


async def launch_campaign(
    db: AsyncSession, campaign_id: UUID, current_user: User
) -> CampaignLaunchResponse:
    camp = await db.get(Campaign, campaign_id)
    if camp is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    seg = await db.get(Segment, camp.segment_id)
    tpl = await db.get(Template, camp.template_id)
    if seg is None or tpl is None:
        raise HTTPException(status_code=404, detail="Segment or template missing")

    # Count opted-out customers excluded from this segment
    base_no_opt_filter = [
        Customer.merged_into_id.is_(None),
        Customer.phone != "erased",
        Customer.opted_out.is_(True),
    ]
    skipped_opted_out = int(
        await db.scalar(
            select(func.count())
            .select_from(Customer)
            .where(and_(*base_no_opt_filter))
        )
        or 0
    )

    clauses = _build_segment_filters(seg.filters or {})
    customers = (
        (await db.execute(select(Customer).where(and_(*clauses))))
        .scalars()
        .all()
    )

    queued = 0
    for c in customers:
        recipient = c.email if tpl.channel == "email" else c.phone
        if not recipient:
            continue
        rendered_body = tpl.body.replace("{{name}}", c.name)
        stmt = (
            pg_insert(Message)
            .values(
                campaign_id=camp.id,
                customer_id=c.id,
                recipient=recipient,
                body=rendered_body,
                status="simulated_queued",
                attempts=1,
                error_message=(
                    "No live SMS/email provider configured "
                    "(queued in outbox)."
                ),
                sent_at=None,
            )
            .on_conflict_do_nothing(
                constraint="uq_campaign_customer_message"
            )
        )
        res = await db.execute(stmt)
        if res.rowcount:
            queued += 1

    camp.status = "queued"
    camp.sent_at = datetime.now(timezone.utc)

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="campaign.launched",
        entity_type="campaign",
        entity_id=camp.id,
        old_values={"status": "draft"},
        new_values={
            "status": "queued",
            "queued_messages": queued,
            "skipped_opted_out": skipped_opted_out,
            "delivery_mode": "queued_simulated",
        },
    )
    await db.commit()
    await db.refresh(camp)

    return CampaignLaunchResponse(
        campaign=CampaignResponse.model_validate(camp),
        queued_messages=queued,
        skipped_opted_out=skipped_opted_out,
        delivery_mode="queued_simulated",
    )


async def list_outbox_messages(
    db: AsyncSession,
    *,
    campaign_id: UUID | None = None,
    status_filter: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> OutboxListResponse:
    filters = []
    if campaign_id is not None:
        filters.append(Message.campaign_id == campaign_id)
    if status_filter and status_filter != "all":
        filters.append(Message.status == status_filter)
    where_clause = and_(*filters) if filters else None

    count_stmt = select(func.count()).select_from(Message)
    if where_clause is not None:
        count_stmt = count_stmt.where(where_clause)
    total = int(await db.scalar(count_stmt) or 0)
    pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    stmt = (
        select(Message)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    if where_clause is not None:
        stmt = stmt.where(where_clause)
    rows = (await db.execute(stmt)).scalars().all()
    return OutboxListResponse(
        items=[OutboxMessageResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


async def retry_outbox_message(
    db: AsyncSession, message_id: UUID
) -> OutboxMessageResponse:
    msg = await db.get(Message, message_id)
    if msg is None:
        raise HTTPException(status_code=404, detail="Message not found")
    msg.attempts += 1
    msg.status = "simulated_queued"
    msg.error_message = "Re-queued in outbox (no live SMS/email provider configured)."
    await db.commit()
    await db.refresh(msg)
    return OutboxMessageResponse.model_validate(msg)
