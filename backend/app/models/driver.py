from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SQLEnum,
    ForeignKey,
    Index,
    Numeric,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import DriverStatus, VehicleType
from app.models.user import User


class Driver(TimestampMixin, Base):
    __tablename__ = "drivers"

    __table_args__ = (
        CheckConstraint(
            "last_lat IS NULL OR last_lat BETWEEN -90 AND 90",
            name="ck_drivers_latitude",
        ),
        CheckConstraint(
            "last_lng IS NULL OR last_lng BETWEEN -180 AND 180",
            name="ck_drivers_longitude",
        ),
        CheckConstraint(
            """
            (last_lat IS NULL AND last_lng IS NULL)
            OR
            (last_lat IS NOT NULL AND last_lng IS NOT NULL)
            """,
            name="ck_drivers_location_pair",
        ),
        Index(
            "ix_drivers_status_verified_last_seen",
            "status",
            "is_verified",
            "last_seen_at",
        ),
        Index(
            "ix_drivers_status_verified_idle_since",
            "status",
            "is_verified",
            "idle_since",
        ),
    )

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )

    licence_no: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False,
    )

    vehicle_type: Mapped[VehicleType] = mapped_column(
        SQLEnum(
            VehicleType,
            name="vehicle_type",
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )

    vehicle_no: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    status: Mapped[DriverStatus] = mapped_column(
        SQLEnum(
            DriverStatus,
            name="driver_status",
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=DriverStatus.OFFLINE,
        server_default=text("'offline'"),
    )

    is_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    last_lat: Mapped[float | None] = mapped_column(
        Numeric(10, 7),
        nullable=True,
    )

    last_lng: Mapped[float | None] = mapped_column(
        Numeric(10, 7),
        nullable=True,
    )

    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    idle_since: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    user: Mapped["User"] = relationship(
        "User",
        back_populates="driver",
    )