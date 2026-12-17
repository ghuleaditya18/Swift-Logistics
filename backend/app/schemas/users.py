from uuid import UUID

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.models.enums import UserRole, VehicleType
from datetime import datetime


class DriverDetails(BaseModel):
    licence_no: str = Field(min_length=3, max_length=50)
    vehicle_type: VehicleType
    vehicle_no: str = Field(min_length=3, max_length=30)


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=72)
    role: UserRole
    is_active: bool = True
    driver_details: DriverDetails | None = None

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
    email: EmailStr | None = None
    role: UserRole | None = None
    is_active: bool | None = None
    driver_details: DriverDetails | None = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value


class UserListItem(BaseModel):
    id: UUID
    email: EmailStr
    role: UserRole
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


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