import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.config import settings
from app.core.security import hash_password
from app.database import get_db
from app.main import app
from app.models.customer import (
    Customer,
    CustomerPriority,
    CustomerSource,
    CustomerStatus,
)
from app.models.sample_order import SampleOrder
from app.models.system import AuditLog, RefreshToken
from app.models.user import User, UserRole

TEST_PASSWORD = "SwiftTest@2026!"


@asynccontextmanager
async def _test_context():
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            yield client, session_factory
    finally:
        app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


def test_sample_order_isolated_after_erase_and_transferred_on_merge():
    async def run():
        marker = uuid.uuid4().hex[:8]
        p1 = f"+9183{uuid.uuid4().int % 10**8:08d}"
        p2 = f"+9184{uuid.uuid4().int % 10**8:08d}"
        p3 = f"+9185{uuid.uuid4().int % 10**8:08d}"
        p4 = f"+9186{uuid.uuid4().int % 10**8:08d}"

        admin_id: uuid.UUID | None = None
        cust_ids: list[uuid.UUID] = []
        order_ids: list[uuid.UUID] = []

        async with _test_context() as (client, session_factory):
            try:
                async with session_factory() as db:
                    admin = User(
                        email=f"so_assoc_{marker}@example.com",
                        password_hash=hash_password(TEST_PASSWORD),
                        role=UserRole.ADMIN,
                        is_active=True,
                    )
                    db.add(admin)
                    await db.flush()
                    admin_id = admin.id

                    c1 = Customer(
                        name=f"Erased One {marker}",
                        phone=p1,
                        email=f"e1_{marker}@example.com",
                        company="Co One",
                        source=CustomerSource.WEBSITE,
                        status=CustomerStatus.ACTIVE,
                        priority=CustomerPriority.NORMAL,
                        owner_id=admin.id,
                    )
                    c2 = Customer(
                        name=f"Erased Two {marker}",
                        phone=p2,
                        email=f"e2_{marker}@example.com",
                        company="Co Two",
                        source=CustomerSource.WEBSITE,
                        status=CustomerStatus.ACTIVE,
                        priority=CustomerPriority.NORMAL,
                        owner_id=admin.id,
                    )
                    c_src = Customer(
                        name=f"Merge Source {marker}",
                        phone=p3,
                        email=f"ms_{marker}@example.com",
                        company="Co Src",
                        source=CustomerSource.WEBSITE,
                        status=CustomerStatus.ACTIVE,
                        priority=CustomerPriority.NORMAL,
                        owner_id=admin.id,
                    )
                    c_tgt = Customer(
                        name=f"Merge Target {marker}",
                        phone=p4,
                        email=f"mt_{marker}@example.com",
                        company="Co Tgt",
                        source=CustomerSource.WEBSITE,
                        status=CustomerStatus.ACTIVE,
                        priority=CustomerPriority.NORMAL,
                        owner_id=admin.id,
                    )
                    db.add_all([c1, c2, c_src, c_tgt])
                    await db.flush()
                    cust_ids = [c1.id, c2.id, c_src.id, c_tgt.id]

                    o1 = SampleOrder(
                        customer_id=c1.id,
                        customer_phone=p1,
                        number=f"SO-E1-{marker}",
                        amount=Decimal("1000.00"),
                        status="completed",
                        date=date.today(),
                    )
                    o2 = SampleOrder(
                        customer_id=c2.id,
                        customer_phone=p2,
                        number=f"SO-E2-{marker}",
                        amount=Decimal("2500.00"),
                        status="completed",
                        date=date.today(),
                    )
                    o_src = SampleOrder(
                        customer_id=c_src.id,
                        customer_phone=p3,
                        number=f"SO-MS-{marker}",
                        amount=Decimal("750.00"),
                        status="completed",
                        date=date.today(),
                    )
                    o_tgt = SampleOrder(
                        customer_id=c_tgt.id,
                        customer_phone=p4,
                        number=f"SO-MT-{marker}",
                        amount=Decimal("500.00"),
                        status="completed",
                        date=date.today(),
                    )
                    db.add_all([o1, o2, o_src, o_tgt])
                    await db.commit()
                    order_ids = [o1.id, o2.id, o_src.id, o_tgt.id]

                login_resp = await client.post(
                    "/api/auth/login",
                    json={"email": admin.email, "password": TEST_PASSWORD},
                )
                assert login_resp.status_code == 200, login_resp.text
                headers = {
                    "Authorization": f"Bearer {login_resp.json()['access_token']}"
                }

                # Erase both c1 and c2
                r1 = await client.post(
                    f"/api/customers/{c1.id}/erase",
                    json={"version": 1},
                    headers=headers,
                )
                assert r1.status_code == 200, r1.text
                r2 = await client.post(
                    f"/api/customers/{c2.id}/erase",
                    json={"version": 1},
                    headers=headers,
                )
                assert r2.status_code == 200, r2.text

                # Verify each erased customer profile sees ONLY its own order
                prof1 = await client.get(
                    f"/api/customers/{c1.id}/profile", headers=headers
                )
                assert prof1.status_code == 200, prof1.text
                d1 = prof1.json()
                assert [o["number"] for o in d1["sample_orders"]] == [
                    f"SO-E1-{marker}"
                ]
                assert Decimal(str(d1["total_sample_order_value"])) == Decimal(
                    "1000.00"
                )

                prof2 = await client.get(
                    f"/api/customers/{c2.id}/profile", headers=headers
                )
                assert prof2.status_code == 200, prof2.text
                d2 = prof2.json()
                assert [o["number"] for o in d2["sample_orders"]] == [
                    f"SO-E2-{marker}"
                ]
                assert Decimal(str(d2["total_sample_order_value"])) == Decimal(
                    "2500.00"
                )

                # Verify phone was erased while customer_id was preserved in DB
                async with session_factory() as db:
                    o1_db = await db.get(SampleOrder, o1.id)
                    o2_db = await db.get(SampleOrder, o2.id)
                    assert o1_db.customer_phone == "erased"
                    assert o1_db.customer_id == c1.id
                    assert o2_db.customer_phone == "erased"
                    assert o2_db.customer_id == c2.id

                # Merge c_src into c_tgt and verify SampleOrder transfers
                merge_resp = await client.post(
                    "/api/customers/merge",
                    json={
                        "source_customer_id": str(c_src.id),
                        "target_customer_id": str(c_tgt.id),
                        "source_version": 1,
                        "target_version": 1,
                    },
                    headers=headers,
                )
                assert merge_resp.status_code == 200, merge_resp.text
                assert merge_resp.json()["reassigned_counts"]["sample_orders"] == 1

                prof_tgt = await client.get(
                    f"/api/customers/{c_tgt.id}/profile", headers=headers
                )
                assert prof_tgt.status_code == 200, prof_tgt.text
                dt = prof_tgt.json()
                numbers = sorted(o["number"] for o in dt["sample_orders"])
                assert numbers == sorted([f"SO-MS-{marker}", f"SO-MT-{marker}"])
                assert Decimal(str(dt["total_sample_order_value"])) == Decimal(
                    "1250.00"
                )

                async with session_factory() as db:
                    o_src_db = (
                        await db.execute(
                            select(SampleOrder).where(SampleOrder.id == o_src.id)
                        )
                    ).scalar_one()
                    assert o_src_db.customer_id == c_tgt.id
            finally:
                async with session_factory() as db:
                    if order_ids:
                        await db.execute(
                            delete(SampleOrder).where(SampleOrder.id.in_(order_ids))
                        )
                    if admin_id:
                        await db.execute(
                            delete(AuditLog).where(AuditLog.user_id == admin_id)
                        )
                        await db.execute(
                            delete(RefreshToken).where(
                                RefreshToken.user_id == admin_id
                            )
                        )
                    if cust_ids:
                        await db.execute(
                            delete(Customer).where(Customer.id.in_(cust_ids))
                        )
                    if admin_id:
                        await db.execute(delete(User).where(User.id == admin_id))
                    await db.commit()

    asyncio.run(run())
