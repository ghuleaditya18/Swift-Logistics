import math
from datetime import date, datetime, time, timezone
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system import AuditLog
from app.models.user import User, UserRole
from app.schemas.audit import AuditLogListResponse, AuditLogResponse

SENSITIVE_KEY_FRAGMENTS = (
    "password",
    "token",
    "secret",
    "jwt",
    "api_key",
    "apikey",
    "authorization",
    "credential",
)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(fragment in lowered for fragment in SENSITIVE_KEY_FRAGMENTS)


def _serialize_value(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return sanitize_audit_payload(value)
    if isinstance(value, (list, tuple)):
        return [_serialize_value(item) for item in value]
    return value


def sanitize_audit_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Remove sensitive fields and normalize values for JSONB storage."""
    if payload is None:
        return None
    sanitized: dict[str, Any] = {}
    for key, value in payload.items():
        if _is_sensitive_key(str(key)):
            continue
        sanitized[str(key)] = _serialize_value(value)
    return sanitized


async def record_audit_log(
    db: AsyncSession,
    *,
    user_id: UUID | None,
    action: str,
    entity_type: str,
    entity_id: UUID | None = None,
    old_values: dict[str, Any] | None = None,
    new_values: dict[str, Any] | None = None,
) -> AuditLog:
    """Stage an immutable AuditLog entry inside the caller's transaction."""
    entry = AuditLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        old_values=sanitize_audit_payload(old_values),
        new_values=sanitize_audit_payload(new_values),
    )
    db.add(entry)
    return entry


def _normalize_date_bound(value: date | datetime, *, end_of_day: bool) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    bound_time = time.max if end_of_day else time.min
    return datetime.combine(value, bound_time, tzinfo=timezone.utc)


async def list_audit_logs(
    db: AsyncSession,
    *,
    actor_user: User,
    user_id: UUID | None = None,
    user_email: str | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    date_from: date | datetime | None = None,
    date_to: date | datetime | None = None,
    page: int = 1,
    page_size: int = 20,
) -> AuditLogListResponse:
    """List audit logs with RBAC enforcement, filtering, and pagination."""
    filters = []

    if actor_user.role == UserRole.AGENT:
        if user_id is not None and user_id != actor_user.id:
            raise HTTPException(
                status_code=403,
                detail="Agents can only view their own audit records",
            )
        if user_email and user_email.strip().lower() != actor_user.email.lower():
            raise HTTPException(
                status_code=403,
                detail="Agents can only view their own audit records",
            )
        filters.append(AuditLog.user_id == actor_user.id)
    else:
        if user_id is not None:
            filters.append(AuditLog.user_id == user_id)
        if user_email and user_email.strip():
            filters.append(User.email.ilike(f"%{user_email.strip()}%"))

    if action and action.strip():
        filters.append(AuditLog.action.ilike(f"%{action.strip()}%"))

    if entity_type and entity_type.strip():
        filters.append(AuditLog.entity_type == entity_type.strip().lower())

    if date_from is not None:
        filters.append(
            AuditLog.created_at >= _normalize_date_bound(date_from, end_of_day=False)
        )

    if date_to is not None:
        filters.append(
            AuditLog.created_at <= _normalize_date_bound(date_to, end_of_day=True)
        )

    where_clause = and_(*filters) if filters else None

    count_stmt = (
        select(func.count())
        .select_from(AuditLog)
        .outerjoin(User, AuditLog.user_id == User.id)
    )
    if where_clause is not None:
        count_stmt = count_stmt.where(where_clause)
    total = int(await db.scalar(count_stmt) or 0)

    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size

    rows_stmt = (
        select(AuditLog, User.email, User.role)
        .outerjoin(User, AuditLog.user_id == User.id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset(offset)
        .limit(page_size)
    )
    if where_clause is not None:
        rows_stmt = rows_stmt.where(where_clause)

    rows = (await db.execute(rows_stmt)).all()
    items = [
        AuditLogResponse(
            id=audit.id,
            user_id=audit.user_id,
            user_email=email,
            user_role=role.value if isinstance(role, UserRole) else role,
            action=audit.action,
            entity_type=audit.entity_type,
            entity_id=audit.entity_id,
            old_values=audit.old_values,
            new_values=audit.new_values,
            created_at=audit.created_at,
        )
        for audit, email, role in rows
    ]

    return AuditLogListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )
