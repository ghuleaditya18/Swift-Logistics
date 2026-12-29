from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FollowUpView(str, Enum):
    OVERDUE = "overdue"
    TODAY = "today"
    UPCOMING = "upcoming"
    COMPLETED = "completed"
    ALL = "all"


class FollowUpCreateRequest(BaseModel):
    customer_id: UUID | None = None
    lead_id: UUID | None = None
    owner_id: UUID | None = None
    type: str = Field(..., min_length=1, max_length=50)
    due_at: datetime
    outcome: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_single_target(self):
        has_customer = self.customer_id is not None
        has_lead = self.lead_id is not None
        if has_customer == has_lead:
            raise ValueError(
                "Exactly one of customer_id or lead_id must be provided"
            )
        return self


class FollowUpUpdateRequest(BaseModel):
    owner_id: UUID | None = None
    type: str | None = Field(default=None, min_length=1, max_length=50)
    due_at: datetime | None = None
    outcome: str | None = Field(default=None, max_length=2000)


class FollowUpCompleteRequest(BaseModel):
    outcome: str | None = Field(default=None, max_length=2000)


class FollowUpResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_id: UUID | None
    lead_id: UUID | None
    owner_id: UUID
    owner_email: str | None = None
    target_name: str | None = None
    type: str
    due_at: datetime
    done_at: datetime | None
    outcome: str | None
    created_at: datetime
    updated_at: datetime


class FollowUpListResponse(BaseModel):
    items: list[FollowUpResponse]
    total: int
    page: int
    page_size: int
    pages: int
