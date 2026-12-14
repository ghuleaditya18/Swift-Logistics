import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import BaseMixin


class Segment(BaseMixin, Base):
    __tablename__ = "segments"

    name: Mapped[str] = mapped_column(String(120), unique=True)

    description: Mapped[str | None] = mapped_column(Text)

    filters: Mapped[dict] = mapped_column(JSONB, default=dict)

    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)


class Template(BaseMixin, Base):
    __tablename__ = "templates"

    name: Mapped[str] = mapped_column(String(120), unique=True)

    channel: Mapped[str] = mapped_column(String(20), index=True)

    subject: Mapped[str | None] = mapped_column(String(255))

    body: Mapped[str] = mapped_column(Text)

    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class Campaign(BaseMixin, Base):
    __tablename__ = "campaigns"

    name: Mapped[str] = mapped_column(String(120), index=True)

    segment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("segments.id"), index=True)

    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("templates.id"), index=True
    )

    status: Mapped[str] = mapped_column(String(30), default="draft", index=True)

    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))

    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Message(BaseMixin, Base):
    __tablename__ = "messages"

    __table_args__ = (
        UniqueConstraint(
            "campaign_id",
            "customer_id",
            name="uq_campaign_customer_message",
        ),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("campaigns.id"), index=True
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id"), index=True
    )

    recipient: Mapped[str] = mapped_column(String(255))

    body: Mapped[str] = mapped_column(Text)

    status: Mapped[str] = mapped_column(String(30), default="pending", index=True)

    attempts: Mapped[int] = mapped_column(Integer, default=0)

    error_message: Mapped[str | None] = mapped_column(Text)

    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
