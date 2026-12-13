from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Numeric,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Settings(TimestampMixin, Base):
    __tablename__ = "settings"

    __table_args__ = (
        CheckConstraint(
            "singleton_key = 1",
            name="ck_settings_singleton_key",
        ),
        CheckConstraint(
            "tax_rate >= 0 AND tax_rate <= 1",
            name="ck_settings_tax_rate",
        ),
    )

    # Ensures that only one settings record can exist.
    singleton_key: Mapped[int] = mapped_column(
        SmallInteger,
        unique=True,
        nullable=False,
        default=1,
        server_default=text("1"),
    )

    # Company information
    company_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )

    company_email: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    company_phone: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    company_address: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # Regional configuration
    currency_code: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="INR",
        server_default=text("'INR'"),
    )

    time_zone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Asia/Kolkata",
        server_default=text("'Asia/Kolkata'"),
    )

    country_code: Mapped[str] = mapped_column(
        String(5),
        nullable=False,
        default="+91",
        server_default=text("'+91'"),
    )

    # Pricing configuration
    base_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("5.00"),
        server_default=text("5.00"),
    )

    rate_per_km: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("1.50"),
        server_default=text("1.50"),
    )

    free_weight_kg: Mapped[Decimal] = mapped_column(
        Numeric(8, 2),
        nullable=False,
        default=Decimal("5.00"),
        server_default=text("5.00"),
    )

    rate_per_kg: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.50"),
        server_default=text("0.50"),
    )

    tax_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 4),
        nullable=False,
        default=Decimal("0.18"),
        server_default=text("0.18"),
    )

    # Application switches
    auto_dispatch_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    notifications_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    tracking_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )