from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditLogItem(BaseModel):
    id: UUID
    user_id: UUID | None
    user_email: str | None = None
    action: str
    entity_type: str
    entity_id: UUID
    old_values: dict[str, Any] | None = None
    new_values: dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AuditLogListResponse(BaseModel):
    items: list[AuditLogItem]
    total: int
    page: int
    page_size: int
    pages: int
