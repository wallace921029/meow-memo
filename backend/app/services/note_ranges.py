"""Which notes an API key may touch.

Entries of the Wiki are notes in the folder of the Wiki, but they have scopes of their own: an
agent that keeps the Wiki has no business in the other notes. A key with only one of the two
scopes works on its part. For a signed-in user, and for a key with both, there are no parts.

What a key reads is filtered: `limit_reads` hides the other part from every query of a session.
What it writes is checked beforehand by `check_note` and `check_folder`, as the services have to
see all notes to resolve links and to add up the storage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, and_, event, false, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from app.models.models import FileAsset, Note, NoteGroup, WikiConfig
from app.services.audit import ActorContext

Access = Literal["read", "write"]
_FILTERS = "note_range_filters"


@dataclass(frozen=True)
class NoteRange:
    tenant_id: str
    access: Access
    notes: bool
    wiki: bool
    root_id: str | None = None
    # The folder of the Wiki and all below it. Deleted ones count, for what is in the trash.
    wiki_ids: frozenset[str] = frozenset()
    # The folders that the Wiki is in.
    above_ids: frozenset[str] = frozenset()

    @property
    def is_full(self) -> bool:
        return self.notes and self.wiki

    def is_wiki(self, owner_id: str, group_id: str | None) -> bool:
        return owner_id == self.tenant_id and group_id in self.wiki_ids

    def need(self, *, wiki: bool) -> None:
        if self.wiki if wiki else self.notes:
            return
        place = "属于 Wiki" if wiki else "不在 Wiki 目录中"
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"目标{place}，当前 API Key 缺少所需权限 Scope: "
            f"{'wiki' if wiki else 'notes'}:{self.access}",
        )

    def _part(self, in_wiki: ColumnElement[bool], outside: ColumnElement[bool]) -> ColumnElement:
        if self.is_full:
            return true()
        return in_wiki if self.wiki else outside if self.notes else false()

    @property
    def note_filter(self) -> ColumnElement[bool]:
        own = Note.tenant_id == self.tenant_id
        return self._part(
            and_(own, Note.group_id.in_(self.wiki_ids)),
            or_(~own, Note.group_id.is_(None), Note.group_id.not_in(self.wiki_ids)),
        )

    @property
    def folder_filter(self) -> ColumnElement[bool]:
        own = NoteGroup.tenant_id == self.tenant_id
        return self._part(
            and_(own, NoteGroup.id.in_(self.wiki_ids)),
            or_(~own, NoteGroup.id.not_in(self.wiki_ids)),
        )

    @property
    def file_filter(self) -> ColumnElement[bool]:
        """A file goes with its note."""
        return or_(
            FileAsset.resource_type.is_(None),
            FileAsset.resource_type != "note",
            FileAsset.resource_id.in_(select(Note.id).where(self.note_filter)),
        )


async def load_range(db: AsyncSession, actor: ActorContext, access: Access) -> NoteRange:
    notes, wiki = (actor.has_scope(f"{family}:{access}") for family in ("notes", "wiki"))
    if notes == wiki:
        return NoteRange(actor.tenant_id, access, notes, wiki)
    root_id = await db.scalar(
        select(WikiConfig.wiki_group_id).where(WikiConfig.tenant_id == actor.tenant_id)
    )
    if root_id is None:
        return NoteRange(actor.tenant_id, access, notes, wiki)
    parents: dict[str, str | None] = dict(
        (
            await db.execute(
                select(NoteGroup.id, NoteGroup.parent_id).where(
                    NoteGroup.tenant_id == actor.tenant_id
                )
            )
        ).all()
    )
    children: dict[str | None, list[str]] = {}
    for group_id, parent_id in parents.items():
        children.setdefault(parent_id, []).append(group_id)
    below: set[str] = set()
    pending = [root_id]
    while pending:
        current = pending.pop()
        if current not in below:
            below.add(current)
            pending.extend(children.get(current, []))
    above: set[str] = set()
    parent = parents.get(root_id)
    while parent is not None and parent not in above:
        above.add(parent)
        parent = parents.get(parent)
    return NoteRange(
        actor.tenant_id, access, notes, wiki, root_id, frozenset(below), frozenset(above)
    )


async def limit_reads(db: AsyncSession, actor: ActorContext) -> None:
    """From here on, the session only finds the notes, folders and files that the key may read."""
    visible = await load_range(db, actor, "read")
    if not visible.is_full:
        db.info[_FILTERS] = [
            with_loader_criteria(Note, visible.note_filter, include_aliases=True),
            with_loader_criteria(NoteGroup, visible.folder_filter, include_aliases=True),
            with_loader_criteria(FileAsset, visible.file_filter, include_aliases=True),
        ]


@event.listens_for(Session, "do_orm_execute")
def _apply_filters(state: ORMExecuteState) -> None:
    filters = state.session.info.get(_FILTERS)
    if filters and state.is_select:
        state.statement = state.statement.options(*filters)


async def check_note(db: AsyncSession, actor: ActorContext, note_id: str, access: Access) -> None:
    """Also for a note in the trash. One that does not exist is left to the service."""
    allowed = await load_range(db, actor, access)
    if allowed.is_full:
        return
    place = (
        await db.execute(select(Note.tenant_id, Note.group_id).where(Note.id == note_id))
    ).one_or_none()
    if place is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="笔记不存在")
    allowed.need(wiki=allowed.is_wiki(*place))


async def check_folder(
    db: AsyncSession,
    actor: ActorContext,
    group_id: str | None,
    access: Access,
    *,
    whole: bool = False,
) -> None:
    """None is the place outside of all folders. `whole` is for what also affects the folders
    below, which the Wiki may be one of."""
    allowed = await load_range(db, actor, access)
    if allowed.is_full:
        return
    allowed.need(wiki=group_id in allowed.wiki_ids)
    if whole and group_id in allowed.above_ids:
        allowed.need(wiki=True)
