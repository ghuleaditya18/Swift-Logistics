"""Idempotent one-time backfill for NULL users.full_name in development PostgreSQL.

Updates strictly the `users.full_name` column for rows where `full_name IS NULL`.
Preserves all user IDs, emails, password hashes, roles, statuses, driver links,
orders, invoices, and audit logs.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import sys

from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.demo_names import pick_demo_full_name  # noqa: E402


def load_env() -> None:
    env_file = ROOT_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(
            key.strip(),
            value.strip().strip('"').strip("'"),
        )


def get_database_url() -> str | URL:
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return database_url
    return URL.create(
        drivername="postgresql+asyncpg",
        username=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.getenv("POSTGRES_PORT", "5433")),
        database=os.environ["POSTGRES_DB"],
    )


async def run_backfill() -> None:
    load_env()
    engine = create_async_engine(get_database_url(), echo=False)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

    try:
        async with SessionLocal() as session:
            existing_rows = (
                await session.execute(
                    text(
                        "SELECT id, email, role::text AS role, full_name "
                        "FROM users ORDER BY role::text ASC, email ASC"
                    )
                )
            ).all()

            used_names: set[str] = {
                row.full_name.strip().lower()
                for row in existing_rows
                if row.full_name and row.full_name.strip()
            }

            updates: list[tuple[str, str, str, str]] = []
            for row in existing_rows:
                if row.full_name is not None:
                    continue
                assigned_name = pick_demo_full_name(
                    email=row.email,
                    role=row.role,
                    used_names=used_names,
                )
                updates.append((str(row.id), row.email, row.role, assigned_name))

            for user_id, _email, _role, assigned_name in updates:
                await session.execute(
                    text(
                        "UPDATE users SET full_name = :full_name "
                        "WHERE id = CAST(:user_id AS uuid) "
                        "AND full_name IS NULL"
                    ),
                    {"user_id": user_id, "full_name": assigned_name},
                )

            await session.commit()

            # Verification metrics
            total_users = (
                await session.execute(text("SELECT COUNT(*) FROM users"))
            ).scalar_one()
            populated_users = (
                await session.execute(
                    text(
                        "SELECT COUNT(*) FROM users "
                        "WHERE full_name IS NOT NULL "
                        "AND length(btrim(full_name)) > 0"
                    )
                )
            ).scalar_one()
            null_users = (
                await session.execute(
                    text("SELECT COUNT(*) FROM users WHERE full_name IS NULL")
                )
            ).scalar_one()
            unique_names = (
                await session.execute(
                    text(
                        "SELECT COUNT(DISTINCT lower(full_name)) FROM users "
                        "WHERE full_name IS NOT NULL"
                    )
                )
            ).scalar_one()
            total_drivers = (
                await session.execute(text("SELECT COUNT(*) FROM drivers"))
            ).scalar_one()
            linked_drivers = (
                await session.execute(
                    text(
                        "SELECT COUNT(*) FROM drivers d "
                        "JOIN users u ON d.user_id = u.id "
                        "WHERE u.full_name IS NOT NULL"
                    )
                )
            ).scalar_one()
            total_orders = (
                await session.execute(text("SELECT COUNT(*) FROM orders"))
            ).scalar_one()

            print(f"BACKFILL_UPDATED={len(updates)}")
            for _uid, email, role, name in updates:
                print(f"  [{role}] {email} -> {name}")

            print("VERIFICATION:")
            print(f"  total_users={total_users}")
            print(f"  users_with_full_name={populated_users}")
            print(f"  users_with_null_full_name={null_users}")
            print(f"  unique_populated_names={unique_names}")
            print(f"  drivers_linked_with_name={linked_drivers}/{total_drivers}")
            print(f"  total_orders={total_orders}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run_backfill())
