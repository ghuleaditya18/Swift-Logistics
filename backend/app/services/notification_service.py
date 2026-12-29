import math
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system import Notification
from app.schemas.notification import (
    NotificationListResponse,
    NotificationResponse,
)


async def create_notification(
    db: AsyncSession,
    *,
    user_id: UUID,
    title: str,
    message: str,
    notification_type: str,
    event_key: str,
) -> Notification | None:
    """Create an idempotent notification keyed by event_key (no duplicate alerts)."""
    existing = await db.scalar(
        select(Notification.id).where(Notification.event_key == event_key)
    )
    if existing is not None:
        return None

    notif = Notification(
        user_id=user_id,
        title=title[:255],
        message=message,
        type=notification_type[:50],
        event_key=event_key[:255],
        is_read=False,
    )
    db.add(notif)
    await db.flush()
    return notif


async def list_notifications(
    db: AsyncSession,
    *,
    user_id: UUID,
    is_read: bool | None = None,
    page: int = 1,
    page_size: int = 20,
) -> NotificationListResponse:
    filters = [Notification.user_id == user_id]
    if is_read is not None:
        filters.append(Notification.is_read == is_read)

    where_clause = and_(*filters)
    total = int(
        await db.scalar(
            select(func.count()).select_from(Notification).where(where_clause)
        )
        or 0
    )
    unread_count = int(
        await db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )
    pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    rows = (
        (
            await db.execute(
                select(Notification)
                .where(where_clause)
                .order_by(Notification.created_at.desc(), Notification.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )

    return NotificationListResponse(
        items=[NotificationResponse.model_validate(r) for r in rows],
        total=total,
        unread_count=unread_count,
        page=page,
        page_size=page_size,
        pages=pages,
    )


async def mark_notification_read(
    db: AsyncSession,
    notification_id: UUID,
    user_id: UUID,
) -> NotificationResponse:
    notif = (
        await db.execute(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if notif is None:
        raise HTTPException(status_code=404, detail="Notification not found")

    notif.is_read = True
    await db.commit()
    await db.refresh(notif)
    return NotificationResponse.model_validate(notif)


async def mark_all_notifications_read(
    db: AsyncSession,
    user_id: UUID,
) -> int:
    result = await db.execute(
        update(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True)
    )
    await db.commit()
    return int(result.rowcount or 0)
