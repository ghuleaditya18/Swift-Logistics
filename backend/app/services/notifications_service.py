from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import math
import uuid

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Invoice, Notification, Order, User
from app.providers.notification_provider import (
    NotificationProvider,
    get_notification_provider,
)
from app.schemas.notifications import (
    NotificationItem,
    NotificationListResponse,
    NotificationSummary,
)
from app.services.audit_service import record_audit_log
from app.services.settings_service import get_settings


logger = logging.getLogger("swift_logistics.notifications")

NOTIFIABLE_ORDER_EVENTS = {"assigned", "in_transit", "delivered", "failed"}


def _build_order_notification_content(
    *,
    order: Order,
    event_type: str,
) -> tuple[str, str]:
    customer_name = (order.customer_name or "Customer").strip()
    order_no = order.number

    if event_type == "assigned":
        subject = f"Order {order_no} Assigned to a Driver"
        body = (
            f"Hello {customer_name}, your order {order_no} has been assigned to a "
            "driver and is being prepared for pickup."
        )
    elif event_type == "in_transit":
        subject = f"Order {order_no} Is In Transit"
        body = (
            f"Hello {customer_name}, your order {order_no} has been picked up and "
            "is currently in transit to its destination."
        )
    elif event_type == "delivered":
        subject = f"Order {order_no} Delivered"
        body = (
            f"Hello {customer_name}, your order {order_no} has been delivered. "
            "Thank you for choosing Swift Logistics."
        )
    elif event_type == "failed":
        reason_suffix = (
            f" Reason: {order.failure_reason}." if order.failure_reason else ""
        )
        subject = f"Delivery Update for Order {order_no}"
        body = (
            f"Hello {customer_name}, delivery for order {order_no} could not be "
            f"completed.{reason_suffix}"
        )
    else:
        subject = f"Update for Order {order_no}"
        body = (
            f"Hello {customer_name}, order {order_no} changed to status '{event_type}'."
        )

    return subject, body


async def _insert_outbox_record_idempotent(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    channel: str,
    recipient: str,
    subject: str | None,
    body: str,
    event_key: str,
) -> Notification | None:
    stmt = (
        pg_insert(Notification)
        .values(
            order_id=order_id,
            channel=channel,
            recipient=recipient,
            subject=subject,
            body=body,
            event_key=event_key,
            status="pending",
            attempts=0,
        )
        .on_conflict_do_nothing(
            index_elements=["event_key"],
            index_where=Notification.event_key.is_not(None),
        )
        .returning(Notification.id)
    )
    inserted_id = (await db.execute(stmt)).scalar_one_or_none()
    if inserted_id is None:
        return None
    return await db.get(Notification, inserted_id)


async def queue_order_notification_in_session(
    db: AsyncSession,
    *,
    order: Order,
    event_type: str,
    order_event_id: uuid.UUID,
) -> list[Notification]:
    """Queue transactional email/SMS outbox rows for key order status transitions."""
    if event_type not in NOTIFIABLE_ORDER_EVENTS:
        return []

    settings_row = await get_settings(db)
    if not settings_row.notifications_enabled:
        return []

    subject, body = _build_order_notification_content(
        order=order,
        event_type=event_type,
    )

    queued: list[Notification] = []
    email_recipient = (order.customer_email or "").strip()
    phone_recipient = (order.customer_phone or "").strip()

    if email_recipient:
        email_row = await _insert_outbox_record_idempotent(
            db,
            order_id=order.id,
            channel="email",
            recipient=email_recipient,
            subject=subject,
            body=body,
            event_key=f"order:{order.id}:event:{order_event_id}:email",
        )
        if email_row is not None:
            queued.append(email_row)

    if phone_recipient:
        sms_row = await _insert_outbox_record_idempotent(
            db,
            order_id=order.id,
            channel="sms",
            recipient=phone_recipient,
            subject=subject,
            body=body,
            event_key=f"order:{order.id}:event:{order_event_id}:sms",
        )
        if sms_row is not None:
            queued.append(sms_row)

    return queued


async def queue_invoice_reminder_notification_in_session(
    db: AsyncSession,
    *,
    invoice: Invoice,
    order: Order,
    reminder_number: int,
) -> Notification | None:
    """Queue one unpaid invoice reminder (email, or SMS fallback if no email)."""
    email_recipient = (order.customer_email or "").strip()
    phone_recipient = (order.customer_phone or "").strip()

    if email_recipient:
        channel = "email"
        recipient = email_recipient
    elif phone_recipient:
        channel = "sms"
        recipient = phone_recipient
    else:
        logger.warning(
            "invoice_reminder_skipped_no_contact invoice_id=%s order_id=%s",
            invoice.id,
            order.id,
        )
        return None

    customer_name = (order.customer_name or "Customer").strip()
    subject = f"Payment Reminder ({reminder_number}/3): Invoice {invoice.number}"
    body = (
        f"Hello {customer_name}, invoice {invoice.number} for order {order.number} "
        f"(amount {invoice.total:.2f}) remains unpaid. Please complete payment at your "
        "earliest convenience."
    )

    return await _insert_outbox_record_idempotent(
        db,
        order_id=order.id,
        channel=channel,
        recipient=recipient,
        subject=subject,
        body=body,
        event_key=f"invoice:{invoice.id}:reminder:{reminder_number}",
    )


async def process_pending_notifications(
    db: AsyncSession,
    *,
    provider: NotificationProvider | None = None,
    batch_size: int | None = None,
    max_retries: int | None = None,
    retry_delay_seconds: int | None = None,
) -> dict[str, int | bool | str]:
    """Process due pending notifications using SKIP LOCKED concurrency protection."""
    settings_row = await get_settings(db)
    if not settings_row.notifications_enabled:
        await db.rollback()
        return {
            "skipped": True,
            "reason": "notifications_disabled",
            "processed": 0,
            "sent": 0,
            "retried": 0,
            "failed": 0,
        }

    resolved_provider = provider or get_notification_provider()
    resolved_batch = batch_size or settings.WORKER_NOTIFICATION_BATCH_SIZE
    resolved_max_retries = (
        settings.NOTIFICATION_MAX_RETRIES if max_retries is None else max_retries
    )
    resolved_delay = (
        settings.NOTIFICATION_RETRY_DELAY_SECONDS
        if retry_delay_seconds is None
        else retry_delay_seconds
    )
    max_total_attempts = 1 + max(0, resolved_max_retries)
    now_utc = datetime.now(timezone.utc)

    rows = list(
        (
            await db.scalars(
                select(Notification)
                .where(
                    Notification.status == "pending",
                    or_(
                        Notification.next_retry_at.is_(None),
                        Notification.next_retry_at <= now_utc,
                    ),
                )
                .order_by(Notification.created_at.asc(), Notification.id.asc())
                .limit(resolved_batch)
                .with_for_update(skip_locked=True)
            )
        ).all()
    )

    sent_count = 0
    retried_count = 0
    failed_count = 0

    try:
        for notif in rows:
            attempt_no = notif.attempts + 1
            notif.attempts = attempt_no

            try:
                outcome = await resolved_provider.send(
                    channel=notif.channel,
                    recipient=notif.recipient,
                    subject=notif.subject,
                    body=notif.body,
                    metadata={
                        "notification_id": str(notif.id),
                        "order_id": str(notif.order_id),
                        "attempt": attempt_no,
                        "event_key": notif.event_key,
                    },
                )
            except Exception as exc:
                logger.exception(
                    "notification_provider_exception notification_id=%s attempt=%s",
                    notif.id,
                    attempt_no,
                )
                outcome_status = "temporary_failure"
                outcome_error = str(exc) or exc.__class__.__name__
            else:
                outcome_status = outcome.status
                outcome_error = outcome.error

            if outcome_status == "sent":
                notif.status = "sent"
                notif.sent_at = now_utc
                notif.error = None
                notif.next_retry_at = None
                sent_count += 1
            elif outcome_status == "permanent_failure":
                notif.status = "failed"
                notif.error = outcome_error or "Permanent delivery failure."
                notif.next_retry_at = None
                failed_count += 1
            else:
                if attempt_no >= max_total_attempts:
                    notif.status = "failed"
                    notif.error = (
                        outcome_error or "Delivery failed after maximum retry attempts."
                    )
                    notif.next_retry_at = None
                    failed_count += 1
                else:
                    notif.status = "pending"
                    notif.error = outcome_error or "Temporary delivery failure."
                    notif.next_retry_at = now_utc + timedelta(seconds=resolved_delay)
                    retried_count += 1

        await db.commit()
    except Exception:
        await db.rollback()
        raise

    return {
        "skipped": False,
        "processed": len(rows),
        "sent": sent_count,
        "retried": retried_count,
        "failed": failed_count,
    }


def _serialize_notification_row(
    notif: Notification,
    *,
    order_number: str | None,
    customer_name: str | None,
) -> NotificationItem:
    return NotificationItem(
        id=notif.id,
        order_id=notif.order_id,
        order_number=order_number,
        customer_name=customer_name,
        channel=notif.channel,  # type: ignore[arg-type]
        recipient=notif.recipient,
        subject=notif.subject,
        body=notif.body,
        event_key=notif.event_key,
        status=notif.status,  # type: ignore[arg-type]
        attempts=notif.attempts,
        error=notif.error,
        sent_at=notif.sent_at,
        next_retry_at=notif.next_retry_at,
        created_at=notif.created_at,
        updated_at=notif.updated_at,
    )


