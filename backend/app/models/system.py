import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import BaseMixin


class ImportJob(BaseMixin, Base):
    __tablename__ = "import_jobs"

    file_name: Mapped[str] = mapped_column(String(255))

    file_hash: Mapped[str] = mapped_column(String(64), index=True)

    status: Mapped[str] = mapped_column(String(30), default="pending", index=True)

    total_rows: Mapped[int] = mapped_column(Integer, default=0)

    processed_rows: Mapped[int] = mapped_column(Integer, default=0)

    success_rows: Mapped[int] = mapped_column(Integer, default=0)

    failed_rows: Mapped[int] = mapped_column(Integer, default=0)

    column_mapping: Mapped[dict] = mapped_column(JSONB, default=dict)

    error_file: Mapped[str | None] = mapped_column(String(500))

    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)


class Notification(BaseMixin, Base):
    __tablename__ = "notifications"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)

    title: Mapped[str] = mapped_column(String(255))

    message: Mapped[str] = mapped_column(Text)

    type: Mapped[str] = mapped_column(String(50), index=True)

    event_key: Mapped[str] = mapped_column(String(255), unique=True)

    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)


class AuditLog(BaseMixin, Base):
    __tablename__ = "audit_log"

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    action: Mapped[str] = mapped_column(String(50), index=True)

    entity_type: Mapped[str] = mapped_column(String(100), index=True)

    entity_id: Mapped[uuid.UUID | None] = mapped_column(index=True)

    old_values: Mapped[dict | None] = mapped_column(JSONB)

    new_values: Mapped[dict | None] = mapped_column(JSONB)


class RefreshToken(BaseMixin, Base):
    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)

    token_hash: Mapped[str] = mapped_column(String(255), unique=True)

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Setting(BaseMixin, Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), unique=True)

    value: Mapped[dict] = mapped_column(JSONB)

    description: Mapped[str | None] = mapped_column(Text)

    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
