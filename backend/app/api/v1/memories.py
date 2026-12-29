from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core.database import get_db
from app.schemas.memories import (
    MemoryCreate,
    MemoryOut,
    MemoryPageOut,
    MemoryPromoteRequest,
    MemoryPromoteResponse,
    MemoryUpdate,
)
from app.services import memories as memories_service
from app.services.audit import ActorContext

router = APIRouter(prefix="/memories", tags=["memories"])


@router.get("", response_model=list[MemoryOut])
async def list_memories(
    tier: str | None = Query(default=None),
    status_filter: str | None = Query(default="active", alias="status"),
    tag: str | None = Query(default=None),
    min_importance: int | None = Query(default=None, ge=1, le=5),
    include_expired: bool = Query(default=False),
    expired_only: bool = Query(default=False),
    q: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[MemoryOut]:
    return await memories_service.list_memories(
        db,
        tenant_id=actor.tenant_id,
        tier=tier,
        status_filter=status_filter,
        tag=tag,
        min_importance=min_importance,
        include_expired=include_expired,
        expired_only=expired_only,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/page", response_model=MemoryPageOut)
async def list_memories_page(
    tier: str | None = Query(default=None),
    status_filter: str | None = Query(default="active", alias="status"),
    tag: str | None = Query(default=None),
    min_importance: int | None = Query(default=None, ge=1, le=5),
    include_expired: bool = Query(default=False),
    expired_only: bool = Query(default=False),
    q: str | None = Query(default=None),
    limit: int = Query(default=18, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> MemoryPageOut:
    return await memories_service.list_memories_page(
        db,
        tenant_id=actor.tenant_id,
        tier=tier,
        status_filter=status_filter,
        tag=tag,
        min_importance=min_importance,
        include_expired=include_expired,
        expired_only=expired_only,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=MemoryOut, status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: MemoryCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> MemoryOut:
    return await memories_service.create_memory(db, actor, payload)


@router.post("/promote", response_model=MemoryPromoteResponse, status_code=status.HTTP_201_CREATED)
async def promote_memories(
    payload: MemoryPromoteRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> MemoryPromoteResponse:
    return await memories_service.promote_memories(db, actor, payload)


@router.get("/{memory_id}", response_model=MemoryOut)
async def get_memory(
    memory_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> MemoryOut:
    return await memories_service.get_memory(db, actor.tenant_id, memory_id)


@router.patch("/{memory_id}", response_model=MemoryOut)
async def update_memory(
    memory_id: str,
    payload: MemoryUpdate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> MemoryOut:
    return await memories_service.update_memory(db, actor, memory_id, payload)


@router.post("/{memory_id}/archive", response_model=MemoryOut)
async def archive_memory(
    memory_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> MemoryOut:
    return await memories_service.archive_memory(db, actor, memory_id)


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await memories_service.soft_delete_memory(db, actor, memory_id)
