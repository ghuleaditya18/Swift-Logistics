"""add audit log metadata columns

Revision ID: 9c4f8a2b1d70
Revises: e12608877d10
Create Date: 2026-12-17 14:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "9c4f8a2b1d70"
down_revision: Union[str, Sequence[str], None] = "e12608877d10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "audit_log",
        sa.Column("actor_email", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "audit_log",
        sa.Column("actor_role", sa.String(length=30), nullable=True),
    )
    op.add_column(
        "audit_log",
        sa.Column("module", sa.String(length=50), nullable=True),
    )
    op.add_column(
        "audit_log",
        sa.Column("description", sa.Text(), nullable=True),
    )
    op.add_column(
        "audit_log",
        sa.Column("ip_address", sa.String(length=45), nullable=True),
    )
    op.add_column(
        "audit_log",
        sa.Column("request_id", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_audit_log_module", "audit_log", ["module"], unique=False)
    op.create_index("ix_audit_log_action", "audit_log", ["action"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_audit_log_action", table_name="audit_log")
    op.drop_index("ix_audit_log_module", table_name="audit_log")
    op.drop_column("audit_log", "request_id")
    op.drop_column("audit_log", "ip_address")
    op.drop_column("audit_log", "description")
    op.drop_column("audit_log", "module")
    op.drop_column("audit_log", "actor_role")
    op.drop_column("audit_log", "actor_email")
