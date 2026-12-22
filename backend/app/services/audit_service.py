from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from enum import Enum
import math
import re
from typing import Any
from uuid import UUID, uuid4

from fastapi import Request
from sqlalchemy import String, case, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.driver import Driver
from app.models.invoice import Invoice
from app.models.order import Order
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

SECURITY_ACTIONS = (
    "LOGIN",
    "LOGIN_FAILED",
    "LOGOUT",
    "LOCKOUT",
    "ACCESS_DENIED",
    "PASSWORD_CHANGE",
)

MODULE_DEFAULT_MAP = {
    "settings": "Settings",
    "setting": "Settings",
    "users": "Users",
    "user": "Users",
    "orders": "Orders",
    "order": "Orders",
    "drivers": "Drivers",
    "driver": "Drivers",
    "invoices": "Invoices",
    "invoice": "Invoices",
    "notifications": "Notifications",
    "notification": "Notifications",
}


def extract_request_metadata(
    request: Request | None,
) -> tuple[str | None, str | None]:
    """Return (ip_address, request_id) from a FastAPI Request when available."""
    if request is None:
        return None, None

    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        ip_address = forwarded_for.split(",")[0].strip()[:45] or None
    elif request.client and request.client.host:
        ip_address = str(request.client.host)[:45]
    else:
        ip_address = None

    request_id = (
        request.headers.get("x-request-id")
        or getattr(request.state, "request_id", None)
    )
    if not request_id:
        request_id = str(uuid4())
        request.state.request_id = request_id

    return ip_address, str(request_id)[:64]


def _infer_module(entity_type: str, module: str | None) -> str:
    if module and module.strip():
        return module.strip()[:50]
    key = (entity_type or "").strip().lower()
    return MODULE_DEFAULT_MAP.get(key, key.capitalize() or "System")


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


def sanitize_audit_values(
    values: dict[str, Any] | None,
) -> dict[str, Any] | None:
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
    user_id: UUID | None = None,
    actor: User | None = None,
    actor_email: str | None = None,
    actor_role: str | None = None,
    module: str | None = None,
    action: str,
    entity_type: str,
    entity_id: UUID,
    description: str | None = None,
    old_values: dict[str, Any] | None = None,
    new_values: dict[str, Any] | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> AuditLog | None:
    """Persist an audit entry in the caller's active transaction.

    Never commits prematurely: callers control transaction commit/rollback so
    failed business operations leave zero mutation audit records behind.
    """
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

    resolved_user_id = actor.id if actor is not None else user_id
    resolved_email = (
        actor.email if actor is not None else actor_email
    )
    resolved_role = (
        (
            actor.role.value
            if isinstance(actor.role, Enum)
            else str(actor.role)
        )
        if actor is not None
        else actor_role
    )
    resolved_module = _infer_module(entity_type, module)

    entry = AuditLog(
        user_id=resolved_user_id,
        actor_email=resolved_email,
        actor_role=resolved_role,
        module=resolved_module,
        action=action.strip().upper(),
        entity_type=entity_type.strip().lower(),
        entity_id=entity_id,
        description=description,
        old_values=stored_old,
        new_values=stored_new,
        ip_address=ip_address,
        request_id=request_id,
    )

    db.add(entry)
    await db.flush()
    return entry


def _normalize_date_bounds(
    *,
    from_date: date | datetime | None,
    to_date: date | datetime | None,
    days: int | None,
) -> tuple[datetime | None, datetime | None]:
    start_dt: datetime | None = None
    end_dt: datetime | None = None

    if days is not None:
        start_dt = datetime.now(timezone.utc) - timedelta(days=days)

    if from_date is not None:
        if isinstance(from_date, datetime):
            start_dt = (
                from_date.astimezone(timezone.utc)
                if from_date.tzinfo
                else from_date.replace(tzinfo=timezone.utc)
            )
        else:
            start_dt = datetime.combine(
                from_date,
                time.min,
                tzinfo=timezone.utc,
            )

    if to_date is not None:
        if isinstance(to_date, datetime):
            end_dt = (
                to_date.astimezone(timezone.utc)
                if to_date.tzinfo
                else to_date.replace(tzinfo=timezone.utc)
            )
        else:
            end_dt = datetime.combine(
                to_date,
                time.max,
                tzinfo=timezone.utc,
            )

    return start_dt, end_dt


ACTION_LABEL_MAP = {
    "CREATE": "Created",
    "UPDATE": "Updated",
    "DELETE": "Deleted",
    "ARCHIVE": "Archived",
    "UNARCHIVE": "Restored",
    "RESTORE": "Restored",
    "ASSIGN": "Driver Assigned",
    "ACTIVATE": "Activated",
    "DEACTIVATE": "Deactivated",
    "PASSWORD_CHANGE": "Password Changed",
    "LOGIN": "Signed In",
    "LOGIN_FAILED": "Failed Sign In",
    "LOGOUT": "Signed Out",
    "LOCKOUT": "Account Locked",
    "ACCESS_DENIED": "Access Denied",
}

_ARCHIVE_ORDER_DESC_RE = re.compile(
    r"^Archived cancelled order ([A-Za-z0-9-]+)\.?$"
)
_RESTORE_ORDER_DESC_RE = re.compile(
    r"^Restored archived cancelled order ([A-Za-z0-9-]+)\.?$"
)
_BULK_ARCHIVE_DESC_RE = re.compile(
    r"^Bulk-archived (\d+) cancelled orders?\.?$"
)
_ORDER_STATUS_DESC_RE = re.compile(
    r"^Order ([A-Za-z0-9-]+) status changed from ([a-z_]+) to ([a-z_]+)\.?$"
)
_ORDER_EDIT_DESC_RE = re.compile(
    r"^Order ([A-Za-z0-9-]+) details updated\.?$"
)


def _parse_uuid(value: Any) -> UUID | None:
    if isinstance(value, UUID):
        return value
    if not isinstance(value, str):
        return None
    try:
        return UUID(value.strip())
    except (ValueError, TypeError):
        return None


def _format_user_display(full_name: str | None, email: str | None) -> str | None:
    if full_name and email:
        return f"{full_name} ({email})"
    return full_name or email


async def _resolve_audit_entities(
    db: AsyncSession,
    page_rows: list[Any],
) -> tuple[dict[UUID, str], dict[UUID, str], dict[UUID, str], dict[UUID, str]]:
    order_ids: set[UUID] = set()
    driver_ids: set[UUID] = set()
    user_ids: set[UUID] = set()
    invoice_ids: set[UUID] = set()

    for audit_row, _, _ in page_rows:
        etype = (audit_row.entity_type or "").strip().lower()
        eid = audit_row.entity_id
        if etype in ("order", "orders"):
            order_ids.add(eid)
        elif etype in ("driver", "drivers"):
            driver_ids.add(eid)
        elif etype in ("user", "users", "auth", "security"):
            user_ids.add(eid)
        elif etype in ("invoice", "invoices"):
            invoice_ids.add(eid)

        for payload in (audit_row.old_values, audit_row.new_values):
            if not isinstance(payload, dict):
                continue
            drv_ref = _parse_uuid(payload.get("driver_id"))
            if drv_ref is not None:
                driver_ids.add(drv_ref)
            for user_key in ("user_id", "archived_by_id"):
                usr_ref = _parse_uuid(payload.get(user_key))
                if usr_ref is not None:
                    user_ids.add(usr_ref)

    order_map: dict[UUID, str] = {}
    if order_ids:
        res = await db.execute(
            select(Order.id, Order.number).where(Order.id.in_(order_ids))
        )
        order_map = {row.id: row.number for row in res.all()}

    driver_map: dict[UUID, str] = {}
    if driver_ids:
        res = await db.execute(
            select(Driver.id, User.full_name, User.email, Driver.vehicle_no)
            .join(User, Driver.user_id == User.id)
            .where(Driver.id.in_(driver_ids))
        )
        for drv_id, full_name, email, vehicle_no in res.all():
            label = full_name or email or vehicle_no
            if label:
                driver_map[drv_id] = label

    user_map: dict[UUID, str] = {}
    if user_ids:
        res = await db.execute(
            select(User.id, User.full_name, User.email).where(
                User.id.in_(user_ids)
            )
        )
        for uid, full_name, email in res.all():
            label = _format_user_display(full_name, email)
            if label:
                user_map[uid] = label

    invoice_map: dict[UUID, str] = {}
    if invoice_ids:
        res = await db.execute(
            select(Invoice.id, Invoice.number).where(
                Invoice.id.in_(invoice_ids)
            )
        )
        invoice_map = {row.id: row.number for row in res.all()}

    return order_map, driver_map, user_map, invoice_map


