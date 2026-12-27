import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import BaseMixin


class CustomerSource(str, enum.Enum):
    WEBSITE = "website"
    REFERRAL = "referral"
    CALL = "call"
    WALK_IN = "walk_in"
    IMPORT = "import"
    OTHER = "other"


class CustomerStatus(str, enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    BLOCKED = "blocked"


class CustomerPriority(str, enum.Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    VIP = "vip"


class Customer(BaseMixin, Base):
    __tablename__ = "customers"

    __table_args__ = (
        CheckConstraint(
            "char_length(name) BETWEEN 2 AND 120",
            name="ck_customer_name_length",
        ),
        CheckConstraint(
            "phone = 'erased' OR phone ~ '^[+][1-9][0-9]{1,14}$'",
            name="ck_customer_phone_format",
        ),
        CheckConstraint(
            "version >= 1",
            name="ck_customer_version_positive",
        ),
        CheckConstraint(
            "merged_into_id IS NULL OR merged_into_id <> id",
            name="ck_customer_not_self_merged",
        ),
        Index(
            "uq_active_customer_phone",
            "phone",
            unique=True,
            postgresql_where=text("status = 'active' AND merged_into_id IS NULL"),
        ),
        Index(
            "ix_customers_email_lower",
            text("lower(email)"),
            postgresql_where=text("email IS NOT NULL"),
        ),
        Index("ix_customers_created_at", "created_at"),
    )

    name: Mapped[str] = mapped_column(String(120), index=True)
    phone: Mapped[str] = mapped_column(String(16), index=True)
    email: Mapped[str | None] = mapped_column(String(255), index=True)
    company: Mapped[str | None] = mapped_column(String(255), index=True)

    source: Mapped[CustomerSource] = mapped_column(
        Enum(
            CustomerSource,
            name="customer_source",
            values_callable=lambda x: [e.value for e in x],
        ),
        index=True,
    )

    status: Mapped[CustomerStatus] = mapped_column(
        Enum(
            CustomerStatus,
            name="customer_status",
            values_callable=lambda x: [e.value for e in x],
        ),
        default=CustomerStatus.ACTIVE,
        index=True,
    )

    priority: Mapped[CustomerPriority] = mapped_column(
        Enum(
            CustomerPriority,
            name="customer_priority",
            values_callable=lambda x: [e.value for e in x],
        ),
        default=CustomerPriority.NORMAL,
        index=True,
    )

    priority_override: Mapped[bool] = mapped_column(Boolean, default=False)

    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id"))

    last_contact_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )

    opted_out: Mapped[bool] = mapped_column(Boolean, default=False)

    version: Mapped[int] = mapped_column(Integer, default=1)

    __mapper_args__ = {"version_id_col": version}
