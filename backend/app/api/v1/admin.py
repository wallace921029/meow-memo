from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_superadmin
from app.core.database import get_db, utcnow
from app.models.models import User
from app.schemas.auth import InviteCodeOut
from app.services.audit import ActorContext, record_audit
from app.services.platform import (
    generate_invite_code,
    get_or_create_platform_settings,
    to_invite_code_out,
)

router = APIRouter(prefix="/admin", tags=["admin"])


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
