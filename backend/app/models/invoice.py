import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Invoice(TimestampMixin, Base):
    __tablename__ = "invoices"

    __table_args__ = (
        CheckConstraint(
            "subtotal >= 0 AND tax >= 0 AND total >= 0",
            name="ck_invoices_amounts",
        ),
        CheckConstraint(
            "tax_rate >= 0 AND tax_rate <= 1",
            name="ck_invoices_tax_rate",
        ),
        CheckConstraint(
            "reminder_count BETWEEN 0 AND 3",
            name="ck_invoices_reminder_count",
        ),
        Index("ix_invoices_paid_at", "paid_at"),
        Index("ix_invoices_created_at", "created_at"),
        Index(
            "ix_invoices_unpaid_reminder",
            "created_at",
            "last_reminded_at",
            "reminder_count",
            postgresql_where=text("paid_at IS NULL"),
        ),
    )

    number: Mapped[str] = mapped_column(
        String(30),
        unique=True,
        nullable=False,
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )

    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    tax_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 4),
        nullable=False,
    )

    tax: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    total: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    method: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    reference: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    reminder_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    last_reminded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )