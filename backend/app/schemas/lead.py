from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.activity import ActivityType
from app.models.customer import CustomerSource
from app.models.lead import LeadStage


class LeadCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=4, max_length=32)
    email: EmailStr | None = None
    source: CustomerSource = CustomerSource.WEBSITE
    need: str | None = Field(default=None, max_length=2000)
    expected_value: Decimal | None = Field(default=None, ge=0)
    owner_id: UUID | None = None


class LeadUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, min_length=4, max_length=32)
    email: EmailStr | None = None
    source: CustomerSource | None = None
    need: str | None = Field(default=None, max_length=2000)
    expected_value: Decimal | None = Field(default=None, ge=0)
    proposal_amount: Decimal | None = Field(default=None, ge=0)
    lost_reason: str | None = Field(default=None, max_length=2000)
    owner_id: UUID | None = None


class LeadStageChangeRequest(BaseModel):
    stage: LeadStage
    lost_reason: str | None = Field(default=None, max_length=2000)
    expected_value: Decimal | None = Field(default=None, ge=0)
    need: str | None = Field(default=None, max_length=2000)
    proposal_amount: Decimal | None = Field(default=None, ge=0)


class LeadActivityCreateRequest(BaseModel):
    type: ActivityType = ActivityType.CALL
    title: str = Field(..., min_length=1, max_length=255)
    details: str | None = Field(default=None, max_length=4000)
    happened_at: datetime | None = None


class LeadActivityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    lead_id: UUID | None
    user_id: UUID
    type: ActivityType
    title: str
    details: str | None
    happened_at: datetime
    created_at: datetime


class LeadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    phone: str
    email: str | None
    source: CustomerSource
    need: str | None
    expected_value: Decimal | None
    proposal_amount: Decimal | None
    stage: LeadStage
    lost_reason: str | None
    owner_id: UUID | None
    customer_id: UUID | None
    existing_customer_match: bool = False
    matching_customer_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class LeadListResponse(BaseModel):
    items: list[LeadResponse]
    total: int
    page: int
    page_size: int
    pages: int


class LeadStageChangeResponse(BaseModel):
    lead: LeadResponse
    converted_customer_id: UUID | None = None
    linked_existing_customer: bool = False
