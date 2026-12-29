"""add_location_point_indexes_and_checks

Revision ID: f1a2b3c4d5e6
Revises: d8f3a1c9b204
Create Date: 2026-12-29 16:35:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "d8f3a1c9b204"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add composite indexes and validation checks on location_points."""
    op.create_index(
        "ix_location_points_driver_recorded",
        "location_points",
        ["driver_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        "ix_location_points_order_recorded",
        "location_points",
        ["order_id", "recorded_at"],
        unique=False,
    )
    op.create_check_constraint(
        "ck_location_points_latitude",
        "location_points",
        "lat BETWEEN -90 AND 90",
    )
    op.create_check_constraint(
        "ck_location_points_longitude",
        "location_points",
        "lng BETWEEN -180 AND 180",
    )
    op.create_check_constraint(
        "ck_location_points_not_zero",
        "location_points",
        "NOT (lat = 0 AND lng = 0)",
    )
    op.create_check_constraint(
        "ck_location_points_accuracy",
        "location_points",
        "accuracy IS NULL OR accuracy >= 0",
    )


def downgrade() -> None:
    """Remove composite indexes and validation checks from location_points."""
    op.drop_constraint(
        "ck_location_points_accuracy",
        "location_points",
        type_="check",
    )
    op.drop_constraint(
        "ck_location_points_not_zero",
        "location_points",
        type_="check",
    )
    op.drop_constraint(
        "ck_location_points_longitude",
        "location_points",
        type_="check",
    )
    op.drop_constraint(
        "ck_location_points_latitude",
        "location_points",
        type_="check",
    )
    op.drop_index(
        "ix_location_points_order_recorded",
        table_name="location_points",
    )
    op.drop_index(
        "ix_location_points_driver_recorded",
        table_name="location_points",
    )
