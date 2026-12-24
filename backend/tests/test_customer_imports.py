import asyncio
import csv
import io
import random
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.config import settings
from app.core.security import hash_password
from app.database import Base, get_db
from app.main import app
from app.models.customer import Customer, CustomerSource, CustomerStatus
from app.models.system import AuditLog, ImportJob, RefreshToken
from app.models.user import User, UserRole
from app.services import customer_import_service

TEST_PASSWORD = "SwiftTest@2026!"


def _random_indian_10_digits() -> str:
    return f"96{random.randint(10_000_000, 99_999_999)}"


@asynccontextmanager
async def _test_client_with_clean_db():
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )

    async def override_get_db():
        async with session_factory() as session:
            yield session

    original_session_local = customer_import_service.AsyncSessionLocal
    customer_import_service.AsyncSessionLocal = session_factory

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
        customer_import_service.AsyncSessionLocal = original_session_local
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


def _build_csv(headers: list[str], rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def test_import_preview_full_validation_background_dedup_and_errors():
    async def scenario():
        suffix = uuid.uuid4().hex[:8]
        mgr_email = f"imp-mgr-{suffix}@swift.example"
        agt_email = f"imp-agt-{suffix}@swift.example"

        used_phones: set[str] = set()

        def next_digits() -> str:
            while True:
                d = _random_indian_10_digits()
                if d not in used_phones:
                    used_phones.add(d)
                    return d

        existing_digits = next_digits()
        valid_digits = [next_digits() for _ in range(22)]

        # 25 rows total:
        # - 21 valid unique rows
        # - 1 valid row whose phone will be duplicated later in file
        # - 1 in-file duplicate (formatted differently)
        # - 1 duplicate against existing active customer
        # - 1 invalid phone row (at row index 25, beyond preview limit of 20!)
        csv_rows = [
            [f"Customer {i} {suffix}", valid_digits[i], f"c{i}-{suffix}@example.com"]
            for i in range(21)
        ]
        dup_target = valid_digits[21]
        csv_rows.append([f"Dup Orig {suffix}", dup_target, f"d1-{suffix}@example.com"])
        csv_rows.append(
            [
                f"Dup InFile {suffix}",
                f"+91-{dup_target[:5]}-{dup_target[5:]}",
                f"d2-{suffix}@example.com",
            ]
        )
        csv_rows.append(
            [f"Dup Existing {suffix}", existing_digits, f"de-{suffix}@example.com"]
        )
        csv_rows.append([f"Bad Phone {suffix}", "12345", f"bad-{suffix}@example.com"])

        csv_bytes = _build_csv(
            ["Customer Full Name", "Mobile No", "Email Address"], csv_rows
        )

        import_ids: list[uuid.UUID] = []
        existing_customer_id = uuid.uuid4()

        async with _test_client_with_clean_db() as (client, session_factory):
            mgr_id = await _create_user(session_factory, mgr_email, UserRole.MANAGER)
            agt_id = await _create_user(session_factory, agt_email, UserRole.AGENT)

            async with session_factory() as session:
                session.add(
                    Customer(
                        id=existing_customer_id,
                        name=f"Existing {suffix}",
                        phone=f"+91{existing_digits}",
                        source=CustomerSource.CALL,
                        status=CustomerStatus.ACTIVE,
                        owner_id=mgr_id,
                        version=1,
                    )
                )
                await session.commit()

            try:
                # Unauthenticated -> 401
                assert (
                    await client.get("/api/customers/imports")
                ).status_code == 401

                mgr_tok = await _login(client, mgr_email)
                agt_tok = await _login(client, agt_email)
                mgr_hdr = {"Authorization": f"Bearer {mgr_tok['access_token']}"}
                agt_hdr = {"Authorization": f"Bearer {agt_tok['access_token']}"}

                # Agent forbidden (403)
                assert (
                    await client.get("/api/customers/imports", headers=agt_hdr)
                ).status_code == 403
                assert (
                    await client.post(
                        "/api/customers/imports/preview",
                        headers=agt_hdr,
                        files={"file": ("test.csv", csv_bytes, "text/csv")},
                    )
                ).status_code == 403

                # Non-CSV file rejected (422)
                bad_ext = await client.post(
                    "/api/customers/imports/preview",
                    headers=mgr_hdr,
                    files={"file": ("notes.txt", b"hello", "text/plain")},
                )
                assert bad_ext.status_code == 422

                # > 10,000 rows rejected (422)
                too_many_rows = [
                    [f"Row {i}", f"95000{i:05d}"] for i in range(10_001)
                ]
                huge_csv = _build_csv(["name", "phone"], too_many_rows)
                too_many_resp = await client.post(
                    "/api/customers/imports/preview",
                    headers=mgr_hdr,
                    files={"file": ("huge.csv", huge_csv, "text/csv")},
                )
                assert too_many_resp.status_code == 422

                # Preview valid CSV with 25 rows (shows 20 rows, validates all 25)
                prev_resp = await client.post(
                    "/api/customers/imports/preview",
                    headers=mgr_hdr,
                    files={"file": ("customers.csv", csv_bytes, "text/csv")},
                )
                assert prev_resp.status_code == 200, prev_resp.text
                preview = prev_resp.json()
                import_id = uuid.UUID(preview["import_id"])
                import_ids.append(import_id)

                assert len(preview["preview_rows"]) == 20
                assert preview["total_rows"] == 25
                assert preview["duplicate_file_warning"] is False

                # Start import with custom column mapping
                mapping = {
                    "name": "Customer Full Name",
                    "phone": "Mobile No",
                    "email": "Email Address",
                }
                start_resp = await client.post(
                    f"/api/customers/imports/{import_id}/start",
                    headers=mgr_hdr,
                    json={"column_mapping": mapping},
                )
                assert start_resp.status_code == 202, start_resp.text

                # Verify job status & counts after background task completes
                job_resp = await client.get(
                    f"/api/customers/imports/{import_id}", headers=mgr_hdr
                )
                assert job_resp.status_code == 200
                job = job_resp.json()
                assert job["status"] == "completed_with_errors"
                assert job["total_rows"] == 25
                assert job["processed_rows"] == 25
                assert job["success_rows"] == 22  # 21 + 1st dup_target
                assert job["failed_rows"] == 3  # in-file dup + existing dup + bad phone
                assert job["error_file_available"] is True

                # Download error CSV and confirm reasons
                err_resp = await client.get(
                    f"/api/customers/imports/{import_id}/errors", headers=mgr_hdr
                )
                assert err_resp.status_code == 200
                assert "text/csv" in err_resp.headers["content-type"]
                parsed_errors = list(csv.DictReader(io.StringIO(err_resp.text)))
                assert len(parsed_errors) == 3
                reasons = " | ".join(r["error_reason"] for r in parsed_errors).lower()
                assert "duplicate" in reasons

                # Re-upload same CSV -> duplicate_file_warning is True, 0 new inserts
                prev2_resp = await client.post(
                    "/api/customers/imports/preview",
                    headers=mgr_hdr,
                    files={"file": ("customers.csv", csv_bytes, "text/csv")},
                )
                assert prev2_resp.status_code == 200
                prev2 = prev2_resp.json()
                import_id_2 = uuid.UUID(prev2["import_id"])
                import_ids.append(import_id_2)
                assert prev2["duplicate_file_warning"] is True
                assert prev2["previous_import_id"] == str(import_id)

                start2_resp = await client.post(
                    f"/api/customers/imports/{import_id_2}/start",
                    headers=mgr_hdr,
                    json={"column_mapping": mapping},
                )
                assert start2_resp.status_code == 202

                job2 = (
                    await client.get(
                        f"/api/customers/imports/{import_id_2}", headers=mgr_hdr
                    )
                ).json()
                assert job2["success_rows"] == 0
                assert job2["failed_rows"] == 25
            finally:
                for iid in import_ids:
                    for suffix_file in (f"{iid}.csv", f"{iid}_errors.csv"):
                        p = Path(settings.IMPORT_STORAGE_DIR) / suffix_file
                        if p.is_file():
                            p.unlink()

                async with session_factory() as session:
                    cust_ids = (
                        (
                            await session.execute(
                                select(Customer.id).where(
                                    Customer.owner_id.in_([mgr_id, agt_id])
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    if import_ids:
                        await session.execute(
                            delete(AuditLog).where(
                                AuditLog.entity_id.in_(import_ids)
                            )
                        )
                        await session.execute(
                            delete(ImportJob).where(ImportJob.id.in_(import_ids))
                        )
                    if cust_ids:
                        await session.execute(
                            delete(Customer).where(Customer.id.in_(cust_ids))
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
