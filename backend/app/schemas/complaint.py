from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.complaint import ComplaintStatus, ComplaintUrgency


class ComplaintCreateRequest(BaseModel):
    customer_id: UUID
    order_number: str | None = Field(default=None, max_length=100)
    category: str = Field(..., min_length=1, max_length=100)
    description: str = Field(..., min_length=3, max_length=4000)
    urgency: ComplaintUrgency = ComplaintUrgency.MEDIUM
    owner_id: UUID | None = None


class ComplaintUpdateRequest(BaseModel):
    status: ComplaintStatus | None = None
    urgency: ComplaintUrgency | None = None
    owner_id: UUID | None = None
    description: str | None = Field(default=None, min_length=3, max_length=4000)


class ComplaintCommentCreateRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)


class ComplaintCommentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    complaint_id: UUID
    author_id: UUID
    author_email: str | None = None
    text: str
    created_at: datetime


class ComplaintAttachmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    complaint_id: UUID
    author_id: UUID
    file_name: str
    content_type: str
    file_size: int
    created_at: datetime


class ComplaintResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    number: str
    customer_id: UUID
    customer_name: str | None = None
    order_number: str | None
    category: str
    description: str
    urgency: ComplaintUrgency
    status: ComplaintStatus
    owner_id: UUID | None
    owner_email: str | None = None
    first_response_due: datetime
    resolve_due: datetime
    first_responded_at: datetime | None
    resolved_at: datetime | None
    breached: bool
    created_at: datetime
    updated_at: datetime


class ComplaintDetailResponse(ComplaintResponse):
    comments: list[ComplaintCommentResponse] = []
    attachments: list[ComplaintAttachmentResponse] = []


class ComplaintListResponse(BaseModel):
    items: list[ComplaintResponse]
    total: int
    page: int
    page_size: int
    pages: int


class SlaCheckResponse(BaseModel):
    checked_count: int
    newly_breached: int
    notifications_sent: int
