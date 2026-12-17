from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user

from app.models.user import User

from app.schemas.auth import (
    LoginRequest,
    TokenResponse,
    RefreshRequest,
    LogoutRequest,
    ChangePasswordRequest,
    UpdateEmailRequest,
    UserResponse,
)

from app.services import auth_service
from app.services.audit_service import extract_request_metadata


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)


@router.post(
    "/login",
    response_model=TokenResponse,
)
async def login(
    payload: LoginRequest,
    db: AsyncSession = Depends(get_db),
):
    return await auth_service.login(
        db=db,
        email=str(payload.email),
        password=payload.password,
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
)
async def refresh(
    payload: RefreshRequest,
    db: AsyncSession = Depends(get_db),
):

    return await auth_service.refresh_tokens(
        db=db,
        raw_token=payload.refresh_token,
    )


@router.post("/logout")
async def logout(
    payload: LogoutRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await auth_service.logout(
        db=db,
        user_id=current_user.id,
        raw_token=payload.refresh_token,
    )


@router.get(
    "/me",
    response_model=UserResponse,
)
async def get_me(
    current_user: User = Depends(get_current_user),
):

    return current_user


@router.post("/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ip_address, request_id = extract_request_metadata(request)
    return await auth_service.change_password(
        db=db,
        user=current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.patch(
    "/me/email",
    response_model=UserResponse,
)
async def update_own_email(
    payload: UpdateEmailRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ip_address, request_id = extract_request_metadata(request)
    return await auth_service.update_email(
        db=db,
        user=current_user,
        new_email=str(payload.new_email),
        current_password=payload.current_password,
        ip_address=ip_address,
        request_id=request_id,
    )