def _resolve_related_record(
    audit_row: AuditLog,
    *,
    order_map: dict[UUID, str],
    driver_map: dict[UUID, str],
    user_map: dict[UUID, str],
    invoice_map: dict[UUID, str],
) -> str | None:
    etype = (audit_row.entity_type or "").strip().lower()
    eid = audit_row.entity_id
    new_vals = audit_row.new_values if isinstance(audit_row.new_values, dict) else {}
    old_vals = audit_row.old_values if isinstance(audit_row.old_values, dict) else {}

    if etype in ("settings", "setting"):
        return "Company Settings"
    if etype in ("order", "orders"):
        return (
            order_map.get(eid)
            or new_vals.get("number")
            or old_vals.get("number")
        )
    if etype in ("driver", "drivers"):
        return (
            driver_map.get(eid)
            or _format_user_display(
                new_vals.get("full_name") or old_vals.get("full_name"),
                new_vals.get("email") or old_vals.get("email"),
            )
            or new_vals.get("vehicle_no")
            or old_vals.get("vehicle_no")
        )
    if etype in ("user", "users"):
        return user_map.get(eid) or _format_user_display(
            new_vals.get("full_name") or old_vals.get("full_name"),
            new_vals.get("email") or old_vals.get("email"),
        )
    if etype in ("invoice", "invoices"):
        return (
            invoice_map.get(eid)
            or new_vals.get("number")
            or old_vals.get("number")
        )
    if etype in ("auth", "security"):
        return user_map.get(eid) or audit_row.actor_email
    return None


def _humanize_action_label(
    action: str | None,
    entity_type: str | None,
    new_values: dict[str, Any] | None,
) -> str:
    normalized = (action or "").strip().upper()
    etype = (entity_type or "").strip().lower()
    if normalized in ("UPDATE", "STATUS_CHANGE") and etype in (
        "order",
        "orders",
    ):
        if isinstance(new_values, dict) and (
            new_values.get("status") == "assigned"
            or (new_values.get("driver_id") is not None and "driver_id" in new_values)
        ):
            return "Driver Assigned"
    if normalized == "STATUS_CHANGE":
        return "Status Updated"
    return ACTION_LABEL_MAP.get(
        normalized, normalized.replace("_", " ").title() or "Activity"
    )


def _humanize_audit_description(
    audit_row: AuditLog,
    *,
    related_record: str | None,
    action_label: str,
) -> str:
    raw = (audit_row.description or "").strip()
    if raw:
        arch = _ARCHIVE_ORDER_DESC_RE.match(raw)
        if arch:
            return (
                f"The cancelled order {arch.group(1)} was successfully archived."
            )
        rest = _RESTORE_ORDER_DESC_RE.match(raw)
        if rest:
            return (
                f"The cancelled order {rest.group(1)} was restored to Active Orders."
            )
        bulk = _BULK_ARCHIVE_DESC_RE.match(raw)
        if bulk:
            count = bulk.group(1)
            noun = "order was" if count == "1" else "orders were"
            return f"{count} cancelled {noun} moved to Archived Orders."
        status_match = _ORDER_STATUS_DESC_RE.match(raw)
        if status_match:
            ord_no, old_s, new_s = status_match.groups()
            old_lbl = old_s.replace("_", " ").title()
            new_lbl = new_s.replace("_", " ").title()
            return f"Order {ord_no} moved from {old_lbl} to {new_lbl}."
        edit_match = _ORDER_EDIT_DESC_RE.match(raw)
        if edit_match:
            return f"Details for order {edit_match.group(1)} were updated."
        return raw

    if related_record:
        return f"{action_label}: {related_record}."
    return f"{action_label} recorded."


