import csv
import io

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_roles
from app.database import get_db
from app.models.campaign import Message
from app.models.complaint import Complaint, ComplaintStatus
from app.models.customer import Customer, CustomerStatus
from app.models.follow_up import FollowUp
from app.models.lead import Lead, LeadStage
from app.models.user import User, UserRole
from app.services.audit_service import record_audit_log
from app.services.customer_service import _csv_safe_cell

router = APIRouter(
    prefix="/api/reports",
    tags=["Reports"],
)


async def _compute_summary(db: AsyncSession) -> dict:
    total_customers = int(
        await db.scalar(select(func.count()).select_from(Customer)) or 0
    )
    active_customers = int(
        await db.scalar(
            select(func.count())
            .select_from(Customer)
            .where(
                Customer.status == CustomerStatus.ACTIVE,
                Customer.merged_into_id.is_(None),
            )
        )
        or 0
    )
    opted_out_customers = int(
        await db.scalar(
            select(func.count())
            .select_from(Customer)
            .where(Customer.opted_out.is_(True))
        )
        or 0
    )

    lead_stage_rows = (
        await db.execute(
            select(Lead.stage, func.count()).group_by(Lead.stage)
        )
    ).all()
    leads_by_stage = {stage.value: 0 for stage in LeadStage}
    for stage, count in lead_stage_rows:
        leads_by_stage[stage.value] = int(count)
    total_leads = sum(leads_by_stage.values())
    closed_leads = leads_by_stage["won"] + leads_by_stage["lost"]
    win_rate = (
        round((leads_by_stage["won"] / closed_leads) * 100, 1)
        if closed_leads > 0
        else 0.0
    )

    total_follow_ups = int(
        await db.scalar(select(func.count()).select_from(FollowUp)) or 0
    )
    completed_follow_ups = int(
        await db.scalar(
            select(func.count())
            .select_from(FollowUp)
            .where(FollowUp.done_at.is_not(None))
        )
        or 0
    )

    total_complaints = int(
        await db.scalar(select(func.count()).select_from(Complaint)) or 0
    )
    open_complaints = int(
        await db.scalar(
            select(func.count())
            .select_from(Complaint)
            .where(
                Complaint.status.in_(
                    [ComplaintStatus.OPEN, ComplaintStatus.IN_PROGRESS]
                )
            )
        )
        or 0
    )
    breached_complaints = int(
        await db.scalar(
            select(func.count())
            .select_from(Complaint)
            .where(Complaint.breached.is_(True))
        )
        or 0
    )
    sla_compliance = (
        round(
            ((total_complaints - breached_complaints) / total_complaints) * 100,
            1,
        )
        if total_complaints > 0
        else 100.0
    )

    total_outbox_messages = int(
        await db.scalar(select(func.count()).select_from(Message)) or 0
    )

    return {
        "customers": {
            "total": total_customers,
            "active": active_customers,
            "opted_out": opted_out_customers,
        },
        "leads": {
            "total": total_leads,
            "by_stage": leads_by_stage,
            "win_rate_percent": win_rate,
        },
        "follow_ups": {
            "total": total_follow_ups,
            "completed": completed_follow_ups,
            "completion_rate_percent": (
                round((completed_follow_ups / total_follow_ups) * 100, 1)
                if total_follow_ups > 0
                else 0.0
            ),
        },
        "complaints": {
            "total": total_complaints,
            "open": open_complaints,
            "breached": breached_complaints,
            "sla_compliance_percent": sla_compliance,
        },
        "campaigns": {
            "total_outbox_messages": total_outbox_messages,
        },
    }


@router.get("/summary")
async def get_reports_summary(
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    return await _compute_summary(db)


@router.get("/export")
async def export_reports_csv(
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    summary = await _compute_summary(db)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Section", "Metric", "Value"])
    for section, metrics in summary.items():
        for key, value in metrics.items():
            if isinstance(value, dict):
                for sub_key, sub_val in value.items():
                    writer.writerow(
                        [
                            _csv_safe_cell(section),
                            _csv_safe_cell(f"{key}.{sub_key}"),
                            _csv_safe_cell(sub_val),
                        ]
                    )
            else:
                writer.writerow(
                    [
                        _csv_safe_cell(section),
                        _csv_safe_cell(key),
                        _csv_safe_cell(value),
                    ]
                )

    await record_audit_log(
        db,
        user_id=current_user.id,
        action="report.exported",
        entity_type="report",
        entity_id=None,
        old_values=None,
        new_values={"format": "csv"},
    )
    await db.commit()

    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="crm_report_summary.csv"'
        },
    )
