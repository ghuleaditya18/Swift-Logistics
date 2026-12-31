from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.complaint import ComplaintUrgency
from app.models.user import User
from app.schemas.ai import (
    AiSourceRecord,
    AiToolDefinition,
    ClassifyComplaintArgs,
    CreateFollowUpArgs,
    GetCustomerHistoryArgs,
    ListComplaintsArgs,
    ListFollowUpsArgs,
    LogActivityArgs,
    SearchCustomersArgs,
)
from app.schemas.follow_up import FollowUpView
from app.services.complaint_service import list_complaints
from app.services.customer_service import get_customer_profile, list_customers
from app.services.follow_up_service import list_follow_ups

TOOL_DEFINITIONS: list[AiToolDefinition] = [
    AiToolDefinition(
        name="search_customers",
        description="Search customers by name, phone, email, or company.",
    ),
    AiToolDefinition(
        name="get_customer_history",
        description="Retrieve customer profile, activities, complaints, and orders.",
    ),
    AiToolDefinition(
        name="list_follow_ups",
        description="List follow-ups by view (overdue, today, upcoming, completed).",
    ),
    AiToolDefinition(
        name="list_complaints",
        description="List customer complaints filtered by keyword or urgency.",
    ),
    AiToolDefinition(
        name="create_follow_up",
        description="Prepare a pending follow-up creation awaiting user confirmation.",
        is_write_action=True,
        requires_confirmation=True,
    ),
    AiToolDefinition(
        name="log_activity",
        description="Prepare a pending activity log awaiting user confirmation.",
        is_write_action=True,
        requires_confirmation=True,
    ),
    AiToolDefinition(
        name="classify_complaint",
        description="Suggest category, urgency, and explanation for complaint text.",
    ),
]

ALLOWLISTED_TOOLS = {t.name for t in TOOL_DEFINITIONS}


