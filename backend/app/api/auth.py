from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    hash_password,
    normalize_email,
    verify_password,
)
from app.db.base import get_session
from app.db.models import UserProfile
from app.domain.schemas import AuthLogin, AuthRegister, AuthResponse
from app.services.profile_mapper import to_profile_response


router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()


def _set_session_cookie(response: Response, profile_id: int) -> None:
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=create_access_token(profile_id),
        max_age=settings.jwt_expire_minutes * 60,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
        domain=settings.auth_cookie_domain,
        path="/",
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: AuthRegister,
    response: Response,
    session: AsyncSession = Depends(get_session),
):
    email = normalize_email(payload.email)
    existing = await session.execute(select(UserProfile).where(UserProfile.email == email))
    if existing.scalars().first():
        raise HTTPException(status_code=409, detail="该邮箱已注册")
    authenticated_count = await session.scalar(
        select(UserProfile.id).where(UserProfile.email.is_not(None)).limit(1)
    )
    legacy_profile = None
    if authenticated_count is None:
        legacy_profile = await session.scalar(
            select(UserProfile)
            .where(UserProfile.email.is_(None))
            .order_by(UserProfile.id)
            .limit(1)
        )
    profile = legacy_profile or UserProfile()
    profile.email = email
    profile.password_hash = hash_password(payload.password)
    if not legacy_profile:
        profile.nickname = payload.nickname.strip()
    session.add(profile)
    await session.commit()
    await session.refresh(profile)
    _set_session_cookie(response, profile.id)
    return AuthResponse(profile=to_profile_response(profile))


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: AuthLogin,
    response: Response,
    session: AsyncSession = Depends(get_session),
):
    email = normalize_email(payload.email)
    result = await session.execute(select(UserProfile).where(UserProfile.email == email))
    profile = result.scalars().first()
    if not profile or not verify_password(payload.password, profile.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="邮箱或密码错误",
        )
    _set_session_cookie(response, profile.id)
    return AuthResponse(profile=to_profile_response(profile))


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(
        settings.auth_cookie_name,
        path="/",
        domain=settings.auth_cookie_domain,
    )
    return {"message": "已退出登录"}


@router.get("/me", response_model=AuthResponse)
async def me(current_user: UserProfile = Depends(get_current_user)):
    return AuthResponse(profile=to_profile_response(current_user))
