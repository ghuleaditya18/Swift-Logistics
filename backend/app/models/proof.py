import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum as SQLEnum,
    ForeignKey,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin
from app.models.enums import ProofType


class Proof(TimestampMixin, Base):
    __tablename__ = "proofs"

    __table_args__ = (
        CheckConstraint(
            "(lat IS NULL AND lng IS NULL) OR "
            "(lat IS NOT NULL AND lng IS NOT NULL)",
            name="ck_proofs_location_pair",
        ),
        CheckConstraint(
            "lat IS NULL OR lat BETWEEN -90 AND 90",
            name="ck_proofs_latitude",
        ),
        CheckConstraint(
            "lng IS NULL OR lng BETWEEN -180 AND 180",
            name="ck_proofs_longitude",
        ),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )

    receiver_name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    file_path: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    proof_type: Mapped[ProofType] = mapped_column(
        SQLEnum(
            ProofType,
            name="proof_type",
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )

    lat: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 7),
        nullable=True,
    )

    lng: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 7),
        nullable=True,
    )

    delivered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )