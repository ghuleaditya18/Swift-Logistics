import uuid

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.security import hash_password
from app.models import AuditLog, Driver, User
from app.models.enums import UserRole, VehicleType
from app.services.users_service import delete_user


@pytest_asyncio.fixture
async def temp_driver_user():
    engine = create_async_engine(
        settings.database_url,
        poolclass=NullPool,
        pool_pre_ping=True,
    )

    TestSessionLocal = async_sessionmaker(
        engine,
        expire_on_commit=False,
    )

    email = f"delete-test-{uuid.uuid4().hex}@example.test"
    licence_no = f"LIC-{uuid.uuid4().hex[:10].upper()}"
    user_id = None
    driver_id = None

    try:
        async with TestSessionLocal() as db:
            user = User(
                email=email,
                password_hash=hash_password("StrongTestPassword123!"),
                role=UserRole.DRIVER,
                is_active=True,
            )
            db.add(user)
            await db.flush()

            driver = Driver(
                user_id=user.id,
                licence_no=licence_no,
                vehicle_type=VehicleType.VAN,
                vehicle_no="MH01AB1234",
            )
            db.add(driver)
            await db.flush()
            driver_id = driver.id
            await db.commit()
            user_id = user.id

        yield TestSessionLocal, user_id
    finally:
        if user_id is not None:
            async with TestSessionLocal() as db:
                entity_ids = [
                    eid for eid in (user_id, driver_id) if eid is not None
                ]
                await db.execute(
                    delete(AuditLog).where(
                        or_(
                            AuditLog.entity_id.in_(entity_ids),
                            AuditLog.description.ilike(f"%{email}%"),
                        )
                    )
                )
                await db.execute(delete(User).where(User.id == user_id))
                await db.commit()

        await engine.dispose()


@pytest.mark.asyncio
async def test_delete_user_removes_user_and_cascades_driver(temp_driver_user):
    TestSessionLocal, user_id = temp_driver_user

    async with TestSessionLocal() as db:
        result = await delete_user(db=db, user_id=user_id)
        assert result == {"message": "User deleted successfully."}

    async with TestSessionLocal() as db:
        remaining_user = await db.scalar(
            select(User).where(User.id == user_id)
        )
        remaining_driver = await db.scalar(
            select(Driver).where(Driver.user_id == user_id)
        )
        assert remaining_user is None
        assert remaining_driver is None


@pytest.mark.asyncio
async def test_delete_nonexistent_user_raises_404():
    engine = create_async_engine(
        settings.database_url,
        poolclass=NullPool,
        pool_pre_ping=True,
    )

    TestSessionLocal = async_sessionmaker(
        engine,
        expire_on_commit=False,
    )

    try:
        async with TestSessionLocal() as db:
            with pytest.raises(HTTPException) as exc_info:
                await delete_user(db=db, user_id=uuid.uuid4())
            assert exc_info.value.status_code == 404
    finally:
        await engine.dispose()
