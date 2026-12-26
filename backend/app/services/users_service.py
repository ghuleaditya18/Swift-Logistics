from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import hash_password
from app.models.user import User
from app.models.driver import Driver
from app.models.enums import DriverStatus, UserRole
from app.schemas.users import UserCreate, UserUpdate
from app.services.audit_service import record_audit_log
from app.services.auth_service import revoke_user_refresh_tokens
from app.services.drivers_service import (
    ensure_no_active_order_for_driver,
    is_concurrency_conflict_error,
    lock_user_and_driver,
    set_driver_availability_status,
)


def _serialize_user(user: User) -> dict:
    driver_summary = None
    if user.driver is not None:
        driver_summary = {
            "id": user.driver.id,
            "licence_no": user.driver.licence_no,
            "vehicle_type": user.driver.vehicle_type,
            "vehicle_no": user.driver.vehicle_no,
            "status": user.driver.status,
            "is_verified": user.driver.is_verified,
        }
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at,
        "driver_details": driver_summary,
    }


def _display_user_ref(user: User) -> str:
    if user.full_name:
        return f"{user.full_name} ({user.email})"
    return user.email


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
        term = f"%{search.strip()}%"
        query = query.where(
            or_(
                User.full_name.ilike(term),
                User.email.ilike(term),
            )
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
        .options(selectinload(User.driver))
        .order_by(User.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    users = result.scalars().all()

    return {
        "items": [_serialize_user(user) for user in users],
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


async def create_user(
    db: AsyncSession,
    payload: UserCreate,
    actor: User | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
):
    user = User(
        full_name=payload.full_name,
        email=str(payload.email).lower(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=payload.is_active,
    )

    db.add(user)

    try:
        await db.flush()

        audit_values: dict[str, object] = {
            "full_name": user.full_name,
            "email": user.email,
            "role": user.role.value,
            "is_active": user.is_active,
        }

        audit_module = "Users"
        audit_entity_type = "user"
        audit_entity_id = user.id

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
            await db.flush()

            audit_module = "Drivers"
            audit_entity_type = "driver"
            audit_entity_id = driver.id
            audit_values["licence_no"] = details.licence_no
            audit_values["vehicle_type"] = details.vehicle_type.value
            audit_values["vehicle_no"] = details.vehicle_no

        await record_audit_log(
            db,
            actor=actor,
            module=audit_module,
            action="CREATE",
            entity_type=audit_entity_type,
            entity_id=audit_entity_id,
            description=(
                f"Created {user.role.value} account for "
                f"{_display_user_ref(user)}."
            ),
            old_values=None,
            new_values=audit_values,
            ip_address=ip_address,
            request_id=request_id,
        )

        await db.commit()
        result = await db.execute(
            select(User)
            .options(selectinload(User.driver))
            .where(User.id == user.id)
        )
        refreshed_user = result.scalar_one()

    except IntegrityError:
        await db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or driver licence number already exists.",
        )

    except Exception:
        await db.rollback()
        raise

    return _serialize_user(refreshed_user)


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
    actor: User | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
):
    updates = payload.model_dump(exclude_unset=True)

    try:
        user, old_driver = await lock_user_and_driver(db, user_id=user_id)

        if user is None:
            raise HTTPException(
                status_code=404,
                detail="User not found.",
            )

        old_snapshot: dict[str, object] = {
            "full_name": user.full_name,
            "email": user.email,
            "role": user.role.value,
            "is_active": user.is_active,
        }
        if old_driver is not None:
            old_snapshot["licence_no"] = old_driver.licence_no
            old_snapshot["vehicle_type"] = old_driver.vehicle_type.value
            old_snapshot["vehicle_no"] = old_driver.vehicle_no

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

        # Prevent bypassing driver active-order protections via /users.
        if old_driver is not None:
            if new_active_status is False:
                await ensure_no_active_order_for_driver(
                    db,
                    old_driver.id,
                    detail="Cannot deactivate a driver with an active order.",
                )
            if new_role != UserRole.DRIVER:
                await ensure_no_active_order_for_driver(
                    db,
                    old_driver.id,
                    detail="Cannot change role of a driver with an active order.",
                )

        driver_details = updates.pop("driver_details", None)

        # Update full name.
        if "full_name" in updates and updates["full_name"] is not None:
            user.full_name = updates["full_name"]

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
        driver = old_driver
        if user.role == UserRole.DRIVER:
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
                await db.flush()

            elif driver_details is not None:
                driver.licence_no = driver_details["licence_no"]
                driver.vehicle_type = driver_details["vehicle_type"]
                driver.vehicle_no = driver_details["vehicle_no"]

        # Do not delete an existing Driver record when changing roles.
        # Historical order and delivery records may reference it.

        # Revoke sessions and take driver offline when inactive.
        if user.is_active is False:
            await revoke_user_refresh_tokens(
                db,
                user.id,
            )
            if driver is not None:
                set_driver_availability_status(
                    driver,
                    DriverStatus.OFFLINE,
                    is_active=False,
                )

        new_snapshot: dict[str, object] = {
            "full_name": user.full_name,
            "email": user.email,
            "role": user.role.value,
            "is_active": user.is_active,
        }
        if driver is not None and user.role == UserRole.DRIVER:
            new_snapshot["licence_no"] = driver.licence_no
            new_snapshot["vehicle_type"] = driver.vehicle_type.value
            new_snapshot["vehicle_no"] = driver.vehicle_no

        changed_keys = [
            key
            for key in set(old_snapshot) | set(new_snapshot)
            if old_snapshot.get(key) != new_snapshot.get(key)
        ]

        is_driver_event = (
            user.role == UserRole.DRIVER
            or old_snapshot["role"] == UserRole.DRIVER.value
        )
        subject_label = "driver" if is_driver_event else "user"
        subject_ref = _display_user_ref(user)

        if changed_keys == ["is_active"]:
            audit_action = "ACTIVATE" if user.is_active else "DEACTIVATE"
            audit_desc = (
                f"Activated {subject_label} {subject_ref}."
                if user.is_active
                else f"Deactivated {subject_label} {subject_ref}."
            )
        else:
            audit_action = "UPDATE"
            audit_desc = f"Updated {subject_label} {subject_ref}."

        await record_audit_log(
            db,
            actor=actor,
            module="Drivers" if is_driver_event else "Users",
            action=audit_action,
            entity_type="driver" if is_driver_event else "user",
            entity_id=(
                driver.id
                if is_driver_event and driver is not None
                else user.id
            ),
            description=audit_desc,
            old_values=old_snapshot,
            new_values=new_snapshot,
            ip_address=ip_address,
            request_id=request_id,
        )

        await db.commit()
        refreshed = (
            await db.execute(
                select(User)
                .options(selectinload(User.driver))
                .where(User.id == user.id)
            )
        ).scalar_one()

    except HTTPException:
        await db.rollback()
        raise

    except IntegrityError:
        await db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or driver licence number already exists.",
        )

    except DBAPIError as exc:
        await db.rollback()
        if is_concurrency_conflict_error(exc):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="User update conflicted with a concurrent operation.",
            ) from exc
        raise

    except Exception:
        await db.rollback()
        raise

    return _serialize_user(refreshed)


