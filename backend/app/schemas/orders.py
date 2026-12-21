from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.models.enums import OrderCategory, OrderStatus
from app.providers.distance_provider import validate_coordinates


class CoordinatePairMixin(BaseModel):
    pickup_lat: Decimal
    pickup_lng: Decimal
    drop_lat: Decimal
    drop_lng: Decimal

    @model_validator(mode="after")
    def check_coordinates(self):
        self.pickup_lat, self.pickup_lng = validate_coordinates(
            self.pickup_lat,
            self.pickup_lng,
            label="pickup",
        )
        self.drop_lat, self.drop_lng = validate_coordinates(
            self.drop_lat,
            self.drop_lng,
            label="drop",
        )
        return self


class OrderQuoteRequest(CoordinatePairMixin):
    weight_kg: Decimal = Field(ge=Decimal("0.1"), le=Decimal("1000"))


class OrderQuoteResponse(BaseModel):
    distance_km: Decimal
    distance_source: str
    provider_name: str
    fallback_used: bool
    duration_seconds: int | None = None
    route_geometry: list[list[float]] | None = None
    currency_code: str
    base_amount: Decimal
    rate_per_km: Decimal
    distance_amount: Decimal
    free_weight_kg: Decimal
    weight_kg: Decimal
    rate_per_kg: Decimal
    weight_amount: Decimal
    subtotal: Decimal
    tax_rate: Decimal
    tax: Decimal
    final_total: Decimal


class OrderCreate(CoordinatePairMixin):
    customer_name: str = Field(min_length=2, max_length=120)
    customer_phone: str = Field(min_length=4, max_length=25)
    customer_email: str | None = Field(default=None, max_length=255)
    pickup_address: str = Field(min_length=3, max_length=500)
    drop_address: str = Field(min_length=3, max_length=500)
    category: OrderCategory
    description: str = Field(min_length=2, max_length=1000)
    weight_kg: Decimal = Field(ge=Decimal("0.1"), le=Decimal("1000"))
    instructions: str | None = Field(default=None, max_length=1000)

    @field_validator(
        "customer_name",
        "customer_phone",
        "pickup_address",
        "drop_address",
        "description",
        mode="before",
    )
    @classmethod
    def strip_required_text(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("customer_email", mode="before")
    @classmethod
    def normalize_optional_email(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip().lower()
            if not cleaned:
                return None
            try:
                return validate_email(
                    cleaned,
                    check_deliverability=False,
                    test_environment=True,
                ).normalized.lower()
            except EmailNotValidError as exc:
                raise ValueError(f"value is not a valid email address: {exc}") from exc
        raise ValueError("Customer email must be a string.")

    @field_validator("instructions", mode="before")
    @classmethod
    def normalize_optional_instructions(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


class OrderResponse(BaseModel):
    id: UUID
    number: str
    tracking_code: str
    customer_name: str
    customer_phone: str
    customer_email: str | None
    pickup_address: str
    pickup_lat: Decimal
    pickup_lng: Decimal
    drop_address: str
    drop_lat: Decimal
    drop_lng: Decimal
    category: OrderCategory
    description: str
    weight_kg: Decimal
    instructions: str | None
    distance_km: Decimal
    base_amount: Decimal
    distance_amount: Decimal
    weight_amount: Decimal
    total: Decimal
    tax_rate: Decimal | None = None
    tax: Decimal | None = None
    final_total: Decimal | None = None
    status: OrderStatus
    driver_id: UUID | None
    retry_count: int
    version: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrderListResponse(BaseModel):
    items: list[OrderResponse]
    total: int
    page: int
    page_size: int
    pages: int


class CustomerLookupResponse(BaseModel):
    found: bool
    customer_phone: str
    customer_name: str | None = None
    customer_email: str | None = None
    pickup_address: str | None = None
    pickup_lat: Decimal | None = None
    pickup_lng: Decimal | None = None
    drop_address: str | None = None
    drop_lat: Decimal | None = None
    drop_lng: Decimal | None = None


class AddressSuggestionItem(BaseModel):
    address: str
    lat: Decimal
    lng: Decimal
    place_id: str | None = None
    primary_text: str | None = None
    secondary_text: str | None = None


class AddressSearchResponse(BaseModel):
    configured: bool
    provider: str | None = None
    suggestions: list[AddressSuggestionItem]
    message: str | None = None


class ReverseGeocodeResponse(BaseModel):
    found: bool
    address: str | None = None
    lat: Decimal
    lng: Decimal
    place_id: str | None = None
    provider: str | None = None
    message: str | None = None


class LocationConfigResponse(BaseModel):
    country_code: str
    region_codes: list[str]
