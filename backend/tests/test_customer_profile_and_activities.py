import asyncio
import random
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import httpx
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.config import settings
from app.core.security import hash_password
from app.database import Base, get_db
from app.main import app
from app.models.activity import Activity
from app.models.complaint import Complaint, ComplaintStatus, ComplaintUrgency
from app.models.customer import (
    Customer,
    CustomerPriority,
    CustomerSource,
    CustomerStatus,
)
from app.models.customer_details import Address, CustomerTag, Tag
from app.models.follow_up import FollowUp
from app.models.sample_order import SampleOrder
from app.models.system import AuditLog, RefreshToken
from app.models.user import User, UserRole

TEST_PASSWORD = "SwiftTest@2026!"


def _random_phone() -> str:
    return f"+9197{random.randint(10_000_000, 99_999_999)}"


@asynccontextmanager
async def _test_client_with_clean_db():
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )

    async def override_get_db():
        async with session_factory() as session:
            yield session

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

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


async def _create_user(session_factory, email: str, role: UserRole) -> uuid.UUID:
    user_id = uuid.uuid4()
    async with session_factory() as session:
        session.add(
            User(
                id=user_id,
                email=email,
                password_hash=hash_password(TEST_PASSWORD),
                role=role,
                is_active=True,
            )
        )
        await session.commit()
    return user_id


