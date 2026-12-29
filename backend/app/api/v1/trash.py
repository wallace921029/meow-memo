from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core.database import get_db
from app.schemas.trash import TrashItemOut
from app.services import trash as trash_service
from app.services.audit import ActorContext

router = APIRouter(prefix="/trash", tags=["trash"])


@router.get("", response_model=list[TrashItemOut])
async def list_trash(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[TrashItemOut]:
    return await trash_service.list_trash(db, actor.tenant_id)


@router.delete("/empty")
async def empty_trash(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    purged = await trash_service.empty_trash(db, actor)
    return {"purged": purged}


@router.post("/{resource_type}/{item_id}/restore", status_code=status.HTTP_204_NO_CONTENT)
async def restore_item(
    resource_type: str,
    item_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await trash_service.restore_trash_item(db, actor, resource_type, item_id)


@router.delete("/{resource_type}/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def purge_item(
    resource_type: str,
    item_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await trash_service.permanently_delete_trash_item(db, actor, resource_type, item_id)
