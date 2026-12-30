from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.enums import DriverStatus, VehicleType
from app.schemas.users import normalize_full_name


class DriverResponse(BaseModel):
    id: UUID
    user_id: UUID
    full_name: str | None = None
    email: EmailStr
    is_active: bool
    vehicle_type: VehicleType
    vehicle_no: str
    licence_no: str
    status: DriverStatus
    is_verified: bool
    idle_since: datetime | None = None
    has_active_order: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DriverUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    email: EmailStr | None = None
    is_active: bool | None = None
    licence_no: str | None = Field(default=None, min_length=3, max_length=50)
    vehicle_type: VehicleType | None = None
    vehicle_no: str | None = Field(default=None, min_length=3, max_length=30)
    status: DriverStatus | None = None
    is_verified: bool | None = None

    @field_validator("full_name", mode="before")
    @classmethod
    def validate_full_name(cls, value):
        return normalize_full_name(value, allow_none=False)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("licence_no", "vehicle_no", mode="before")
    @classmethod
    def strip_text(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value


class DriverSummary(BaseModel):
    total_drivers: int = 0
    available: int = 0
    busy: int = 0
    offline: int = 0
    verified: int = 0
    unverified: int = 0


class DriverListResponse(BaseModel):
    items: list[DriverResponse]
    total: int
    page: int
    page_size: int
    pages: int
    summary: DriverSummary


class DriverPerformanceMetrics(BaseModel):
    delivered_orders: int = 0
    failed_orders: int = 0
    success_rate: float | None = None
    average_rating: float | None = None
    average_delivery_time_minutes: float | None = None


class DriverPerformanceResponse(BaseModel):
    driver_id: UUID
    performance: DriverPerformanceMetrics
