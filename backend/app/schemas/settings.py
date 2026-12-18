import re
from datetime import datetime
from uuid import UUID
from zoneinfo import available_timezones

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

PHONE_REGEX = re.compile(r"^\+[1-9]\d{6,14}$")
COUNTRY_CODE_REGEX = re.compile(r"^\+[1-9]\d{0,3}$")


def _normalize_category_list(values: list[str], field_label: str) -> list[str]:
    if not values:
        raise ValueError(f"{field_label} must contain at least one category")
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values:
        item = raw.strip()
        if len(item) < 2 or len(item) > 60:
            raise ValueError(
                f"Each item in {field_label} must be between 2 and 60 characters"
            )
        lowered = item.lower()
        if lowered in seen:
            raise ValueError(f"Duplicate category '{item}' in {field_label}")
        seen.add(lowered)
        cleaned.append(item)
    if len(cleaned) > 30:
        raise ValueError(f"{field_label} cannot exceed 30 categories")
    return cleaned


class CompanyDetailsSettings(BaseModel):
    company_name: str = Field(default="Swift Logistics", min_length=2, max_length=120)
    company_email: EmailStr = Field(default="support@swiftlogistics.example")
    company_phone: str = Field(default="+912200000000")
    company_address: str = Field(
        default="Mumbai, Maharashtra, India", min_length=2, max_length=300
    )

    @field_validator("company_name", "company_address")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Value must be at least 2 characters")
        return cleaned

    @field_validator("company_email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("company_phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        cleaned = value.strip()
        if not PHONE_REGEX.match(cleaned):
            raise ValueError(
                "Company phone must be in international format (e.g. +912200000000)"
            )
        return cleaned


class RegionalSettings(BaseModel):
    timezone: str = Field(default="Asia/Kolkata")
    default_country_code: str = Field(default="+91")

    @field_validator("timezone")
    @classmethod
    def validate_iana_timezone(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned not in available_timezones():
            raise ValueError(f"'{cleaned}' is not a valid IANA time zone")
        return cleaned

    @field_validator("default_country_code")
    @classmethod
    def validate_country_code(cls, value: str) -> str:
        cleaned = value.strip()
        if not COUNTRY_CODE_REGEX.match(cleaned):
            raise ValueError(
                "Default country code must start with '+' followed by 1 to 4 digits"
            )
        return cleaned


class CategoriesSettings(BaseModel):
    complaint_categories: list[str] = Field(
        default_factory=lambda: [
            "Delivery Delay",
            "Damaged Goods",
            "Billing & Invoice",
            "Missing Shipment",
            "Service Quality",
        ]
    )
    customer_categories: list[str] = Field(
        default_factory=lambda: [
            "Enterprise",
            "E-Commerce",
            "Cold Chain",
            "Retail",
        ]
    )

    @field_validator("complaint_categories")
    @classmethod
    def validate_complaint_categories(cls, value: list[str]) -> list[str]:
        return _normalize_category_list(value, "complaint_categories")

    @field_validator("customer_categories")
    @classmethod
    def validate_customer_categories(cls, value: list[str]) -> list[str]:
        return _normalize_category_list(value, "customer_categories")


class PriorityLimitsSettings(BaseModel):
    vip_min_order_value: float = Field(default=5000.0, ge=1)
    high_min_order_value: float = Field(default=1000.0, ge=1)
    lookback_days: int = Field(default=90, ge=1, le=3650)

    @model_validator(mode="after")
    def validate_thresholds(self) -> "PriorityLimitsSettings":
        if self.vip_min_order_value <= self.high_min_order_value:
            raise ValueError(
                "VIP order threshold must be strictly greater than High order threshold"
            )
        return self


class ServiceTimeTarget(BaseModel):
    first_response_hours: int = Field(ge=1, le=720)
    resolution_hours: int = Field(ge=1, le=2160)

    @model_validator(mode="after")
    def validate_target(self) -> "ServiceTimeTarget":
        if self.resolution_hours < self.first_response_hours:
            raise ValueError(
                "Resolution time must be greater than or equal to first response time"
            )
        return self


class ComplaintServiceTimesSettings(BaseModel):
    high: ServiceTimeTarget = Field(
        default_factory=lambda: ServiceTimeTarget(
            first_response_hours=2, resolution_hours=24
        )
    )
    medium: ServiceTimeTarget = Field(
        default_factory=lambda: ServiceTimeTarget(
            first_response_hours=8, resolution_hours=72
        )
    )
    low: ServiceTimeTarget = Field(
        default_factory=lambda: ServiceTimeTarget(
            first_response_hours=24, resolution_hours=168
        )
    )

    @model_validator(mode="after")
    def validate_urgency_progression(self) -> "ComplaintServiceTimesSettings":
        if not (
            self.high.first_response_hours
            <= self.medium.first_response_hours
            <= self.low.first_response_hours
        ):
            raise ValueError(
                "First response hours must satisfy High <= Medium <= Low urgency"
            )
        if not (
            self.high.resolution_hours
            <= self.medium.resolution_hours
            <= self.low.resolution_hours
        ):
            raise ValueError(
                "Resolution hours must satisfy High <= Medium <= Low urgency"
            )
        return self


class SettingsUpdateRequest(BaseModel):
    company_details: CompanyDetailsSettings | None = None
    regional_settings: RegionalSettings | None = None
    categories: CategoriesSettings | None = None
    priority_limits: PriorityLimitsSettings | None = None
    complaint_service_times: ComplaintServiceTimesSettings | None = None


class SettingsResponse(BaseModel):
    company_details: CompanyDetailsSettings
    regional_settings: RegionalSettings
    categories: CategoriesSettings
    priority_limits: PriorityLimitsSettings
    complaint_service_times: ComplaintServiceTimesSettings
    updated_at: datetime | None = None
    updated_by: UUID | None = None
    available_timezones: list[str]
