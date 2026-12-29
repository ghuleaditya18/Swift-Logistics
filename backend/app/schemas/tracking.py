from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import math
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import DriverStatus, OrderStatus, VehicleType
from app.providers.distance_provider import validate_coordinates


class DriverLocationSubmitRequest(BaseModel):
    lat: Decimal | None = None
    lng: Decimal | None = None
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    accuracy: Decimal | None = Field(
        default=None, ge=Decimal("0"), le=Decimal("100000")
    )
    order_id: UUID | None = None
    recorded_at: datetime | None = None

    @field_validator("lat", "lng", "latitude", "longitude", "accuracy", mode="before")
    @classmethod
    def reject_non_finite_or_bool(cls, value):
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError("Coordinate values must be numeric.")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("Value must be a finite number.")
        return value

    @model_validator(mode="after")
    def resolve_and_validate_coordinates(self):
        if (
            self.lat is not None
            and self.latitude is not None
            and self.lat != self.latitude
        ):
            raise ValueError("Conflicting 'lat' and 'latitude' values provided.")
        if (
            self.lng is not None
            and self.longitude is not None
            and self.lng != self.longitude
        ):
            raise ValueError("Conflicting 'lng' and 'longitude' values provided.")

        resolved_lat = self.lat if self.lat is not None else self.latitude
        resolved_lng = self.lng if self.lng is not None else self.longitude

        validated_lat, validated_lng = validate_coordinates(
            resolved_lat,
            resolved_lng,
            label="driver location",
        )
        self.lat = validated_lat
        self.lng = validated_lng
        return self


class DriverLocationSubmitResponse(BaseModel):
    id: UUID | None = None
    driver_id: UUID
    order_id: UUID
    order_number: str
    order_status: OrderStatus
    lat: float
    lng: float
    accuracy: float | None = None
    recorded_at: datetime
    deduplicated: bool = False


class LocationPointItem(BaseModel):
    id: UUID
    driver_id: UUID
    order_id: UUID
    lat: float
    lng: float
    accuracy: float | None = None
    recorded_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrderLocationHistoryResponse(BaseModel):
    order_id: UUID
    order_number: str
    items: list[LocationPointItem]
    total: int


class LiveMapOrderSummary(BaseModel):
    id: UUID
    number: str
    tracking_code: str
    status: OrderStatus
    pickup_address: str
    pickup_lat: float
    pickup_lng: float
    drop_address: str
    drop_lat: float
    drop_lng: float
    assigned_at: datetime | None = None
    picked_up_at: datetime | None = None


class LiveMapDriverItem(BaseModel):
    driver_id: UUID
    driver_name: str
    vehicle_type: VehicleType
    vehicle_no: str
    status: DriverStatus
    is_verified: bool
    lat: float | None = None
    lng: float | None = None
    accuracy: float | None = None
    last_seen_at: datetime | None = None
    freshness: Literal["fresh", "delayed", "stale", "no_location"]
    age_seconds: int | None = None
    active_order: LiveMapOrderSummary | None = None


class LiveMapSummary(BaseModel):
    total_drivers: int = 0
    with_location: int = 0
    active_jobs: int = 0
    in_transit: int = 0
    stale_locations: int = 0
    no_location: int = 0


class LiveMapSnapshotResponse(BaseModel):
    generated_at: datetime
    stale_threshold_seconds: int
    summary: LiveMapSummary
    items: list[LiveMapDriverItem]


class PublicLocationPoint(BaseModel):
    lat: float
    lng: float
    accuracy: float | None = None
    recorded_at: datetime


class PublicWaypoint(BaseModel):
    label: str
    lat: float
    lng: float


class PublicEtaInfo(BaseModel):
    distance_km: float
    estimated_minutes: int
    estimated_arrival_at: datetime
    method: str
    is_approximate: bool
    label: str


class PublicTimelineEvent(BaseModel):
    status: OrderStatus
    event_at: datetime


class PublicOrderTrackingResponse(BaseModel):
    tracking_code: str
    order_number: str
    status: OrderStatus
    driver_first_name: str | None = None
    driver_location: PublicLocationPoint | None = None
    pickup: PublicWaypoint
    drop: PublicWaypoint
    eta: PublicEtaInfo | None = None
    timeline: list[PublicTimelineEvent] = Field(default_factory=list)
    last_updated_at: datetime
    expires_at: datetime | None = None
    is_expired: bool = False
