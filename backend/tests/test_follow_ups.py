import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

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
from app.models.follow_up import FollowUp
from app.models.lead import Lead, LeadStage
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


def test_follow_up_crud_views_completion_validation_and_audit():
    async def run():
        marker = uuid.uuid4().hex[:8]
        phone = f"+9190{uuid.uuid4().int % 10**8:08d}"
        user_id: uuid.UUID | None = None
        cust_id: uuid.UUID | None = None
        lead_id: uuid.UUID | None = None
        fu_ids: list[uuid.UUID] = []

        async with _test_context() as (client, session_factory):
            try:
                async with session_factory() as db:
                    user = User(
                        email=f"fu_agent_{marker}@example.com",
                        password_hash=hash_password(TEST_PASSWORD),
                        role=UserRole.AGENT,
                        is_active=True,
                    )
                    db.add(user)
                    await db.flush()
                    user_id = user.id

                    cust = Customer(
                        name=f"FU Customer {marker}",
                        phone=phone,
                        email=f"fucust_{marker}@example.com",
                        company="FU Co",
                        source=CustomerSource.WEBSITE,
                        status=CustomerStatus.ACTIVE,
                        priority=CustomerPriority.NORMAL,
                        owner_id=user.id,
                    )
                    lead = Lead(
                        name=f"FU Lead {marker}",
                        phone=phone,
                        email=f"fulead_{marker}@example.com",
                        source=CustomerSource.WEBSITE,
                        stage=LeadStage.NEW,
                        owner_id=user.id,
                    )
                    db.add_all([cust, lead])
                    await db.commit()
                    cust_id, lead_id = cust.id, lead.id

                # Unauthenticated -> 401
                assert (await client.get("/api/follow-ups")).status_code == 401

                login = await client.post(
                    "/api/auth/login",
                    json={"email": user.email, "password": TEST_PASSWORD},
                )
                assert login.status_code == 200, login.text
                headers = {
                    "Authorization": f"Bearer {login.json()['access_token']}"
                }

                now = datetime.now(timezone.utc)
                overdue_dt = (now - timedelta(days=2)).isoformat()
                today_dt = now.isoformat()
                upcoming_dt = (now + timedelta(days=3)).isoformat()

                # XOR validation: neither -> 422, both -> 422
                r_none = await client.post(
                    "/api/follow-ups",
                    json={"type": "call", "due_at": today_dt},
                    headers=headers,
                )
                assert r_none.status_code == 422

                r_both = await client.post(
                    "/api/follow-ups",
                    json={
                        "customer_id": str(cust_id),
                        "lead_id": str(lead_id),
                        "type": "call",
                        "due_at": today_dt,
                    },
                    headers=headers,
                )
                assert r_both.status_code == 422

                # Missing target -> 404
                r_missing = await client.post(
                    "/api/follow-ups",
                    json={
                        "lead_id": str(uuid.uuid4()),
                        "type": "call",
                        "due_at": today_dt,
                    },
                    headers=headers,
                )
                assert r_missing.status_code == 404

                # Create overdue (lead), today (customer), upcoming (lead)
                r_over = await client.post(
                    "/api/follow-ups",
                    json={
                        "lead_id": str(lead_id),
                        "type": "call",
                        "due_at": overdue_dt,
                    },
                    headers=headers,
                )
                assert r_over.status_code == 201, r_over.text
                over_id = uuid.UUID(r_over.json()["id"])
                fu_ids.append(over_id)

                r_today = await client.post(
                    "/api/follow-ups",
                    json={
                        "customer_id": str(cust_id),
                        "type": "email",
                        "due_at": today_dt,
                    },
                    headers=headers,
                )
                assert r_today.status_code == 201, r_today.text
                today_id = uuid.UUID(r_today.json()["id"])
                fu_ids.append(today_id)

                r_up = await client.post(
                    "/api/follow-ups",
                    json={
                        "lead_id": str(lead_id),
                        "type": "meeting",
                        "due_at": upcoming_dt,
                    },
                    headers=headers,
                )
                assert r_up.status_code == 201, r_up.text
                up_id = uuid.UUID(r_up.json()["id"])
                fu_ids.append(up_id)

                # Verify views scoped to owner_id
                v_over = await client.get(
                    f"/api/follow-ups?view=overdue&owner_id={user_id}",
                    headers=headers,
                )
                assert v_over.status_code == 200
                assert [i["id"] for i in v_over.json()["items"]] == [str(over_id)]

                v_today = await client.get(
                    f"/api/follow-ups?view=today&owner_id={user_id}",
                    headers=headers,
                )
                assert v_today.status_code == 200
                assert [i["id"] for i in v_today.json()["items"]] == [
                    str(today_id)
                ]

                v_up = await client.get(
                    f"/api/follow-ups?view=upcoming&owner_id={user_id}",
                    headers=headers,
                )
                assert v_up.status_code == 200
                assert [i["id"] for i in v_up.json()["items"]] == [str(up_id)]

                # Reschedule overdue to upcoming
                r_patch = await client.patch(
                    f"/api/follow-ups/{over_id}",
                    json={"due_at": upcoming_dt, "type": "email"},
                    headers=headers,
                )
                assert r_patch.status_code == 200, r_patch.text
                assert r_patch.json()["type"] == "email"

                # Complete today follow-up
                r_comp = await client.post(
                    f"/api/follow-ups/{today_id}/complete",
                    json={"outcome": "Customer confirmed shipment"},
                    headers=headers,
                )
                assert r_comp.status_code == 200, r_comp.text
                assert r_comp.json()["done_at"] is not None
                assert (
                    r_comp.json()["outcome"] == "Customer confirmed shipment"
                )

                # Second complete returns 409
                r_comp2 = await client.post(
                    f"/api/follow-ups/{today_id}/complete",
                    json={},
                    headers=headers,
                )
                assert r_comp2.status_code == 409

                # Verify completed view
                v_done = await client.get(
                    f"/api/follow-ups?view=completed&owner_id={user_id}",
                    headers=headers,
                )
                assert v_done.status_code == 200
                assert [i["id"] for i in v_done.json()["items"]] == [
                    str(today_id)
                ]

                # Missing ID -> 404
                assert (
                    await client.get(
                        f"/api/follow-ups/{uuid.uuid4()}", headers=headers
                    )
                ).status_code == 404

                # Verify audit logs recorded
                async with session_factory() as db:
                    actions = set(
                        (
                            await db.execute(
                                select(AuditLog.action).where(
                                    AuditLog.user_id == user_id,
                                    AuditLog.entity_type == "follow_up",
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    assert {
                        "follow_up.created",
                        "follow_up.updated",
                        "follow_up.completed",
                    }.issubset(actions)
            finally:
                async with session_factory() as db:
                    if fu_ids:
                        await db.execute(
                            delete(FollowUp).where(FollowUp.id.in_(fu_ids))
                        )
                    if lead_id:
                        await db.execute(delete(Lead).where(Lead.id == lead_id))
                    if cust_id:
                        await db.execute(
                            delete(Customer).where(Customer.id == cust_id)
                        )
                    if user_id:
                        await db.execute(
                            delete(AuditLog).where(AuditLog.user_id == user_id)
                        )
                        await db.execute(
                            delete(RefreshToken).where(
                                RefreshToken.user_id == user_id
                            )
                        )
                        await db.execute(delete(User).where(User.id == user_id))
                    await db.commit()

    asyncio.run(run())