def _collect_resolved_references(
    audit_row: AuditLog,
    *,
    driver_map: dict[UUID, str],
    user_map: dict[UUID, str],
) -> dict[str, str] | None:
    refs: dict[str, str] = {}
    for payload in (audit_row.old_values, audit_row.new_values):
        if not isinstance(payload, dict):
            continue
        drv_ref = _parse_uuid(payload.get("driver_id"))
        if drv_ref is not None and drv_ref in driver_map:
            refs[str(drv_ref)] = driver_map[drv_ref]
        for user_key in ("user_id", "archived_by_id"):
            usr_ref = _parse_uuid(payload.get(user_key))
            if usr_ref is not None and usr_ref in user_map:
                refs[str(usr_ref)] = user_map[usr_ref]
    return refs or None


async def list_audit_logs(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    action: str | None = None,
    module: str | None = None,
    entity_type: str | None = None,
    user_id: UUID | None = None,
    days: int | None = None,
    from_date: date | datetime | None = None,
    to_date: date | datetime | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    start_dt, end_dt = _normalize_date_bounds(
        from_date=from_date,
        to_date=to_date,
        days=days,
    )

    # ---------------------------------------------------------
    # SUMMARY CLASSIFICATION RULES (SRS & Day 5 Specification)
    # ---------------------------------------------------------
    # 1. Security Events: Authentication/security module, auth entity,
    #    or security actions (LOGIN, LOGIN_FAILED, LOGOUT, LOCKOUT,
    #    ACCESS_DENIED, PASSWORD_CHANGE).
    # 2. System Events: Non-security automated/system records with no
    #    human actor (user_id IS NULL or actor_role == 'system' or
    #    module == 'System').
    # 3. User Actions: Non-security events performed directly by an
    #    authenticated human user (including Settings updates, User CRUD,
    #    Activate/Deactivate, etc.).
    # 4. Total Activities: All persisted AuditLog records in window.
    # ---------------------------------------------------------

    module_lower = func.lower(func.coalesce(AuditLog.module, ""))
    entity_lower = func.lower(AuditLog.entity_type)
    action_upper = func.upper(AuditLog.action)
    role_lower = func.lower(func.coalesce(AuditLog.actor_role, ""))

    is_security_expr = or_(
        module_lower.in_(["authentication", "security"]),
        entity_lower.in_(["auth", "security"]),
        action_upper.in_(SECURITY_ACTIONS),
    )

    is_system_expr = (~is_security_expr) & or_(
        AuditLog.user_id.is_(None),
        role_lower == "system",
        module_lower == "system",
    )

    is_user_action_expr = (
        (~is_security_expr)
        & AuditLog.user_id.is_not(None)
        & (role_lower != "system")
        & (module_lower != "system")
    )

    summary_query = select(
        func.count(AuditLog.id).label("total_activities"),
        func.count(case((is_user_action_expr, 1), else_=None)).label(
            "user_actions"
        ),
        func.count(case((is_system_expr, 1), else_=None)).label(
            "system_events"
        ),
        func.count(case((is_security_expr, 1), else_=None)).label(
            "security_events"
        ),
    )

    if start_dt is not None:
        summary_query = summary_query.where(AuditLog.created_at >= start_dt)
    if end_dt is not None:
        summary_query = summary_query.where(AuditLog.created_at <= end_dt)

    summary_row = (await db.execute(summary_query)).mappings().one()

    users_query = (
        select(User.id, User.full_name, User.email)
        .join(AuditLog, AuditLog.user_id == User.id)
        .distinct()
    )
    user_options = sorted(
        [
            {"id": row.id, "full_name": row.full_name, "email": row.email}
            for row in (await db.execute(users_query)).all()
        ],
        key=lambda item: (item["full_name"] or item["email"]).lower(),
    )

    base_query = (
        select(
            AuditLog,
            User.full_name.label("joined_user_full_name"),
            User.email.label("joined_user_email"),
        )
        .outerjoin(User, AuditLog.user_id == User.id)
    )

    if start_dt is not None:
        base_query = base_query.where(AuditLog.created_at >= start_dt)
    if end_dt is not None:
        base_query = base_query.where(AuditLog.created_at <= end_dt)

    if action:
        base_query = base_query.where(
            func.upper(AuditLog.action) == action.strip().upper()
        )

    effective_module = module or entity_type
    if effective_module:
        mod_norm = effective_module.strip().lower()
        if mod_norm in ("driver", "drivers"):
            base_query = base_query.where(
                or_(
                    func.lower(func.coalesce(AuditLog.module, "")) == "drivers",
                    func.lower(AuditLog.entity_type).in_(["driver", "drivers"]),
                    AuditLog.new_values["role"].astext == "driver",
                    AuditLog.old_values["role"].astext == "driver",
                )
            )
        else:
            base_query = base_query.where(
                or_(
                    func.lower(func.coalesce(AuditLog.module, "")) == mod_norm,
                    func.lower(AuditLog.entity_type) == mod_norm,
                    func.lower(AuditLog.entity_type) == mod_norm.rstrip("s"),
                )
            )

    if user_id is not None:
        base_query = base_query.where(AuditLog.user_id == user_id)

    if search:
        term = f"%{search.strip()}%"
        base_query = base_query.where(
            or_(
                User.full_name.ilike(term),
                User.email.ilike(term),
                AuditLog.actor_email.ilike(term),
                AuditLog.description.ilike(term),
                AuditLog.module.ilike(term),
                AuditLog.action.ilike(term),
                AuditLog.entity_type.ilike(term),
                cast(AuditLog.entity_id, String).ilike(term),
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

    page_rows = (await db.execute(rows_query)).all()
    order_map, driver_map, user_map, invoice_map = await _resolve_audit_entities(
        db, page_rows
    )

    items = []
    for audit_row, joined_full_name, joined_user_email in page_rows:
        effective_email = joined_user_email or audit_row.actor_email
        related_record = _resolve_related_record(
            audit_row,
            order_map=order_map,
            driver_map=driver_map,
            user_map=user_map,
            invoice_map=invoice_map,
        )
        action_label = _humanize_action_label(
            audit_row.action,
            audit_row.entity_type,
            audit_row.new_values,
        )
        human_desc = _humanize_audit_description(
            audit_row,
            related_record=related_record,
            action_label=action_label,
        )
        resolved_refs = _collect_resolved_references(
            audit_row,
            driver_map=driver_map,
            user_map=user_map,
        )

        items.append(
            {
                "id": audit_row.id,
                "user_id": audit_row.user_id,
                "user_email": effective_email,
                "actor_full_name": joined_full_name,
                "actor_email": audit_row.actor_email or joined_user_email,
                "actor_role": audit_row.actor_role,
                "module": audit_row.module
                or _infer_module(audit_row.entity_type, None),
                "action": audit_row.action,
                "action_label": action_label,
                "entity_type": audit_row.entity_type,
                "entity_id": audit_row.entity_id,
                "related_record": related_record,
                "description": audit_row.description,
                "human_description": human_desc,
                "old_values": audit_row.old_values,
                "new_values": audit_row.new_values,
                "resolved_references": resolved_refs,
                "ip_address": audit_row.ip_address,
                "request_id": audit_row.request_id,
                "created_at": audit_row.created_at,
            }
        )

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "summary": {
            "total_activities": summary_row["total_activities"] or 0,
            "user_actions": summary_row["user_actions"] or 0,
            "system_events": summary_row["system_events"] or 0,
            "security_events": summary_row["security_events"] or 0,
        },
        "users": user_options,
    }
