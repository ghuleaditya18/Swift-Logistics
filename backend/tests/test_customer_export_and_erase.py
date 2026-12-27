import asyncio
import csv
import io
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
from app.models.activity import Activity, ActivityType
from app.models.campaign import Campaign, Message, Segment, Template
from app.models.customer import (
    Customer,
    CustomerPriority,
    CustomerSource,
    CustomerStatus,
)
from app.models.customer_details import Address
from app.models.lead import Lead, LeadStage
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


async def _create_user(db: AsyncSession, role: UserRole, tag: str) -> User:
    user = User(
        email=f"d11_{role.value}_{tag}@example.com",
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


def test_export_filters_formula_safety_rbac_and_audit():
    async def run():
        marker = uuid.uuid4().hex[:8]
        formula_name = f"=SUM(1,2) {marker}"
        phone = f"+9181{uuid.uuid4().int % 10**8:08d}"
        user_ids: list[uuid.UUID] = []
        cust_id: uuid.UUID | None = None

        async with _test_context() as (client, session_factory):
            try:
                async with session_factory() as db:
                    admin = await _create_user(db, UserRole.ADMIN, marker)
                    manager = await _create_user(db, UserRole.MANAGER, marker)
                    agent = await _create_user(db, UserRole.AGENT, marker)
                    user_ids = [admin.id, manager.id, agent.id]

                    cust = Customer(
                        name=formula_name,
                        phone=phone,
                        email=f"+evil_{marker}@example.com",
                        company=f"@corp-{marker}",
                        source=CustomerSource.WEBSITE,
                        status=CustomerStatus.ACTIVE,
                        priority=CustomerPriority.VIP,
                        owner_id=admin.id,
                    )
                    db.add(cust)
                    await db.commit()
                    cust_id = cust.id

                admin_headers = await _login_headers(client, admin.email)
                manager_headers = await _login_headers(client, manager.email)
                agent_headers = await _login_headers(client, agent.email)

                # Agent must receive 403
                agent_resp = await client.get(
                    "/api/customers/export", headers=agent_headers
                )
                assert agent_resp.status_code == 403

                # Manager exports filtered CSV
                export_resp = await client.get(
                    f"/api/customers/export?q={marker}&priority=vip&status=active",
                    headers=manager_headers,
                )
                assert export_resp.status_code == 200, export_resp.text
                assert export_resp.headers["content-type"].startswith("text/csv")
                assert export_resp.headers["x-export-row-count"] == "1"

                rows = list(csv.DictReader(io.StringIO(export_resp.text)))
                assert len(rows) == 1
                row = rows[0]
                assert row["id"] == str(cust_id)
                assert row["name"] == f"'{formula_name}"
                assert row["email"] == f"'+evil_{marker}@example.com"
                assert row["company"] == f"'@corp-{marker}"

                # Audit log recorded customer.exported
                async with session_factory() as db:
                    log = (
                        await db.execute(
                            select(AuditLog)
                            .where(
                                AuditLog.action == "customer.exported",
                                AuditLog.user_id == manager.id,
                            )
                            .order_by(AuditLog.created_at.desc())
                        )
                    ).scalar_one()
                    assert log.new_values["row_count"] == 1
                    assert log.new_values["filters"]["q"] == marker

                # Admin can also export
                admin_resp = await client.get(
                    f"/api/customers/export?q={marker}",
                    headers=admin_headers,
                )
                assert admin_resp.status_code == 200
            finally:
                async with session_factory() as db:
                    if user_ids:
                        await db.execute(
                            delete(AuditLog).where(AuditLog.user_id.in_(user_ids))
                        )
                        await db.execute(
                            delete(RefreshToken).where(
                                RefreshToken.user_id.in_(user_ids)
                            )
                        )
                    if cust_id is not None:
                        await db.execute(
                            delete(Customer).where(Customer.id == cust_id)
                        )
                    if user_ids:
                        await db.execute(
                            delete(User).where(User.id.in_(user_ids))
                        )
                    await db.commit()

    asyncio.run(run())


def test_erase_customer_anonymizes_pii_preserves_totals_and_audits():
    async def run():
        marker = uuid.uuid4().hex[:8]
        original_name = f"Alice Erase {marker}"
        original_phone = f"+9182{uuid.uuid4().int % 10**8:08d}"
        original_email = f"alice.erase.{marker}@example.com"
        original_company = f"Secret Logistics {marker}"

        user_ids: list[uuid.UUID] = []
        cust_id: uuid.UUID | None = None
        addr_id: uuid.UUID | None = None
        lead_id: uuid.UUID | None = None
        seg_id: uuid.UUID | None = None
        tpl_id: uuid.UUID | None = None
        camp_id: uuid.UUID | None = None
        msg_id: uuid.UUID | None = None
        order_id: uuid.UUID | None = None
        activity_id: uuid.UUID | None = None

        async with _test_context() as (client, session_factory):
            try:
                async with session_factory() as db:
                    admin = await _create_user(db, UserRole.ADMIN, marker)
                    agent = await _create_user(db, UserRole.AGENT, marker)
                    user_ids = [admin.id, agent.id]

                    cust = Customer(
                        name=original_name,
                        phone=original_phone,
                        email=original_email,
                        company=original_company,
                        source=CustomerSource.WEBSITE,
                        status=CustomerStatus.ACTIVE,
                        priority=CustomerPriority.HIGH,
                        owner_id=admin.id,
                    )
                    db.add(cust)
                    await db.flush()
                    cust_id = cust.id

                    addr = Address(
                        customer_id=cust.id,
                        address_line_1="123 Private Lane",
                        address_line_2="Suite 9",
                        city="Mumbai",
                        state="MH",
                        postal_code="400001",
                        is_primary=True,
                    )
                    lead = Lead(
                        name=original_name,
                        phone=original_phone,
                        email=original_email,
                        source=CustomerSource.WEBSITE,
                        stage=LeadStage.WON,
                        customer_id=cust.id,
                        owner_id=admin.id,
                    )
                    seg = Segment(
                        name=f"seg-{marker}",
                        filters={},
                        created_by=admin.id,
                    )
                    tpl = Template(
                        name=f"tpl-{marker}",
                        channel="sms",
                        body="Hi",
                        created_by=admin.id,
                    )
                    db.add_all([addr, lead, seg, tpl])
                    await db.flush()
                    addr_id, lead_id, seg_id, tpl_id = (
                        addr.id,
                        lead.id,
                        seg.id,
                        tpl.id,
                    )

                    camp = Campaign(
                        name=f"camp-{marker}",
                        segment_id=seg.id,
                        template_id=tpl.id,
                        created_by=admin.id,
                    )
                    db.add(camp)
                    await db.flush()
                    camp_id = camp.id

                    msg = Message(
                        campaign_id=camp.id,
                        customer_id=cust.id,
                        recipient=original_phone,
                        body="Hello",
                        status="sent",
                    )
                    order = SampleOrder(
                        customer_phone=original_phone,
                        number=f"SO-ERASE-{marker}",
                        amount=Decimal("2500.00"),
                        status="completed",
                        date=date.today(),
                    )
                    activity = Activity(
                        customer_id=cust.id,
                        user_id=admin.id,
                        type=ActivityType.CALL,
                        title="Intro call",
                    )
                    db.add_all([msg, order, activity])
                    await db.commit()
                    msg_id, order_id, activity_id = (
                        msg.id,
                        order.id,
                        activity.id,
                    )

                admin_headers = await _login_headers(client, admin.email)
                agent_headers = await _login_headers(client, agent.email)

                # Agent blocked
                resp_agent = await client.post(
                    f"/api/customers/{cust_id}/erase",
                    json={"version": 1},
                    headers=agent_headers,
                )
                assert resp_agent.status_code == 403

                # Missing customer -> 404
                resp_missing = await client.post(
                    f"/api/customers/{uuid.uuid4()}/erase",
                    json={"version": 1},
                    headers=admin_headers,
                )
                assert resp_missing.status_code == 404

                # Stale version -> 409
                resp_conflict = await client.post(
                    f"/api/customers/{cust_id}/erase",
                    json={"version": 999},
                    headers=admin_headers,
                )
                assert resp_conflict.status_code == 409

                # Valid erase
                resp = await client.post(
                    f"/api/customers/{cust_id}/erase",
                    json={"version": 1},
                    headers=admin_headers,
                )
                assert resp.status_code == 200, resp.text
                body = resp.json()
                assert body["already_erased"] is False
                assert body["customer"]["name"] == "erased"
                assert body["customer"]["phone"] == "erased"
                assert body["customer"]["email"] == "erased"
                assert body["customer"]["company"] == "erased"
                assert body["customer"]["status"] == "inactive"
                assert body["erased_counts"] == {
                    "addresses": 1,
                    "leads": 1,
                    "messages": 1,
                    "sample_orders": 1,
                }

                # Verify DB records preserved and PII erased
                async with session_factory() as db:
                    cust = await db.get(Customer, cust_id)
                    assert cust is not None
                    assert cust.name == "erased"
                    assert cust.phone == "erased"
                    assert cust.email == "erased"
                    assert cust.company == "erased"
                    assert cust.status == CustomerStatus.INACTIVE

                    addr = await db.get(Address, addr_id)
                    assert addr.address_line_1 == "erased"
                    assert addr.city == "erased"

                    lead = await db.get(Lead, lead_id)
                    assert lead.name == "erased"
                    assert lead.phone == "erased"
                    assert lead.email == "erased"

                    msg = await db.get(Message, msg_id)
                    assert msg.recipient == "erased"

                    order = await db.get(SampleOrder, order_id)
                    assert order is not None
                    assert order.customer_phone == "erased"
                    assert order.amount == Decimal("2500.00")
                    assert order.status == "completed"

                    activity = await db.get(Activity, activity_id)
                    assert activity is not None

                    log = (
                        await db.execute(
                            select(AuditLog)
                            .where(
                                AuditLog.action == "customer.erased",
                                AuditLog.entity_id == cust_id,
                            )
                            .order_by(AuditLog.created_at.desc())
                        )
                    ).scalar_one()
                    serialized = str(log.old_values) + str(log.new_values)
                    assert original_name not in serialized
                    assert original_phone not in serialized
                    assert original_email not in serialized
                    assert original_company not in serialized

                # Idempotent re-erase
                resp_again = await client.post(
                    f"/api/customers/{cust_id}/erase",
                    json={},
                    headers=admin_headers,
                )
                assert resp_again.status_code == 200
                assert resp_again.json()["already_erased"] is True
            finally:
                async with session_factory() as db:
                    if activity_id:
                        await db.execute(
                            delete(Activity).where(Activity.id == activity_id)
                        )
                    if msg_id:
                        await db.execute(
                            delete(Message).where(Message.id == msg_id)
                        )
                    if order_id:
                        await db.execute(
                            delete(SampleOrder).where(SampleOrder.id == order_id)
                        )
                    if camp_id:
                        await db.execute(
                            delete(Campaign).where(Campaign.id == camp_id)
                        )
                    if tpl_id:
                        await db.execute(
                            delete(Template).where(Template.id == tpl_id)
                        )
                    if seg_id:
                        await db.execute(
                            delete(Segment).where(Segment.id == seg_id)
                        )
                    if lead_id:
                        await db.execute(delete(Lead).where(Lead.id == lead_id))
                    if addr_id:
                        await db.execute(
                            delete(Address).where(Address.id == addr_id)
                        )
                    if user_ids:
                        await db.execute(
                            delete(AuditLog).where(AuditLog.user_id.in_(user_ids))
                        )
                        await db.execute(
                            delete(RefreshToken).where(
                                RefreshToken.user_id.in_(user_ids)
                            )
                        )
                    if cust_id:
                        await db.execute(
                            delete(Customer).where(Customer.id == cust_id)
                        )
                    if user_ids:
                        await db.execute(
                            delete(User).where(User.id.in_(user_ids))
                        )
                    await db.commit()

    asyncio.run(run())
