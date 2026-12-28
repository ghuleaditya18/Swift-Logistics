from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    ProofType,
    VehicleType,
)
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
    routing_mode: str | None = None
    traffic_model: str | None = None
    travel_time_label: str | None = None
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


class OrderUpdate(BaseModel):
    customer_name: str | None = Field(default=None, min_length=2, max_length=120)
    customer_phone: str | None = Field(default=None, min_length=4, max_length=25)
    customer_email: str | None = Field(default=None, max_length=255)
    pickup_address: str | None = Field(default=None, min_length=3, max_length=500)
    pickup_lat: Decimal | None = None
    pickup_lng: Decimal | None = None
    drop_address: str | None = Field(default=None, min_length=3, max_length=500)
    drop_lat: Decimal | None = None
    drop_lng: Decimal | None = None
    category: OrderCategory | None = None
    description: str | None = Field(default=None, min_length=2, max_length=1000)
    weight_kg: Decimal | None = Field(
        default=None, ge=Decimal("0.1"), le=Decimal("1000")
    )
    instructions: str | None = Field(default=None, max_length=1000)
    expected_version: int = Field(ge=1)

    @field_validator(
        "customer_name",
        "customer_phone",
        "pickup_address",
        "drop_address",
        "description",
        mode="before",
    )
    @classmethod
    def strip_if_provided(cls, value):
        if value is None:
            return None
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
                raise ValueError(
                    f"value is not a valid email address: {exc}"
                ) from exc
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

    @model_validator(mode="after")
    def validate_coordinate_pairs_and_non_null_fields(self):
        for required_if_sent in (
            "customer_name",
            "customer_phone",
            "pickup_address",
            "drop_address",
            "category",
            "description",
            "weight_kg",
        ):
            if (
                required_if_sent in self.model_fields_set
                and getattr(self, required_if_sent) is None
            ):
                raise ValueError(f"{required_if_sent} cannot be null.")

        if (self.pickup_lat is None) != (self.pickup_lng is None):
            raise ValueError(
                "Both pickup_lat and pickup_lng must be provided together."
            )
        if self.pickup_lat is not None and self.pickup_lng is not None:
            self.pickup_lat, self.pickup_lng = validate_coordinates(
                self.pickup_lat,
                self.pickup_lng,
                label="pickup",
            )

        if (self.drop_lat is None) != (self.drop_lng is None):
            raise ValueError(
                "Both drop_lat and drop_lng must be provided together."
            )
        if self.drop_lat is not None and self.drop_lng is not None:
            self.drop_lat, self.drop_lng = validate_coordinates(
                self.drop_lat,
                self.drop_lng,
                label="drop",
            )

        return self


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
    driver_full_name: str | None = None
    driver_email: str | None = None
    driver_vehicle_type: VehicleType | None = None
    driver_vehicle_no: str | None = None
    retry_count: int
    failure_reason: str | None = None
    assigned_at: datetime | None = None
    accepted_at: datetime | None = None
    picked_up_at: datetime | None = None
    delivered_at: datetime | None = None
    failed_at: datetime | None = None
    version: int
    archived_at: datetime | None = None
    archived_by_id: UUID | None = None
    archived_by_full_name: str | None = None
    archived_by_email: str | None = None
    archive_reason: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrderArchiveRequest(BaseModel):
    archive_reason: str | None = Field(default=None, max_length=1000)

    @field_validator("archive_reason", mode="before")
    @classmethod
    def strip_reason(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


class OrderBulkArchiveRequest(BaseModel):
    order_ids: list[UUID] = Field(min_length=1, max_length=100)
    archive_reason: str | None = Field(default=None, max_length=1000)

    @field_validator("archive_reason", mode="before")
    @classmethod
    def strip_reason(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator("order_ids")
    @classmethod
    def reject_duplicate_ids(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("Duplicate order IDs are not allowed.")
        return value


class OrderBulkArchiveResponse(BaseModel):
    archived_count: int
    archived_order_ids: list[UUID]
    archived_at: datetime


class OrderListResponse(BaseModel):
    items: list[OrderResponse]
    total: int
    page: int
    page_size: int
    pages: int


class DriverOptionItem(BaseModel):
    id: UUID
    user_id: UUID
    full_name: str | None = None
    email: str
    is_active: bool = True
    licence_no: str
    vehicle_type: VehicleType
    vehicle_no: str
    status: DriverStatus
    is_verified: bool
    has_active_order: bool = False


class DriverOptionsResponse(BaseModel):
    items: list[DriverOptionItem]


class OrderStatusUpdateRequest(BaseModel):
    status: OrderStatus
    reason: str | None = Field(default=None, max_length=1000)
    driver_id: UUID | None = None
    receiver_name: str | None = Field(default=None, max_length=120)
    proof_type: ProofType | None = None
    lat: Decimal | None = None
    lng: Decimal | None = None
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("reason", "receiver_name", mode="before")
    @classmethod
    def strip_optional_text(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


class OrderAssignRequest(BaseModel):
    mode: Literal["manual", "automatic"] = "manual"
    driver_id: UUID | None = None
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

    @model_validator(mode="after")
    def validate_mode_and_driver(self):
        if self.mode == "manual" and self.driver_id is None:
            raise ValueError(
                "driver_id is required when assignment mode is 'manual'."
            )
        if self.mode == "automatic" and self.driver_id is not None:
            raise ValueError(
                "driver_id must not be provided when assignment mode is 'automatic'."
            )
        return self


class OrderStatusTransitionResponse(OrderResponse):
    invoice_number: str | None = None
    proof_id: UUID | None = None
    event_id: UUID | None = None
    assignment_mode: Literal["manual", "automatic"] | None = None
    selection_strategy: str | None = None


class OrderEventItem(BaseModel):
    id: UUID
    order_id: UUID
    old_status: OrderStatus | None = None
    new_status: OrderStatus
    user_id: UUID | None = None
    actor_full_name: str | None = None
    actor_email: str | None = None
    actor_role: str | None = None
    reason: str | None = None
    event_at: datetime
    created_at: datetime


class OrderEventsResponse(BaseModel):
    order_id: UUID
    order_number: str
    current_status: OrderStatus
    items: list[OrderEventItem]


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


class OrderDriverDetail(BaseModel):
    id: UUID
    user_id: UUID
    full_name: str | None = None
    email: str
    vehicle_type: VehicleType
    vehicle_no: str
    licence_no: str
    status: DriverStatus
    is_verified: bool


class OrderPricingBreakdown(BaseModel):
    currency_code: str
    distance_km: Decimal
    base_amount: Decimal
    distance_amount: Decimal
    weight_kg: Decimal
    weight_amount: Decimal
    subtotal: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    final_total: Decimal
    is_estimate: bool
    pricing_source: str


class OrderProofDetail(BaseModel):
    id: UUID
    receiver_name: str
    proof_type: ProofType
    lat: Decimal | None = None
    lng: Decimal | None = None
    delivered_at: datetime
    created_at: datetime
    has_file: bool
    file_extension: str | None = None


class OrderInvoiceDetail(BaseModel):
    id: UUID
    number: str
    subtotal: Decimal
    tax_rate: Decimal
    tax: Decimal
    total: Decimal
    paid_at: datetime | None = None
    method: str | None = None
    reference: str | None = None
    created_at: datetime


class OrderDetailResponse(OrderResponse):
    driver: OrderDriverDetail | None = None
    pricing: OrderPricingBreakdown
    proof: OrderProofDetail | None = None
    invoice: OrderInvoiceDetail | None = None
    events: list[OrderEventItem] = Field(default_factory=list)


class CsvImportRowPreview(BaseModel):
    row_number: int
    status: Literal["valid", "invalid", "duplicate"]
    customer_name: str | None = None
    customer_phone: str | None = None
    customer_email: str | None = None
    pickup_address: str | None = None
    drop_address: str | None = None
    category: str | None = None
    weight_kg: Decimal | None = None
    distance_km: Decimal | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    final_total: Decimal | None = None
    currency_code: str | None = None
    errors: list[str] = Field(default_factory=list)
    duplicate_of: str | None = None


class CsvImportPreviewResponse(BaseModel):
    filename: str
    checksum: str
    total_rows: int
    valid_count: int
    invalid_count: int
    duplicate_count: int
    estimated_subtotal: Decimal
    estimated_tax: Decimal
    estimated_final_total: Decimal
    currency_code: str
    rows: list[CsvImportRowPreview]


class CsvImportRowResult(BaseModel):
    row_number: int
    status: Literal["imported", "invalid", "duplicate", "failed"]
    order_id: UUID | None = None
    order_number: str | None = None
    tracking_code: str | None = None
    customer_name: str | None = None
    customer_phone: str | None = None
    subtotal: Decimal | None = None
    final_total: Decimal | None = None
    errors: list[str] = Field(default_factory=list)
    duplicate_of: str | None = None


class CsvImportConfirmResponse(BaseModel):
    filename: str
    checksum: str
    total_rows: int
    valid_count: int
    invalid_count: int
    duplicate_count: int
    imported_count: int
    failed_count: int
    skipped_duplicate_count: int
    currency_code: str
    imported_orders: list[OrderResponse]
    row_results: list[CsvImportRowResult]
