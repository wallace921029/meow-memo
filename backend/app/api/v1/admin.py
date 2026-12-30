from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_superadmin
from app.core.database import get_db
from app.models.models import User
from app.schemas.auth import (
    AdminUserLevelUpdate,
    AdminUserOut,
    AdminUsersPageOut,
    InviteCodeOut,
)
from app.services import admin as admin_service
from app.services.audit import ActorContext

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/invite-code", response_model=InviteCodeOut)
async def get_invite_code(
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> InviteCodeOut:
    return await admin_service.get_invite_code(db, ActorContext(tenant_id=admin.id))


@router.post("/invite-code/refresh", response_model=InviteCodeOut)
async def refresh_invite_code(
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> InviteCodeOut:
    return await admin_service.refresh_invite_code(db, ActorContext(tenant_id=admin.id))


@router.get("/users", response_model=AdminUsersPageOut)
async def list_platform_users(
    q: str | None = Query(default=None),
    level: int | None = Query(default=None, ge=1, le=6),
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> AdminUsersPageOut:
    return await admin_service.list_platform_users(db, q=q, level=level, limit=limit, offset=offset)


@router.patch("/users/{user_id}/level", response_model=AdminUserOut)
async def update_user_level(
    user_id: str,
    payload: AdminUserLevelUpdate,
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> AdminUserOut:
    return await admin_service.update_user_level(
        db, ActorContext(tenant_id=admin.id), user_id, payload
    )
