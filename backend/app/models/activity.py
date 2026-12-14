import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import BaseMixin


class ActivityType(str, enum.Enum):
    CALL = "call"
    EMAIL = "email"
    MEETING = "meeting"
    NOTE = "note"
    SYSTEM = "system"


class Activity(BaseMixin, Base):
    __tablename__ = "activities"

    __table_args__ = (
        CheckConstraint(
            "(customer_id IS NOT NULL AND lead_id IS NULL) OR "
            "(customer_id IS NULL AND lead_id IS NOT NULL)",
            name="ck_activity_exactly_one_target",
        ),
    )

    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("customers.id"), index=True
    )

    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("leads.id"), index=True
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)

    type: Mapped[ActivityType] = mapped_column(
        Enum(
            ActivityType,
            name="activity_type",
            values_callable=lambda x: [e.value for e in x],
        ),
        index=True,
    )

    title: Mapped[str] = mapped_column(String(255))

    details: Mapped[str | None] = mapped_column(Text)

    happened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        index=True,
    )
