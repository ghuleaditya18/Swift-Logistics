"""allow erased literal in customer phone check constraint

Revision ID: 9c4d2e1f8a3b
Revises: 1742a665b217
Create Date: 2026-12-26 18:37:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9c4d2e1f8a3b"
down_revision: str | Sequence[str] | None = "1742a665b217"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_customer_phone_format",
        "customers",
        type_="check",
    )
    op.create_check_constraint(
        "ck_customer_phone_format",
        "customers",
        "phone = 'erased' OR phone ~ '^[+][1-9][0-9]{1,14}$'",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_customer_phone_format",
        "customers",
        type_="check",
    )
    op.create_check_constraint(
        "ck_customer_phone_format",
        "customers",
        "phone ~ '^[+][1-9][0-9]{1,14}$'",
    )
