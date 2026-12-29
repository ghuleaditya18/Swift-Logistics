from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import logging
import time
from typing import Any, AsyncIterator
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, exists, or_, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine as default_engine
from app.models import Driver, Invoice, Order, User
from app.models.enums import DriverStatus, OrderStatus
from app.providers.notification_provider import NotificationProvider
from app.schemas.orders import OrderAssignRequest, OrderStatusUpdateRequest
from app.services import assignment_service, orders_service
from app.services.audit_service import record_audit_log
from app.services.notifications_service import (
    process_pending_notifications,
    queue_invoice_reminder_notification_in_session,
)
from app.services.settings_service import get_settings


logger = logging.getLogger("swift_logistics.scheduler")

# Stable 64-bit PostgreSQL session advisory lock identifiers per scheduled job.
JOB_LOCK_AUTO_DISPATCH = 410001
JOB_LOCK_STALE_TRANSIT = 410002
JOB_LOCK_FAILED_RETRY = 410003
JOB_LOCK_INVOICE_REMINDER = 410004
JOB_LOCK_NOTIFICATION_DISPATCH = 410005
JOB_LOCK_LOCATION_CLEANUP = 410006

MAX_RETRY_COUNT = 3
STALE_TRANSIT_AGE = timedelta(hours=24)
RETRY_WINDOW_AGE = timedelta(hours=48)
INVOICE_MIN_AGE = timedelta(days=30)
INVOICE_REMINDER_COOLDOWN = timedelta(days=7)
MAX_INVOICE_REMINDERS = 3


@asynccontextmanager
async def advisory_lock_session(
    *,
    lock_id: int,
    job_name: str,
    lock_engine: AsyncEngine | None = None,
) -> AsyncIterator[bool]:
    """Acquire a PostgreSQL session-level advisory lock on a dedicated connection."""
    target_engine = lock_engine or default_engine
    acquired = False

    async with target_engine.connect() as conn:
        autocommit_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        try:
            acquired = bool(
                await autocommit_conn.scalar(
                    text("SELECT pg_try_advisory_lock(:lock_id)"),
                    {"lock_id": lock_id},
                )
            )
            yield acquired
        finally:
            if acquired:
                try:
                    await asyncio.shield(
                        autocommit_conn.execute(
                            text("SELECT pg_advisory_unlock(:lock_id)"),
                            {"lock_id": lock_id},
                        )
                    )
                except Exception:
                    logger.exception(
                        "advisory_unlock_failed job=%s lock_id=%s",
                        job_name,
                        lock_id,
                    )


async def _has_eligible_available_driver(db: AsyncSession) -> bool:
    active_order_exists = exists(
        select(Order.id).where(
            Order.driver_id == Driver.id,
            Order.status.in_([OrderStatus.ASSIGNED, OrderStatus.IN_TRANSIT]),
        )
    )
    stmt = (
        select(Driver.id)
        .join(User, Driver.user_id == User.id)
        .where(
            User.is_active.is_(True),
            Driver.is_verified.is_(True),
            Driver.status == DriverStatus.AVAILABLE,
            ~active_order_exists,
        )
        .limit(1)
    )
    return (await db.scalar(stmt)) is not None


