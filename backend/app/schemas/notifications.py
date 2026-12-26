from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


NotificationChannel = Literal["email", "sms"]
NotificationStatus = Literal["pending", "sent", "failed"]


class NotificationSummary(BaseModel):
    total_notifications: int = 0
    pending_count: int = 0
    sent_count: int = 0
    failed_count: int = 0


class NotificationItem(BaseModel):
    id: UUID
    order_id: UUID
    order_number: str | None = None
    customer_name: str | None = None
    channel: NotificationChannel
    recipient: str
    subject: str | None = None
    body: str
    event_key: str | None = None
    status: NotificationStatus
    attempts: int
    error: str | None = None
    sent_at: datetime | None = None
    next_retry_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class NotificationListResponse(BaseModel):
    items: list[NotificationItem]
    total: int
    page: int
    page_size: int
    pages: int
    summary: NotificationSummary


class NotificationResendRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=255)
