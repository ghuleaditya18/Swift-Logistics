"""add_driver_idle_order_failed_and_indexes

Revision ID: 80a656973144
Revises: b7e4d2a1c803
Create Date: 2026-12-26 14:25:27.181002

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '80a656973144'
down_revision: Union[str, Sequence[str], None] = 'b7e4d2a1c803'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    bind = op.get_bind()
    duplicate_drivers = bind.execute(
        sa.text(
            """
            SELECT driver_id, count(*) AS active_count
            FROM orders
            WHERE driver_id IS NOT NULL
              AND status IN ('assigned', 'in_transit')
            GROUP BY driver_id
            HAVING count(*) > 1
            """
        )
    ).fetchall()
    if duplicate_drivers:
        details = ", ".join(
            f"{row.driver_id} ({row.active_count})" for row in duplicate_drivers
        )
        raise RuntimeError(
            "Cannot create uq_orders_active_driver: duplicate active "
            f"assignments exist for driver(s): {details}"
        )

    op.add_column(
        "drivers",
        sa.Column("idle_since", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "orders",
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
    )

    # Backfill failed_at only from reliable OrderEvent history (never fabricate).
    op.execute(
        sa.text(
            """
            UPDATE orders AS o
            SET failed_at = latest_fail.failed_event_at
            FROM (
                SELECT order_id, MAX(event_at) AS failed_event_at
                FROM order_events
                WHERE new_status = 'failed'
                GROUP BY order_id
            ) AS latest_fail
            WHERE o.id = latest_fail.order_id
              AND o.status = 'failed'
              AND o.failed_at IS NULL
            """
        )
    )

    # Database-level guard: one active (assigned / in_transit) order per driver.
    op.create_index(
        "uq_orders_active_driver",
        "orders",
        ["driver_id"],
        unique=True,
        postgresql_where=sa.text(
            "driver_id IS NOT NULL AND status IN ('assigned', 'in_transit')"
        ),
    )

    # Supporting indexes for DR-2 driver selection & scheduled jobs.
    op.create_index(
        "ix_drivers_status_verified_last_seen",
        "drivers",
        ["status", "is_verified", "last_seen_at"],
        unique=False,
    )
    op.create_index(
        "ix_drivers_status_verified_idle_since",
        "drivers",
        ["status", "is_verified", "idle_since"],
        unique=False,
    )
    op.create_index(
        "ix_orders_pending_created_at",
        "orders",
        ["created_at"],
        unique=False,
        postgresql_where=sa.text("status = 'pending' AND archived_at IS NULL"),
    )
    op.create_index(
        "ix_orders_in_transit_picked_up_at",
        "orders",
        ["picked_up_at"],
        unique=False,
        postgresql_where=sa.text("status = 'in_transit' AND archived_at IS NULL"),
    )
    op.create_index(
        "ix_orders_failed_retry_failed_at",
        "orders",
        ["failed_at", "retry_count"],
        unique=False,
        postgresql_where=sa.text("status = 'failed' AND archived_at IS NULL"),
    )
    op.create_index(
        "ix_invoices_unpaid_reminder",
        "invoices",
        ["created_at", "last_reminded_at", "reminder_count"],
        unique=False,
        postgresql_where=sa.text("paid_at IS NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_invoices_unpaid_reminder", table_name="invoices")
    op.drop_index("ix_orders_failed_retry_failed_at", table_name="orders")
    op.drop_index("ix_orders_in_transit_picked_up_at", table_name="orders")
    op.drop_index("ix_orders_pending_created_at", table_name="orders")
    op.drop_index("ix_drivers_status_verified_idle_since", table_name="drivers")
    op.drop_index("ix_drivers_status_verified_last_seen", table_name="drivers")
    op.drop_index("uq_orders_active_driver", table_name="orders")
    op.drop_column("orders", "failed_at")
    op.drop_column("drivers", "idle_since")
