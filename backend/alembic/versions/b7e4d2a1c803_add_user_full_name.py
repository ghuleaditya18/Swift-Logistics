"""add user full_name

Revision ID: b7e4d2a1c803
Revises: a3b8c1d4e9f2
Create Date: 2026-12-22 15:25:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "b7e4d2a1c803"
down_revision: Union[str, Sequence[str], None] = "a3b8c1d4e9f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "users",
        sa.Column("full_name", sa.String(length=120), nullable=True),
    )
    op.create_check_constraint(
        "ck_users_full_name_non_empty",
        "users",
        "full_name IS NULL OR length(btrim(full_name)) > 0",
    )
    op.create_index(
        "ix_users_full_name",
        "users",
        ["full_name"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_users_full_name", table_name="users")
    op.drop_constraint(
        "ck_users_full_name_non_empty",
        "users",
        type_="check",
    )
    op.drop_column("users", "full_name")
