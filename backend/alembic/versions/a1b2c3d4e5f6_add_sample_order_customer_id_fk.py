"""add nullable indexed customer_id fk to sample_orders

Revision ID: a1b2c3d4e5f6
Revises: 9c4d2e1f8a3b
Create Date: 2026-12-27 18:29:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: str | Sequence[str] | None = "9c4d2e1f8a3b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sample_orders",
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index(
        op.f("ix_sample_orders_customer_id"),
        "sample_orders",
        ["customer_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_sample_orders_customer_id_customers",
        "sample_orders",
        "customers",
        ["customer_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_sample_orders_customer_id_customers",
        "sample_orders",
        type_="foreignkey",
    )
    op.drop_index(
        op.f("ix_sample_orders_customer_id"),
        table_name="sample_orders",
    )
    op.drop_column("sample_orders", "customer_id")
