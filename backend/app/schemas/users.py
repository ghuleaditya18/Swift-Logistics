from datetime import datetime
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.models.enums import DriverStatus, UserRole, VehicleType


def normalize_full_name(value: object, *, allow_none: bool) -> str | None:
    if value is None:
        if allow_none:
            return None
        raise ValueError("Full name is required.")
    if not isinstance(value, str):
        raise ValueError("Full name must be text.")
    stripped = value.strip()
    if not stripped:
        raise ValueError("Full name is required.")
    if len(stripped) > 120:
        raise ValueError("Full name cannot exceed 120 characters.")
    return stripped


class DriverDetails(BaseModel):
    licence_no: str = Field(min_length=3, max_length=50)
    vehicle_type: VehicleType
    vehicle_no: str = Field(min_length=3, max_length=30)

    @field_validator("licence_no", "vehicle_no", mode="before")
    @classmethod
    def strip_text(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value


class UserDriverSummary(BaseModel):
    id: UUID
    licence_no: str
    vehicle_type: VehicleType
    vehicle_no: str
    status: DriverStatus
    is_verified: bool

    model_config = ConfigDict(from_attributes=True)


class UserCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=10, max_length=72)
    role: UserRole
    is_active: bool = True
    driver_details: DriverDetails | None = None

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

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value):
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password cannot exceed 72 UTF-8 bytes.")
        return value

    @model_validator(mode="after")
    def validate_driver_details(self):
        if self.role == UserRole.DRIVER and self.driver_details is None:
            raise ValueError(
                "Driver details are required when creating a driver account."
            )

        if self.role != UserRole.DRIVER and self.driver_details is not None:
            raise ValueError(
                "Driver details are only allowed for driver accounts."
            )

        return self


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    email: EmailStr | None = None
    role: UserRole | None = None
    is_active: bool | None = None
    driver_details: DriverDetails | None = None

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


class UserListItem(BaseModel):
    id: UUID
    full_name: str | None = None
    email: EmailStr
    role: UserRole
    is_active: bool
    created_at: datetime
    driver_details: UserDriverSummary | None = None

    model_config = ConfigDict(from_attributes=True)


class UserSummary(BaseModel):
    total_users: int = 0
    admins: int = 0
    dispatchers: int = 0
    drivers: int = 0


class UserListResponse(BaseModel):
    items: list[UserListItem]
    total: int
    page: int
    page_size: int
    summary: UserSummary