async def _login(
    client: httpx.AsyncClient, email: str, password: str = TEST_PASSWORD
) -> dict:
    response = await client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_customer_profile_sample_orders_and_activity_timeline():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        author_email = f"prof-agt1-{suffix}@swift.example"
        other_email = f"prof-agt2-{suffix}@swift.example"
        phone = _random_phone()
        customer_id = uuid.uuid4()
        tag_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        async with _test_client_with_clean_db() as (client, session_factory):
            author_id = await _create_user(
                session_factory, author_email, UserRole.AGENT
            )
            other_id = await _create_user(session_factory, other_email, UserRole.AGENT)

            order_ids = [uuid.uuid4(), uuid.uuid4(), uuid.uuid4()]
            fu_id = uuid.uuid4()
            comp_id = uuid.uuid4()
            addr_id = uuid.uuid4()

            async with session_factory() as session:
                session.add(
                    Customer(
                        id=customer_id,
                        name=f"Profile Test Co {suffix}",
                        phone=phone,
                        email=f"prof-{suffix}@example.com",
                        company=f"ProfileCorp {suffix}",
                        source=CustomerSource.WEBSITE,
                        status=CustomerStatus.ACTIVE,
                        priority=CustomerPriority.VIP,
                        owner_id=author_id,
                        last_contact_at=None,
                        version=1,
                    )
                )
                session.add(Tag(id=tag_id, name=f"PriorityTag-{suffix}"))
                await session.flush()

                session.add(CustomerTag(customer_id=customer_id, tag_id=tag_id))
                session.add(
                    Address(
                        id=addr_id,
                        customer_id=customer_id,
                        address_line_1="101 Logistics Park",
                        city="Pune",
                        state="MH",
                        postal_code="411001",
                        country="India",
                        is_primary=True,
                    )
                )
                session.add(
                    FollowUp(
                        id=fu_id,
                        customer_id=customer_id,
                        owner_id=author_id,
                        type="call",
                        due_at=now + timedelta(days=2),
                    )
                )
                session.add(
                    Complaint(
                        id=comp_id,
                        number=f"CMP-{suffix}",
                        customer_id=customer_id,
                        category="Delivery Delay",
                        description="Delayed shipment",
                        urgency=ComplaintUrgency.HIGH,
                        status=ComplaintStatus.OPEN,
                        owner_id=author_id,
                        first_response_due=now + timedelta(hours=2),
                        resolve_due=now + timedelta(hours=24),
                        breached=False,
                    )
                )
                session.add_all(
                    [
                        SampleOrder(
                            id=order_ids[0],
                            customer_phone=phone,
                            number=f"ORD-{suffix}-1",
                            amount=Decimal("2500.50"),
                            status="delivered",
                            date=date.today(),
                        ),
                        SampleOrder(
                            id=order_ids[1],
                            customer_phone=phone,
                            number=f"ORD-{suffix}-2",
                            amount=Decimal("1000.00"),
                            status="cancelled",
                            date=date.today(),
                        ),
                        SampleOrder(
                            id=order_ids[2],
                            customer_phone=phone,
                            number=f"ORD-{suffix}-3",
                            amount=Decimal("499.50"),
                            status="confirmed",
                            date=date.today(),
                        ),
                    ]
                )
                await session.commit()

            created_activity_ids: list[uuid.UUID] = []
            try:
                # Unauthenticated -> 401
                assert (
                    await client.get(f"/api/customers/{customer_id}/profile")
                ).status_code == 401

                author_tok = await _login(client, author_email)
                other_tok = await _login(client, other_email)
                author_hdr = {"Authorization": f"Bearer {author_tok['access_token']}"}
                other_hdr = {"Authorization": f"Bearer {other_tok['access_token']}"}

                # Invalid / missing customer ID -> 404 / 422
                assert (
                    await client.get(
                        f"/api/customers/{uuid.uuid4()}/profile", headers=author_hdr
                    )
                ).status_code == 404
                assert (
                    await client.get(
                        "/api/customers/not-a-uuid/profile", headers=author_hdr
                    )
                ).status_code == 422

                # Profile returns details, addresses, tags, follow-ups, complaints,
                # sample orders, and excludes cancelled orders from total
                prof_resp = await client.get(
                    f"/api/customers/{customer_id}/profile", headers=author_hdr
                )
                assert prof_resp.status_code == 200, prof_resp.text
                prof = prof_resp.json()
                assert prof["customer"]["name"] == f"Profile Test Co {suffix}"
                assert prof["customer"]["tags"] == [f"PriorityTag-{suffix}"]
                assert len(prof["addresses"]) == 1
                assert len(prof["follow_ups"]) == 1
                assert len(prof["complaints"]) == 1
                assert len(prof["sample_orders"]) == 3
                # 2500.50 + 499.50 = 3000.00 (excludes 1000.00 cancelled)
                assert Decimal(str(prof["total_sample_order_value"])) == Decimal(
                    "3000.00"
                )

                # Adding a NOTE must NOT update last_contact_at
                note_resp = await client.post(
                    f"/api/customers/{customer_id}/activities",
                    headers=author_hdr,
                    json={
                        "type": "note",
                        "title": "Internal note",
                        "details": "Initial note details",
                        "happened_at": (now - timedelta(hours=3)).isoformat(),
                    },
                )
                assert note_resp.status_code == 201, note_resp.text
                note_id = uuid.UUID(note_resp.json()["id"])
                created_activity_ids.append(note_id)

                after_note = (
                    await client.get(
                        f"/api/customers/{customer_id}", headers=author_hdr
                    )
                ).json()
                assert after_note["last_contact_at"] is None

                # Adding a CALL MUST update last_contact_at
                call_time = now - timedelta(hours=1)
                call_resp = await client.post(
                    f"/api/customers/{customer_id}/activities",
                    headers=author_hdr,
                    json={
                        "type": "call",
                        "title": "Discovery call",
                        "details": "Discussed freight routes",
                        "happened_at": call_time.isoformat(),
                    },
                )
                assert call_resp.status_code == 201
                call_id = uuid.UUID(call_resp.json()["id"])
                created_activity_ids.append(call_id)

                after_call = (
                    await client.get(
                        f"/api/customers/{customer_id}", headers=author_hdr
                    )
                ).json()
                assert after_call["last_contact_at"] is not None

                # Timeline pagination and newest-first ordering
                act_p1 = (
                    await client.get(
                        f"/api/customers/{customer_id}/activities",
                        headers=author_hdr,
                        params={"page": 1, "page_size": 1},
                    )
                ).json()
                assert act_p1["total"] == 2
                assert act_p1["pages"] == 2
                assert act_p1["items"][0]["id"] == str(call_id)

                act_p2 = (
                    await client.get(
                        f"/api/customers/{customer_id}/activities",
                        headers=author_hdr,
                        params={"page": 2, "page_size": 1},
                    )
                ).json()
                assert act_p2["items"][0]["id"] == str(note_id)

                # Author can edit own note within 24 hours
                edit_ok = await client.patch(
                    f"/api/customers/{customer_id}/activities/{note_id}",
                    headers=author_hdr,
                    json={"title": "Updated internal note", "details": "Edited"},
                )
                assert edit_ok.status_code == 200
                assert edit_ok.json()["title"] == "Updated internal note"

                # Another user CANNOT edit the note (403)
                edit_other = await client.patch(
                    f"/api/customers/{customer_id}/activities/{note_id}",
                    headers=other_hdr,
                    json={"title": "Tampered"},
                )
                assert edit_other.status_code == 403

                # Non-note activity CANNOT be edited (400)
                edit_call = await client.patch(
                    f"/api/customers/{customer_id}/activities/{call_id}",
                    headers=author_hdr,
                    json={"title": "Edited call"},
                )
                assert edit_call.status_code == 400

                # Backdate note created_at > 24 hours -> edit rejected (403)
                async with session_factory() as session:
                    await session.execute(
                        update(Activity)
                        .where(Activity.id == note_id)
                        .values(created_at=now - timedelta(hours=25))
                    )
                    await session.commit()

                edit_expired = await client.patch(
                    f"/api/customers/{customer_id}/activities/{note_id}",
                    headers=author_hdr,
                    json={"title": "Too late"},
                )
                assert edit_expired.status_code == 403
            finally:
                async with session_factory() as session:
                    if created_activity_ids:
                        await session.execute(
                            delete(AuditLog).where(
                                AuditLog.entity_id.in_(created_activity_ids)
                            )
                        )
                        await session.execute(
                            delete(Activity).where(
                                Activity.id.in_(created_activity_ids)
                            )
                        )
                    await session.execute(
                        delete(SampleOrder).where(SampleOrder.id.in_(order_ids))
                    )
                    await session.execute(
                        delete(Complaint).where(Complaint.id == comp_id)
                    )
                    await session.execute(delete(FollowUp).where(FollowUp.id == fu_id))
                    await session.execute(delete(Address).where(Address.id == addr_id))
                    await session.execute(
                        delete(CustomerTag).where(CustomerTag.tag_id == tag_id)
                    )
                    await session.execute(delete(Tag).where(Tag.id == tag_id))
                    await session.execute(
                        delete(Customer).where(Customer.id == customer_id)
                    )
                    await session.execute(
                        delete(AuditLog).where(
                            AuditLog.user_id.in_([author_id, other_id])
                        )
                    )
                    await session.execute(
                        delete(RefreshToken).where(
                            RefreshToken.user_id.in_([author_id, other_id])
                        )
                    )
                    await session.execute(
                        delete(User).where(User.id.in_([author_id, other_id]))
                    )
                    await session.commit()

    asyncio.run(scenario())
