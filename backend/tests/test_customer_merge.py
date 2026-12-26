import asyncio
import random
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.config import settings
from app.core.security import hash_password
from app.database import Base, get_db
from app.main import app
from app.models.activity import Activity, ActivityType
from app.models.campaign import Campaign, Message, Segment, Template
from app.models.complaint import Complaint, ComplaintStatus, ComplaintUrgency
from app.models.customer import (
    Customer,
    CustomerPriority,
    CustomerSource,
    CustomerStatus,
)
from app.models.customer_details import Address, CustomerTag, Tag
from app.models.follow_up import FollowUp
from app.models.lead import Lead, LeadStage
from app.models.sample_order import SampleOrder
from app.models.system import AuditLog, RefreshToken
from app.models.user import User, UserRole
from app.schemas.customer import CustomerMergeRequest
from app.services.customer_service import merge_customers

TEST_PASSWORD = "SwiftTest@2026!"


def _random_phone(used: set[str]) -> str:
    while True:
        p = f"+9195{random.randint(10_000_000, 99_999_999)}"
        if p not in used:
            used.add(p)
            return p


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


async def _login(client: httpx.AsyncClient, email: str) -> dict:
    resp = await client.post(
        "/api/auth/login", json={"email": email, "password": TEST_PASSWORD}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_duplicate_detection_merge_conflicts_sample_orders_and_audit():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        mgr_email = f"mrg-mgr-{suffix}@swift.example"
        agt_email = f"mrg-agt-{suffix}@swift.example"
        used_phones: set[str] = set()
        now = datetime.now(timezone.utc)

        src_id, tgt_id, child_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        src_phone = _random_phone(used_phones)
        tgt_phone = _random_phone(used_phones)
        child_phone = _random_phone(used_phones)

        shared_tag_id, src_only_tag_id = uuid.uuid4(), uuid.uuid4()
        seg_id, tpl_id = uuid.uuid4(), uuid.uuid4()
        shared_camp_id, src_only_camp_id = uuid.uuid4(), uuid.uuid4()
        src_order_id, tgt_order_id = uuid.uuid4(), uuid.uuid4()
        act_id, fu_id, comp_id, lead_id = (
            uuid.uuid4(),
            uuid.uuid4(),
            uuid.uuid4(),
            uuid.uuid4(),
        )
        src_addr_id, tgt_addr_id = uuid.uuid4(), uuid.uuid4()
        msg_shared_src, msg_shared_tgt, msg_unique_src = (
            uuid.uuid4(),
            uuid.uuid4(),
            uuid.uuid4(),
        )

        async with _test_client_with_clean_db() as (client, session_factory):
            mgr_id = await _create_user(session_factory, mgr_email, UserRole.MANAGER)
            agt_id = await _create_user(session_factory, agt_email, UserRole.AGENT)

            async with session_factory() as session:
                dup_name = f"Duplicate Cargo {suffix}"
                dup_email = f"dup-{suffix}@example.com"
                session.add_all(
                    [
                        Customer(
                            id=tgt_id,
                            name=dup_name,
                            phone=tgt_phone,
                            email=dup_email,
                            company=None,
                            source=CustomerSource.WEBSITE,
                            status=CustomerStatus.ACTIVE,
                            priority=CustomerPriority.HIGH,
                            owner_id=mgr_id,
                            last_contact_at=now - timedelta(days=5),
                            version=1,
                        ),
                        Customer(
                            id=src_id,
                            name=dup_name,
                            phone=src_phone,
                            email=dup_email,
                            company=f"MergedCo {suffix}",
                            source=CustomerSource.CALL,
                            status=CustomerStatus.ACTIVE,
                            priority=CustomerPriority.NORMAL,
                            owner_id=mgr_id,
                            last_contact_at=now - timedelta(days=1),
                            version=1,
                        ),
                        Customer(
                            id=child_id,
                            name=f"Old Child {suffix}",
                            phone=child_phone,
                            source=CustomerSource.OTHER,
                            status=CustomerStatus.INACTIVE,
                            merged_into_id=src_id,
                            version=1,
                        ),
                        Tag(id=shared_tag_id, name=f"Shared-{suffix}"),
                        Tag(id=src_only_tag_id, name=f"OnlySrc-{suffix}"),
                        Segment(
                            id=seg_id,
                            name=f"Seg-{suffix}",
                            filters={},
                            created_by=mgr_id,
                        ),
                        Template(
                            id=tpl_id,
                            name=f"Tpl-{suffix}",
                            channel="email",
                            body="Hello",
                            created_by=mgr_id,
                        ),
                    ]
                )
                await session.flush()

                session.add_all(
                    [
                        Campaign(
                            id=shared_camp_id,
                            name=f"CampShared-{suffix}",
                            segment_id=seg_id,
                            template_id=tpl_id,
                            created_by=mgr_id,
                        ),
                        Campaign(
                            id=src_only_camp_id,
                            name=f"CampOnlySrc-{suffix}",
                            segment_id=seg_id,
                            template_id=tpl_id,
                            created_by=mgr_id,
                        ),
                        CustomerTag(customer_id=tgt_id, tag_id=shared_tag_id),
                        CustomerTag(customer_id=src_id, tag_id=shared_tag_id),
                        CustomerTag(customer_id=src_id, tag_id=src_only_tag_id),
                        Address(
                            id=tgt_addr_id,
                            customer_id=tgt_id,
                            address_line_1="Target Primary",
                            city="Mumbai",
                            country="India",
                            is_primary=True,
                        ),
                        Address(
                            id=src_addr_id,
                            customer_id=src_id,
                            address_line_1="Source Primary",
                            city="Pune",
                            country="India",
                            is_primary=True,
                        ),
                        Activity(
                            id=act_id,
                            customer_id=src_id,
                            user_id=mgr_id,
                            type=ActivityType.CALL,
                            title="Source call",
                            happened_at=now - timedelta(days=1),
                        ),
                        FollowUp(
                            id=fu_id,
                            customer_id=src_id,
                            owner_id=mgr_id,
                            type="call",
                            due_at=now + timedelta(days=3),
                        ),
                        Complaint(
                            id=comp_id,
                            number=f"CMP-MRG-{suffix}",
                            customer_id=src_id,
                            category="Delay",
                            description="Test delay",
                            urgency=ComplaintUrgency.MEDIUM,
                            status=ComplaintStatus.OPEN,
                            owner_id=mgr_id,
                            first_response_due=now + timedelta(hours=8),
                            resolve_due=now + timedelta(hours=72),
                            breached=False,
                        ),
                        Lead(
                            id=lead_id,
                            name=f"Lead-{suffix}",
                            phone=src_phone,
                            source=CustomerSource.CALL,
                            stage=LeadStage.WON,
                            customer_id=src_id,
                        ),
                        SampleOrder(
                            id=tgt_order_id,
                            customer_phone=tgt_phone,
                            number=f"ORD-TGT-{suffix}",
                            amount=Decimal("1000.00"),
                            status="delivered",
                            date=date.today(),
                        ),
                        SampleOrder(
                            id=src_order_id,
                            customer_phone=src_phone,
                            number=f"ORD-SRC-{suffix}",
                            amount=Decimal("2500.00"),
                            status="confirmed",
                            date=date.today(),
                        ),
                    ]
                )
                await session.flush()

                session.add_all(
                    [
                        Message(
                            id=msg_shared_tgt,
                            campaign_id=shared_camp_id,
                            customer_id=tgt_id,
                            recipient=tgt_phone,
                            body="Target msg",
                        ),
                        Message(
                            id=msg_shared_src,
                            campaign_id=shared_camp_id,
                            customer_id=src_id,
                            recipient=src_phone,
                            body="Source dup msg",
                        ),
                        Message(
                            id=msg_unique_src,
                            campaign_id=src_only_camp_id,
                            customer_id=src_id,
                            recipient=src_phone,
                            body="Source unique msg",
                        ),
                    ]
                )
                await session.commit()

            try:
                mgr_tok = await _login(client, mgr_email)
                agt_tok = await _login(client, agt_email)
                mgr_hdr = {"Authorization": f"Bearer {mgr_tok['access_token']}"}
                agt_hdr = {"Authorization": f"Bearer {agt_tok['access_token']}"}

                # Agent receives 403 on duplicate detection and merge
                assert (
                    await client.get("/api/customers/duplicates", headers=agt_hdr)
                ).status_code == 403
                assert (
                    await client.post(
                        "/api/customers/merge",
                        headers=agt_hdr,
                        json={
                            "source_customer_id": str(src_id),
                            "target_customer_id": str(tgt_id),
                        },
                    )
                ).status_code == 403

                # Duplicate detection finds (src, tgt) once with email & name reasons
                dup_resp = await client.get(
                    "/api/customers/duplicates",
                    headers=mgr_hdr,
                    params={"page_size": 100},
                )
                assert dup_resp.status_code == 200, dup_resp.text
                matching_pairs = [
                    p
                    for p in dup_resp.json()["items"]
                    if {p["customer_a"]["id"], p["customer_b"]["id"]}
                    == {str(src_id), str(tgt_id)}
                ]
                assert len(matching_pairs) == 1
                assert "email" in matching_pairs[0]["match_reasons"]
                assert "name" in matching_pairs[0]["match_reasons"]

                # Self-merge rejected (400)
                self_resp = await client.post(
                    "/api/customers/merge",
                    headers=mgr_hdr,
                    json={
                        "source_customer_id": str(tgt_id),
                        "target_customer_id": str(tgt_id),
                    },
                )
                assert self_resp.status_code == 400

                # Successful merge
                merge_resp = await client.post(
                    "/api/customers/merge",
                    headers=mgr_hdr,
                    json={
                        "source_customer_id": str(src_id),
                        "target_customer_id": str(tgt_id),
                        "source_version": 1,
                        "target_version": 1,
                    },
                )
                assert merge_resp.status_code == 200, merge_resp.text
                merge_data = merge_resp.json()
                counts = merge_data["reassigned_counts"]
                assert counts["activities"] == 1
                assert counts["follow_ups"] == 1
                assert counts["complaints"] == 1
                assert counts["addresses"] == 1
                assert counts["customer_tags"] == 1  # only non-conflicting tag
                assert counts["leads"] == 1
                assert counts["messages"] == 1  # only non-conflicting campaign message
                assert counts["merged_children"] == 1
                assert counts["sample_orders"] == 1

                # Re-merging already-merged source rejected (409)
                remerge_resp = await client.post(
                    "/api/customers/merge",
                    headers=mgr_hdr,
                    json={
                        "source_customer_id": str(src_id),
                        "target_customer_id": str(tgt_id),
                    },
                )
                assert remerge_resp.status_code == 409

                # Verify target profile shows combined history and sample orders
                prof = (
                    await client.get(
                        f"/api/customers/{tgt_id}/profile", headers=mgr_hdr
                    )
                ).json()
                assert prof["customer"]["company"] == f"MergedCo {suffix}"
                assert len(prof["sample_orders"]) == 2
                assert Decimal(str(prof["total_sample_order_value"])) == Decimal(
                    "3500.00"
                )
                primary_addresses = [
                    a for a in prof["addresses"] if a["is_primary"]
                ]
                assert len(primary_addresses) == 1

                # Verify audit log contains both customer IDs
                async with session_factory() as session:
                    audit = await session.scalar(
                        select(AuditLog).where(
                            AuditLog.action == "customer.merged",
                            AuditLog.entity_id == tgt_id,
                        )
                    )
                    assert audit is not None
                    assert audit.new_values["source_customer_id"] == str(src_id)
                    assert audit.new_values["target_customer_id"] == str(tgt_id)

                    src_row = await session.get(Customer, src_id)
                    assert src_row.merged_into_id == tgt_id
                    assert src_row.status == CustomerStatus.INACTIVE

                    child_row = await session.get(Customer, child_id)
                    assert child_row.merged_into_id == tgt_id
            finally:
                async with session_factory() as session:
                    await session.execute(
                        delete(Message).where(
                            Message.campaign_id.in_(
                                [shared_camp_id, src_only_camp_id]
                            )
                        )
                    )
                    await session.execute(
                        delete(Campaign).where(
                            Campaign.id.in_([shared_camp_id, src_only_camp_id])
                        )
                    )
                    await session.execute(delete(Template).where(Template.id == tpl_id))
                    await session.execute(delete(Segment).where(Segment.id == seg_id))
                    await session.execute(
                        delete(SampleOrder).where(
                            SampleOrder.id.in_([src_order_id, tgt_order_id])
                        )
                    )
                    await session.execute(delete(Lead).where(Lead.id == lead_id))
                    await session.execute(
                        delete(Complaint).where(Complaint.id == comp_id)
                    )
                    await session.execute(delete(FollowUp).where(FollowUp.id == fu_id))
                    await session.execute(delete(Activity).where(Activity.id == act_id))
                    await session.execute(
                        delete(Address).where(
                            Address.id.in_([src_addr_id, tgt_addr_id])
                        )
                    )
                    await session.execute(
                        delete(CustomerTag).where(
                            CustomerTag.tag_id.in_([shared_tag_id, src_only_tag_id])
                        )
                    )
                    await session.execute(
                        delete(Tag).where(Tag.id.in_([shared_tag_id, src_only_tag_id]))
                    )
                    await session.execute(
                        delete(AuditLog).where(
                            AuditLog.entity_id.in_([src_id, tgt_id, child_id])
                        )
                    )
                    await session.execute(
                        delete(Customer).where(Customer.id == child_id)
                    )
                    await session.execute(
                        delete(Customer).where(Customer.id == src_id)
                    )
                    await session.execute(
                        delete(Customer).where(Customer.id == tgt_id)
                    )
                    await session.execute(
                        delete(AuditLog).where(
                            AuditLog.user_id.in_([mgr_id, agt_id])
                        )
                    )
                    await session.execute(
                        delete(RefreshToken).where(
                            RefreshToken.user_id.in_([mgr_id, agt_id])
                        )
                    )
                    await session.execute(
                        delete(User).where(User.id.in_([mgr_id, agt_id]))
                    )
                    await session.commit()

    asyncio.run(scenario())


def test_merge_rolls_back_all_changes_on_forced_failure():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        mgr_email = f"rb-mgr-{suffix}@swift.example"
        used: set[str] = set()
        src_id, tgt_id = uuid.uuid4(), uuid.uuid4()
        act_id = uuid.uuid4()

        async with _test_client_with_clean_db() as (_client, session_factory):
            mgr_id = await _create_user(session_factory, mgr_email, UserRole.MANAGER)
            async with session_factory() as session:
                actor = await session.get(User, mgr_id)
                session.add_all(
                    [
                        Customer(
                            id=tgt_id,
                            name=f"RB Target {suffix}",
                            phone=_random_phone(used),
                            source=CustomerSource.WEBSITE,
                            status=CustomerStatus.ACTIVE,
                            owner_id=mgr_id,
                            version=1,
                        ),
                        Customer(
                            id=src_id,
                            name=f"RB Source {suffix}",
                            phone=_random_phone(used),
                            source=CustomerSource.CALL,
                            status=CustomerStatus.ACTIVE,
                            owner_id=mgr_id,
                            version=1,
                        ),
                    ]
                )
                await session.flush()
                session.add(
                    Activity(
                        id=act_id,
                        customer_id=src_id,
                        user_id=mgr_id,
                        type=ActivityType.NOTE,
                        title="Should stay on source",
                    )
                )
                await session.commit()

            try:
                async with session_factory() as session:
                    actor = await session.get(User, mgr_id)
                    with patch(
                        "app.services.customer_service.record_audit_log",
                        side_effect=RuntimeError("Forced audit failure"),
                    ):
                        with pytest.raises(RuntimeError, match="Forced audit failure"):
                            await merge_customers(
                                session,
                                CustomerMergeRequest(
                                    source_customer_id=src_id,
                                    target_customer_id=tgt_id,
                                ),
                                actor,
                            )

                # Confirm zero partial changes persisted
                async with session_factory() as session:
                    act = await session.get(Activity, act_id)
                    src = await session.get(Customer, src_id)
                    assert act.customer_id == src_id
                    assert src.merged_into_id is None
                    assert src.status == CustomerStatus.ACTIVE
            finally:
                async with session_factory() as session:
                    await session.execute(delete(Activity).where(Activity.id == act_id))
                    await session.execute(
                        delete(Customer).where(Customer.id.in_([src_id, tgt_id]))
                    )
                    await session.execute(
                        delete(RefreshToken).where(RefreshToken.user_id == mgr_id)
                    )
                    await session.execute(delete(User).where(User.id == mgr_id))
                    await session.commit()

    asyncio.run(scenario())


def test_duplicate_detection_email_name_both_pagination_and_merged_excluded():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        mgr_email = f"opt-mgr-{suffix}@swift.example"
        used: set[str] = set()

        e1, e2 = uuid.uuid4(), uuid.uuid4()
        n1, n2 = uuid.uuid4(), uuid.uuid4()
        b1, b2 = uuid.uuid4(), uuid.uuid4()
        m1 = uuid.uuid4()

        async with _test_client_with_clean_db() as (client, session_factory):
            mgr_id = await _create_user(session_factory, mgr_email, UserRole.MANAGER)
            async with session_factory() as session:
                session.add_all(
                    [
                        Customer(
                            id=e1,
                            name=f"EmailOne {suffix}",
                            phone=_random_phone(used),
                            email=f"shared-{suffix}@example.com",
                            source=CustomerSource.WEBSITE,
                            status=CustomerStatus.ACTIVE,
                            owner_id=mgr_id,
                            version=1,
                        ),
                        Customer(
                            id=e2,
                            name=f"EmailTwo {suffix}",
                            phone=_random_phone(used),
                            email=f"SHARED-{suffix}@example.com",
                            source=CustomerSource.CALL,
                            status=CustomerStatus.ACTIVE,
                            owner_id=mgr_id,
                            version=1,
                        ),
                        Customer(
                            id=n1,
                            name=f"Same Name {suffix}",
                            phone=_random_phone(used),
                            email=f"n1-{suffix}@example.com",
                            source=CustomerSource.WEBSITE,
                            status=CustomerStatus.ACTIVE,
                            owner_id=mgr_id,
                            version=1,
                        ),
                        Customer(
                            id=n2,
                            name=f"  same name {suffix}  ",
                            phone=_random_phone(used),
                            email=f"n2-{suffix}@example.com",
                            source=CustomerSource.CALL,
                            status=CustomerStatus.ACTIVE,
                            owner_id=mgr_id,
                            version=1,
                        ),
                        Customer(
                            id=b1,
                            name=f"Both Match {suffix}",
                            phone=_random_phone(used),
                            email=f"both-{suffix}@example.com",
                            source=CustomerSource.WEBSITE,
                            status=CustomerStatus.ACTIVE,
                            owner_id=mgr_id,
                            version=1,
                        ),
                        Customer(
                            id=b2,
                            name=f"both match {suffix}",
                            phone=_random_phone(used),
                            email=f"BOTH-{suffix}@example.com",
                            source=CustomerSource.CALL,
                            status=CustomerStatus.ACTIVE,
                            owner_id=mgr_id,
                            version=1,
                        ),
                        # Already-merged record sharing email & name must be excluded
                        Customer(
                            id=m1,
                            name=f"Both Match {suffix}",
                            phone=_random_phone(used),
                            email=f"both-{suffix}@example.com",
                            source=CustomerSource.OTHER,
                            status=CustomerStatus.INACTIVE,
                            merged_into_id=b1,
                            owner_id=mgr_id,
                            version=1,
                        ),
                    ]
                )
                await session.commit()

            try:
                tok = await _login(client, mgr_email)
                hdr = {"Authorization": f"Bearer {tok['access_token']}"}

                resp = await client.get(
                    "/api/customers/duplicates",
                    headers=hdr,
                    params={"page": 1, "page_size": 100},
                )
                assert resp.status_code == 200, resp.text
                data = resp.json()

                assert data["page"] == 1
                assert data["page_size"] == 100
                assert data["pages"] >= 1
                assert data["total"] >= 3

                def find_pair(id_x, id_y):
                    target_set = {str(id_x), str(id_y)}
                    return [
                        p
                        for p in data["items"]
                        if {p["customer_a"]["id"], p["customer_b"]["id"]} == target_set
                    ]

                email_matches = find_pair(e1, e2)
                assert len(email_matches) == 1
                assert email_matches[0]["match_reasons"] == ["email"]

                name_matches = find_pair(n1, n2)
                assert len(name_matches) == 1
                assert name_matches[0]["match_reasons"] == ["name"]

                both_matches = find_pair(b1, b2)
                assert len(both_matches) == 1
                assert set(both_matches[0]["match_reasons"]) == {"email", "name"}

                # Already-merged customer must never appear in any pair
                assert all(
                    str(m1) not in {p["customer_a"]["id"], p["customer_b"]["id"]}
                    for p in data["items"]
                )
            finally:
                async with session_factory() as session:
                    await session.execute(
                        delete(Customer).where(Customer.id == m1)
                    )
                    await session.execute(
                        delete(Customer).where(
                            Customer.id.in_([e1, e2, n1, n2, b1, b2])
                        )
                    )
                    await session.execute(
                        delete(RefreshToken).where(RefreshToken.user_id == mgr_id)
                    )
                    await session.execute(delete(User).where(User.id == mgr_id))
                    await session.commit()

    asyncio.run(scenario())
