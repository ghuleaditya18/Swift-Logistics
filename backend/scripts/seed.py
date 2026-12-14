import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from faker import Faker
from pwdlib import PasswordHash
from sqlalchemy import func, insert, select

from app.database import AsyncSessionLocal, engine
from app.models.activity import Activity, ActivityType
from app.models.customer import (
    Customer,
    CustomerPriority,
    CustomerSource,
    CustomerStatus,
)
from app.models.user import User, UserRole

fake = Faker("en_IN")
password_hasher = PasswordHash.recommended()

CUSTOMER_COUNT = 20_000
ACTIVITY_COUNT = 100_000
BATCH_SIZE = 1000


async def seed():
    async with AsyncSessionLocal() as session:
        existing = await session.scalar(select(func.count()).select_from(Customer))

        if existing:
            print("Customers already exist. Seed skipped.")
            return

        # 1. Create role-based users
        users = []
        password_hash = password_hasher.hash("SwiftDemo@123")

        for role in UserRole:
            email = f"{role.value}@swift.example"

            user = await session.scalar(select(User).where(User.email == email))

            if user is None:
                user = User(
                    id=uuid.uuid4(),
                    email=email,
                    password_hash=password_hash,
                    role=role,
                    is_active=True,
                )
                session.add(user)

            users.append(user)

        await session.flush()

        user_ids = [user.id for user in users]

        print("3 role-based users ready.")

        # 2. Generate customers
        customer_ids = []
        customers = []

        for i in range(CUSTOMER_COUNT):
            customer_id = uuid.uuid4()
            customer_ids.append(customer_id)

            customers.append(
                {
                    "id": customer_id,
                    "name": fake.name(),
                    "phone": f"+919000{i:06d}",
                    "email": f"customer{i}@example.com",
                    "company": fake.company(),
                    "source": fake.random_element(list(CustomerSource)),
                    "status": CustomerStatus.ACTIVE,
                    "priority": fake.random_element(list(CustomerPriority)),
                    "priority_override": False,
                    "owner_id": fake.random_element(user_ids),
                    "opted_out": False,
                    "version": 1,
                }
            )

            if len(customers) == BATCH_SIZE:
                await session.execute(insert(Customer), customers)
                customers.clear()

        if customers:
            await session.execute(insert(Customer), customers)

        print("20,000 customers generated.")

        # 3. Generate activities
        activities = []
        now = datetime.now(timezone.utc)

        for i in range(ACTIVITY_COUNT):
            activity_type = fake.random_element(list(ActivityType))

            activities.append(
                {
                    "id": uuid.uuid4(),
                    "customer_id": customer_ids[i % CUSTOMER_COUNT],
                    "lead_id": None,
                    "user_id": fake.random_element(user_ids),
                    "type": activity_type,
                    "title": f"Customer {activity_type.value}",
                    "details": fake.sentence(),
                    "happened_at": now - timedelta(days=fake.random_int(0, 365)),
                }
            )

            if len(activities) == BATCH_SIZE:
                await session.execute(insert(Activity), activities)
                activities.clear()

                if (i + 1) % 10000 == 0:
                    print(f"{i + 1} activities generated.")

        if activities:
            await session.execute(insert(Activity), activities)

        # 4. Save everything
        await session.commit()

        print("Seed data committed successfully!")


async def main():
    try:
        await seed()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
