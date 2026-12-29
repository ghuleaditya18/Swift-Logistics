import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class LocationPoint(TimestampMixin, Base):
    __tablename__ = "location_points"

    __table_args__ = (
        CheckConstraint(
            "lat BETWEEN -90 AND 90",
            name="ck_location_points_latitude",
        ),
        CheckConstraint(
            "lng BETWEEN -180 AND 180",
            name="ck_location_points_longitude",
        ),
        CheckConstraint(
            "NOT (lat = 0 AND lng = 0)",
            name="ck_location_points_not_zero",
        ),
        CheckConstraint(
            "accuracy IS NULL OR accuracy >= 0",
            name="ck_location_points_accuracy",
        ),
        Index("ix_location_points_driver_id", "driver_id"),
        Index("ix_location_points_order_id", "order_id"),
        Index("ix_location_points_recorded_at", "recorded_at"),
        Index("ix_location_points_driver_recorded", "driver_id", "recorded_at"),
        Index("ix_location_points_order_recorded", "order_id", "recorded_at"),
    )

    driver_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("drivers.id", ondelete="CASCADE"),
        nullable=False,
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
    )

    lat: Mapped[Decimal] = mapped_column(
        Numeric(10, 7),
        nullable=False,
    )

    lng: Mapped[Decimal] = mapped_column(
        Numeric(10, 7),
        nullable=False,
    )

    accuracy: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2),
        nullable=True,
    )

    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )