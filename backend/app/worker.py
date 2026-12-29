from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
from pathlib import Path
import signal
import sys
from typing import Any, Callable, Coroutine

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED, JobExecutionEvent
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import (
    AsyncSessionLocal,
    close_database_connection,
    engine as default_engine,
    verify_database_connection,
)
from app.services import scheduler_jobs_service


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("swift_logistics.worker")


def _write_heartbeat(heartbeat_path: str | Path | None = None) -> None:
    target = Path(heartbeat_path or settings.WORKER_HEARTBEAT_FILE)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
    except OSError:
        logger.debug("heartbeat_write_failed path=%s", target, exc_info=True)


def _clear_heartbeat(heartbeat_path: str | Path | None = None) -> None:
    target = Path(heartbeat_path or settings.WORKER_HEARTBEAT_FILE)
    try:
        target.unlink(missing_ok=True)
    except OSError:
        logger.debug("heartbeat_clear_failed path=%s", target, exc_info=True)


async def _run_isolated_job(
    job_name: str,
    coro_fn: Callable[[], Coroutine[Any, Any, dict[str, Any]]],
) -> dict[str, Any] | None:
    """Execute one scheduled job cleanly so one failure never stops the scheduler."""
    try:
        result = await coro_fn()
        _write_heartbeat()
        return result
    except asyncio.CancelledError:
        logger.warning("job_cancelled job=%s", job_name)
        raise
    except Exception:
        logger.exception("job_failed job=%s", job_name)
        return None


def _on_job_event(event: JobExecutionEvent) -> None:
    if event.exception is not None:
        logger.error(
            "apscheduler_job_error job_id=%s exception=%s",
            event.job_id,
            event.exception,
        )
    else:
        logger.debug("apscheduler_job_executed job_id=%s", event.job_id)


def build_scheduler(
    *,
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    lock_engine: AsyncEngine | None = None,
    notification_poll_seconds: int | None = None,
) -> AsyncIOScheduler:
    """Build the UTC APScheduler instance matching SRS job frequencies."""
    poll_seconds = (
        settings.WORKER_NOTIFICATION_POLL_SECONDS
        if notification_poll_seconds is None
        else notification_poll_seconds
    )

    scheduler = AsyncIOScheduler(
        timezone=timezone.utc,
        job_defaults={
            "coalesce": True,
            "max_instances": 1,
            "misfire_grace_time": 120,
        },
    )
    scheduler.add_listener(_on_job_event, EVENT_JOB_EXECUTED | EVENT_JOB_ERROR)

    async def _job_auto_dispatch() -> dict[str, Any] | None:
        return await _run_isolated_job(
            "auto_dispatch",
            lambda: scheduler_jobs_service.run_auto_dispatch_job(
                session_factory,
                lock_engine=lock_engine or default_engine,
            ),
        )

    async def _job_stale_transit() -> dict[str, Any] | None:
        return await _run_isolated_job(
            "stale_transit_failure",
            lambda: scheduler_jobs_service.run_stale_transit_failure_job(
                session_factory,
                lock_engine=lock_engine or default_engine,
            ),
        )

    async def _job_failed_retry() -> dict[str, Any] | None:
        return await _run_isolated_job(
            "failed_order_retry",
            lambda: scheduler_jobs_service.run_failed_order_retry_job(
                session_factory,
                lock_engine=lock_engine or default_engine,
            ),
        )

    async def _job_invoice_reminders() -> dict[str, Any] | None:
        return await _run_isolated_job(
            "unpaid_invoice_reminder",
            lambda: scheduler_jobs_service.run_unpaid_invoice_reminder_job(
                session_factory,
                lock_engine=lock_engine or default_engine,
            ),
        )

    async def _job_notification_dispatch() -> dict[str, Any] | None:
        return await _run_isolated_job(
            "notification_dispatch",
            lambda: scheduler_jobs_service.run_notification_dispatch_job(
                session_factory,
                lock_engine=lock_engine or default_engine,
            ),
        )

    async def _job_location_cleanup() -> dict[str, Any] | None:
        return await _run_isolated_job(
            "location_history_cleanup",
            lambda: scheduler_jobs_service.run_location_history_cleanup_job(
                session_factory,
                lock_engine=lock_engine or default_engine,
            ),
        )

    async def _job_heartbeat() -> None:
        _write_heartbeat()

    # Exact SRS intervals; IntervalTrigger leaves initial run at now + interval
    # so startup avoids immediate bulk execution.
    scheduler.add_job(
        _job_auto_dispatch,
        trigger=IntervalTrigger(minutes=5, timezone=timezone.utc),
        id="job_auto_dispatch",
        name="Automatic pending order dispatch (every 5 minutes)",
        replace_existing=True,
    )
    scheduler.add_job(
        _job_stale_transit,
        trigger=IntervalTrigger(minutes=30, timezone=timezone.utc),
        id="job_stale_transit_failure",
        name="Stale in-transit order failure (every 30 minutes)",
        replace_existing=True,
    )
    scheduler.add_job(
        _job_failed_retry,
        trigger=IntervalTrigger(hours=2, timezone=timezone.utc),
        id="job_failed_order_retry",
        name="Failed order retry recovery (every 2 hours)",
        replace_existing=True,
    )
    scheduler.add_job(
        _job_invoice_reminders,
        trigger=IntervalTrigger(hours=6, timezone=timezone.utc),
        id="job_unpaid_invoice_reminder",
        name="Unpaid invoice reminders (every 6 hours)",
        replace_existing=True,
    )
    scheduler.add_job(
        _job_notification_dispatch,
        trigger=IntervalTrigger(seconds=poll_seconds, timezone=timezone.utc),
        id="job_notification_dispatch",
        name="Notification outbox delivery worker",
        replace_existing=True,
    )
    scheduler.add_job(
        _job_location_cleanup,
        trigger=IntervalTrigger(hours=24, timezone=timezone.utc),
        id="job_location_history_cleanup",
        name="Location history retention cleanup (90 days, daily)",
        replace_existing=True,
    )
    scheduler.add_job(
        _job_heartbeat,
        trigger=IntervalTrigger(seconds=15, timezone=timezone.utc),
        id="job_worker_heartbeat",
        name="Worker liveness heartbeat",
        replace_existing=True,
    )

    return scheduler


async def shutdown_worker_gracefully(
    scheduler: AsyncIOScheduler,
    *,
    close_db: bool = True,
    heartbeat_path: str | Path | None = None,
) -> None:
    """Stop scheduler cleanly, clear heartbeat, and release DB pool connections."""
    logger.info("worker_shutting_down")
    if scheduler.running:
        scheduler.shutdown(wait=True)
        await asyncio.sleep(0)
    _clear_heartbeat(heartbeat_path)
    if close_db:
        await close_database_connection()
    logger.info("worker_shutdown_complete")


async def run_worker() -> None:
    await verify_database_connection()
    scheduler = build_scheduler()
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()

    def _request_shutdown(sig_name: str) -> None:
        logger.info("worker_signal_received signal=%s", sig_name)
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _request_shutdown, sig.name)
        except NotImplementedError:
            signal.signal(
                sig,
                lambda s, _f: loop.call_soon_threadsafe(
                    _request_shutdown, signal.Signals(s).name
                ),
            )

    scheduler.start()
    _write_heartbeat()
    logger.info(
        "worker_started jobs=%s",
        [job.id for job in scheduler.get_jobs()],
    )

    try:
        await stop_event.wait()
    finally:
        await shutdown_worker_gracefully(scheduler, close_db=True)


def main() -> int:
    try:
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
