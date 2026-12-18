import math
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import and_, case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.system import RefreshToken
from app.models.user import User, UserRole
from app.schemas.user import (
    UserCreateRequest,
    UserListResponse,
    UserResponse,
    UserSummary,
    UserUpdateRequest,
)
from app.services.audit_service import record_audit_log


async def list_users(
    db: AsyncSession,
    *,
    search: str | None = None,
    role: UserRole | None = None,
    is_active: bool | None = None,
    page: int = 1,
    page_size: int = 20,
) -> UserListResponse:
    """List users with optional search, role/status filters, and summary counts."""
    filters = []
    if search:
        cleaned = search.strip()
        if cleaned:
            filters.append(User.email.ilike(f"%{cleaned}%"))
    if role is not None:
        filters.append(User.role == role)
    if is_active is not None:
        filters.append(User.is_active == is_active)

    where_clause = and_(*filters) if filters else None

    count_stmt = select(func.count()).select_from(User)
    if where_clause is not None:
        count_stmt = count_stmt.where(where_clause)
    total = int(await db.scalar(count_stmt) or 0)

    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size

    users_stmt = (
        select(User)
        .order_by(User.created_at.desc(), User.email.asc())
        .offset(offset)
        .limit(page_size)
    )
    if where_clause is not None:
        users_stmt = users_stmt.where(where_clause)

    users = (await db.execute(users_stmt)).scalars().all()

    now = datetime.now(timezone.utc)
    summary_stmt = select(
        func.count().label("total_users"),
        func.coalesce(
            func.sum(case((User.is_active.is_(True), 1), else_=0)), 0
        ).label("active_users"),
        func.coalesce(
            func.sum(case((User.is_active.is_(False), 1), else_=0)), 0
        ).label("inactive_users"),
        func.coalesce(
            func.sum(
                case(
                    (and_(User.role == UserRole.ADMIN, User.is_active.is_(True)), 1),
                    else_=0,
                )
            ),
            0,
        ).label("admin_count"),
        func.coalesce(
            func.sum(case((User.locked_until > now, 1), else_=0)), 0
        ).label("locked_users"),
    )
    summary_row = (await db.execute(summary_stmt)).one()

    return UserListResponse(
        items=[UserResponse.model_validate(user) for user in users],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        summary=UserSummary(
            total_users=int(summary_row.total_users or 0),
            active_users=int(summary_row.active_users or 0),
            inactive_users=int(summary_row.inactive_users or 0),
            admin_count=int(summary_row.admin_count or 0),
            locked_users=int(summary_row.locked_users or 0),
        ),
    )


async def get_user_by_id(db: AsyncSession, user_id: UUID) -> User:
    """Fetch a single user by UUID or raise 404."""
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


async def create_user(
    db: AsyncSession,
    payload: UserCreateRequest,
    actor_user: User | None = None,
) -> User:
    """Create a new user with an Argon2-hashed password and audit log."""
    existing = await db.scalar(
        select(User.id).where(func.lower(User.email) == payload.email.lower())
    )
    if existing is not None:
        raise HTTPException(
            status_code=409, detail="A user with this email already exists"
        )

    user = User(
        id=uuid4(),
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=payload.is_active,
    )
    db.add(user)
    await record_audit_log(
        db,
        user_id=actor_user.id if actor_user else None,
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        old_values=None,
        new_values={
            "email": user.email,
            "role": user.role.value,
            "is_active": user.is_active,
        },
    )
    await db.commit()
    await db.refresh(user)
    return user


async def _ensure_not_last_active_admin(
    db: AsyncSession,
    target_user: User,
    next_role: UserRole,
    next_is_active: bool,
) -> None:
    """Guard against deactivating or demoting the final active admin account."""
    is_currently_active_admin = (
        target_user.role == UserRole.ADMIN and target_user.is_active
    )
    will_remain_active_admin = next_role == UserRole.ADMIN and next_is_active

    if not is_currently_active_admin or will_remain_active_admin:
        return

    other_active_admins = (
        await db.execute(
            select(User.id)
            .where(
                User.role == UserRole.ADMIN,
                User.is_active.is_(True),
                User.id != target_user.id,
            )
            .with_for_update()
        )
    ).scalars().all()

    if not other_active_admins:
        raise HTTPException(
            status_code=400,
            detail="Cannot deactivate or demote the last active administrator",
        )


async def _revoke_user_refresh_tokens(
    db: AsyncSession, user_id: UUID, now: datetime
) -> None:
    await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )


async def update_user(
    db: AsyncSession,
    user_id: UUID,
    payload: UserUpdateRequest,
    actor_user: User,
) -> User:
    """Update user metadata, role, status, password, or lock state."""
    result = await db.execute(
        select(User).where(User.id == user_id).with_for_update()
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    next_role = payload.role if payload.role is not None else user.role
    next_is_active = (
        payload.is_active if payload.is_active is not None else user.is_active
    )

    await _ensure_not_last_active_admin(db, user, next_role, next_is_active)

    if user.id == actor_user.id:
        if payload.is_active is False:
            raise HTTPException(
                status_code=400,
                detail="You cannot deactivate your own account",
            )
        if payload.role is not None and payload.role != user.role:
            raise HTTPException(
                status_code=400,
                detail="You cannot change your own role",
            )

    old_changes: dict = {}
    new_changes: dict = {}

    if payload.email is not None and payload.email.lower() != user.email.lower():
        duplicate = await db.scalar(
            select(User.id).where(
                func.lower(User.email) == payload.email.lower(),
                User.id != user.id,
            )
        )
        if duplicate is not None:
            raise HTTPException(
                status_code=409,
                detail="A user with this email already exists",
            )
        old_changes["email"] = user.email
        new_changes["email"] = payload.email
        user.email = payload.email

    was_active = user.is_active
    old_role = user.role

    if next_role != old_role:
        old_changes["role"] = old_role.value
        new_changes["role"] = next_role.value
    if next_is_active != was_active:
        old_changes["is_active"] = was_active
        new_changes["is_active"] = next_is_active

    user.role = next_role
    user.is_active = next_is_active

    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
        new_changes["password_reset"] = True

    unlocked = False
    if payload.unlock_account and (
        user.failed_login_attempts > 0 or user.locked_until is not None
    ):
        old_changes["failed_login_attempts"] = user.failed_login_attempts
        old_changes["locked_until"] = user.locked_until
        new_changes["failed_login_attempts"] = 0
        new_changes["locked_until"] = None
        user.failed_login_attempts = 0
        user.locked_until = None
        unlocked = True

    if was_active and not user.is_active:
        await _revoke_user_refresh_tokens(
            db, user.id, datetime.now(timezone.utc)
        )

    if old_changes or new_changes:
        if "is_active" in new_changes:
            audit_action = (
                "user.activated" if user.is_active else "user.deactivated"
            )
        elif unlocked and set(new_changes.keys()) <= {
            "failed_login_attempts",
            "locked_until",
        }:
            audit_action = "user.unlocked"
        elif "role" in new_changes and set(new_changes.keys()) == {"role"}:
            audit_action = "user.role_updated"
        else:
            audit_action = "user.updated"

        await record_audit_log(
            db,
            user_id=actor_user.id,
            action=audit_action,
            entity_type="user",
            entity_id=user.id,
            old_values=old_changes or None,
            new_values=new_changes or None,
        )

    await db.commit()
    await db.refresh(user)
    return user
