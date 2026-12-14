import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import BaseMixin


class FollowUp(BaseMixin, Base):
    __tablename__ = "follow_ups"

    __table_args__ = (
        CheckConstraint(
            "(customer_id IS NOT NULL AND lead_id IS NULL) OR "
            "(customer_id IS NULL AND lead_id IS NOT NULL)",
            name="ck_follow_up_exactly_one_target",
        ),
    )

    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("customers.id"), index=True
    )

    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("leads.id"), index=True
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)

    type: Mapped[str] = mapped_column(String(50))

    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

    done_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )

    outcome: Mapped[str | None] = mapped_column(Text)
