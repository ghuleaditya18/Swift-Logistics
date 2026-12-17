from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.settings import Settings
from app.models.user import User
from app.schemas.settings import SettingsUpdate, normalize_phone_number
from app.services.audit_service import record_audit_log


AUDITED_SETTINGS_FIELDS = (
    "company_name",
    "company_email",
    "company_phone",
    "company_address",
    "currency_code",
    "time_zone",
    "country_code",
    "base_amount",
    "rate_per_km",
    "free_weight_kg",
    "rate_per_kg",
    "tax_rate",
    "auto_dispatch_enabled",
    "notifications_enabled",
    "tracking_enabled",
)

FIELD_LABELS = {
    "company_name": "Company name",
    "company_email": "Company email",
    "company_phone": "Company phone",
    "company_address": "Company address",
    "currency_code": "Currency",
    "time_zone": "Timezone",
    "country_code": "Country code",
    "base_amount": "Base amount",
    "rate_per_km": "Rate per km",
    "free_weight_kg": "Free weight",
    "rate_per_kg": "Rate per kg",
    "tax_rate": "Tax rate",
    "auto_dispatch_enabled": "Automatic dispatch",
    "notifications_enabled": "Notifications",
    "tracking_enabled": "Live tracking",
}


def _snapshot_settings(settings_row: Settings) -> dict[str, Any]:
    return {field: getattr(settings_row, field) for field in AUDITED_SETTINGS_FIELDS}


def _build_settings_description(
    old_values: dict[str, Any],
    new_values: dict[str, Any],
) -> str:
    changed = [
        FIELD_LABELS.get(field, field)
        for field in AUDITED_SETTINGS_FIELDS
        if old_values.get(field) != new_values.get(field)
    ]
    if not changed:
        return "Settings updated."
    if len(changed) == 1:
        return f"{changed[0]} updated."
    if len(changed) <= 3:
        return f"Updated {', '.join(item.lower() for item in changed)}."
    return (
        f"Updated {', '.join(item.lower() for item in changed[:3])} "
        f"(+{len(changed) - 3} more)."
    )


async def _get_singleton_row(
    db: AsyncSession,
    *,
    for_update: bool = False,
) -> Settings | None:
    query = select(Settings).where(Settings.singleton_key == 1)
    if for_update:
        query = query.with_for_update()
    result = await db.execute(query)
    return result.scalar_one_or_none()


async def get_settings(db: AsyncSession) -> Settings:
    settings_row = await _get_singleton_row(db)
    if settings_row is not None:
        return settings_row

    settings_row = Settings(singleton_key=1)
    db.add(settings_row)

    try:
        await db.commit()
        await db.refresh(settings_row)
        return settings_row
    except IntegrityError:
        await db.rollback()
        existing = await _get_singleton_row(db)
        if existing is not None:
            return existing
        raise


async def update_settings(
    db: AsyncSession,
    *,
    payload: SettingsUpdate,
    actor: User,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> Settings:
    try:
        settings_row = await _get_singleton_row(db, for_update=True)
        if settings_row is None:
            settings_row = Settings(singleton_key=1)
            db.add(settings_row)
            await db.flush()

        old_values = _snapshot_settings(settings_row)
        updates = payload.model_dump(exclude_unset=True)

        effective_country_code = updates.get(
            "country_code",
            settings_row.country_code,
        )

        if "company_phone" in updates:
            try:
                updates["company_phone"] = normalize_phone_number(
                    updates["company_phone"],
                    default_country_code=effective_country_code,
                )
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

        for field, value in updates.items():
            setattr(settings_row, field, value)

        await db.flush()

        new_values = _snapshot_settings(settings_row)

        await record_audit_log(
            db,
            actor=actor,
            module="Settings",
            action="UPDATE",
            entity_type="settings",
            entity_id=settings_row.id,
            description=_build_settings_description(old_values, new_values),
            old_values=old_values,
            new_values=new_values,
            ip_address=ip_address,
            request_id=request_id,
        )

        await db.commit()
        await db.refresh(settings_row)
        return settings_row

    except HTTPException:
        await db.rollback()
        raise
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Settings conflict detected.",
        ) from exc
    except Exception:
        await db.rollback()
        raise