async def deactivate_user(
    db: AsyncSession,
    user_id: UUID,
    actor: User | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
):
    try:
        user, driver = await lock_user_and_driver(db, user_id=user_id)

        if user is None:
            raise HTTPException(
                status_code=404,
                detail="User not found.",
            )

        if driver is not None:
            await ensure_no_active_order_for_driver(
                db,
                driver.id,
                detail="Cannot deactivate a driver with an active order.",
            )

        if not user.is_active:
            if driver is not None and driver.status != DriverStatus.OFFLINE:
                set_driver_availability_status(
                    driver,
                    DriverStatus.OFFLINE,
                    is_active=False,
                )
                await db.commit()
            else:
                await db.rollback()
            return {
                "message": "User is already inactive."
            }

        if user.role == UserRole.ADMIN:
            await protect_last_active_admin(db, user)

        is_driver = user.role == UserRole.DRIVER or driver is not None
        driver_id = driver.id if driver is not None else None

        user.is_active = False

        await revoke_user_refresh_tokens(
            db,
            user.id,
        )

        if driver is not None:
            set_driver_availability_status(
                driver,
                DriverStatus.OFFLINE,
                is_active=False,
            )

        subject_label = "driver" if is_driver else "user"
        await record_audit_log(
            db,
            actor=actor,
            module="Drivers" if is_driver else "Users",
            action="DEACTIVATE",
            entity_type="driver" if is_driver else "user",
            entity_id=driver_id or user.id,
            description=f"Deactivated {subject_label} {_display_user_ref(user)}.",
            old_values={"is_active": True, "role": user.role.value},
            new_values={"is_active": False, "role": user.role.value},
            ip_address=ip_address,
            request_id=request_id,
        )

        await db.commit()
    except HTTPException:
        await db.rollback()
        raise
    except DBAPIError as exc:
        await db.rollback()
        if is_concurrency_conflict_error(exc):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="User deactivation conflicted with a concurrent operation.",
            ) from exc
        raise
    except Exception:
        await db.rollback()
        raise

    return {
        "message": "User deactivated successfully."
    }


async def delete_user(
    db: AsyncSession,
    user_id: UUID,
    actor: User | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
):
    try:
        user, driver = await lock_user_and_driver(db, user_id=user_id)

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

        if driver is not None:
            await ensure_no_active_order_for_driver(
                db,
                driver.id,
                detail="Cannot delete a driver with an active order.",
            )

        is_driver = user.role == UserRole.DRIVER or driver is not None
        driver_id = driver.id if driver is not None else None

        deleted_snapshot = {
            "full_name": user.full_name,
            "email": user.email,
            "role": user.role.value,
            "is_active": user.is_active,
        }

        await db.execute(
            delete(User).where(User.id == user.id)
        )

        subject_label = "driver" if is_driver else "user"
        deleted_ref = (
            f"{deleted_snapshot['full_name']} ({deleted_snapshot['email']})"
            if deleted_snapshot["full_name"]
            else deleted_snapshot["email"]
        )
        await record_audit_log(
            db,
            actor=actor,
            module="Drivers" if is_driver else "Users",
            action="DELETE",
            entity_type="driver" if is_driver else "user",
            entity_id=driver_id or user.id,
            description=f"Deleted {subject_label} {deleted_ref}.",
            old_values=deleted_snapshot,
            new_values={"deleted": True},
            ip_address=ip_address,
            request_id=request_id,
        )

        await db.commit()
    except HTTPException:
        await db.rollback()
        raise
    except DBAPIError as exc:
        await db.rollback()
        if is_concurrency_conflict_error(exc):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="User deletion conflicted with a concurrent operation.",
            ) from exc
        raise
    except Exception:
        await db.rollback()
        raise

    return {
        "message": "User deleted successfully."
    }