async def run_auto_dispatch_job(
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    *,
    batch_size: int | None = None,
    lock_engine: AsyncEngine | None = None,
) -> dict[str, Any]:
    """Job 1 (every 5 min): assign pending orders oldest-first when enabled."""
    started = time.perf_counter()
    job_name = "auto_dispatch"
    logger.info("job_start job=%s", job_name)

    async with advisory_lock_session(
        lock_id=JOB_LOCK_AUTO_DISPATCH,
        job_name=job_name,
        lock_engine=lock_engine,
    ) as acquired:
        if not acquired:
            logger.info(
                "job_skipped_locked job=%s lock_id=%s", job_name, JOB_LOCK_AUTO_DISPATCH
            )
            return {
                "job": job_name,
                "executed": False,
                "skipped_locked": True,
                "assigned_count": 0,
            }

        page_limit = batch_size or settings.WORKER_DISPATCH_BATCH_SIZE
        assigned_count = 0
        conflict_skipped_count = 0
        stopped_reason: str | None = None
        last_cursor: tuple[datetime, UUID] | None = None
        processed_ids: set[UUID] = set()

        async with session_factory() as check_db:
            settings_row = await get_settings(check_db)
            if not settings_row.auto_dispatch_enabled:
                duration_ms = round((time.perf_counter() - started) * 1000, 2)
                logger.info(
                    "job_complete job=%s skipped=true "
                    "reason=auto_dispatch_disabled duration_ms=%s",
                    job_name,
                    duration_ms,
                )
                return {
                    "job": job_name,
                    "executed": True,
                    "skipped_locked": False,
                    "skipped_disabled": True,
                    "assigned_count": 0,
                    "duration_ms": duration_ms,
                }

        while True:
            async with session_factory() as db:
                settings_row = await get_settings(db)
                if not settings_row.auto_dispatch_enabled:
                    stopped_reason = "auto_dispatch_disabled"
                    break

                if not await _has_eligible_available_driver(db):
                    stopped_reason = "no_eligible_drivers"
                    break

                stmt = select(Order.id, Order.created_at).where(
                    Order.status == OrderStatus.PENDING,
                    Order.archived_at.is_(None),
                )
                if last_cursor is not None:
                    last_created_at, last_id = last_cursor
                    stmt = stmt.where(
                        or_(
                            Order.created_at > last_created_at,
                            and_(
                                Order.created_at == last_created_at,
                                Order.id > last_id,
                            ),
                        )
                    )
                stmt = stmt.order_by(Order.created_at.asc(), Order.id.asc()).limit(
                    page_limit
                )
                candidates = (await db.execute(stmt)).all()

            if not candidates:
                break

            stop_all = False
            for order_id, order_created_at in candidates:
                last_cursor = (order_created_at, order_id)
                if order_id in processed_ids:
                    continue
                processed_ids.add(order_id)

                async with session_factory() as assign_db:
                    try:
                        await assignment_service.assign_driver(
                            assign_db,
                            order_id=order_id,
                            payload=OrderAssignRequest(
                                mode="automatic",
                                reason="Automatic scheduled dispatch.",
                            ),
                            actor=None,
                            is_system=True,
                        )
                        assigned_count += 1
                    except HTTPException as exc:
                        await assign_db.rollback()
                        if exc.status_code == 409:
                            detail = str(exc.detail or "")
                            if "No eligible available driver" in detail:
                                stopped_reason = "no_eligible_drivers"
                                stop_all = True
                                break
                            conflict_skipped_count += 1
                            logger.warning(
                                "auto_dispatch_order_conflict order_id=%s detail=%s",
                                order_id,
                                detail,
                            )
                            continue
                        raise

                if batch_size is not None and len(processed_ids) >= batch_size:
                    stopped_reason = "batch_limit_reached"
                    stop_all = True
                    break

            if stop_all or len(candidates) < page_limit:
                break

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        logger.info(
            "job_complete job=%s assigned=%s conflicts=%s "
            "stopped_reason=%s duration_ms=%s",
            job_name,
            assigned_count,
            conflict_skipped_count,
            stopped_reason,
            duration_ms,
        )
        return {
            "job": job_name,
            "executed": True,
            "skipped_locked": False,
            "skipped_disabled": False,
            "assigned_count": assigned_count,
            "conflict_skipped_count": conflict_skipped_count,
            "stopped_reason": stopped_reason,
            "duration_ms": duration_ms,
        }


async def run_stale_transit_failure_job(
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    *,
    batch_size: int | None = None,
    lock_engine: AsyncEngine | None = None,
) -> dict[str, Any]:
    """Job 2 (every 30 min): fail orders in transit for more than 24 hours."""
    started = time.perf_counter()
    job_name = "stale_transit_failure"
    logger.info("job_start job=%s", job_name)

    async with advisory_lock_session(
        lock_id=JOB_LOCK_STALE_TRANSIT,
        job_name=job_name,
        lock_engine=lock_engine,
    ) as acquired:
        if not acquired:
            logger.info(
                "job_skipped_locked job=%s lock_id=%s", job_name, JOB_LOCK_STALE_TRANSIT
            )
            return {
                "job": job_name,
                "executed": False,
                "skipped_locked": True,
                "failed_count": 0,
            }

        limit = batch_size or settings.WORKER_STALE_TRANSIT_BATCH_SIZE
        now_utc = datetime.now(timezone.utc)
        cutoff = now_utc - STALE_TRANSIT_AGE

        async with session_factory() as list_db:
            candidate_ids = list(
                (
                    await list_db.scalars(
                        select(Order.id)
                        .where(
                            Order.status == OrderStatus.IN_TRANSIT,
                            Order.archived_at.is_(None),
                            Order.picked_up_at.is_not(None),
                            Order.picked_up_at < cutoff,
                        )
                        .order_by(Order.picked_up_at.asc(), Order.id.asc())
                        .limit(limit)
                    )
                ).all()
            )

        failed_count = 0
        skipped_count = 0

        for order_id in candidate_ids:
            async with session_factory() as db:
                try:
                    locked_order = (
                        await db.scalars(
                            select(Order)
                            .where(Order.id == order_id)
                            .with_for_update(skip_locked=True)
                        )
                    ).first()

                    recheck_cutoff = datetime.now(timezone.utc) - STALE_TRANSIT_AGE
                    if (
                        locked_order is None
                        or locked_order.archived_at is not None
                        or locked_order.status != OrderStatus.IN_TRANSIT
                        or locked_order.picked_up_at is None
                        or locked_order.picked_up_at >= recheck_cutoff
                    ):
                        await db.rollback()
                        skipped_count += 1
                        continue

                    await orders_service.transition_order_status(
                        db,
                        order_id=locked_order.id,
                        payload=OrderStatusUpdateRequest(
                            status=OrderStatus.FAILED,
                            reason=(
                                "Automatically marked failed after exceeding 24 hours "
                                "in transit."
                            ),
                            expected_version=locked_order.version,
                        ),
                        actor=None,
                        is_system=True,
                    )
                    failed_count += 1
                except HTTPException as exc:
                    await db.rollback()
                    if exc.status_code == 409:
                        skipped_count += 1
                        continue
                    raise

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        logger.info(
            "job_complete job=%s processed=%s failed_orders=%s "
            "skipped=%s duration_ms=%s",
            job_name,
            len(candidate_ids),
            failed_count,
            skipped_count,
            duration_ms,
        )
        return {
            "job": job_name,
            "executed": True,
            "skipped_locked": False,
            "failed_count": failed_count,
            "skipped_count": skipped_count,
            "duration_ms": duration_ms,
        }


async def run_failed_order_retry_job(
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    *,
    batch_size: int | None = None,
    lock_engine: AsyncEngine | None = None,
) -> dict[str, Any]:
    """Job 3 (every 2 hours): retry failed orders (<48h, retry_count<3) to pending."""
    started = time.perf_counter()
    job_name = "failed_order_retry"
    logger.info("job_start job=%s", job_name)

    async with advisory_lock_session(
        lock_id=JOB_LOCK_FAILED_RETRY,
        job_name=job_name,
        lock_engine=lock_engine,
    ) as acquired:
        if not acquired:
            logger.info(
                "job_skipped_locked job=%s lock_id=%s", job_name, JOB_LOCK_FAILED_RETRY
            )
            return {
                "job": job_name,
                "executed": False,
                "skipped_locked": True,
                "retried_count": 0,
            }

        limit = batch_size or settings.WORKER_RETRY_BATCH_SIZE
        now_utc = datetime.now(timezone.utc)
        window_cutoff = now_utc - RETRY_WINDOW_AGE

        async with session_factory() as list_db:
            candidate_ids = list(
                (
                    await list_db.scalars(
                        select(Order.id)
                        .where(
                            Order.status == OrderStatus.FAILED,
                            Order.archived_at.is_(None),
                            Order.failed_at.is_not(None),
                            Order.failed_at >= window_cutoff,
                            Order.retry_count < MAX_RETRY_COUNT,
                        )
                        .order_by(Order.failed_at.asc(), Order.id.asc())
                        .limit(limit)
                    )
                ).all()
            )

        retried_count = 0
        skipped_count = 0

        for order_id in candidate_ids:
            async with session_factory() as db:
                try:
                    locked_order = (
                        await db.scalars(
                            select(Order)
                            .where(Order.id == order_id)
                            .with_for_update(skip_locked=True)
                        )
                    ).first()

                    recheck_cutoff = datetime.now(timezone.utc) - RETRY_WINDOW_AGE
                    if (
                        locked_order is None
                        or locked_order.archived_at is not None
                        or locked_order.status != OrderStatus.FAILED
                        or locked_order.failed_at is None
                        or locked_order.failed_at < recheck_cutoff
                        or locked_order.retry_count >= MAX_RETRY_COUNT
                    ):
                        await db.rollback()
                        skipped_count += 1
                        continue

                    next_attempt = locked_order.retry_count + 1
                    await orders_service.transition_order_status(
                        db,
                        order_id=locked_order.id,
                        payload=OrderStatusUpdateRequest(
                            status=OrderStatus.PENDING,
                            reason=(
                                f"Automatic retry #{next_attempt} queued for failed "
                                "order within 48-hour recovery window."
                            ),
                            expected_version=locked_order.version,
                        ),
                        actor=None,
                        is_system=True,
                    )
                    retried_count += 1
                except HTTPException as exc:
                    await db.rollback()
                    if exc.status_code == 409:
                        skipped_count += 1
                        continue
                    raise

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        logger.info(
            "job_complete job=%s processed=%s retried=%s skipped=%s duration_ms=%s",
            job_name,
            len(candidate_ids),
            retried_count,
            skipped_count,
            duration_ms,
        )
        return {
            "job": job_name,
            "executed": True,
            "skipped_locked": False,
            "retried_count": retried_count,
            "skipped_count": skipped_count,
            "duration_ms": duration_ms,
        }


