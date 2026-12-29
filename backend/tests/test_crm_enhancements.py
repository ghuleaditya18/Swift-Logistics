import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.config import settings
from app.core.security import hash_password
from app.database import get_db
from app.main import app
from app.models.campaign import Campaign, Message, Segment, Template
from app.models.complaint import Attachment, Complaint, ComplaintComment
from app.models.customer import (
    Customer,
    CustomerPriority,
    CustomerSource,
    CustomerStatus,
)
from app.models.system import AuditLog, Notification, RefreshToken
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


async def _create_user(db: AsyncSession, role: UserRole, marker: str) -> User:
    user = User(
        email=f"enh_{role.value}_{marker}@example.com",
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


def test_notifications_complaints_sla_campaigns_and_reports():
    async def run():
        marker = uuid.uuid4().hex[:8]
        phone_in = f"+9191{uuid.uuid4().int % 10**8:08d}"
        phone_out = f"+9192{uuid.uuid4().int % 10**8:08d}"

        user_ids: list[uuid.UUID] = []
        cust_ids: list[uuid.UUID] = []
        comp_id: uuid.UUID | None = None
        seg_id: uuid.UUID | None = None
        tpl_id: uuid.UUID | None = None
        camp_id: uuid.UUID | None = None

        async with _test_context() as (client, session_factory):
            try:
                async with session_factory() as db:
                    admin = await _create_user(db, UserRole.ADMIN, marker)
                    agent = await _create_user(db, UserRole.AGENT, marker)
                    user_ids = [admin.id, agent.id]

                    c_in = Customer(
                        name=f"OptIn {marker}",
                        phone=phone_in,
                        email=f"in_{marker}@example.com",
                        company="In Co",
                        source=CustomerSource.WEBSITE,
                        status=CustomerStatus.ACTIVE,
                        priority=CustomerPriority.VIP,
                        opted_out=False,
                        owner_id=admin.id,
                    )
                    c_out = Customer(
                        name=f"OptOut {marker}",
                        phone=phone_out,
                        email=f"out_{marker}@example.com",
                        company="Out Co",
                        source=CustomerSource.WEBSITE,
                        status=CustomerStatus.ACTIVE,
                        priority=CustomerPriority.VIP,
                        opted_out=True,
                        owner_id=admin.id,
                    )
                    db.add_all([c_in, c_out])
                    await db.commit()
                    cust_ids = [c_in.id, c_out.id]

                admin_h = await _login_headers(client, admin.email)
                agent_h = await _login_headers(client, agent.email)

                # 1. Create Complaint -> auto SLA + notification to owner
                comp_resp = await client.post(
                    "/api/complaints",
                    json={
                        "customer_id": str(c_in.id),
                        "category": "Delayed Delivery",
                        "description": "Shipment delayed by 2 days",
                        "urgency": "high",
                        "owner_id": str(agent.id),
                    },
                    headers=agent_h,
                )
                assert comp_resp.status_code == 201, comp_resp.text
                comp_id = uuid.UUID(comp_resp.json()["id"])
                assert comp_resp.json()["number"].startswith("CMP-")

                # Agent sees notification
                notifs = await client.get("/api/notifications", headers=agent_h)
                assert notifs.status_code == 200
                assert notifs.json()["unread_count"] >= 1
                notif_id = notifs.json()["items"][0]["id"]

                # Mark read
                mr = await client.patch(
                    f"/api/notifications/{notif_id}/read", headers=agent_h
                )
                assert mr.status_code == 200
                assert mr.json()["is_read"] is True

                # 2. Comment + Attachment upload & download
                cm = await client.post(
                    f"/api/complaints/{comp_id}/comments",
                    json={"text": "Contacted hub manager."},
                    headers=agent_h,
                )
                assert cm.status_code == 201, cm.text

                att = await client.post(
                    f"/api/complaints/{comp_id}/attachments",
                    files={"file": ("proof.txt", b"delivery log", "text/plain")},
                    headers=agent_h,
                )
                assert att.status_code == 201, att.text
                att_id = att.json()["id"]

                dl = await client.get(
                    f"/api/complaints/{comp_id}/attachments/{att_id}",
                    headers=agent_h,
                )
                assert dl.status_code == 200
                assert dl.content == b"delivery log"

                # Word .docx & .doc uploads allowed
                docx_att = await client.post(
                    f"/api/complaints/{comp_id}/attachments",
                    files={
                        "file": (
                            "report.docx",
                            b"PK\x03\x04fake-docx",
                            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        )
                    },
                    headers=agent_h,
                )
                assert docx_att.status_code == 201, docx_att.text

                doc_att = await client.post(
                    f"/api/complaints/{comp_id}/attachments",
                    files={
                        "file": (
                            "legacy.doc",
                            b"\xd0\xcf\x11\xe0fake-doc",
                            "application/msword",
                        )
                    },
                    headers=agent_h,
                )
                assert doc_att.status_code == 201, doc_att.text

                # Unsupported attachment type rejected
                bad_att = await client.post(
                    f"/api/complaints/{comp_id}/attachments",
                    files={
                        "file": (
                            "script.exe",
                            b"MZ",
                            "application/octet-stream",
                        )
                    },
                    headers=agent_h,
                )
                assert bad_att.status_code == 400

                # Cannot delete attachment under a wrong complaint ID
                wrong_del = await client.delete(
                    f"/api/complaints/{uuid.uuid4()}/attachments/{att_id}",
                    headers=agent_h,
                )
                assert wrong_del.status_code == 404

                # Delete attachment removes DB record and file
                del_att = await client.delete(
                    f"/api/complaints/{comp_id}/attachments/{att_id}",
                    headers=agent_h,
                )
                assert del_att.status_code == 204
                dl_after = await client.get(
                    f"/api/complaints/{comp_id}/attachments/{att_id}",
                    headers=agent_h,
                )
                assert dl_after.status_code == 404

                # 3. Force overdue SLA & run sla-check
                async with session_factory() as db:
                    c_db = await db.get(Complaint, comp_id)
                    c_db.resolve_due = datetime.now(timezone.utc) - timedelta(hours=1)
                    await db.commit()

                sla = await client.post("/api/complaints/sla-check", headers=admin_h)
                assert sla.status_code == 200, sla.text
                assert sla.json()["newly_breached"] >= 1

                # 4. Segment (excludes opted_out), Template, Campaign, Outbox
                seg = await client.post(
                    "/api/segments",
                    json={
                        "name": f"Seg {marker}",
                        "filters": {"priority": "vip", "q": marker},
                    },
                    headers=admin_h,
                )
                assert seg.status_code == 201, seg.text
                seg_id = uuid.UUID(seg.json()["id"])

                prev = await client.get(
                    f"/api/segments/{seg_id}/preview", headers=admin_h
                )
                assert prev.status_code == 200
                assert prev.json()["total_matching"] == 1

                tpl = await client.post(
                    "/api/templates",
                    json={
                        "name": f"Tpl {marker}",
                        "channel": "sms",
                        "body": "Hello {{name}}, welcome!",
                    },
                    headers=admin_h,
                )
                assert tpl.status_code == 201, tpl.text
                tpl_id = uuid.UUID(tpl.json()["id"])

                camp = await client.post(
                    "/api/campaigns",
                    json={
                        "name": f"Camp {marker}",
                        "segment_id": str(seg_id),
                        "template_id": str(tpl_id),
                    },
                    headers=admin_h,
                )
                assert camp.status_code == 201, camp.text
                camp_id = uuid.UUID(camp.json()["id"])

                launch = await client.post(
                    f"/api/campaigns/{camp_id}/launch", headers=admin_h
                )
                assert launch.status_code == 200, launch.text
                assert launch.json()["queued_messages"] == 1
                assert launch.json()["delivery_mode"] == "queued_simulated"

                # Outbox lists the queued message & allows retry
                outbox = await client.get(
                    f"/api/outbox?campaign_id={camp_id}", headers=admin_h
                )
                assert outbox.status_code == 200
                assert outbox.json()["total"] == 1
                msg_id = outbox.json()["items"][0]["id"]

                retry = await client.post(
                    f"/api/outbox/{msg_id}/retry", headers=admin_h
                )
                assert retry.status_code == 200
                assert retry.json()["attempts"] == 2

                # 5. Reports RBAC + Summary + CSV export
                assert (
                    await client.get("/api/reports/summary", headers=agent_h)
                ).status_code == 403

                rep = await client.get("/api/reports/summary", headers=admin_h)
                assert rep.status_code == 200
                assert "complaints" in rep.json()
                assert "leads" in rep.json()

                exp = await client.get("/api/reports/export", headers=admin_h)
                assert exp.status_code == 200
                assert exp.headers["content-type"].startswith("text/csv")
            finally:
                async with session_factory() as db:
                    if camp_id:
                        await db.execute(
                            delete(Message).where(Message.campaign_id == camp_id)
                        )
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
                    if comp_id:
                        await db.execute(
                            delete(Attachment).where(
                                Attachment.complaint_id == comp_id
                            )
                        )
                        await db.execute(
                            delete(ComplaintComment).where(
                                ComplaintComment.complaint_id == comp_id
                            )
                        )
                        await db.execute(
                            delete(Complaint).where(Complaint.id == comp_id)
                        )
                    if user_ids:
                        await db.execute(
                            delete(Notification).where(
                                Notification.user_id.in_(user_ids)
                            )
                        )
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
