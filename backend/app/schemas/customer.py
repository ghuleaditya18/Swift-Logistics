from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.activity import ActivityType
from app.models.complaint import ComplaintStatus, ComplaintUrgency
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


class CustomerAddressResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    address_line_1: str
    address_line_2: str | None
    city: str
    state: str | None
    postal_code: str | None
    country: str
    is_primary: bool


class CustomerFollowUpResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    type: str
    due_at: datetime
    done_at: datetime | None
    outcome: str | None
    owner_id: UUID
    owner_email: str | None = None


class CustomerComplaintResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    number: str
    order_number: str | None
    category: str
    description: str
    urgency: ComplaintUrgency
    status: ComplaintStatus
    owner_id: UUID | None
    owner_email: str | None = None
    first_response_due: datetime
    resolve_due: datetime
    breached: bool
    created_at: datetime


class CustomerSampleOrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_phone: str
    number: str
    amount: Decimal
    status: str
    date: date


class ActivityCreateRequest(BaseModel):
    type: ActivityType
    title: str = Field(..., min_length=2, max_length=255)
    details: str | None = Field(default=None, max_length=5000)
    happened_at: datetime | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2 or len(stripped) > 255:
            raise ValueError("Activity title must be between 2 and 255 characters")
        return stripped

    @field_validator("details")
    @classmethod
    def normalize_details(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class ActivityNoteUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=255)
    details: str | None = Field(default=None, max_length=5000)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if len(stripped) < 2 or len(stripped) > 255:
            raise ValueError("Activity title must be between 2 and 255 characters")
        return stripped

    @field_validator("details")
    @classmethod
    def normalize_details(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class ActivityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_id: UUID | None
    user_id: UUID
    user_email: str | None = None
    user_role: str | None = None
    type: ActivityType
    title: str
    details: str | None
    happened_at: datetime
    created_at: datetime
    updated_at: datetime


class ActivityListResponse(BaseModel):
    items: list[ActivityResponse]
    total: int
    page: int
    page_size: int
    pages: int


class CustomerProfileResponse(BaseModel):
    customer: CustomerListItemResponse
    addresses: list[CustomerAddressResponse]
    follow_ups: list[CustomerFollowUpResponse]
    complaints: list[CustomerComplaintResponse]
    sample_orders: list[CustomerSampleOrderResponse]
    total_sample_order_value: Decimal
    activities: ActivityListResponse


class DuplicateCustomerPairResponse(BaseModel):
    customer_a: CustomerResponse
    customer_b: CustomerResponse
    match_reasons: list[str]


class DuplicateCustomerPairListResponse(BaseModel):
    items: list[DuplicateCustomerPairResponse]
    total: int
    page: int
    page_size: int
    pages: int


class CustomerMergeRequest(BaseModel):
    source_customer_id: UUID
    target_customer_id: UUID
    source_version: int | None = Field(default=None, ge=1)
    target_version: int | None = Field(default=None, ge=1)


class CustomerMergeResponse(BaseModel):
    source_customer_id: UUID
    target_customer: CustomerResponse
    reassigned_counts: dict[str, int]


class CustomerEraseRequest(BaseModel):
    version: int | None = Field(default=None, ge=1)


class CustomerEraseResponse(BaseModel):
    customer: CustomerResponse
    erased_counts: dict[str, int]
    already_erased: bool = False
