from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
import math
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.user import User


SENSITIVE_KEYS = frozenset(
    {
        "password",
        "password_hash",
        "hashed_password",
        "token",
        "access_token",
        "refresh_token",
        "token_hash",
        "secret",
        "secret_key",
        "api_key",
        "authorization",
    }
)


def _to_json_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return _to_json_value(value.value)
    if isinstance(value, dict):
        return sanitize_audit_values(value)
    if isinstance(value, (list, tuple, set)):
        return [_to_json_value(item) for item in value]
    return str(value)


def sanitize_audit_values(values: dict[str, Any] | None) -> dict[str, Any] | None:
    if values is None:
        return None

    sanitized: dict[str, Any] = {}

    for key, val in values.items():
        if str(key).lower() in SENSITIVE_KEYS:
            continue
        sanitized[str(key)] = _to_json_value(val)

    return sanitized


async def record_audit_log(
    db: AsyncSession,
    *,
    user_id: UUID | None,
    action: str,
    entity_type: str,
    entity_id: UUID,
    old_values: dict[str, Any] | None = None,
    new_values: dict[str, Any] | None = None,
) -> AuditLog | None:
    """Persist an audit entry in the caller's active transaction when values changed."""
    clean_old = sanitize_audit_values(old_values)
    clean_new = sanitize_audit_values(new_values) or {}

    if clean_old is not None:
        changed_old: dict[str, Any] = {}
        changed_new: dict[str, Any] = {}
        all_keys = dict.fromkeys([*clean_old.keys(), *clean_new.keys()])

        for key in all_keys:
            prev_val = clean_old.get(key)
            next_val = clean_new.get(key)
            if prev_val != next_val:
                changed_old[key] = prev_val
                changed_new[key] = next_val

        if not changed_new:
            return None

        stored_old: dict[str, Any] | None = changed_old
        stored_new = changed_new
    else:
        if not clean_new:
            return None
        stored_old = None
        stored_new = clean_new

    entry = AuditLog(
        user_id=user_id,
        action=action.strip().upper(),
        entity_type=entity_type.strip().lower(),
        entity_id=entity_id,
        old_values=stored_old,
        new_values=stored_new,
    )

    db.add(entry)
    await db.flush()
    return entry


async def list_audit_logs(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    action: str | None = None,
    entity_type: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    base_query = (
        select(AuditLog, User.email.label("user_email"))
        .outerjoin(User, AuditLog.user_id == User.id)
    )

    if action:
        base_query = base_query.where(
            func.upper(AuditLog.action) == action.strip().upper()
        )

    if entity_type:
        base_query = base_query.where(
            func.lower(AuditLog.entity_type) == entity_type.strip().lower()
        )

    if search:
        term = f"%{search.strip()}%"
        base_query = base_query.where(
            or_(
                User.email.ilike(term),
                AuditLog.action.ilike(term),
                AuditLog.entity_type.ilike(term),
            )
        )

    count_query = select(func.count()).select_from(base_query.subquery())
    total = await db.scalar(count_query) or 0
    pages = max(1, math.ceil(total / page_size))

    rows_query = (
        base_query
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    result = await db.execute(rows_query)
    items = [
        {
            "id": audit_row.id,
            "user_id": audit_row.user_id,
            "user_email": user_email,
            "action": audit_row.action,
            "entity_type": audit_row.entity_type,
            "entity_id": audit_row.entity_id,
            "old_values": audit_row.old_values,
            "new_values": audit_row.new_values,
            "created_at": audit_row.created_at,
        }
        for audit_row, user_email in result.all()
    ]

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }
