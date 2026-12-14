import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import BaseMixin


class ComplaintUrgency(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ComplaintStatus(str, enum.Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"


class Complaint(BaseMixin, Base):
    __tablename__ = "complaints"

    number: Mapped[str] = mapped_column(String(30), unique=True)

    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id"), index=True
    )

    order_number: Mapped[str | None] = mapped_column(String(100), index=True)

    category: Mapped[str] = mapped_column(String(100), index=True)

    description: Mapped[str] = mapped_column(Text)

    urgency: Mapped[ComplaintUrgency] = mapped_column(
        Enum(
            ComplaintUrgency,
            name="complaint_urgency",
            values_callable=lambda x: [e.value for e in x],
        ),
        default=ComplaintUrgency.MEDIUM,
        index=True,
    )

    status: Mapped[ComplaintStatus] = mapped_column(
        Enum(
            ComplaintStatus,
            name="complaint_status",
            values_callable=lambda x: [e.value for e in x],
        ),
        default=ComplaintStatus.OPEN,
        index=True,
    )

    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    first_response_due: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True
    )

    resolve_due: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

    first_responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    breached: Mapped[bool] = mapped_column(Boolean, default=False, index=True)


class ComplaintComment(BaseMixin, Base):
    __tablename__ = "complaint_comments"

    complaint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("complaints.id"), index=True
    )

    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))

    text: Mapped[str] = mapped_column(Text)


class Attachment(BaseMixin, Base):
    __tablename__ = "attachments"

    complaint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("complaints.id"), index=True
    )

    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))

    file_name: Mapped[str] = mapped_column(String(255))
    file_path: Mapped[str] = mapped_column(String(500))
    content_type: Mapped[str] = mapped_column(String(100))
    file_size: Mapped[int] = mapped_column(Integer)
