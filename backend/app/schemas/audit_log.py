from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditLogUserOption(BaseModel):
    id: UUID
    full_name: str | None = None
    email: str


class AuditLogSummary(BaseModel):
    total_activities: int = 0
    user_actions: int = 0
    system_events: int = 0
    security_events: int = 0


class AuditLogItem(BaseModel):
    id: UUID
    user_id: UUID | None
    user_email: str | None = None
    actor_full_name: str | None = None
    actor_email: str | None = None
    actor_role: str | None = None
    module: str | None = None
    action: str
    action_label: str | None = None
    entity_type: str
    entity_id: UUID
    related_record: str | None = None
    description: str | None = None
    human_description: str | None = None
    old_values: dict[str, Any] | None = None
    new_values: dict[str, Any]
    resolved_references: dict[str, str] | None = None
    ip_address: str | None = None
    request_id: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AuditLogListResponse(BaseModel):
    items: list[AuditLogItem]
    total: int
    page: int
    page_size: int
    pages: int
    summary: AuditLogSummary
    users: list[AuditLogUserOption] = []
