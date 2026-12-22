"""add order archival columns

Revision ID: a3b8c1d4e9f2
Revises: 9c4f8a2b1d70
Create Date: 2026-12-22 14:25:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a3b8c1d4e9f2"
down_revision: Union[str, Sequence[str], None] = "9c4f8a2b1d70"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "orders",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "orders",
        sa.Column("archived_by_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "orders",
        sa.Column("archive_reason", sa.Text(), nullable=True),
    )
    op.create_foreign_key(
        "fk_orders_archived_by_id_users",
        "orders",
        "users",
        ["archived_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_orders_archived_at",
        "orders",
        ["archived_at"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_orders_archived_at", table_name="orders")
    op.drop_constraint(
        "fk_orders_archived_by_id_users",
        "orders",
        type_="foreignkey",
    )
    op.drop_column("orders", "archive_reason")
    op.drop_column("orders", "archived_by_id")
    op.drop_column("orders", "archived_at")
