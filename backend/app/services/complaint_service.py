import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.complaint import (
    Attachment,
    Complaint,
    ComplaintComment,
    ComplaintStatus,
    ComplaintUrgency,
)
from app.models.customer import Customer
from app.models.system import Setting
from app.models.user import User, UserRole
from app.schemas.complaint import (
    ComplaintAttachmentResponse,
    ComplaintCommentCreateRequest,
    ComplaintCommentResponse,
    ComplaintCreateRequest,
    ComplaintDetailResponse,
    ComplaintListResponse,
    ComplaintResponse,
    ComplaintUpdateRequest,
    SlaCheckResponse,
)
from app.services.audit_service import record_audit_log
from app.services.customer_service import _validate_owner_exists
from app.services.notification_service import create_notification

ATTACHMENTS_DIR = Path(__file__).resolve().parents[2] / "storage" / "attachments"
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_ATTACHMENT_TYPES = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "application/pdf",
    "text/plain",
    "text/csv",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

DEFAULT_SLA_HOURS = {
    "high": {"first_response": 2, "resolution": 24},
    "medium": {"first_response": 8, "resolution": 72},
    "low": {"first_response": 24, "resolution": 168},
}


async def _get_sla_hours(
    db: AsyncSession, urgency: ComplaintUrgency
) -> tuple[int, int]:
    defaults = DEFAULT_SLA_HOURS.get(urgency.value, DEFAULT_SLA_HOURS["medium"])
    setting = (
        await db.execute(
            select(Setting).where(Setting.key == "complaint_service_times")
        )
    ).scalar_one_or_none()
    if setting and isinstance(setting.value, dict):
        cfg = setting.value.get(urgency.value)
        if isinstance(cfg, dict):
            fr = int(cfg.get("first_response_hours", defaults["first_response"]))
            res = int(cfg.get("resolution_hours", defaults["resolution"]))
            return max(1, fr), max(1, res)
    return defaults["first_response"], defaults["resolution"]


def _to_response(
    comp: Complaint,
    *,
    customer_name: str | None = None,
    owner_email: str | None = None,
) -> ComplaintResponse:
    return ComplaintResponse(
        id=comp.id,
        number=comp.number,
        customer_id=comp.customer_id,
        customer_name=customer_name,
        order_number=comp.order_number,
        category=comp.category,
        description=comp.description,
        urgency=comp.urgency,
        status=comp.status,
        owner_id=comp.owner_id,
        owner_email=owner_email,
        first_response_due=comp.first_response_due,
        resolve_due=comp.resolve_due,
        first_responded_at=comp.first_responded_at,
        resolved_at=comp.resolved_at,
        breached=comp.breached,
        created_at=comp.created_at,
        updated_at=comp.updated_at,
    )


async def create_complaint(
    db: AsyncSession,
    payload: ComplaintCreateRequest,
    current_user: User,
) -> ComplaintResponse:
    customer = await db.get(Customer, payload.customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    owner_id = payload.owner_id or current_user.id
    await _validate_owner_exists(db, owner_id)

    now = datetime.now(timezone.utc)
    fr_hours, res_hours = await _get_sla_hours(db, payload.urgency)
    number = f"CMP-{now.strftime('%Y%m%d')}-{uuid4().hex[:6].upper()}"

    comp = Complaint(
        number=number,
        customer_id=customer.id,
        order_number=payload.order_number.strip() if payload.order_number else None,
        category=payload.category.strip(),
        description=payload.description.strip(),
        urgency=payload.urgency,
        status=ComplaintStatus.OPEN,
        owner_id=owner_id,
        first_response_due=now + timedelta(hours=fr_hours),
        resolve_due=now + timedelta(hours=res_hours),
        breached=False,
    )
    db.add(comp)
    await db.flush()

    await create_notification(
        db,
        user_id=owner_id,
        title=f"New Complaint {comp.number}",
        message=f"{comp.urgency.value.upper()} complaint assigned for {customer.name}.",
        notification_type="complaint_assigned",
        event_key=f"complaint.created.{comp.id}.{owner_id}",
    )

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="complaint.created",
        entity_type="complaint",
        entity_id=comp.id,
        old_values=None,
        new_values={
            "number": comp.number,
            "urgency": comp.urgency.value,
            "status": comp.status.value,
            "customer_id": str(customer.id),
        },
    )
    await db.commit()
    await db.refresh(comp)

    owner_email = await db.scalar(select(User.email).where(User.id == owner_id))
    return _to_response(comp, customer_name=customer.name, owner_email=owner_email)


