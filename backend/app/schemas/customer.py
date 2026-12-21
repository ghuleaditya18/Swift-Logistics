from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.customer import CustomerPriority, CustomerSource, CustomerStatus


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class CustomerCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=5, max_length=32)
    email: EmailStr | None = None
    company: str | None = Field(default=None, max_length=255)
    source: CustomerSource = CustomerSource.OTHER
    status: CustomerStatus = CustomerStatus.ACTIVE
    priority: CustomerPriority = CustomerPriority.NORMAL
    priority_override: bool = False
    owner_id: UUID | None = None
    opted_out: bool = False

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2 or len(stripped) > 120:
            raise ValueError("Customer name must be between 2 and 120 characters")
        return stripped

    @field_validator("phone")
    @classmethod
    def strip_phone(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Phone number is required")
        return stripped

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        cleaned = _clean_optional_text(value)
        return cleaned.lower() if cleaned else None

    @field_validator("company")
    @classmethod
    def normalize_company(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class CustomerUpdateRequest(BaseModel):
    version: int = Field(..., ge=1)
    name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, min_length=5, max_length=32)
    email: EmailStr | None = None
    company: str | None = Field(default=None, max_length=255)
    source: CustomerSource | None = None
    status: CustomerStatus | None = None
    priority: CustomerPriority | None = None
    priority_override: bool | None = None
    owner_id: UUID | None = None
    opted_out: bool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if len(stripped) < 2 or len(stripped) > 120:
            raise ValueError("Customer name must be between 2 and 120 characters")
        return stripped

    @field_validator("phone")
    @classmethod
    def strip_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Phone number cannot be empty")
        return stripped

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        cleaned = _clean_optional_text(value)
        return cleaned.lower() if cleaned else None

    @field_validator("company")
    @classmethod
    def normalize_company(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    phone: str
    email: str | None
    company: str | None
    source: CustomerSource
    status: CustomerStatus
    priority: CustomerPriority
    priority_override: bool
    owner_id: UUID | None
    merged_into_id: UUID | None
    last_contact_at: datetime | None
    opted_out: bool
    version: int
    created_at: datetime
    updated_at: datetime


class CustomerListItemResponse(CustomerResponse):
    owner_email: str | None = None
    tags: list[str] = Field(default_factory=list)


class CustomerListResponse(BaseModel):
    items: list[CustomerListItemResponse]
    total: int
    page: int
    page_size: int
    pages: int
