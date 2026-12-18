import asyncio
import random
import uuid
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.config import settings
from app.core.security import hash_password
from app.database import Base, get_db
from app.main import app
from app.models.customer import Customer, CustomerSource, CustomerStatus
from app.models.system import AuditLog, RefreshToken
from app.models.user import User, UserRole
from app.schemas.customer import CustomerUpdateRequest
from app.services.customer_service import update_customer
from app.utils.phone import normalize_phone_number

TEST_PASSWORD = "SwiftTest@2026!"


def _random_indian_10_digits() -> str:
    # Starts with 98/97 so it never collides with seed.py's +919000xxxxxx range
    return f"98{random.randint(10_000_000, 99_999_999)}"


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


async def _cleanup_customer_test_data(
    session_factory,
    *,
    customer_ids: list[uuid.UUID],
    user_ids: list[uuid.UUID],
) -> None:
    async with session_factory() as session:
        if customer_ids:
            await session.execute(
                delete(AuditLog).where(AuditLog.entity_id.in_(customer_ids))
            )
            await session.execute(
                delete(Customer).where(Customer.id.in_(customer_ids))
            )
        if user_ids:
            await session.execute(
                delete(AuditLog).where(
                    (AuditLog.user_id.in_(user_ids))
                    | (AuditLog.entity_id.in_(user_ids))
                )
            )
            await session.execute(
                delete(RefreshToken).where(RefreshToken.user_id.in_(user_ids))
            )
            await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()


async def _login(
    client: httpx.AsyncClient, email: str, password: str = TEST_PASSWORD
) -> dict:
    response = await client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_phone_normalization_rules():
    assert normalize_phone_number("98765 43210") == "+919876543210"
    assert normalize_phone_number("+91-98765-43210") == "+919876543210"
    assert normalize_phone_number("098765 43210") == "+919876543210"
    assert normalize_phone_number("91-98765-43210") == "+919876543210"
    assert normalize_phone_number("0091 98765 43210") == "+919876543210"
    assert normalize_phone_number("+1 (415) 555-2671") == "+14155552671"
    assert normalize_phone_number("415 555 2671", "+1") == "+14155552671"

    for invalid in ("", "12345", "abcde12345", "+0123456789", "987+6543210"):
        with pytest.raises(ValueError):
            normalize_phone_number(invalid)


def test_customer_create_update_duplicate_phone_and_audit():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        mgr_email = f"cust-mgr-{suffix}@swift.example"
        digits_a = _random_indian_10_digits()
        digits_b = _random_indian_10_digits()
        while digits_b == digits_a:
            digits_b = _random_indian_10_digits()

        spaced_phone = f"{digits_a[:5]} {digits_a[5:]}"
        dashed_same_phone = f"+91-{digits_a[:5]}-{digits_a[5:]}"
        leading_zero_same_phone = f"0{digits_a}"

        async with _test_client_with_clean_db() as (client, session_factory):
            mgr_id = await _create_user(session_factory, mgr_email, UserRole.MANAGER)
            user_ids = [mgr_id]
            customer_ids: list[uuid.UUID] = []

            try:
                tok = await _login(client, mgr_email)
                hdr = {"Authorization": f"Bearer {tok['access_token']}"}

                # Required field validation
                missing_resp = await client.post(
                    "/api/customers",
                    headers=hdr,
                    json={"name": "A"},
                )
                assert missing_resp.status_code == 422

                # Invalid phone number rejected
                bad_phone_resp = await client.post(
                    "/api/customers",
                    headers=hdr,
                    json={
                        "name": "Invalid Phone Co",
                        "phone": "12345",
                        "source": "website",
                    },
                )
                assert bad_phone_resp.status_code == 422

                # Successful creation with phone normalization
                create_resp = await client.post(
                    "/api/customers",
                    headers=hdr,
                    json={
                        "name": "  Apex Freight Ltd  ",
                        "phone": spaced_phone,
                        "email": f"INFO-{suffix}@ApexFreight.example",
                        "company": "Apex Freight",
                        "source": "website",
                    },
                )
                assert create_resp.status_code == 201, create_resp.text
                created = create_resp.json()
                customer_id = uuid.UUID(created["id"])
                customer_ids.append(customer_id)

                assert created["name"] == "Apex Freight Ltd"
                assert created["phone"] == f"+91{digits_a}"
                assert created["email"] == f"info-{suffix}@apexfreight.example"
                assert created["version"] == 1
                assert created["owner_id"] == str(mgr_id)

                # Duplicate normalized phone rejected with 409
                for dup_phone in (dashed_same_phone, leading_zero_same_phone):
                    dup_resp = await client.post(
                        "/api/customers",
                        headers=hdr,
                        json={
                            "name": "Duplicate Freight",
                            "phone": dup_phone,
                            "source": "call",
                        },
                    )
                    assert dup_resp.status_code == 409

                # Create second customer to verify duplicate phone check on update
                second_resp = await client.post(
                    "/api/customers",
                    headers=hdr,
                    json={
                        "name": "Beta Logistics",
                        "phone": digits_b,
                        "source": "referral",
                    },
                )
                assert second_resp.status_code == 201
                second = second_resp.json()
                customer_ids.append(uuid.UUID(second["id"]))

                dup_update = await client.patch(
                    f"/api/customers/{second['id']}",
                    headers=hdr,
                    json={"version": second["version"], "phone": dashed_same_phone},
                )
                assert dup_update.status_code == 409

                # Successful update bumps version and writes audit log
                update_resp = await client.patch(
                    f"/api/customers/{customer_id}",
                    headers=hdr,
                    json={
                        "version": 1,
                        "name": "Apex Global Freight",
                        "priority": "high",
                        "company": "Apex Global",
                    },
                )
                assert update_resp.status_code == 200, update_resp.text
                updated = update_resp.json()
                assert updated["name"] == "Apex Global Freight"
                assert updated["priority"] == "high"
                assert updated["version"] == 2

                # Verify audit logs for create and update
                audit_resp = await client.get(
                    "/api/audit-logs",
                    headers=hdr,
                    params={"entity_type": "customer", "user_id": str(mgr_id)},
                )
                assert audit_resp.status_code == 200
                items = [
                    item
                    for item in audit_resp.json()["items"]
                    if item["entity_id"] == str(customer_id)
                ]
                assert len(items) == 2
                assert items[0]["action"] == "customer.updated"
                assert items[0]["old_values"]["name"] == "Apex Freight Ltd"
                assert items[0]["new_values"]["name"] == "Apex Global Freight"
                assert items[0]["new_values"]["priority"] == "high"
                assert items[1]["action"] == "customer.created"
                assert items[1]["new_values"]["phone"] == f"+91{digits_a}"
            finally:
                await _cleanup_customer_test_data(
                    session_factory,
                    customer_ids=customer_ids,
                    user_ids=user_ids,
                )

    asyncio.run(scenario())