async def list_notifications(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    status: str | None = None,
    channel: str | None = None,
    search: str | None = None,
) -> NotificationListResponse:
    summary_stmt = select(
        func.count(Notification.id).label("total_notifications"),
        func.count(Notification.id)
        .filter(Notification.status == "pending")
        .label("pending_count"),
        func.count(Notification.id)
        .filter(Notification.status == "sent")
        .label("sent_count"),
        func.count(Notification.id)
        .filter(Notification.status == "failed")
        .label("failed_count"),
    )
    summary_row = (await db.execute(summary_stmt)).one()

    base_stmt = select(
        Notification,
        Order.number.label("order_number"),
        Order.customer_name.label("customer_name"),
    ).join(Order, Notification.order_id == Order.id)

    count_stmt = select(func.count(Notification.id)).join(
        Order, Notification.order_id == Order.id
    )

    if status:
        clean_status = status.strip().lower()
        base_stmt = base_stmt.where(Notification.status == clean_status)
        count_stmt = count_stmt.where(Notification.status == clean_status)

    if channel:
        clean_channel = channel.strip().lower()
        base_stmt = base_stmt.where(Notification.channel == clean_channel)
        count_stmt = count_stmt.where(Notification.channel == clean_channel)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        search_filter = or_(
            Notification.recipient.ilike(pattern),
            Notification.subject.ilike(pattern),
            Order.number.ilike(pattern),
            Order.customer_name.ilike(pattern),
        )
        base_stmt = base_stmt.where(search_filter)
        count_stmt = count_stmt.where(search_filter)

    total = int(await db.scalar(count_stmt) or 0)
    pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size

    rows = (
        await db.execute(
            base_stmt.order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset(offset)
            .limit(page_size)
        )
    ).all()

    items = [
        _serialize_notification_row(
            row[0],
            order_number=row.order_number,
            customer_name=row.customer_name,
        )
        for row in rows
    ]

    return NotificationListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
        summary=NotificationSummary(
            total_notifications=int(summary_row.total_notifications or 0),
            pending_count=int(summary_row.pending_count or 0),
            sent_count=int(summary_row.sent_count or 0),
            failed_count=int(summary_row.failed_count or 0),
        ),
    )


async def get_notification(
    db: AsyncSession,
    *,
    notification_id: uuid.UUID,
) -> NotificationItem:
    row = (
        await db.execute(
            select(
                Notification,
                Order.number.label("order_number"),
                Order.customer_name.label("customer_name"),
            )
            .join(Order, Notification.order_id == Order.id)
            .where(Notification.id == notification_id)
        )
    ).one_or_none()

    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found.")

    return _serialize_notification_row(
        row[0],
        order_number=row.order_number,
        customer_name=row.customer_name,
    )


async def resend_notification(
    db: AsyncSession,
    *,
    notification_id: uuid.UUID,
    actor: User,
    reason: str | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> NotificationItem:
    try:
        notif = (
            await db.scalars(
                select(Notification)
                .where(Notification.id == notification_id)
                .with_for_update()
            )
        ).first()

        if notif is None:
            raise HTTPException(status_code=404, detail="Notification not found.")

        if notif.status != "failed":
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Cannot resend notification with status '{notif.status}'. "
                    "Only failed notifications can be resent."
                ),
            )

        order_row = (
            await db.execute(
                select(Order.number, Order.customer_name).where(
                    Order.id == notif.order_id
                )
            )
        ).one_or_none()
        order_number = order_row.number if order_row else None
        customer_name = order_row.customer_name if order_row else None

        old_values = {
            "status": notif.status,
            "attempts": notif.attempts,
            "error": notif.error,
            "sent_at": notif.sent_at.isoformat() if notif.sent_at else None,
            "next_retry_at": (
                notif.next_retry_at.isoformat() if notif.next_retry_at else None
            ),
        }

        notif.status = "pending"
        notif.attempts = 0
        notif.error = None
        notif.sent_at = None
        notif.next_retry_at = None

        new_values = {
            "status": notif.status,
            "attempts": notif.attempts,
            "error": None,
            "sent_at": None,
            "next_retry_at": None,
        }
        if reason and reason.strip():
            new_values["reason"] = reason.strip()

        await record_audit_log(
            db,
            actor=actor,
            module="Notifications",
            action="RESEND",
            entity_type="notification",
            entity_id=notif.id,
            description=(
                f"Queued failed {notif.channel} notification to {notif.recipient} "
                f"for resend (order {order_number or notif.order_id})."
            ),
            old_values=old_values,
            new_values=new_values,
            ip_address=ip_address,
            request_id=request_id,
        )

        await db.commit()
        await db.refresh(notif)
    except HTTPException:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        raise

    return _serialize_notification_row(
        notif,
        order_number=order_number,
        customer_name=customer_name,
    )
