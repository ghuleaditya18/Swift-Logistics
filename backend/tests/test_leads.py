import asyncio
import uuid
from contextlib import asynccontextmanager
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.config import settings
from app.core.security import hash_password
from app.database import get_db
from app.main import app
from app.models.activity import Activity
from app.models.customer import (
    Customer,
    CustomerPriority,
    CustomerSource,
    CustomerStatus,
)
from app.models.lead import Lead, LeadStage
from app.models.system import AuditLog, RefreshToken
from app.models.user import User, UserRole
from app.schemas.lead import LeadStageChangeRequest
from app.services.lead_service import transition_lead_stage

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


async def _create_user(db: AsyncSession, role: UserRole, marker: str) -> User:
    user = User(
        email=f"lead_{role.value}_{marker}@example.com",
        password_hash=hash_password(TEST_PASSWORD),
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    return user


async def _login_headers(client: httpx.AsyncClient, email: str) -> dict[str, str]:
    resp = await client.post(
        "/api/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_lead_lifecycle_stage_rules_existing_customer_link_and_rbac():
    async def run():
        marker = uuid.uuid4().hex[:8]
        new_phone = f"+9187{uuid.uuid4().int % 10**8:08d}"
        existing_phone = f"+9188{uuid.uuid4().int % 10**8:08d}"

        user_ids: list[uuid.UUID] = []
        lead_ids: list[uuid.UUID] = []
        cust_ids: list[uuid.UUID] = []

        async with _test_context() as (client, session_factory):
            try:
                async with session_factory() as db:
                    admin = await _create_user(db, UserRole.ADMIN, marker)
                    agent = await _create_user(db, UserRole.AGENT, marker)
                    user_ids = [admin.id, agent.id]

                    existing_cust = Customer(
                        name=f"Existing Cust {marker}",
                        phone=existing_phone,
                        email=f"exist_{marker}@example.com",
                        company="Existing Co",
                        source=CustomerSource.WEBSITE,
                        status=CustomerStatus.ACTIVE,
                        priority=CustomerPriority.NORMAL,
                        owner_id=admin.id,
                    )
                    db.add(existing_cust)
                    await db.commit()
                    cust_ids.append(existing_cust.id)

                admin_headers = await _login_headers(client, admin.email)
                agent_headers = await _login_headers(client, agent.email)

                # Unauthenticated -> 401
                unauth = await client.get("/api/leads")
                assert unauth.status_code == 401

                # Create lead with NEW phone
                create_resp = await client.post(
                    "/api/leads",
                    json={
                        "name": f"New Lead {marker}",
                        "phone": new_phone,
                        "email": f"newlead_{marker}@example.com",
                        "source": "website",
                    },
                    headers=agent_headers,
                )
                assert create_resp.status_code == 201, create_resp.text
                lead = create_resp.json()
                lead_id = uuid.UUID(lead["id"])
                lead_ids.append(lead_id)
                assert lead["stage"] == "new"
                assert lead["existing_customer_match"] is False

                # Create lead with EXISTING customer phone -> flagged
                dup_resp = await client.post(
                    "/api/leads",
                    json={
                        "name": f"Dup Lead {marker}",
                        "phone": existing_phone,
                        "email": f"duplead_{marker}@example.com",
                        "source": "referral",
                    },
                    headers=agent_headers,
                )
                assert dup_resp.status_code == 201, dup_resp.text
                dup_lead = dup_resp.json()
                dup_lead_id = uuid.UUID(dup_lead["id"])
                lead_ids.append(dup_lead_id)
                assert dup_lead["existing_customer_match"] is True
                assert dup_lead["matching_customer_id"] == str(existing_cust.id)

                # List & retrieve leads
                list_resp = await client.get(
                    f"/api/leads?q={marker}", headers=agent_headers
                )
                assert list_resp.status_code == 200
                assert list_resp.json()["total"] == 2

                get_resp = await client.get(
                    f"/api/leads/{lead_id}", headers=agent_headers
                )
                assert get_resp.status_code == 200
                assert get_resp.json()["id"] == str(lead_id)

                # Invalid skip: new -> qualified returns 409
                skip_resp = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "qualified"},
                    headers=agent_headers,
                )
                assert skip_resp.status_code == 409

                # new -> contacted without activity returns 409
                no_act = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "contacted"},
                    headers=agent_headers,
                )
                assert no_act.status_code == 409

                # Log activity then new -> contacted succeeds
                act_resp = await client.post(
                    f"/api/leads/{lead_id}/activities",
                    json={"type": "call", "title": "Discovery call"},
                    headers=agent_headers,
                )
                assert act_resp.status_code == 201, act_resp.text

                contacted = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "contacted"},
                    headers=agent_headers,
                )
                assert contacted.status_code == 200, contacted.text
                assert contacted.json()["lead"]["stage"] == "contacted"

                # contacted -> qualified without expected_value & need returns 409
                no_qual = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "qualified"},
                    headers=agent_headers,
                )
                assert no_qual.status_code == 409

                # contacted -> qualified with expected_value & need succeeds
                qualified = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={
                        "stage": "qualified",
                        "expected_value": 15000,
                        "need": "Bulk air freight",
                    },
                    headers=agent_headers,
                )
                assert qualified.status_code == 200, qualified.text
                assert qualified.json()["lead"]["stage"] == "qualified"

                # qualified -> proposal without proposal_amount returns 409
                no_prop = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "proposal"},
                    headers=agent_headers,
                )
                assert no_prop.status_code == 409

                # qualified -> proposal with proposal_amount succeeds
                proposal = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "proposal", "proposal_amount": 14000},
                    headers=agent_headers,
                )
                assert proposal.status_code == 200, proposal.text
                assert proposal.json()["lead"]["stage"] == "proposal"

                # proposal -> lost without lost_reason returns 409
                no_reason = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "lost"},
                    headers=agent_headers,
                )
                assert no_reason.status_code == 409

                # PATCH saves lost_reason and GET returns it
                patch_reason = await client.patch(
                    f"/api/leads/{lead_id}",
                    json={
                        "lost_reason": (
                            "Customer selected another logistics provider."
                        )
                    },
                    headers=agent_headers,
                )
                assert patch_reason.status_code == 200, patch_reason.text
                assert (
                    patch_reason.json()["lost_reason"]
                    == "Customer selected another logistics provider."
                )

                get_after_patch = await client.get(
                    f"/api/leads/{lead_id}", headers=agent_headers
                )
                assert get_after_patch.status_code == 200
                assert (
                    get_after_patch.json()["lost_reason"]
                    == "Customer selected another logistics provider."
                )

                # proposal -> lost succeeds using the saved lost_reason
                lost = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "lost"},
                    headers=agent_headers,
                )
                assert lost.status_code == 200, lost.text
                assert lost.json()["lead"]["stage"] == "lost"

                # Agent cannot reopen lost -> new (403)
                agent_reopen = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "new"},
                    headers=agent_headers,
                )
                assert agent_reopen.status_code == 403

                # Admin can reopen lost -> new
                admin_reopen = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "new"},
                    headers=admin_headers,
                )
                assert admin_reopen.status_code == 200
                assert admin_reopen.json()["lead"]["stage"] == "new"

                # Progress lead back to proposal and convert to NEW customer
                await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "contacted"},
                    headers=agent_headers,
                )
                await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "qualified"},
                    headers=agent_headers,
                )
                await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "proposal"},
                    headers=agent_headers,
                )
                won = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "won"},
                    headers=agent_headers,
                )
                assert won.status_code == 200, won.text
                won_body = won.json()
                assert won_body["lead"]["stage"] == "won"
                assert won_body["linked_existing_customer"] is False
                converted_id = uuid.UUID(won_body["converted_customer_id"])
                cust_ids.append(converted_id)

                # won is final -> cannot transition again (409)
                after_won = await client.post(
                    f"/api/leads/{lead_id}/stage",
                    json={"stage": "lost", "lost_reason": "Oops"},
                    headers=admin_headers,
                )
                assert after_won.status_code == 409

                # Convert dup_lead -> MUST link existing customer, no duplicate
                await client.post(
                    f"/api/leads/{dup_lead_id}/activities",
                    json={"type": "email", "title": "Follow-up"},
                    headers=agent_headers,
                )
                await client.post(
                    f"/api/leads/{dup_lead_id}/stage",
                    json={"stage": "contacted"},
                    headers=agent_headers,
                )
                await client.post(
                    f"/api/leads/{dup_lead_id}/stage",
                    json={
                        "stage": "qualified",
                        "expected_value": 5000,
                        "need": "Express",
                    },
                    headers=agent_headers,
                )
                await client.post(
                    f"/api/leads/{dup_lead_id}/stage",
                    json={"stage": "proposal", "proposal_amount": 4800},
                    headers=agent_headers,
                )
                dup_won = await client.post(
                    f"/api/leads/{dup_lead_id}/stage",
                    json={"stage": "won"},
                    headers=agent_headers,
                )
                assert dup_won.status_code == 200, dup_won.text
                assert dup_won.json()["linked_existing_customer"] is True
                assert dup_won.json()["converted_customer_id"] == str(
                    existing_cust.id
                )

                # Verify only one customer exists with existing_phone
                async with session_factory() as db:
                    matches = (
                        (
                            await db.execute(
                                select(Customer).where(
                                    Customer.phone == existing_phone
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    assert len(matches) == 1
            finally:
                async with session_factory() as db:
                    if lead_ids:
                        await db.execute(
                            delete(Activity).where(Activity.lead_id.in_(lead_ids))
                        )
                        await db.execute(delete(Lead).where(Lead.id.in_(lead_ids)))
                    if user_ids:
                        await db.execute(
                            delete(AuditLog).where(AuditLog.user_id.in_(user_ids))
                        )
                        await db.execute(
                            delete(RefreshToken).where(
                                RefreshToken.user_id.in_(user_ids)
                            )
                        )
                    if cust_ids:
                        await db.execute(
                            delete(Customer).where(Customer.id.in_(cust_ids))
                        )
                    if user_ids:
                        await db.execute(
                            delete(User).where(User.id.in_(user_ids))
                        )
                    await db.commit()

    asyncio.run(run())


def test_lead_conversion_rolls_back_on_forced_failure():
    async def run():
        marker = uuid.uuid4().hex[:8]
        phone = f"+9189{uuid.uuid4().int % 10**8:08d}"
        admin_id: uuid.UUID | None = None
        lead_id: uuid.UUID | None = None

        async with _test_context() as (_, session_factory):
            try:
                async with session_factory() as db:
                    admin = await _create_user(db, UserRole.ADMIN, marker)
                    admin_id = admin.id

                    lead = Lead(
                        name=f"Rollback Lead {marker}",
                        phone=phone,
                        email=f"rb_{marker}@example.com",
                        source=CustomerSource.WEBSITE,
                        need="Cold chain",
                        expected_value=20000,
                        proposal_amount=19000,
                        stage=LeadStage.PROPOSAL,
                        owner_id=admin.id,
                    )
                    db.add(lead)
                    await db.commit()
                    lead_id = lead.id

                async with session_factory() as db:
                    admin_db = await db.get(User, admin_id)
                    with patch(
                        "app.services.lead_service.record_audit_log",
                        side_effect=RuntimeError("Forced audit failure"),
                    ):
                        with pytest.raises(RuntimeError, match="Forced audit failure"):
                            await transition_lead_stage(
                                db,
                                lead_id,
                                LeadStageChangeRequest(stage=LeadStage.WON),
                                admin_db,
                            )

                async with session_factory() as db:
                    refreshed = await db.get(Lead, lead_id)
                    assert refreshed.stage == LeadStage.PROPOSAL
                    assert refreshed.customer_id is None
                    cust = (
                        await db.execute(
                            select(Customer).where(Customer.phone == phone)
                        )
                    ).scalar_one_or_none()
                    assert cust is None
            finally:
                async with session_factory() as db:
                    if lead_id:
                        await db.execute(delete(Lead).where(Lead.id == lead_id))
                    if admin_id:
                        await db.execute(
                            delete(AuditLog).where(AuditLog.user_id == admin_id)
                        )
                        await db.execute(delete(User).where(User.id == admin_id))
                    await db.commit()

    asyncio.run(run())
