from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core.database import get_db
from app.schemas.notes import NoteGroupCreate, NoteGroupOut, NoteGroupUpdate
from app.services import notes as notes_service
from app.services import wiki_topics
from app.services.audit import ActorContext

router = APIRouter(prefix="/note-groups", tags=["note-groups"])


@router.get("", response_model=list[NoteGroupOut])
async def list_groups(
    exclude_wiki: bool = Query(default=False),
    wiki_only: bool = Query(default=False),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[NoteGroupOut]:
    return await notes_service.list_group_tree(
        db, actor.tenant_id, exclude_wiki=exclude_wiki, wiki_only=wiki_only
    )


@router.post("", response_model=NoteGroupOut, status_code=status.HTTP_201_CREATED)
async def create_group(
    payload: NoteGroupCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> NoteGroupOut:
    return await notes_service.create_group(db, actor, payload)


@router.patch("/{group_id}", response_model=NoteGroupOut)
async def update_group(
    group_id: str,
    payload: NoteGroupUpdate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> NoteGroupOut:
    return await notes_service.update_group(db, actor, group_id, payload)


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group(
    group_id: str,
    delete_notes: bool = Query(default=True),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await wiki_topics.delete_folder(db, actor, group_id, delete_notes=delete_notes)
