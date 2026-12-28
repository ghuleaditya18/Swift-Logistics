from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    VehicleType,
)
from app.schemas.orders import OrderEventItem


class DriverProfileSummary(BaseModel):
    id: UUID
    user_id: UUID
    full_name: str | None = None
    email: str
    vehicle_type: VehicleType
    vehicle_no: str
    licence_no: str
    status: DriverStatus
    is_verified: bool


class DriverJobItem(BaseModel):
    id: UUID
    number: str
    tracking_code: str
    status: OrderStatus
    customer_name: str
    customer_phone: str
    customer_email: str | None = None
    pickup_address: str
    pickup_lat: Decimal
    pickup_lng: Decimal
    drop_address: str
    drop_lat: Decimal
    drop_lng: Decimal
    category: OrderCategory
    description: str
    weight_kg: Decimal
    instructions: str | None = None
    distance_km: Decimal
    assigned_at: datetime | None = None
    accepted_at: datetime | None = None
    picked_up_at: datetime | None = None
    version: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DriverJobsResponse(BaseModel):
    driver: DriverProfileSummary | None = None
    items: list[DriverJobItem]
    total: int


class DriverJobDetailResponse(DriverJobItem):
    driver: DriverProfileSummary | None = None
    events: list[OrderEventItem] = Field(default_factory=list)


class DriverJobActionRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_optional_reason(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


class DriverJobReasonRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_required_reason(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value
