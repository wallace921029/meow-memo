from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.models.models import User
from app.schemas.auth import (
    PasswordChangeRequest,
    ProfileUpdateRequest,
    StorageBreakdownOut,
    UserLevelTierOut,
    UserOut,
    UserStorageOut,
)
from app.services.audit import ActorContext, record_audit
from app.services.storage import USER_LEVEL_SPECS, compute_storage_breakdown, get_level_spec


async def build_user_out(db: AsyncSession, user: User) -> UserOut:
    spec = get_level_spec(user.level)
    breakdown = await compute_storage_breakdown(db, user.id)
    base = UserOut.model_validate(user)
    return base.model_copy(
        update={
            "level": spec.level,
            "storage_used_bytes": breakdown.total_bytes,
            "storage_quota_bytes": spec.quota_bytes,
            "is_storage_unlimited": spec.is_unlimited,
            "max_file_bytes": spec.max_file_bytes,
        }
    )


async def get_user_storage(db: AsyncSession, user: User) -> UserStorageOut:
    spec = get_level_spec(user.level)
    breakdown = await compute_storage_breakdown(db, user.id)
    used = breakdown.total_bytes
    pct = (
        round(min(100.0, (used / spec.quota_bytes) * 100.0), 2)
        if spec.quota_bytes and spec.quota_bytes > 0
        else 0.0
    )
    return UserStorageOut(
        level=spec.level,
        level_code=spec.code,
        level_name_zh=spec.name_zh,
        level_name_en=spec.name_en,
        quota_gb=spec.quota_gb,
        quota_bytes=spec.quota_bytes,
        max_file_mb=spec.max_file_mb,
        max_file_bytes=spec.max_file_bytes,
        is_unlimited=spec.is_unlimited,
        is_hidden_tier=spec.is_hidden,
        used_bytes=used,
        usage_percent=pct,
        breakdown=StorageBreakdownOut(
            notes_bytes=breakdown.notes_bytes,
            todos_bytes=breakdown.todos_bytes,
            tasks_bytes=breakdown.tasks_bytes,
            knowledge_bytes=breakdown.knowledge_bytes,
            memories_bytes=breakdown.memories_bytes,
            files_bytes=breakdown.files_bytes,
            embeddings_bytes=breakdown.embeddings_bytes,
        ),
        tiers=[
            UserLevelTierOut(
                level=s.level,
                code=s.code,
                name_zh=s.name_zh,
                name_en=s.name_en,
                quota_gb=s.quota_gb,
                quota_bytes=s.quota_bytes,
                max_file_mb=s.max_file_mb,
                max_file_bytes=s.max_file_bytes,
                is_hidden=s.is_hidden,
                is_unlimited=s.is_unlimited,
            )
            for s in USER_LEVEL_SPECS.values()
            if not s.is_hidden
        ],
    )


async def update_profile(
    db: AsyncSession, actor: ActorContext, user: User, data: ProfileUpdateRequest
) -> UserOut:
    user.nickname = data.nickname
    user.avatar = data.avatar
    await record_audit(db, actor, "update_profile", "user", user.id, "更新用户信息")
    await db.commit()
    return await build_user_out(db, user)


async def change_password(
    db: AsyncSession, actor: ActorContext, user: User, data: PasswordChangeRequest
) -> None:
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前密码不正确")
    user.password_hash = hash_password(data.new_password)
    await record_audit(db, actor, "change_password", "user", user.id, "修改登录密码")
    await db.commit()