def test_customer_concurrent_update_conflict_409():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        admin_email = f"occ-adm-{suffix}@swift.example"
        mgr_email = f"occ-mgr-{suffix}@swift.example"
        digits = _random_indian_10_digits()

        async with _test_client_with_clean_db() as (client, session_factory):
            admin_id = await _create_user(session_factory, admin_email, UserRole.ADMIN)
            mgr_id = await _create_user(session_factory, mgr_email, UserRole.MANAGER)
            customer_ids: list[uuid.UUID] = []

            try:
                adm_tok = await _login(client, admin_email)
                mgr_tok = await _login(client, mgr_email)
                adm_hdr = {"Authorization": f"Bearer {adm_tok['access_token']}"}
                mgr_hdr = {"Authorization": f"Bearer {mgr_tok['access_token']}"}

                create_resp = await client.post(
                    "/api/customers",
                    headers=adm_hdr,
                    json={
                        "name": "Concurrent Cargo",
                        "phone": digits,
                        "source": "call",
                    },
                )
                assert create_resp.status_code == 201
                customer_id = uuid.UUID(create_resp.json()["id"])
                customer_ids.append(customer_id)

                # Two users read version 1
                read_a = (
                    await client.get(f"/api/customers/{customer_id}", headers=adm_hdr)
                ).json()
                read_b = (
                    await client.get(f"/api/customers/{customer_id}", headers=mgr_hdr)
                ).json()
                assert read_a["version"] == 1
                assert read_b["version"] == 1

                # User A commits update -> version becomes 2
                ok_update = await client.patch(
                    f"/api/customers/{customer_id}",
                    headers=adm_hdr,
                    json={
                        "version": read_a["version"],
                        "name": "Concurrent Cargo Updated By A",
                    },
                )
                assert ok_update.status_code == 200
                assert ok_update.json()["version"] == 2

                # User B submits stale version 1 -> rejected with 409 Conflict
                stale_update = await client.patch(
                    f"/api/customers/{customer_id}",
                    headers=mgr_hdr,
                    json={
                        "version": read_b["version"],
                        "name": "Stale Overwrite By B",
                    },
                )
                assert stale_update.status_code == 409

                # Verify User A's data was NOT overwritten and no stale audit exists
                latest = (
                    await client.get(f"/api/customers/{customer_id}", headers=adm_hdr)
                ).json()
                assert latest["name"] == "Concurrent Cargo Updated By A"
                assert latest["version"] == 2

                async with session_factory() as session:
                    audit_count = int(
                        await session.scalar(
                            select(func.count())
                            .select_from(AuditLog)
                            .where(AuditLog.entity_id == customer_id)
                        )
                        or 0
                    )
                assert audit_count == 2  # only create + User A update
            finally:
                await _cleanup_customer_test_data(
                    session_factory,
                    customer_ids=customer_ids,
                    user_ids=[admin_id, mgr_id],
                )

    asyncio.run(scenario())


