import asyncio
import uuid
from contextlib import asynccontextmanager

import httpx
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.config import settings
from app.core.security import hash_password
from app.database import get_db
from app.main import app
from app.models.system import RefreshToken
from app.models.user import User, UserRole

TEST_PASSWORD = "SwiftTest@2026!"
PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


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


def test_user_profile_edit_and_avatar_lifecycle():
    async def run():
        marker = uuid.uuid4().hex[:8]
        user_id: uuid.UUID | None = None

        async with _test_context() as (client, session_factory):
            try:
                async with session_factory() as db:
                    user = User(
                        email=f"prof_{marker}@example.com",
                        password_hash=hash_password(TEST_PASSWORD),
                        role=UserRole.AGENT,
                        is_active=True,
                    )
                    db.add(user)
                    await db.commit()
                    user_id = user.id

                # Unauthenticated -> 401
                assert (await client.get("/api/users/me")).status_code == 401
                assert (
                    await client.patch(
                        "/api/users/me", json={"full_name": "X"}
                    )
                ).status_code == 401

                login = await client.post(
                    "/api/auth/login",
                    json={"email": user.email, "password": TEST_PASSWORD},
                )
                assert login.status_code == 200, login.text
                headers = {
                    "Authorization": f"Bearer {login.json()['access_token']}"
                }

                # Retrieve initial profile
                me = await client.get("/api/users/me", headers=headers)
                assert me.status_code == 200
                assert me.json()["email"] == user.email
                assert me.json()["role"] == "agent"

                # Invalid phone -> 422
                bad_phone = await client.patch(
                    "/api/users/me",
                    json={"phone": "12345"},
                    headers=headers,
                )
                assert bad_phone.status_code == 422

                # Update profile (role cannot be escalated)
                upd = await client.patch(
                    "/api/users/me",
                    json={
                        "full_name": "Riya Sharma",
                        "phone": "9876543210",
                        "designation": "Logistics Executive",
                        "role": "admin",
                    },
                    headers=headers,
                )
                assert upd.status_code == 200, upd.text
                body = upd.json()
                assert body["full_name"] == "Riya Sharma"
                assert body["phone"] == "9876543210"
                assert body["designation"] == "Logistics Executive"
                assert body["role"] == "agent"

                # Invalid format -> 400
                bad_type = await client.post(
                    "/api/users/me/avatar",
                    files={"file": ("note.txt", b"hello", "text/plain")},
                    headers=headers,
                )
                assert bad_type.status_code == 400

                # Oversized (> 5 MB) -> 400
                too_big = await client.post(
                    "/api/users/me/avatar",
                    files={
                        "file": (
                            "big.png",
                            b"\x00" * (5 * 1024 * 1024 + 1),
                            "image/png",
                        )
                    },
                    headers=headers,
                )
                assert too_big.status_code == 400

                # Valid upload
                up = await client.post(
                    "/api/users/me/avatar",
                    files={"file": ("avatar.png", PNG_BYTES, "image/png")},
                    headers=headers,
                )
                assert up.status_code == 200, up.text
                avatar_url = up.json()["avatar_url"]
                assert avatar_url and "/api/users/me/avatar/" in avatar_url

                # Serve avatar
                img_resp = await client.get(avatar_url)
                assert img_resp.status_code == 200
                assert img_resp.content == PNG_BYTES

                # Replace avatar
                up2 = await client.post(
                    "/api/users/me/avatar",
                    files={"file": ("avatar2.png", PNG_BYTES, "image/png")},
                    headers=headers,
                )
                assert up2.status_code == 200
                avatar_url_2 = up2.json()["avatar_url"]
                assert avatar_url_2 != avatar_url

                # Remove avatar
                rem = await client.delete(
                    "/api/users/me/avatar", headers=headers
                )
                assert rem.status_code == 200
                assert rem.json()["avatar_url"] is None
            finally:
                async with session_factory() as db:
                    if user_id:
                        await db.execute(
                            delete(RefreshToken).where(
                                RefreshToken.user_id == user_id
                            )
                        )
                        await db.execute(delete(User).where(User.id == user_id))
                    await db.commit()

    asyncio.run(run())
