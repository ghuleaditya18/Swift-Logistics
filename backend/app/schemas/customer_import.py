from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ALLOWED_CUSTOMER_IMPORT_FIELDS = (
    "name",
    "phone",
    "email",
    "company",
    "source",
    "status",
    "priority",
    "opted_out",
)


class ImportRowError(BaseModel):
    row_number: int
    error: str
    data: dict[str, str] = Field(default_factory=dict)


class ImportPreviewResponse(BaseModel):
    import_id: UUID
    file_name: str
    file_hash: str
    headers: list[str]
    suggested_mapping: dict[str, str]
    available_fields: list[str]
    total_rows: int
    valid_rows: int
    invalid_rows: int
    preview_rows: list[dict[str, Any]]
    row_errors: list[ImportRowError]
    errors_truncated: bool = False
    duplicate_file_warning: bool = False
    previous_import_id: UUID | None = None


class ImportStartRequest(BaseModel):
    column_mapping: dict[str, str]


class ImportJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    file_name: str
    file_hash: str
    status: str
    total_rows: int
    processed_rows: int
    success_rows: int
    failed_rows: int
    column_mapping: dict[str, Any]
    error_file_available: bool
    created_by: UUID
    created_at: datetime
    updated_at: datetime


class ImportJobListResponse(BaseModel):
    items: list[ImportJobResponse]
    total: int
    page: int
    page_size: int
    pages: int