async def run_unpaid_invoice_reminder_job(
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    *,
    batch_size: int | None = None,
    lock_engine: AsyncEngine | None = None,
) -> dict[str, Any]:
    """Job 4 (every 6 hours): remind unpaid invoices >30d (<=3x, 7d cooldown)."""
    started = time.perf_counter()
    job_name = "unpaid_invoice_reminder"
    logger.info("job_start job=%s", job_name)

    async with advisory_lock_session(
        lock_id=JOB_LOCK_INVOICE_REMINDER,
        job_name=job_name,
        lock_engine=lock_engine,
    ) as acquired:
        if not acquired:
            logger.info(
                "job_skipped_locked job=%s lock_id=%s",
                job_name,
                JOB_LOCK_INVOICE_REMINDER,
            )
            return {
                "job": job_name,
                "executed": False,
                "skipped_locked": True,
                "reminded_count": 0,
            }

        limit = batch_size or settings.WORKER_INVOICE_REMINDER_BATCH_SIZE
        now_utc = datetime.now(timezone.utc)
        age_cutoff = now_utc - INVOICE_MIN_AGE
        cooldown_cutoff = now_utc - INVOICE_REMINDER_COOLDOWN

        async with session_factory() as list_db:
            candidate_ids = list(
                (
                    await list_db.scalars(
                        select(Invoice.id)
                        .where(
                            Invoice.paid_at.is_(None),
                            Invoice.created_at < age_cutoff,
                            or_(
                                Invoice.last_reminded_at.is_(None),
                                Invoice.last_reminded_at < cooldown_cutoff,
                            ),
                            Invoice.reminder_count < MAX_INVOICE_REMINDERS,
                        )
                        .order_by(Invoice.created_at.asc(), Invoice.id.asc())
                        .limit(limit)
                    )
                ).all()
            )

        reminded_count = 0
        skipped_count = 0

        for invoice_id in candidate_ids:
            async with session_factory() as db:
                try:
                    locked_invoice = (
                        await db.scalars(
                            select(Invoice)
                            .where(Invoice.id == invoice_id)
                            .with_for_update(skip_locked=True)
                        )
                    ).first()

                    recheck_now = datetime.now(timezone.utc)
                    recheck_age_cutoff = recheck_now - INVOICE_MIN_AGE
                    recheck_cooldown_cutoff = recheck_now - INVOICE_REMINDER_COOLDOWN

                    if (
                        locked_invoice is None
                        or locked_invoice.paid_at is not None
                        or locked_invoice.created_at >= recheck_age_cutoff
                        or (
                            locked_invoice.last_reminded_at is not None
                            and locked_invoice.last_reminded_at
                            >= recheck_cooldown_cutoff
                        )
                        or locked_invoice.reminder_count >= MAX_INVOICE_REMINDERS
                    ):
                        await db.rollback()
                        skipped_count += 1
                        continue

                    order = await db.get(Order, locked_invoice.order_id)
                    if order is None:
                        await db.rollback()
                        skipped_count += 1
                        continue

                    next_reminder_number = locked_invoice.reminder_count + 1
                    old_values = {
                        "reminder_count": locked_invoice.reminder_count,
                        "last_reminded_at": (
                            locked_invoice.last_reminded_at.isoformat()
                            if locked_invoice.last_reminded_at
                            else None
                        ),
                    }

                    notif = await queue_invoice_reminder_notification_in_session(
                        db,
                        invoice=locked_invoice,
                        order=order,
                        reminder_number=next_reminder_number,
                    )
                    if notif is None:
                        await db.rollback()
                        skipped_count += 1
                        continue

                    locked_invoice.reminder_count = next_reminder_number
                    locked_invoice.last_reminded_at = recheck_now

                    await record_audit_log(
                        db,
                        actor=None,
                        actor_role="system",
                        module="Invoices",
                        action="REMINDER",
                        entity_type="invoice",
                        entity_id=locked_invoice.id,
                        description=(
                            f"Queued unpaid invoice reminder #{next_reminder_number} "
                            f"for invoice {locked_invoice.number} via {notif.channel}."
                        ),
                        old_values=old_values,
                        new_values={
                            "reminder_count": locked_invoice.reminder_count,
                            "last_reminded_at": recheck_now.isoformat(),
                            "notification_id": str(notif.id),
                            "channel": notif.channel,
                            "recipient": notif.recipient,
                        },
                    )

                    await db.commit()
                    reminded_count += 1
                except Exception:
                    await db.rollback()
                    raise

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        logger.info(
            "job_complete job=%s processed=%s reminded=%s skipped=%s duration_ms=%s",
            job_name,
            len(candidate_ids),
            reminded_count,
            skipped_count,
            duration_ms,
        )
        return {
            "job": job_name,
            "executed": True,
            "skipped_locked": False,
            "reminded_count": reminded_count,
            "skipped_count": skipped_count,
            "duration_ms": duration_ms,
        }


async def run_notification_dispatch_job(
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    *,
    provider: NotificationProvider | None = None,
    batch_size: int | None = None,
    max_retries: int | None = None,
    retry_delay_seconds: int | None = None,
    lock_engine: AsyncEngine | None = None,
) -> dict[str, Any]:
    """Process queued notifications safely under an advisory lock + SKIP LOCKED."""
    started = time.perf_counter()
    job_name = "notification_dispatch"
    logger.info("job_start job=%s", job_name)

    async with advisory_lock_session(
        lock_id=JOB_LOCK_NOTIFICATION_DISPATCH,
        job_name=job_name,
        lock_engine=lock_engine,
    ) as acquired:
        if not acquired:
            logger.info(
                "job_skipped_locked job=%s lock_id=%s",
                job_name,
                JOB_LOCK_NOTIFICATION_DISPATCH,
            )
            return {
                "job": job_name,
                "executed": False,
                "skipped_locked": True,
                "processed": 0,
            }

        async with session_factory() as db:
            stats = await process_pending_notifications(
                db,
                provider=provider,
                batch_size=batch_size,
                max_retries=max_retries,
                retry_delay_seconds=retry_delay_seconds,
            )

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        logger.info(
            "job_complete job=%s stats=%s duration_ms=%s",
            job_name,
            stats,
            duration_ms,
        )
        return {
            "job": job_name,
            "executed": True,
            "skipped_locked": False,
            **stats,
            "duration_ms": duration_ms,
        }


async def run_location_history_cleanup_job(
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    *,
    retention_days: int | None = None,
    batch_size: int | None = None,
    lock_engine: AsyncEngine | None = None,
) -> dict[str, Any]:
    """Job 6 (daily): delete location_points older than retention_days (default 90d)."""
    from app.services.tracking_service import cleanup_expired_location_points

    started = time.perf_counter()
    job_name = "location_history_cleanup"
    logger.info("job_start job=%s", job_name)

    async with advisory_lock_session(
        lock_id=JOB_LOCK_LOCATION_CLEANUP,
        job_name=job_name,
        lock_engine=lock_engine,
    ) as acquired:
        if not acquired:
            logger.info(
                "job_skipped_locked job=%s lock_id=%s",
                job_name,
                JOB_LOCK_LOCATION_CLEANUP,
            )
            return {
                "job": job_name,
                "executed": False,
                "skipped_locked": True,
                "deleted_count": 0,
            }

        async with session_factory() as db:
            deleted_count = await cleanup_expired_location_points(
                db,
                retention_days=retention_days,
                batch_size=batch_size,
            )

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        logger.info(
            "job_complete job=%s deleted_count=%s duration_ms=%s",
            job_name,
            deleted_count,
            duration_ms,
        )
        return {
            "job": job_name,
            "executed": True,
            "skipped_locked": False,
            "deleted_count": deleted_count,
            "duration_ms": duration_ms,
        }
