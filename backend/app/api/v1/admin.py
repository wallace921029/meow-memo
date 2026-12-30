from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_superadmin
from app.core.database import get_db
from app.models.models import User
from app.schemas.auth import (
    AdminUserLevelUpdate,
    AdminUserOut,
    AdminUsersPageOut,
)
from app.schemas.invite_codes import (
    InviteCodeOut,
    InviteCodesCreate,
    InviteCodesDelete,
    InviteCodesDeletedOut,
    InviteCodesPageOut,
    InviteCodeStatus,
    InviteCodeUpdate,
    RegistrationSettings,
)
from app.services import admin as admin_service
from app.services import invite_codes as invite_codes_service
from app.services.audit import ActorContext

router = APIRouter(prefix="/admin", tags=["admin"])


@router.put("/registration", response_model=RegistrationSettings)
async def update_registration(
    payload: RegistrationSettings,
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> RegistrationSettings:
    return await invite_codes_service.update_registration(
        db, ActorContext(tenant_id=admin.id), payload
    )


@router.get("/invite-codes", response_model=InviteCodesPageOut)
async def list_invite_codes(
    q: str | None = Query(default=None),
    status_filter: InviteCodeStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> InviteCodesPageOut:
    return await invite_codes_service.list_invite_codes(
        db, q=q, status_filter=status_filter, limit=limit, offset=offset
    )


@router.post(
    "/invite-codes", response_model=list[InviteCodeOut], status_code=status.HTTP_201_CREATED
)
async def create_invite_codes(
    payload: InviteCodesCreate,
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> list[InviteCodeOut]:
    return await invite_codes_service.create_invite_codes(
        db, ActorContext(tenant_id=admin.id), payload
    )


@router.post("/invite-codes/delete", response_model=InviteCodesDeletedOut)
async def delete_invite_codes(
    payload: InviteCodesDelete,
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> InviteCodesDeletedOut:
    deleted = await invite_codes_service.delete_invite_codes(
        db, ActorContext(tenant_id=admin.id), payload.ids
    )
    return InviteCodesDeletedOut(deleted=deleted)


@router.patch("/invite-codes/{code_id}", response_model=InviteCodeOut)
async def update_invite_code(
    code_id: str,
    payload: InviteCodeUpdate,
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> InviteCodeOut:
    return await invite_codes_service.update_invite_code(
        db, ActorContext(tenant_id=admin.id), code_id, payload
    )


@router.delete("/invite-codes/{code_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_invite_code(
    code_id: str,
    admin: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
) -> None:
    await invite_codes_service.delete_invite_code(db, ActorContext(tenant_id=admin.id), code_id)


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
