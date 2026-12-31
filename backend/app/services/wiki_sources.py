"""What becomes of Wiki entries when the notes and documents they were made from are deleted.

An entry that was built from deleted sources only goes to the trash with them, and comes back with
them. One that also has something from another source stays, as does one that the user wrote.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import KnowledgeBase, KnowledgeDocument, Note, NoteLink, WikiCompileJob
from app.services import wiki_jobs, wiki_topics
from app.services.audit import ActorContext, record_audit
from app.services.wiki_links import clear_inbound_links_for_note, sync_note_links

Source = tuple[wiki_jobs.Kind, str]


async def _find_entries_only_from(
    db: AsyncSession, tenant_id: str, deleted: set[Source]
) -> list[Note]:
    root_id = await wiki_topics.get_root_id(db, tenant_id)
    if root_id is None or not deleted:
        return []
    topics = await wiki_topics.load_topics(db, tenant_id, root_id)
    entries = await wiki_topics.load_entries(db, topics)
    entry_ids = [entry.id for entry in entries]
    sources: dict[str, set[Source]] = {id_: set() for id_ in entry_ids}
    built = {entry.id for entry in entries if entry.source_type == "mcp"}

    jobs = await db.scalars(
        select(WikiCompileJob).where(
            WikiCompileJob.tenant_id == tenant_id, WikiCompileJob.progress.is_not(None)
        )
    )
    for job in jobs:
        progress = wiki_jobs.read_progress(job)
        built.update(progress.created)
        for id_ in {*progress.entries, *progress.created} & sources.keys():
            sources[id_].add((job.kind, job.item_id))  # type: ignore[arg-type]
    links = await db.execute(
        select(NoteLink.source_note_id, NoteLink.target_note_id, NoteLink.target_knowledge_doc_id)
        .where(NoteLink.tenant_id == tenant_id, NoteLink.source_note_id.in_(entry_ids))
    )
    for id_, note_id, document_id in links:
        if document_id is not None:
            sources[id_].add(("document", document_id))
        elif note_id is not None:
            sources[id_].add(("note", note_id))

    found = [e for e in entries if e.id in built and sources[e.id] & deleted]
    others = set().union(*(sources[e.id] for e in found)) - deleted
    # Links between entries say nothing about where the text is from.
    wiki_groups = {root_id, *topics.name_by_group}
    note_rows = await db.execute(
        select(Note.id, Note.group_id).where(
            Note.id.in_([id_ for kind, id_ in others if kind == "note"]), Note.deleted_at.is_(None)
        )
    )
    live: set[Source] = {("note", id_) for id_, group in note_rows if group not in wiki_groups}
    documents = await db.scalars(
        select(KnowledgeDocument.id)
        .join(KnowledgeBase, KnowledgeBase.id == KnowledgeDocument.base_id)
        .where(
            KnowledgeDocument.id.in_([id_ for kind, id_ in others if kind == "document"]),
            KnowledgeDocument.deleted_at.is_(None),
            KnowledgeBase.deleted_at.is_(None),
        )
    )
    live.update(("document", id_) for id_ in documents)
    return [e for e in found if not sources[e.id] & live]


async def trash_entries(
    db: AsyncSession, actor: ActorContext, tenant_id: str, deleted: set[Source], now: datetime
) -> list[str]:
    """Call it before the sources are changed, and `update_index` with the result after the commit.

    The entries get the `deleted_at` of their sources, by which they are found again.
    """
    entries = await _find_entries_only_from(db, tenant_id, deleted)
    for entry in entries:
        entry.deleted_at = now
        entry.updated_by_user_id = actor.tenant_id
        await sync_note_links(db, entry)
        await clear_inbound_links_for_note(db, entry.id)
    titles = [entry.title for entry in entries]
    if titles:
        await record_audit(
            db,
            actor,
            "delete_wiki_entries",
            "wiki",
            None,
            f"原文已删除，{len(titles)} 篇词条一并移入回收站：{'、'.join(titles)}"[:300],
        )
    return titles


async def update_index(db: AsyncSession, tenant_id: str, dropped: list[str]) -> None:
    root_id = await wiki_topics.get_root_id(db, tenant_id) if dropped else None
    if root_id is not None:
        # The Wiki belongs to the owner of the sources, whoever deleted them.
        owner = ActorContext(tenant_id=tenant_id, actor_type="user")
        await wiki_topics.update_index(db, owner, root_id, dropped=dropped)


async def find_trashed_entries(
    db: AsyncSession, tenant_id: str, restored: dict[Source, str], deleted_at: set[datetime]
) -> list[Note]:
    """Entries that were deleted together with one of these sources, given with their titles."""
    root_id = await wiki_topics.get_root_id(db, tenant_id)
    if root_id is None or not restored:
        return []
    topics = await wiki_topics.load_topics(db, tenant_id, root_id)
    entries = await db.scalars(
        select(Note).where(
            Note.tenant_id == tenant_id,
            Note.group_id.in_([root_id, *topics.name_by_group]),
            Note.deleted_at.in_(deleted_at),
        )
    )
    built: set[str] = set()
    for job in await db.scalars(
        select(WikiCompileJob).where(
            WikiCompileJob.tenant_id == tenant_id,
            WikiCompileJob.item_id.in_([id_ for _, id_ in restored]),
        )
    ):
        progress = wiki_jobs.read_progress(job)
        built.update(progress.entries, progress.created)
    # Notes in the trash have no links, so their text has to tell.
    marks = [
        f"[[kb:{id_}" if kind == "document" else f"[[{title}"
        for (kind, id_), title in restored.items()
    ]
    return [
        entry
        for entry in entries
        if entry.id in built or any(mark in (entry.content or "") for mark in marks)
    ]
