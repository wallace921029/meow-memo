from __future__ import annotations

import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.models import User
from app.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    RefreshRequest,
    RegisterRequest,
    RegistrationStatusOut,
    UserOut,
    UserStorageOut,
)
from app.services import account as account_service
from app.services.audit import ActorContext
from app.services.invite_codes import (
    check_invite_code,
    claim_invite_code,
    is_registration_open,
)

router = APIRouter(prefix="/auth", tags=["auth"])


async def _derive_unique_username(db: AsyncSession, email: str) -> str:
    local_part = email.split("@", 1)[0]
    cleaned = re.sub(r"[^a-zA-Z0-9_\-]", "", local_part)[:48] or "user"
    candidate = cleaned
    for _ in range(10):
        res = await db.execute(select(User.id).where(User.username == candidate))
        if res.scalar_one_or_none() is None:
            return candidate
        candidate = f"{cleaned[:40]}_{secrets.token_hex(3)}"
    return f"user_{secrets.token_hex(6)}"


@router.get("/registration-status", response_model=RegistrationStatusOut)
async def registration_status(db: AsyncSession = Depends(get_db)) -> RegistrationStatusOut:
    count_res = await db.execute(select(func.count()).select_from(User))
    has_users = int(count_res.scalar_one() or 0) > 0
    return RegistrationStatusOut(
        has_users=has_users,
        requires_invite_code=has_users and not await is_registration_open(db),
    )


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)) -> AuthTokenResponse:
    email = payload.email.strip().lower()

    exists_res = await db.execute(select(User.id).where(User.email == email))
    if exists_res.scalar_one_or_none() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该邮箱已被注册")

    count_res = await db.execute(select(func.count()).select_from(User))
    existing_user_count = int(count_res.scalar_one() or 0)
    is_first_user = existing_user_count == 0

    invite_code = None
    if not is_first_user and not await is_registration_open(db):
        invite_code = await check_invite_code(db, payload.invite_code)

    username = await _derive_unique_username(db, email)
    # Let the unique index arbitrate concurrent signups. Each retry generates a new public_id.
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    statement = (
        insert(User)
        .values(
            username=username,
            email=email,
            password_hash=hash_password(payload.password),
            is_superadmin=is_first_user,
            level=6 if is_first_user else 1,
        )
        .on_conflict_do_nothing(index_elements=[User.public_id])
        .returning(User)
    )
    if invite_code is not None:
        await claim_invite_code(db, invite_code)
    for _ in range(10):
        user = await db.scalar(statement)
        if user is not None:
            break
    else:
        raise HTTPException(status_code=503, detail="暂时无法分配用户 ID，请稍后重试")

    await db.commit()
    await db.refresh(user)

    return AuthTokenResponse(
        access_token=create_access_token(user.id),
        refresh_token=create_refresh_token(user.id),
        user=await account_service.build_user_out(db, user),
    )


@router.post("/login", response_model=AuthTokenResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> AuthTokenResponse:
    ident = payload.identifier.strip()
    res = await db.execute(
        select(User).where(or_(User.email == ident.lower(), User.username == ident))
    )
    user = res.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="邮箱或密码错误",
        )

    return AuthTokenResponse(
        access_token=create_access_token(user.id),
        refresh_token=create_refresh_token(user.id),
        user=await account_service.build_user_out(db, user),
    )


@router.post("/refresh", response_model=AuthTokenResponse)
async def refresh_token(
    payload: RefreshRequest, db: AsyncSession = Depends(get_db)
) -> AuthTokenResponse:
    user_id = decode_token(payload.refresh_token, expected_type="refresh")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh Token 无效或已过期")

    res = await db.execute(select(User).where(User.id == user_id))
    user = res.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在")

    return AuthTokenResponse(
        access_token=create_access_token(user.id),
        refresh_token=create_refresh_token(user.id),
        user=await account_service.build_user_out(db, user),
    )


@router.get("/me", response_model=UserOut)
async def me(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    return await account_service.build_user_out(db, user)


@router.get("/storage", response_model=UserStorageOut)
async def get_my_storage(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserStorageOut:
    return await account_service.get_user_storage(db, user)


@router.put("/me", response_model=UserOut)
async def update_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    actor = ActorContext(tenant_id=user.id)
    return await account_service.update_profile(db, actor, user, payload)


@router.put("/password")
async def change_password(
    payload: PasswordChangeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    await account_service.change_password(db, ActorContext(tenant_id=user.id), user, payload)
    return {"message": "密码已更新"}
