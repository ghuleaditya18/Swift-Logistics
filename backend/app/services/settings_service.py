from zoneinfo import available_timezones

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system import Setting
from app.models.user import User
from app.schemas.settings import (
    CategoriesSettings,
    CompanyDetailsSettings,
    ComplaintServiceTimesSettings,
    PriorityLimitsSettings,
    RegionalSettings,
    SettingsResponse,
    SettingsUpdateRequest,
)
from app.services.audit_service import record_audit_log

SECTION_DEFINITIONS = {
    "company_details": (
        CompanyDetailsSettings,
        "Corporate identity and contact details",
    ),
    "regional_settings": (
        RegionalSettings,
        "Default IANA time zone and country calling code",
    ),
    "categories": (
        CategoriesSettings,
        "Configurable complaint and customer categories",
    ),
    "priority_limits": (
        PriorityLimitsSettings,
        "Customer VIP and High priority order value thresholds",
    ),
    "complaint_service_times": (
        ComplaintServiceTimesSettings,
        "Complaint first response and resolution SLA targets in hours",
    ),
}


def _default_rows_payload() -> list[dict]:
    return [
        {
            "key": key,
            "value": schema_cls().model_dump(mode="json"),
            "description": description,
            "updated_by": None,
        }
        for key, (schema_cls, description) in SECTION_DEFINITIONS.items()
    ]


async def ensure_default_settings(db: AsyncSession) -> None:
    """Idempotently seed default settings rows if any section is missing."""
    stmt = (
        pg_insert(Setting)
        .values(_default_rows_payload())
        .on_conflict_do_nothing(index_elements=[Setting.key])
    )
    await db.execute(stmt)


async def _load_settings_rows(
    db: AsyncSession, *, for_update: bool = False
) -> dict[str, Setting]:
    stmt = select(Setting).where(Setting.key.in_(list(SECTION_DEFINITIONS.keys())))
    if for_update:
        stmt = stmt.with_for_update()
    rows = (await db.execute(stmt)).scalars().all()
    return {row.key: row for row in rows}


def _build_settings_response(rows_by_key: dict[str, Setting]) -> SettingsResponse:
    parsed: dict = {}
    latest_updated_at = None
    latest_updated_by = None

    for key, (schema_cls, _) in SECTION_DEFINITIONS.items():
        row = rows_by_key.get(key)
        parsed[key] = (
            schema_cls.model_validate(row.value) if row is not None else schema_cls()
        )
        if row is not None and row.updated_by is not None:
            if latest_updated_at is None or row.updated_at > latest_updated_at:
                latest_updated_at = row.updated_at
                latest_updated_by = row.updated_by

    if latest_updated_at is None and rows_by_key:
        latest_updated_at = max(row.updated_at for row in rows_by_key.values())

    return SettingsResponse(
        company_details=parsed["company_details"],
        regional_settings=parsed["regional_settings"],
        categories=parsed["categories"],
        priority_limits=parsed["priority_limits"],
        complaint_service_times=parsed["complaint_service_times"],
        updated_at=latest_updated_at,
        updated_by=latest_updated_by,
        available_timezones=sorted(available_timezones()),
    )


async def get_settings(db: AsyncSession) -> SettingsResponse:
    """Retrieve all CRM settings, initializing defaults idempotently if needed."""
    rows_by_key = await _load_settings_rows(db)
    if len(rows_by_key) < len(SECTION_DEFINITIONS):
        await ensure_default_settings(db)
        await db.commit()
        rows_by_key = await _load_settings_rows(db)

    return _build_settings_response(rows_by_key)


async def update_settings(
    db: AsyncSession,
    payload: SettingsUpdateRequest,
    actor_user: User,
) -> SettingsResponse:
    """Update one or more settings sections and write audit logs atomically."""
    await ensure_default_settings(db)
    rows_by_key = await _load_settings_rows(db, for_update=True)

    for key in SECTION_DEFINITIONS:
        section_model = getattr(payload, key)
        if section_model is None:
            continue

        row = rows_by_key[key]
        old_dict = dict(row.value)
        new_dict = section_model.model_dump(mode="json")

        if old_dict == new_dict:
            continue

        row.value = new_dict
        row.updated_by = actor_user.id

        await record_audit_log(
            db,
            user_id=actor_user.id,
            action="settings.updated",
            entity_type="setting",
            entity_id=row.id,
            old_values={"section": key, **old_dict},
            new_values={"section": key, **new_dict},
        )

    await db.commit()
    refreshed_rows = await _load_settings_rows(db)
    return _build_settings_response(refreshed_rows)