async def list_complaints(
    db: AsyncSession,
    *,
    q: str | None = None,
    status: ComplaintStatus | None = None,
    urgency: ComplaintUrgency | None = None,
    breached: bool | None = None,
    page: int = 1,
    page_size: int = 20,
) -> ComplaintListResponse:
    filters = []
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                Complaint.number.ilike(pattern),
                Complaint.category.ilike(pattern),
                Complaint.order_number.ilike(pattern),
                Customer.name.ilike(pattern),
            )
        )
    if status is not None:
        filters.append(Complaint.status == status)
    if urgency is not None:
        filters.append(Complaint.urgency == urgency)
    if breached is not None:
        filters.append(Complaint.breached == breached)

    where_clause = and_(*filters) if filters else None

    count_stmt = (
        select(func.count())
        .select_from(Complaint)
        .outerjoin(Customer, Complaint.customer_id == Customer.id)
    )
    if where_clause is not None:
        count_stmt = count_stmt.where(where_clause)
    total = int(await db.scalar(count_stmt) or 0)
    pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    stmt = (
        select(Complaint, Customer.name, User.email)
        .outerjoin(Customer, Complaint.customer_id == Customer.id)
        .outerjoin(User, Complaint.owner_id == User.id)
        .order_by(Complaint.created_at.desc(), Complaint.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    if where_clause is not None:
        stmt = stmt.where(where_clause)

    rows = (await db.execute(stmt)).all()
    items = [
        _to_response(c, customer_name=c_name, owner_email=o_email)
        for c, c_name, o_email in rows
    ]
    return ComplaintListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


async def get_complaint_detail(
    db: AsyncSession, complaint_id: UUID
) -> ComplaintDetailResponse:
    row = (
        await db.execute(
            select(Complaint, Customer.name, User.email)
            .outerjoin(Customer, Complaint.customer_id == Customer.id)
            .outerjoin(User, Complaint.owner_id == User.id)
            .where(Complaint.id == complaint_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Complaint not found")

    comp, customer_name, owner_email = row

    comment_rows = (
        await db.execute(
            select(ComplaintComment, User.email)
            .outerjoin(User, ComplaintComment.author_id == User.id)
            .where(ComplaintComment.complaint_id == comp.id)
            .order_by(ComplaintComment.created_at.asc())
        )
    ).all()
    comments = [
        ComplaintCommentResponse(
            id=cm.id,
            complaint_id=cm.complaint_id,
            author_id=cm.author_id,
            author_email=a_email,
            text=cm.text,
            created_at=cm.created_at,
        )
        for cm, a_email in comment_rows
    ]

    att_rows = (
        (
            await db.execute(
                select(Attachment)
                .where(Attachment.complaint_id == comp.id)
                .order_by(Attachment.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    attachments = [
        ComplaintAttachmentResponse.model_validate(a) for a in att_rows
    ]

    base = _to_response(
        comp, customer_name=customer_name, owner_email=owner_email
    )
    return ComplaintDetailResponse(
        **base.model_dump(),
        comments=comments,
        attachments=attachments,
    )


async def update_complaint(
    db: AsyncSession,
    complaint_id: UUID,
    payload: ComplaintUpdateRequest,
    current_user: User,
) -> ComplaintResponse:
    comp = await db.get(Complaint, complaint_id)
    if comp is None:
        raise HTTPException(status_code=404, detail="Complaint not found")

    now = datetime.now(timezone.utc)
    old_status = comp.status.value

    if payload.description is not None:
        comp.description = payload.description.strip()
    if payload.urgency is not None:
        comp.urgency = payload.urgency
    if payload.owner_id is not None:
        await _validate_owner_exists(db, payload.owner_id)
        comp.owner_id = payload.owner_id
    if payload.status is not None:
        comp.status = payload.status
        if (
            payload.status in {ComplaintStatus.IN_PROGRESS, ComplaintStatus.RESOLVED}
            and comp.first_responded_at is None
        ):
            comp.first_responded_at = now
        if payload.status in {ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED}:
            if comp.resolved_at is None:
                comp.resolved_at = now

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="complaint.updated",
        entity_type="complaint",
        entity_id=comp.id,
        old_values={"status": old_status},
        new_values={"status": comp.status.value, "urgency": comp.urgency.value},
    )
    await db.commit()
    await db.refresh(comp)

    customer_name = await db.scalar(
        select(Customer.name).where(Customer.id == comp.customer_id)
    )
    owner_email = (
        await db.scalar(select(User.email).where(User.id == comp.owner_id))
        if comp.owner_id
        else None
    )
    return _to_response(comp, customer_name=customer_name, owner_email=owner_email)


async def add_complaint_comment(
    db: AsyncSession,
    complaint_id: UUID,
    payload: ComplaintCommentCreateRequest,
    current_user: User,
) -> ComplaintCommentResponse:
    comp = await db.get(Complaint, complaint_id)
    if comp is None:
        raise HTTPException(status_code=404, detail="Complaint not found")

    comment = ComplaintComment(
        complaint_id=comp.id,
        author_id=current_user.id,
        text=payload.text.strip(),
    )
    db.add(comment)
    if comp.first_responded_at is None:
        comp.first_responded_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(comment)

    return ComplaintCommentResponse(
        id=comment.id,
        complaint_id=comment.complaint_id,
        author_id=comment.author_id,
        author_email=current_user.email,
        text=comment.text,
        created_at=comment.created_at,
    )


async def add_complaint_attachment(
    db: AsyncSession,
    complaint_id: UUID,
    file: UploadFile,
    current_user: User,
) -> ComplaintAttachmentResponse:
    comp = await db.get(Complaint, complaint_id)
    if comp is None:
        raise HTTPException(status_code=404, detail="Complaint not found")

    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_ATTACHMENT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=(
                "Unsupported attachment type. "
                "Allowed: PNG, JPG, WEBP, PDF, TXT, CSV, DOC, DOCX."
            ),
        )

    content = await file.read()
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise HTTPException(
            status_code=400,
            detail="Attachment size must be 5 MB or smaller.",
        )

    safe_name = Path(file.filename or "attachment").name
    stored_name = f"{comp.id}_{uuid4().hex[:8]}_{safe_name}"
    ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)
    dest = ATTACHMENTS_DIR / stored_name
    dest.write_bytes(content)

    att = Attachment(
        complaint_id=comp.id,
        author_id=current_user.id,
        file_name=safe_name[:255],
        file_path=stored_name[:500],
        content_type=content_type[:100],
        file_size=len(content),
    )
    db.add(att)
    await db.commit()
    await db.refresh(att)
    return ComplaintAttachmentResponse.model_validate(att)


async def delete_complaint_attachment(
    db: AsyncSession,
    complaint_id: UUID,
    attachment_id: UUID,
    current_user: User,
) -> None:
    att = await db.get(Attachment, attachment_id)
    if att is None or att.complaint_id != complaint_id:
        raise HTTPException(status_code=404, detail="Attachment not found")

    file_name = att.file_name
    stored_path = (ATTACHMENTS_DIR / att.file_path).resolve()

    await db.delete(att)
    await record_audit_log(
        db,
        user_id=current_user.id,
        action="complaint.attachment_deleted",
        entity_type="complaint",
        entity_id=complaint_id,
        old_values={"attachment_id": str(attachment_id), "file_name": file_name},
        new_values=None,
    )
    await db.commit()

    if stored_path.parent == ATTACHMENTS_DIR.resolve() and stored_path.exists():
        stored_path.unlink(missing_ok=True)


async def check_and_escalate_sla(db: AsyncSession) -> SlaCheckResponse:
    """Detect SLA-breached complaints and send idempotent escalation alerts."""
    now = datetime.now(timezone.utc)
    open_complaints = (
        (
            await db.execute(
                select(Complaint).where(
                    Complaint.status.in_(
                        [ComplaintStatus.OPEN, ComplaintStatus.IN_PROGRESS]
                    )
                )
            )
        )
        .scalars()
        .all()
    )

    managers_and_admins = (
        (
            await db.execute(
                select(User.id).where(
                    User.role.in_([UserRole.ADMIN, UserRole.MANAGER]),
                    User.is_active.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )

    newly_breached = 0
    notifications_sent = 0

    for comp in open_complaints:
        fr_breached = (
            comp.first_responded_at is None and comp.first_response_due < now
        )
        res_breached = comp.resolve_due < now
        if not (fr_breached or res_breached):
            continue

        if not comp.breached:
            comp.breached = True
            newly_breached += 1

        recipients = set(managers_and_admins)
        if comp.owner_id:
            recipients.add(comp.owner_id)

        reason = "resolution" if res_breached else "first response"
        for uid in recipients:
            created = await create_notification(
                db,
                user_id=uid,
                title=f"SLA Breach: {comp.number}",
                message=f"Complaint {comp.number} has breached its {reason} SLA.",
                notification_type="sla_breach",
                event_key=f"sla.breach.{comp.id}.{reason}.{uid}",
            )
            if created is not None:
                notifications_sent += 1

    if newly_breached > 0 or notifications_sent > 0:
        await db.commit()

    return SlaCheckResponse(
        checked_count=len(open_complaints),
        newly_breached=newly_breached,
        notifications_sent=notifications_sent,
    )
