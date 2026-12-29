from pathlib import Path
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user, require_roles
from app.database import get_db
from app.models.user import User, UserRole
from app.schemas.user import (
    UserCreateRequest,
    UserListResponse,
    UserProfileUpdateRequest,
    UserResponse,
    UserRoleUpdateRequest,
    UserStatusUpdateRequest,
    UserUpdateRequest,
)
from app.services.user_service import (
    create_user,
    get_user_by_id,
    list_users,
    update_user,
)

AVATARS_DIR = Path(__file__).resolve().parents[2] / "storage" / "avatars"
ALLOWED_AVATAR_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}
MAX_AVATAR_BYTES = 5 * 1024 * 1024  # 5 MB

router = APIRouter(
    prefix="/api/users",
    tags=["Users"],
)


@router.get("", response_model=UserListResponse)
async def get_users(
    search: str | None = Query(default=None, max_length=255),
    role: UserRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    return await list_users(
        db,
        search=search,
        role=role,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )


@router.get("/me", response_model=UserResponse)
async def read_my_profile(current_user: User = Depends(get_current_user)):
    return current_user


@router.patch("/me", response_model=UserResponse)
async def update_my_profile(
    payload: UserProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if payload.full_name is not None:
        cleaned = payload.full_name.strip()
        current_user.full_name = cleaned or None
    if payload.phone is not None:
        cleaned_phone = payload.phone.strip()
        current_user.phone = cleaned_phone or None
    if payload.designation is not None:
        cleaned_desig = payload.designation.strip()
        current_user.designation = cleaned_desig or None
    await db.commit()
    await db.refresh(current_user)
    return current_user


@router.post("/me/avatar", response_model=UserResponse)
async def upload_my_avatar(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ext = ALLOWED_AVATAR_TYPES.get((file.content_type or "").lower())
    if ext is None:
        raise HTTPException(
            status_code=400,
            detail="Only PNG, JPG, and WEBP images are supported.",
        )

    content = await file.read()
    if len(content) > MAX_AVATAR_BYTES:
        raise HTTPException(
            status_code=400,
            detail="Profile picture must be 5 MB or smaller.",
        )

    AVATARS_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{current_user.id}_{uuid4().hex[:8]}{ext}"
    dest = AVATARS_DIR / filename
    dest.write_bytes(content)

    # Remove previous avatar file if stored locally
    if current_user.avatar_url and "/me/avatar/" in current_user.avatar_url:
        old_name = current_user.avatar_url.rsplit("/", 1)[-1]
        old_path = (AVATARS_DIR / old_name).resolve()
        if old_path.parent == AVATARS_DIR.resolve() and old_path.exists():
            old_path.unlink(missing_ok=True)

    current_user.avatar_url = f"/api/users/me/avatar/{filename}"
    await db.commit()
    await db.refresh(current_user)
    return current_user


@router.delete("/me/avatar", response_model=UserResponse)
async def delete_my_avatar(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.avatar_url and "/me/avatar/" in current_user.avatar_url:
        old_name = current_user.avatar_url.rsplit("/", 1)[-1]
        old_path = (AVATARS_DIR / old_name).resolve()
        if old_path.parent == AVATARS_DIR.resolve() and old_path.exists():
            old_path.unlink(missing_ok=True)
    current_user.avatar_url = None
    await db.commit()
    await db.refresh(current_user)
    return current_user


@router.get("/me/avatar/{filename}")
async def get_avatar_file(filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    path = (AVATARS_DIR / filename).resolve()
    if path.parent != AVATARS_DIR.resolve() or not path.exists():
        raise HTTPException(status_code=404, detail="Avatar not found")
    return FileResponse(path)


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: UUID,
    _: User = Depends(require_roles(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    return await get_user_by_id(db, user_id)


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_new_user(
    payload: UserCreateRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    return await create_user(db, payload, current_user)


@router.patch("/{user_id}", response_model=UserResponse)
async def patch_user(
    user_id: UUID,
    payload: UserUpdateRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    return await update_user(db, user_id, payload, current_user)


@router.patch("/{user_id}/status", response_model=UserResponse)
async def patch_user_status(
    user_id: UUID,
    payload: UserStatusUpdateRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    return await update_user(
        db,
        user_id,
        UserUpdateRequest(is_active=payload.is_active),
        current_user,
    )


@router.patch("/{user_id}/role", response_model=UserResponse)
async def patch_user_role(
    user_id: UUID,
    payload: UserRoleUpdateRequest,
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    return await update_user(
        db,
        user_id,
        UserUpdateRequest(role=payload.role),
        current_user,
    )
