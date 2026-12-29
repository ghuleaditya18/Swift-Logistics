from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SegmentCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    filters: dict[str, Any] = Field(default_factory=dict)


class SegmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    filters: dict[str, Any]
    created_by: UUID
    created_at: datetime


class SegmentPreviewCustomer(BaseModel):
    id: UUID
    name: str
    phone: str
    email: str | None
    status: str
    priority: str


class SegmentPreviewResponse(BaseModel):
    segment_id: UUID
    total_matching: int
    sample_customers: list[SegmentPreviewCustomer]


class TemplateCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    channel: str = Field(..., pattern="^(email|sms|whatsapp)$")
    subject: str | None = Field(default=None, max_length=255)
    body: str = Field(..., min_length=1, max_length=5000)


class TemplateUpdateRequest(BaseModel):
    subject: str | None = Field(default=None, max_length=255)
    body: str | None = Field(default=None, min_length=1, max_length=5000)


class TemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    channel: str
    subject: str | None
    body: str
    created_by: UUID
    created_at: datetime


class CampaignCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    segment_id: UUID
    template_id: UUID


class CampaignResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    segment_id: UUID
    template_id: UUID
    status: str
    created_by: UUID
    sent_at: datetime | None
    created_at: datetime


class CampaignLaunchResponse(BaseModel):
    campaign: CampaignResponse
    queued_messages: int
    skipped_opted_out: int
    delivery_mode: str = "queued_simulated"


class OutboxMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    campaign_id: UUID
    customer_id: UUID
    recipient: str
    body: str
    status: str
    attempts: int
    error_message: str | None
    sent_at: datetime | None
    created_at: datetime


class OutboxListResponse(BaseModel):
    items: list[OutboxMessageResponse]
    total: int
    page: int
    page_size: int
    pages: int
