import asyncio
import os
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from secrets import token_urlsafe
import sys

import bcrypt

from sqlalchemy import func, select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)

from app.models import (
    Driver,
    Order,
    Settings,
    User,
)
from app.models.enums import (
    DriverStatus,
    OrderCategory,
    OrderStatus,
    UserRole,
    VehicleType,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.demo_names import pick_demo_full_name  # noqa: E402


ROOT_DIR = Path(__file__).resolve().parents[2]


def load_env():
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


def get_database_url():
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


def hash_password(password: str) -> str:
    if len(password) < 10:
        raise ValueError("Seed passwords must contain at least 10 characters.")

    hashed = bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt(),
    )

    return hashed.decode("utf-8")


async def seed_database():

    load_env()

    engine = create_async_engine(
        get_database_url(),
        echo=False,
    )

    SessionLocal = async_sessionmaker(
        engine,
        expire_on_commit=False,
    )

    admin_password = os.getenv("SEED_ADMIN_PASSWORD")
    dispatcher_password = os.getenv("SEED_DISPATCHER_PASSWORD")
    driver_password = os.getenv("SEED_DRIVER_PASSWORD")

    if not all(
        [admin_password, dispatcher_password, driver_password]
    ):
        raise RuntimeError(
            "Set SEED_ADMIN_PASSWORD, "
            "SEED_DISPATCHER_PASSWORD and "
            "SEED_DRIVER_PASSWORD first."
        )

    try:
        async with SessionLocal() as session:

            existing_orders = await session.scalar(
                select(func.count()).select_from(Order)
            )

            if existing_orders:
                raise RuntimeError(
                    "Orders already exist. Seed stopped to prevent duplicates."
                )

            existing_admin = await session.scalar(
                select(User).where(
                    User.email == "admin@swiftlogistics.com"
                )
            )

            if existing_admin:
                raise RuntimeError(
                    "Seed users already exist. "
                    "Reset the development database before reseeding."
                )

            used_names: set[str] = set()

            # Admin
            admin = User(
                full_name=pick_demo_full_name(
                    email="admin@swiftlogistics.com",
                    role=UserRole.ADMIN.value,
                    used_names=used_names,
                ),
                email="admin@swiftlogistics.com",
                password_hash=hash_password(admin_password),
                role=UserRole.ADMIN,
                is_active=True,
            )

            # Dispatcher
            dispatcher = User(
                full_name=pick_demo_full_name(
                    email="dispatcher@swiftlogistics.com",
                    role=UserRole.DISPATCHER.value,
                    used_names=used_names,
                ),
                email="dispatcher@swiftlogistics.com",
                password_hash=hash_password(dispatcher_password),
                role=UserRole.DISPATCHER,
                is_active=True,
            )

            session.add_all([admin, dispatcher])

            # Create 50 drivers and their user accounts.
            drivers = []

            vehicle_types = list(VehicleType)

            for index in range(1, 51):
                drv_email = f"driver{index:03d}@swiftlogistics.com"
                driver_user = User(
                    full_name=pick_demo_full_name(
                        email=drv_email,
                        role=UserRole.DRIVER.value,
                        used_names=used_names,
                    ),
                    email=drv_email,
                    password_hash=hash_password(driver_password),
                    role=UserRole.DRIVER,
                    is_active=True,
                )

                driver = Driver(
                    user=driver_user,
                    licence_no=f"LIC-SWIFT-{index:04d}",
                    vehicle_type=vehicle_types[
                        (index - 1) % len(vehicle_types)
                    ],
                    vehicle_no=f"MH20AB{index:04d}",
                    status=DriverStatus.AVAILABLE,
                    is_verified=True,
                )

                session.add(driver)
                drivers.append(driver)

            # Create the single settings row.
            settings = Settings(
                company_name="Swift Logistics",
            )

            session.add(settings)

            await session.flush()

            # Generate 10,000 orders.
            orders = []

            base_amount = Decimal("5.00")
            rate_per_km = Decimal("1.50")
            free_weight = Decimal("5.00")
            rate_per_kg = Decimal("0.50")

            categories = list(OrderCategory)

            for index in range(10000):

                weight = (
                    Decimal("0.10")
                    + Decimal(index % 250) / Decimal("10")
                ).quantize(Decimal("0.01"))

                distance = (
                    Decimal("1.00")
                    + Decimal(index % 300) / Decimal("10")
                ).quantize(Decimal("0.01"))

                distance_amount = (
                    distance * rate_per_km
                ).quantize(
                    Decimal("0.01"),
                    rounding=ROUND_HALF_UP,
                )

                weight_amount = (
                    max(Decimal("0"), weight - free_weight)
                    * rate_per_kg
                ).quantize(
                    Decimal("0.01"),
                    rounding=ROUND_HALF_UP,
                )

                total = (
                    base_amount
                    + distance_amount
                    + weight_amount
                ).quantize(
                    Decimal("0.01"),
                    rounding=ROUND_HALF_UP,
                )

                order_date = date.today() - timedelta(
                    days=index // 9999
                )

                sequence = index % 9999 + 1

                order = Order(
                    number=(
                        f"ORD-{order_date.strftime('%Y%m%d')}-"
                        f"{sequence:04d}"
                    ),

                    tracking_code=token_urlsafe(16),

                    customer_name=f"Customer {index + 1}",

                    customer_phone=f"+9198765{index + 1:05d}",

                    customer_email=(
                        f"customer{index + 1}@example.test"
                    ),

                    pickup_address=(
                        "Pickup Address, "
                        f"Area {index % 100}, Pune"
                    ),

                    pickup_lat=Decimal("18.5204000")
                    + Decimal(index % 1000) / Decimal("10000"),

                    pickup_lng=Decimal("73.8567000")
                    + Decimal(index % 1000) / Decimal("10000"),

                    drop_address=(
                        "Delivery Address, "
                        f"Area {(index + 1) % 100}, Pune"
                    ),

                    drop_lat=Decimal("18.5704000")
                    + Decimal(index % 1000) / Decimal("10000"),

                    drop_lng=Decimal("73.9067000")
                    + Decimal(index % 1000) / Decimal("10000"),

                    category=categories[
                        index % len(categories)
                    ],

                    description=f"Seed parcel {index + 1}",

                    weight_kg=weight,

                    instructions="Handle with care",

                    distance_km=distance,

                    base_amount=base_amount,

                    distance_amount=distance_amount,

                    weight_amount=weight_amount,

                    total=total,

                    status=OrderStatus.PENDING,

                    retry_count=0,

                    version=1,
                )

                orders.append(order)

            session.add_all(orders)

            await session.commit()

            print("====================================")
            print("SWIFT LOGISTICS DATABASE SEEDED")
            print("====================================")
            print("Admin user: 1")
            print("Dispatcher user: 1")
            print("Driver users: 50")
            print("Drivers: 50")
            print("Orders: 10,000")
            print("Settings records: 1")
            print("Total order amount calculated successfully.")
            print("====================================")

    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed_database())