def test_customer_stale_data_error_rolls_back_and_returns_409():
    async def scenario():
        customer_id = uuid.uuid4()
        actor = User(
            id=uuid.uuid4(),
            email="actor@swift.example",
            password_hash="hash",
            role=UserRole.ADMIN,
            is_active=True,
        )
        customer = Customer(
            id=customer_id,
            name="Race Test",
            phone="+919876543210",
            source=CustomerSource.CALL,
            status=CustomerStatus.ACTIVE,
            version=1,
        )

        mock_db = AsyncMock(spec=AsyncSession)
        mock_db.get = AsyncMock(return_value=customer)
        mock_db.add = MagicMock()
        mock_db.commit = AsyncMock(side_effect=StaleDataError("stale"))
        mock_db.rollback = AsyncMock()

        with pytest.raises(HTTPException) as exc:
            await update_customer(
                mock_db,
                customer_id,
                CustomerUpdateRequest(version=1, name="Race New Name"),
                actor,
            )
        assert exc.value.status_code == 409
        mock_db.rollback.assert_awaited_once()

    asyncio.run(scenario())


def test_customer_auth_and_rbac_permissions():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        mgr_email = f"rbac-mgr-{suffix}@swift.example"
        agt1_email = f"rbac-agt1-{suffix}@swift.example"
        agt2_email = f"rbac-agt2-{suffix}@swift.example"
        digits1 = _random_indian_10_digits()
        digits2 = _random_indian_10_digits()
        while digits2 == digits1:
            digits2 = _random_indian_10_digits()

        async with _test_client_with_clean_db() as (client, session_factory):
            mgr_id = await _create_user(session_factory, mgr_email, UserRole.MANAGER)
            agt1_id = await _create_user(session_factory, agt1_email, UserRole.AGENT)
            agt2_id = await _create_user(session_factory, agt2_email, UserRole.AGENT)
            customer_ids: list[uuid.UUID] = []

            try:
                # Unauthenticated requests blocked with 401
                assert (
                    await client.post(
                        "/api/customers",
                        json={"name": "No Auth", "phone": digits1},
                    )
                ).status_code == 401

                agt1_tok = await _login(client, agt1_email)
                agt2_tok = await _login(client, agt2_email)
                mgr_tok = await _login(client, mgr_email)
                agt1_hdr = {"Authorization": f"Bearer {agt1_tok['access_token']}"}
                agt2_hdr = {"Authorization": f"Bearer {agt2_tok['access_token']}"}
                mgr_hdr = {"Authorization": f"Bearer {mgr_tok['access_token']}"}

                # Agent cannot assign customer to someone else or override priority
                assign_other = await client.post(
                    "/api/customers",
                    headers=agt1_hdr,
                    json={
                        "name": "Forbidden Assign",
                        "phone": digits1,
                        "owner_id": str(agt2_id),
                    },
                )
                assert assign_other.status_code == 403

                override_create = await client.post(
                    "/api/customers",
                    headers=agt1_hdr,
                    json={
                        "name": "Forbidden Override",
                        "phone": digits1,
                        "priority_override": True,
                    },
                )
                assert override_create.status_code == 403

                # Agent creates own customer
                own_create = await client.post(
                    "/api/customers",
                    headers=agt1_hdr,
                    json={"name": "Agent One Customer", "phone": digits1},
                )
                assert own_create.status_code == 201
                c1 = own_create.json()
                c1_id = uuid.UUID(c1["id"])
                customer_ids.append(c1_id)
                assert c1["owner_id"] == str(agt1_id)

                # Agent 1 can update own customer
                own_update = await client.patch(
                    f"/api/customers/{c1_id}",
                    headers=agt1_hdr,
                    json={"version": 1, "company": "Agent One Co"},
                )
                assert own_update.status_code == 200

                # Agent 2 cannot update Agent 1's customer (403)
                other_agent_update = await client.patch(
                    f"/api/customers/{c1_id}",
                    headers=agt2_hdr,
                    json={"version": 2, "company": "Hijacked"},
                )
                assert other_agent_update.status_code == 403

                # Manager can update any customer and assign owner / priority_override
                mgr_update = await client.patch(
                    f"/api/customers/{c1_id}",
                    headers=mgr_hdr,
                    json={
                        "version": 2,
                        "owner_id": str(agt2_id),
                        "priority": "vip",
                        "priority_override": True,
                    },
                )
                assert mgr_update.status_code == 200
                assert mgr_update.json()["owner_id"] == str(agt2_id)
                assert mgr_update.json()["priority_override"] is True

                # Manager can create customer assigned to Agent 1
                mgr_create = await client.post(
                    "/api/customers",
                    headers=mgr_hdr,
                    json={
                        "name": "Manager Assigned",
                        "phone": digits2,
                        "owner_id": str(agt1_id),
                    },
                )
                assert mgr_create.status_code == 201
                customer_ids.append(uuid.UUID(mgr_create.json()["id"]))
            finally:
                await _cleanup_customer_test_data(
                    session_factory,
                    customer_ids=customer_ids,
                    user_ids=[mgr_id, agt1_id, agt2_id],
                )

    asyncio.run(scenario())
