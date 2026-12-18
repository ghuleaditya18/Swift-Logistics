"""add customer version constraints and lookup indexes

Revision ID: 1742a665b217
Revises: 581be0a53b98
Create Date: 2026-12-18 18:04:02.778393

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1742a665b217"
down_revision: Union[str, Sequence[str], None] = "581be0a53b98"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_check_constraint(
        "ck_customer_version_positive",
        "customers",
        "version >= 1",
    )
    op.create_check_constraint(
        "ck_customer_not_self_merged",
        "customers",
        "merged_into_id IS NULL OR merged_into_id <> id",
    )
    op.create_index(
        "ix_customers_created_at",
        "customers",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_customers_email_lower",
        "customers",
        [sa.literal_column("lower(email)")],
        unique=False,
        postgresql_where=sa.text("email IS NOT NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "ix_customers_email_lower",
        table_name="customers",
        postgresql_where=sa.text("email IS NOT NULL"),
    )
    op.drop_index("ix_customers_created_at", table_name="customers")
    op.drop_constraint("ck_customer_not_self_merged", "customers", type_="check")
    op.drop_constraint("ck_customer_version_positive", "customers", type_="check")
