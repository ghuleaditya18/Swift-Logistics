from __future__ import annotations

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import re
from uuid import UUID
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, EmailStr, field_validator


CURRENCY_CODE_RE = re.compile(r"^[A-Z]{3}$")
COUNTRY_CODE_RE = re.compile(r"^\+[1-9]\d{0,3}$")
TIME_ZONE_RE = re.compile(r"^(?:UTC|[A-Za-z_]+(?:/[A-Za-z0-9_+-]+){1,2})$")
PHONE_E164_RE = re.compile(r"^\+[1-9]\d{6,14}$")

MAX_MONEY = Decimal("9999999999.99")
MAX_FREE_WEIGHT = Decimal("999999.99")


def _quantize_two(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _quantize_four(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def normalize_phone_number(
    raw_phone: str | None,
    default_country_code: str = "+91",
) -> str | None:
    if raw_phone is None:
        return None

    cleaned = re.sub(r"[\s().-]+", "", raw_phone.strip())

    if not cleaned:
        return None

    if cleaned.startswith("00"):
        cleaned = f"+{cleaned[2:]}"

    if not cleaned.startswith("+"):
        digits = re.sub(r"\D", "", cleaned)
        if not digits:
            raise ValueError(
                "Enter a valid phone number in E.164 format "
                "(for example +919876543210)."
            )
        digits = digits.lstrip("0") or digits
        cleaned = f"{default_country_code}{digits}"

    if len(cleaned) > 20 or not PHONE_E164_RE.match(cleaned):
        raise ValueError(
            "Enter a valid phone number in E.164 format (for example +919876543210)."
        )

    return cleaned


class SettingsResponse(BaseModel):
    id: UUID
    company_name: str | None
    company_email: str | None
    company_phone: str | None
    company_address: str | None
    currency_code: str
    time_zone: str
    country_code: str
    base_amount: Decimal
    rate_per_km: Decimal
    free_weight_kg: Decimal
    rate_per_kg: Decimal
    tax_rate: Decimal
    auto_dispatch_enabled: bool
    notifications_enabled: bool
    tracking_enabled: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SettingsUpdate(BaseModel):
    company_name: str | None = None
    company_email: EmailStr | None = None
    company_phone: str | None = None
    company_address: str | None = None
    currency_code: str | None = None
    time_zone: str | None = None
    country_code: str | None = None
    base_amount: Decimal | None = None
    rate_per_km: Decimal | None = None
    free_weight_kg: Decimal | None = None
    rate_per_kg: Decimal | None = None
    tax_rate: Decimal | None = None
    auto_dispatch_enabled: bool | None = None
    notifications_enabled: bool | None = None
    tracking_enabled: bool | None = None

    @field_validator("company_name", mode="before")
    @classmethod
    def require_company_name_if_present(cls, value):
        if value is None:
            raise ValueError("Company name is required.")
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("Company name is required.")
            return stripped
        return value

    @field_validator("company_address", mode="before")
    @classmethod
    def normalize_optional_text(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("company_name")
    @classmethod
    def validate_company_name(cls, value: str | None) -> str | None:
        if value is not None and len(value) > 150:
            raise ValueError("Company name cannot exceed 150 characters.")
        return value

    @field_validator("company_address")
    @classmethod
    def validate_company_address(cls, value: str | None) -> str | None:
        if value is not None and len(value) > 1000:
            raise ValueError("Company address cannot exceed 1000 characters.")
        return value

    @field_validator("company_email", mode="before")
    @classmethod
    def normalize_company_email(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip().lower()
            return stripped or None
        return value

    @field_validator("company_phone", mode="before")
    @classmethod
    def normalize_optional_phone(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("currency_code", mode="before")
    @classmethod
    def normalize_currency_code(cls, value):
        if value is None:
            raise ValueError("Currency code cannot be empty.")
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("currency_code")
    @classmethod
    def validate_currency_code(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("Currency code cannot be empty.")
        if not CURRENCY_CODE_RE.match(value):
            raise ValueError(
                "Currency code must be a 3-letter ISO code "
                "(for example INR or USD)."
            )
        return value

    @field_validator("time_zone", mode="before")
    @classmethod
    def normalize_time_zone(cls, value):
        if value is None:
            raise ValueError("Time zone cannot be empty.")
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("time_zone")
    @classmethod
    def validate_time_zone(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("Time zone cannot be empty.")
        if len(value) > 64 or not TIME_ZONE_RE.match(value):
            raise ValueError(
                "Enter a valid IANA time zone "
                "(for example Asia/Kolkata or UTC)."
            )
        tz_set = available_timezones()
        if tz_set and value not in tz_set:
            raise ValueError(
                "Enter a valid IANA time zone "
                "(for example Asia/Kolkata or UTC)."
            )
        return value

    @field_validator("country_code", mode="before")
    @classmethod
    def normalize_country_code(cls, value):
        if value is None:
            raise ValueError("Country code cannot be empty.")
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("country_code")
    @classmethod
    def validate_country_code(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("Country code cannot be empty.")
        if len(value) > 5 or not COUNTRY_CODE_RE.match(value):
            raise ValueError(
                "Country code must start with + followed by "
                "1 to 4 digits (for example +91)."
            )
        return value

    @field_validator("base_amount", "rate_per_km", "rate_per_kg", mode="before")
    @classmethod
    def reject_null_money(cls, value):
        if value is None:
            raise ValueError("Amount cannot be empty.")
        return value

    @field_validator("base_amount", "rate_per_km", "rate_per_kg")
    @classmethod
    def validate_money_amount(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            raise ValueError("Amount cannot be empty.")
        if value < Decimal("0"):
            raise ValueError("Amount must be 0 or greater.")
        if value > MAX_MONEY:
            raise ValueError("Amount exceeds maximum allowed precision.")
        return _quantize_two(value)

    @field_validator("free_weight_kg", mode="before")
    @classmethod
    def reject_null_weight(cls, value):
        if value is None:
            raise ValueError("Free weight cannot be empty.")
        return value

    @field_validator("free_weight_kg")
    @classmethod
    def validate_free_weight(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            raise ValueError("Free weight cannot be empty.")
        if value < Decimal("0"):
            raise ValueError("Free weight must be 0 or greater.")
        if value > MAX_FREE_WEIGHT:
            raise ValueError("Free weight exceeds maximum allowed limit.")
        return _quantize_two(value)

    @field_validator("tax_rate", mode="before")
    @classmethod
    def reject_null_tax_rate(cls, value):
        if value is None:
            raise ValueError("Tax rate cannot be empty.")
        return value

    @field_validator("tax_rate")
    @classmethod
    def validate_tax_rate(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            raise ValueError("Tax rate cannot be empty.")
        if value < Decimal("0") or value > Decimal("1"):
            raise ValueError(
                "Tax rate must be between 0 and 1 "
                "(for example 0.18 for 18%)."
            )
        return _quantize_four(value)

    @field_validator(
        "auto_dispatch_enabled",
        "notifications_enabled",
        "tracking_enabled",
        mode="before",
    )
    @classmethod
    def reject_null_flags(cls, value):
        if value is None:
            raise ValueError("Preference toggle must be true or false.")
        return value
