from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_superadmin
from app.core.database import get_db, utcnow
from app.models.models import User
from app.schemas.auth import (
    AdminUserLevelUpdate,
    AdminUserOut,
    AdminUsersPageOut,
    AdminUsersSummaryOut,
    InviteCodeOut,
    StorageBreakdownOut,
)
from app.services.audit import ActorContext, record_audit
from app.services.platform import (
    generate_invite_code,
    get_or_create_platform_settings,
    to_invite_code_out,
)
from app.services.storage import (
    StorageBreakdown,
    compute_bulk_storage_breakdowns,
    compute_storage_breakdown,
    get_level_spec,
)

router = APIRouter(prefix="/admin", tags=["admin"])


def _to_admin_user_out(u: User, breakdown: StorageBreakdown) -> AdminUserOut:
    spec = get_level_spec(u.level)
    return AdminUserOut(
        id=u.id,
        public_id=u.public_id,
        username=u.username,
        nickname=u.nickname,
        avatar=u.avatar,  # type: ignore[arg-type]
        email=u.email,
        is_superadmin=u.is_superadmin,
        level=spec.level,
        storage_used_bytes=breakdown.total_bytes,
        storage_quota_bytes=spec.quota_bytes,
        is_storage_unlimited=spec.is_unlimited,
        breakdown=StorageBreakdownOut(
            notes_bytes=breakdown.notes_bytes,
            todos_bytes=breakdown.todos_bytes,
            tasks_bytes=breakdown.tasks_bytes,
            memories_bytes=breakdown.memories_bytes,
            files_bytes=breakdown.files_bytes,
            embeddings_bytes=breakdown.embeddings_bytes,
        ),
        created_at=u.created_at,
    )


@router.get("/invite-code", response_model=InviteCodeOut)
async def get_invite_code(
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> InviteCodeOut:
    settings = await get_or_create_platform_settings(db, updated_by=admin.id)
    await db.commit()
    return to_invite_code_out(settings)


@router.post("/invite-code/refresh", response_model=InviteCodeOut)
async def refresh_invite_code(
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> InviteCodeOut:
    settings = await get_or_create_platform_settings(db, updated_by=admin.id)
    settings.invite_code = generate_invite_code()
    settings.invite_code_usage_count = 0
    settings.invite_code_updated_at = utcnow()
    settings.invite_code_updated_by = admin.id

    await record_audit(
        db,
        ActorContext(tenant_id=admin.id, actor_type="user"),
        "refresh_invite_code",
        "platform_settings",
        "1",
        "超级管理员刷新了平台注册邀请码",
    )
    await db.commit()
    await db.refresh(settings)
    return to_invite_code_out(settings)


@router.get("/users", response_model=AdminUsersPageOut)
async def list_platform_users(
    q: str | None = Query(default=None),
    level: int | None = Query(default=None, ge=1, le=6),
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> AdminUsersPageOut:
    # Platform-wide summary
    all_user_rows = (await db.execute(select(User.id, User.level))).all()
    all_ids = [uid for uid, _ in all_user_rows]
    all_breakdowns = await compute_bulk_storage_breakdowns(db, all_ids)
    total_storage_bytes = sum(bd.total_bytes for bd in all_breakdowns.values())
    unlimited_users = sum(1 for _, lv in all_user_rows if int(lv or 1) >= 6)
    summary = AdminUsersSummaryOut(
        total_users=len(all_user_rows),
        total_storage_bytes=total_storage_bytes,
        unlimited_users=unlimited_users,
    )

    conditions = []
    if level is not None:
        conditions.append(User.level == level)
    if q and q.strip():
        pattern = f"%{q.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(User.username).like(pattern),
                func.lower(func.coalesce(User.nickname, "")).like(pattern),
                func.lower(User.email).like(pattern),
                User.public_id.like(f"%{q.strip()}%"),
            )
        )

    total_filtered = int(
        (
            await db.execute(select(func.count()).select_from(User).where(*conditions))
        ).scalar_one()
        or 0
    )
    page_users = list(
        (
            await db.execute(
                select(User)
                .where(*conditions)
                .order_by(asc(User.created_at), User.id)
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    items = [_to_admin_user_out(u, all_breakdowns.get(u.id, StorageBreakdown())) for u in page_users]
    return AdminUsersPageOut(
        items=items,
        total=total_filtered,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total_filtered,
        summary=summary,
    )


@router.patch("/users/{user_id}/level", response_model=AdminUserOut)
async def update_user_level(
    user_id: str,
    payload: AdminUserLevelUpdate,
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> AdminUserOut:
    target = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    spec = get_level_spec(payload.level)
    old_spec = get_level_spec(target.level)
    target.level = spec.level
    target.updated_at = utcnow()

    await record_audit(
        db,
        ActorContext(tenant_id=admin.id, actor_type="user"),
        "update_user_level",
        "user",
        target.id,
        f"调整用户 {target.public_id} 等级：Lv.{old_spec.level} {old_spec.name_zh} → Lv.{spec.level} {spec.name_zh}",
    )
    await db.commit()
    await db.refresh(target)

    breakdown = await compute_storage_breakdown(db, target.id)
    return _to_admin_user_out(target, breakdown)
