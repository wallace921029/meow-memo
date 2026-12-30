from __future__ import annotations

from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core.database import get_db
from app.schemas.note_shares import (
    NoteShareOut,
    NoteShareUpdate,
    PublicShareOut,
    PublicShareVerifyRequest,
)
from app.services import note_shares as share_service
from app.services.audit import ActorContext

router = APIRouter(tags=["note-shares"])


# ---------------------------------------------------------------------------
# Authenticated Owner Endpoints
# ---------------------------------------------------------------------------


@router.get("/note-shares", response_model=list[NoteShareOut])
async def list_my_shares(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[NoteShareOut]:
    return await share_service.list_my_shares(db, actor.tenant_id)


@router.get("/notes/{note_id}/share", response_model=NoteShareOut | None)
async def get_note_share(
    note_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> NoteShareOut | None:
    return await share_service.get_note_share(db, actor.tenant_id, note_id)


@router.put("/notes/{note_id}/share", response_model=NoteShareOut)
async def upsert_note_share(
    note_id: str,
    payload: NoteShareUpdate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> NoteShareOut:
    return await share_service.upsert_note_share(db, actor, note_id, payload)


@router.delete("/notes/{note_id}/share", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note_share(
    note_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await share_service.delete_note_share(db, actor, note_id)


# ---------------------------------------------------------------------------
# Public Anonymous Endpoints (NO login / JWT required)
# ---------------------------------------------------------------------------


@router.get("/public/shares/{share_token}", response_model=PublicShareOut)
async def read_public_share(
    share_token: str,
    x_share_token: str | None = Header(default=None, alias="X-Share-Token"),
    db: AsyncSession = Depends(get_db),
) -> PublicShareOut:
    return await share_service.get_public_share(db, share_token, access_token=x_share_token)


@router.post("/public/shares/{share_token}/verify", response_model=PublicShareOut)
async def verify_public_share(
    share_token: str,
    payload: PublicShareVerifyRequest,
    db: AsyncSession = Depends(get_db),
) -> PublicShareOut:
    return await share_service.verify_public_share_password(db, share_token, payload.password)
