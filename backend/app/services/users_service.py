from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import case, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.user import User
from app.models.driver import Driver
from app.models.enums import UserRole
from app.models.refresh_token import RefreshToken
from app.schemas.users import UserCreate, UserUpdate


async def list_users(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 10,
    search: str | None = None,
    role: UserRole | None = None,
    is_active: bool | None = None,
):
    # ---------------------------------------------
    # BASE QUERY
    # ---------------------------------------------

    query = select(User)

    if search:
        query = query.where(
            User.email.ilike(f"%{search.strip()}%")
        )

    if role is not None:
        query = query.where(User.role == role)

    if is_active is not None:
        query = query.where(User.is_active == is_active)

    # ---------------------------------------------
    # FILTERED RECORD COUNT
    # ---------------------------------------------

    count_query = (
        select(func.count())
        .select_from(query.subquery())
    )

    total = await db.scalar(count_query)

    # ---------------------------------------------
    # ROLE SUMMARY
    # Counts are independent of current filters.
    # ---------------------------------------------

    summary_query = select(
        func.count(User.id).label("total_users"),

        func.count(
            case(
                (User.role == UserRole.ADMIN, 1),
                else_=None,
            )
        ).label("admins"),

        func.count(
            case(
                (User.role == UserRole.DISPATCHER, 1),
                else_=None,
            )
        ).label("dispatchers"),

        func.count(
            case(
                (User.role == UserRole.DRIVER, 1),
                else_=None,
            )
        ).label("drivers"),
    )

    summary_result = await db.execute(summary_query)
    summary = summary_result.mappings().one()

    # ---------------------------------------------
    # PAGINATED USER RECORDS
    # ---------------------------------------------

    result = await db.execute(
        query
        .order_by(User.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    return {
        "items": result.scalars().all(),
        "total": total or 0,
        "page": page,
        "page_size": page_size,
        "summary": {
            "total_users": summary["total_users"] or 0,
            "admins": summary["admins"] or 0,
            "dispatchers": summary["dispatchers"] or 0,
            "drivers": summary["drivers"] or 0,
        },
    }


async def revoke_user_refresh_tokens(
    db: AsyncSession,
    user_id: UUID,
):
    await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=func.now())
    )


async def create_user(
    db: AsyncSession,
    payload: UserCreate,
):
    user = User(
        email=str(payload.email).lower(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=payload.is_active,
    )

    db.add(user)

    try:
        await db.flush()

        if payload.role == UserRole.DRIVER:
            details = payload.driver_details

            if details is None:
                raise HTTPException(
                    status_code=400,
                    detail="Driver details are required.",
                )

            driver = Driver(
                user_id=user.id,
                licence_no=details.licence_no,
                vehicle_type=details.vehicle_type,
                vehicle_no=details.vehicle_no,
            )

            db.add(driver)

        await db.commit()
        await db.refresh(user)

    except IntegrityError:
        await db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or driver licence number already exists.",
        )

    except Exception:
        await db.rollback()
        raise

    return user


async def protect_last_active_admin(
    db: AsyncSession,
    user: User,
    detail: str = (
        "The last active administrator "
        "cannot be deactivated or demoted."
    ),
):
    if user.role != UserRole.ADMIN or not user.is_active:
        return

    result = await db.execute(
        select(func.count(User.id)).where(
            User.role == UserRole.ADMIN,
            User.is_active.is_(True),
        )
    )

    active_admins = result.scalar_one()

    if active_admins <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detail,
        )


async def update_user(
    db: AsyncSession,
    user_id: UUID,
    payload: UserUpdate,
):
    result = await db.execute(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
    )

    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="User not found.",
        )

    updates = payload.model_dump(exclude_unset=True)

    new_role = updates.get("role", user.role)
    new_active_status = updates.get(
        "is_active",
        user.is_active,
    )

    # Protect the last active administrator.
    will_lose_admin_access = (
        user.role == UserRole.ADMIN
        and user.is_active
        and (
            new_role != UserRole.ADMIN
            or new_active_status is False
        )
    )

    if will_lose_admin_access:
        await protect_last_active_admin(db, user)

    driver_details = updates.pop("driver_details", None)

    try:
        # Update email.
        if updates.get("email") is not None:
            user.email = str(updates["email"]).lower()

        # Update role.
        if updates.get("role") is not None:
            user.role = updates["role"]

        # Update active status.
        if updates.get("is_active") is not None:
            user.is_active = updates["is_active"]

        # Handle Driver profile.
        if user.role == UserRole.DRIVER:
            driver_result = await db.execute(
                select(Driver).where(
                    Driver.user_id == user.id
                )
            )

            driver = driver_result.scalar_one_or_none()

            if driver is None:
                if driver_details is None:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            "Driver details are required "
                            "when changing role to driver."
                        ),
                    )

                driver = Driver(
                    user_id=user.id,
                    licence_no=driver_details["licence_no"],
                    vehicle_type=driver_details["vehicle_type"],
                    vehicle_no=driver_details["vehicle_no"],
                )

                db.add(driver)

            elif driver_details is not None:
                driver.licence_no = driver_details["licence_no"]
                driver.vehicle_type = driver_details["vehicle_type"]
                driver.vehicle_no = driver_details["vehicle_no"]

        # Do not delete an existing Driver record when changing roles.
        # Historical order and delivery records may reference it.

        # Revoke sessions when the account becomes inactive.
        if user.is_active is False:
            await revoke_user_refresh_tokens(
                db,
                user.id,
            )

        await db.commit()
        await db.refresh(user)

    except IntegrityError:
        await db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or driver licence number already exists.",
        )

    except Exception:
        await db.rollback()
        raise

    return user


async def deactivate_user(
    db: AsyncSession,
    user_id: UUID,
):
    result = await db.execute(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
    )

    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="User not found.",
        )

    if not user.is_active:
        return {
            "message": "User is already inactive."
        }

    if user.role == UserRole.ADMIN:
        await protect_last_active_admin(db, user)

    user.is_active = False

    await revoke_user_refresh_tokens(
        db,
        user.id,
    )

    await db.commit()

    return {
        "message": "User deactivated successfully."
    }


async def delete_user(
    db: AsyncSession,
    user_id: UUID,
):
    result = await db.execute(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
    )

    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="User not found.",
        )

    if user.role == UserRole.ADMIN:
        await protect_last_active_admin(
            db,
            user,
            detail="The last active administrator cannot be deleted.",
        )

    await db.execute(
        delete(User).where(User.id == user.id)
    )

    await db.commit()

    return {
        "message": "User deleted successfully."
    }