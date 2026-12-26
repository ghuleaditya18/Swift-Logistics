"""add_notification_outbox_columns

Revision ID: c4d9e2f1a708
Revises: 80a656973144
Create Date: 2026-12-26 17:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c4d9e2f1a708"
down_revision: Union[str, Sequence[str], None] = "80a656973144"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add outbox deduplication key and retry scheduling columns."""
    op.add_column(
        "notifications",
        sa.Column("event_key", sa.String(length=160), nullable=True),
    )
    op.add_column(
        "notifications",
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_notifications_event_key",
        "notifications",
        ["event_key"],
        unique=True,
        postgresql_where=sa.text("event_key IS NOT NULL"),
    )
    op.create_index(
        "ix_notifications_pending_retry",
        "notifications",
        ["next_retry_at", "created_at"],
        unique=False,
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    """Remove outbox deduplication key and retry scheduling columns."""
    op.drop_index("ix_notifications_pending_retry", table_name="notifications")
    op.drop_index("uq_notifications_event_key", table_name="notifications")
    op.drop_column("notifications", "next_retry_at")
    op.drop_column("notifications", "event_key")
