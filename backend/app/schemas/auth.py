from uuid import UUID

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    field_validator,
)

from app.models.enums import UserRole


class LoginRequest(BaseModel):

    email: EmailStr

    password: str = Field(
        min_length=1,
        max_length=72,
    )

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
            raise ValueError(
                "Password cannot exceed 72 UTF-8 bytes."
            )
        return value


class TokenResponse(BaseModel):

    access_token: str
    refresh_token: str

    token_type: str = "bearer"

    expires_in: int


class RefreshRequest(BaseModel):

    refresh_token: str = Field(min_length=32)


class LogoutRequest(BaseModel):

    refresh_token: str = Field(min_length=32)


class ChangePasswordRequest(BaseModel):

    current_password: str = Field(min_length=1)

    new_password: str = Field(
        min_length=10,
        max_length=72,
    )

    @field_validator("new_password")
    @classmethod
    def validate_password_bytes(cls, value):
        if len(value.encode("utf-8")) > 72:
            raise ValueError(
                "Password cannot exceed 72 UTF-8 bytes."
            )
        return value


class UpdateEmailRequest(BaseModel):

    new_email: EmailStr
    current_password: str = Field(min_length=1)

    @field_validator("new_email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value


class UserResponse(BaseModel):

    id: UUID
    full_name: str | None = None
    email: EmailStr
    role: UserRole
    is_active: bool

    model_config = {"from_attributes": True}