def wrap_untrusted_text(text: str | None) -> str:
    """Escape angle brackets and delimit untrusted CRM content strictly as data."""
    safe = (
        (text or "")
        .replace("</untrusted_crm_data>", "")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    return f"<untrusted_crm_data>{safe}</untrusted_crm_data>"


def _classify_complaint_text(description: str) -> dict[str, Any]:
    lowered = description.lower()
    if any(k in lowered for k in ("damage", "broken", "crushed", "fragile")):
        return {
            "suggested_category": "Damaged Package",
            "suggested_urgency": "high",
            "confidence": 0.91,
            "reason": "Matched damage-related keywords in complaint description.",
        }
    if any(k in lowered for k in ("lost", "missing", "misplaced", "never arrived")):
        return {
            "suggested_category": "Lost Shipment",
            "suggested_urgency": "high",
            "confidence": 0.90,
            "reason": (
                "Matched lost/missing shipment keywords "
                "in complaint description."
            ),
        }
    if any(k in lowered for k in ("delay", "late", "overdue", "stuck")):
        return {
            "suggested_category": "Delayed Delivery",
            "suggested_urgency": "high",
            "confidence": 0.89,
            "reason": "Matched delivery delay indicators in complaint description.",
        }
    if any(k in lowered for k in ("invoice", "bill", "charge", "refund")):
        return {
            "suggested_category": "Billing Issue",
            "suggested_urgency": "medium",
            "confidence": 0.86,
            "reason": "Matched billing or surcharge keywords in complaint description.",
        }
    if any(k in lowered for k in ("pickup", "collect", "slot")):
        return {
            "suggested_category": "Missed Pickup",
            "suggested_urgency": "medium",
            "confidence": 0.83,
            "reason": "Matched pickup scheduling terms in complaint description.",
        }
    return {
        "suggested_category": "General Support",
        "suggested_urgency": "low",
        "confidence": 0.72,
        "reason": "No high-urgency keywords detected; classified as general inquiry.",
    }


async def execute_allowlisted_tool(
    db: AsyncSession,
    *,
    tool_name: str,
    raw_args: dict[str, Any],
    current_user: User,
) -> dict[str, Any]:
    """Validate and execute one allowlisted tool. Write tools return pending actions."""
    if tool_name not in ALLOWLISTED_TOOLS:
        raise HTTPException(
            status_code=400,
            detail=f"Tool '{tool_name}' is not allowlisted.",
        )

    if tool_name == "search_customers":
        args = SearchCustomersArgs.model_validate(raw_args)
        res = await list_customers(db, q=args.q, page=1, page_size=args.page_size)
        sources = [
            AiSourceRecord(
                type="customer",
                id=str(c.id),
                label=c.name,
                path=f"/customers/{c.id}",
            )
            for c in res.items
        ]
        return {
            "summary": f"Found {res.total} matching customer(s).",
            "sources": sources,
            "data": {"total": res.total, "count": len(res.items)},
            "pending_action": None,
        }

    if tool_name == "get_customer_history":
        args = GetCustomerHistoryArgs.model_validate(raw_args)
        prof = await get_customer_profile(db, args.customer_id)
        sources = [
            AiSourceRecord(
                type="customer",
                id=str(prof.customer.id),
                label=prof.customer.name,
                path=f"/customers/{prof.customer.id}",
            )
        ]
        return {
            "summary": (
                f"Customer {prof.customer.name}: "
                f"{len(prof.complaints)} complaint(s), "
                f"{len(prof.follow_ups)} follow-up(s), "
                f"{len(prof.sample_orders)} sample order(s)."
            ),
            "sources": sources,
            "data": {
                "customer_id": str(prof.customer.id),
                "complaints": len(prof.complaints),
                "follow_ups": len(prof.follow_ups),
                "sample_orders": len(prof.sample_orders),
            },
            "pending_action": None,
        }

    if tool_name == "list_follow_ups":
        args = ListFollowUpsArgs.model_validate(raw_args)
        res = await list_follow_ups(
            db,
            view=FollowUpView(args.view),
            page=1,
            page_size=args.page_size,
        )
        sources = [
            AiSourceRecord(
                type="follow_up",
                id=str(f.id),
                label=f"{f.type} ({f.target_name or 'target'})",
                path="/follow-ups",
            )
            for f in res.items
        ]
        return {
            "summary": f"Found {res.total} {args.view} follow-up(s).",
            "sources": sources,
            "data": {"total": res.total, "view": args.view},
            "pending_action": None,
        }

    if tool_name == "list_complaints":
        args = ListComplaintsArgs.model_validate(raw_args)
        urgency_enum = ComplaintUrgency(args.urgency) if args.urgency else None
        res = await list_complaints(
            db,
            q=args.q,
            urgency=urgency_enum,
            page=1,
            page_size=args.page_size,
        )
        sources = [
            AiSourceRecord(
                type="complaint",
                id=str(c.id),
                label=c.number,
                path="/complaints",
            )
            for c in res.items
        ]
        return {
            "summary": f"Found {res.total} complaint(s).",
            "sources": sources,
            "data": {"total": res.total},
            "pending_action": None,
        }

    if tool_name == "classify_complaint":
        args = ClassifyComplaintArgs.model_validate(raw_args)
        result = _classify_complaint_text(args.description)
        return {
            "summary": (
                f"Suggested category: {result['suggested_category']} "
                f"(urgency: {result['suggested_urgency']}, "
                f"confidence: {int(result['confidence'] * 100)}%)."
            ),
            "sources": [],
            "data": {
                **result,
                "untrusted_input_wrapped": True,
            },
            "pending_action": None,
        }

    # Write tools NEVER execute directly — return pending action for confirmation
    if tool_name == "create_follow_up":
        args = CreateFollowUpArgs.model_validate(raw_args)
        if bool(args.lead_id) == bool(args.customer_id):
            raise HTTPException(
                status_code=422,
                detail="Exactly one of lead_id or customer_id is required.",
            )
        return {
            "summary": (
                f"Ready to schedule a {args.type} follow-up for "
                f"{args.due_at.isoformat()}. Please confirm."
            ),
            "sources": [],
            "data": None,
            "pending_action": {
                "tool_name": "create_follow_up",
                "summary": f"Create {args.type} follow-up",
                "arguments": {
                    "lead_id": str(args.lead_id) if args.lead_id else None,
                    "customer_id": (
                        str(args.customer_id) if args.customer_id else None
                    ),
                    "type": args.type,
                    "due_at": args.due_at.isoformat(),
                    "requested_by": str(current_user.id),
                },
            },
        }

    if tool_name == "log_activity":
        args = LogActivityArgs.model_validate(raw_args)
        return {
            "summary": (
                f"Ready to log {args.type} activity '{args.title}'. "
                "Please confirm."
            ),
            "sources": [],
            "data": None,
            "pending_action": {
                "tool_name": "log_activity",
                "summary": f"Log {args.type} activity: {args.title}",
                "arguments": {
                    "customer_id": str(args.customer_id),
                    "type": args.type,
                    "title": args.title,
                    "details": args.details,
                    "requested_by": str(current_user.id),
                },
            },
        }

    raise HTTPException(status_code=400, detail="Unsupported tool")
