"""add_order_accepted_at

Revision ID: d8f3a1c9b204
Revises: c4d9e2f1a708
Create Date: 2026-12-28 12:50:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "d8f3a1c9b204"
down_revision: Union[str, Sequence[str], None] = "c4d9e2f1a708"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add accepted_at acknowledgement timestamp on orders."""
    op.add_column(
        "orders",
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Remove accepted_at acknowledgement timestamp from orders."""
    op.drop_column("orders", "accepted_at")
