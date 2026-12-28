from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum as SQLEnum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin
from app.models.enums import OrderCategory, OrderStatus


class Order(TimestampMixin, Base):
    __tablename__ = "orders"

    __table_args__ = (
        CheckConstraint(
            "length(customer_name) BETWEEN 2 AND 120",
            name="ck_orders_customer_name_length",
        ),
        CheckConstraint(
            "weight_kg BETWEEN 0.1 AND 1000",
            name="ck_orders_weight",
        ),
        CheckConstraint(
            "pickup_lat BETWEEN -90 AND 90 "
            "AND pickup_lng BETWEEN -180 AND 180",
            name="ck_orders_pickup_coordinates",
        ),
        CheckConstraint(
            "drop_lat BETWEEN -90 AND 90 "
            "AND drop_lng BETWEEN -180 AND 180",
            name="ck_orders_drop_coordinates",
        ),
        CheckConstraint(
            "NOT (pickup_lat = 0 AND pickup_lng = 0)",
            name="ck_orders_pickup_not_zero",
        ),
        CheckConstraint(
            "NOT (drop_lat = 0 AND drop_lng = 0)",
            name="ck_orders_drop_not_zero",
        ),
        CheckConstraint(
            "retry_count >= 0",
            name="ck_orders_retry_count",
        ),
        Index("ix_orders_customer_phone", "customer_phone"),
        Index("ix_orders_status", "status"),
        Index("ix_orders_driver_id", "driver_id"),
        Index("ix_orders_created_at", "created_at"),
        Index("ix_orders_category", "category"),
        Index("ix_orders_archived_at", "archived_at"),
        Index(
            "uq_orders_active_driver",
            "driver_id",
            unique=True,
            postgresql_where=text(
                "driver_id IS NOT NULL "
                "AND status IN ('assigned', 'in_transit')"
            ),
        ),
        Index(
            "ix_orders_pending_created_at",
            "created_at",
            postgresql_where=text(
                "status = 'pending' AND archived_at IS NULL"
            ),
        ),
        Index(
            "ix_orders_in_transit_picked_up_at",
            "picked_up_at",
            postgresql_where=text(
                "status = 'in_transit' AND archived_at IS NULL"
            ),
        ),
        Index(
            "ix_orders_failed_retry_failed_at",
            "failed_at",
            "retry_count",
            postgresql_where=text(
                "status = 'failed' AND archived_at IS NULL"
            ),
        ),
    )

    number: Mapped[str] = mapped_column(
        String(30),
        unique=True,
        nullable=False,
    )

    tracking_code: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
    )

    customer_name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    customer_phone: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
    )

    customer_email: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    pickup_address: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    pickup_lat: Mapped[Decimal] = mapped_column(
        Numeric(10, 7),
        nullable=False,
    )

    pickup_lng: Mapped[Decimal] = mapped_column(
        Numeric(10, 7),
        nullable=False,
    )

    drop_address: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    drop_lat: Mapped[Decimal] = mapped_column(
        Numeric(10, 7),
        nullable=False,
    )

    drop_lng: Mapped[Decimal] = mapped_column(
        Numeric(10, 7),
        nullable=False,
    )

    category: Mapped[OrderCategory] = mapped_column(
        SQLEnum(
            OrderCategory,
            name="order_category",
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )

    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    weight_kg: Mapped[Decimal] = mapped_column(
        Numeric(8, 2),
        nullable=False,
    )

    instructions: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    distance_km: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    base_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    distance_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    weight_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    total: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    status: Mapped[OrderStatus] = mapped_column(
        SQLEnum(
            OrderStatus,
            name="order_status",
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=OrderStatus.PENDING,
        server_default=text("'pending'"),
    )

    driver_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("drivers.id", ondelete="SET NULL"),
        nullable=True,
    )

    retry_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )

    failure_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    assigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    picked_up_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    failed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )

    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    archived_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    archive_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )