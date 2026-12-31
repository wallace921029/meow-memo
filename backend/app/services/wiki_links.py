"""Wikilink extraction (`[[Note]]` and `[[kb:Doc]]`), backlink queries, and Wiki graph linting."""

from __future__ import annotations

import re
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import and_, delete, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    KnowledgeDocument,
    Note,
    NoteGroup,
    NoteLink,
    WikiCompileJob,
    WikiConfig,
)
from app.schemas.wiki import (
    BacklinkOut,
    CitedSourceOut,
    KnowledgeCitationOut,
    NoteLinkOut,
    NoteLinksOut,
    WikiBrokenLinkOut,
    WikiLintOut,
    WikiLintStatsOut,
    WikiOrphanNoteOut,
    WikiUncompiledDocOut,
)
from app.services.audit import ActorContext
from app.services.friends import resolve_note_access

# Strip fenced code blocks and inline code spans before scanning for [[...]]
_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
_WIKILINK_RE = re.compile(r"\[\[([^\[\]\n]{1,260})\]\]")

_INDEX_LIKE_TITLES = frozenset({"index", "index.md", "log", "log.md", "schema", "schema.md", "目录", "索引", "变更日志"})


@dataclass(frozen=True)
class ParsedWikiLink:
    target_type: str  # "note" | "knowledge"
    target_ref: str
    display_text: str | None
    context_snippet: str


def _mask_code_spans(content: str) -> str:
    """Replace code blocks/spans with same-length spaces so offsets match original content."""

    def _blank(m: re.Match[str]) -> str:
        return "".join("\n" if ch == "\n" else " " for ch in m.group(0))

    masked = _FENCED_CODE_RE.sub(_blank, content)
    return _INLINE_CODE_RE.sub(_blank, masked)


def _extract_snippet(content: str, start: int, end: int) -> str:
    line_start = content.rfind("\n", 0, start) + 1
    line_end = content.find("\n", end)
    if line_end == -1:
        line_end = len(content)
    line = content[line_start:line_end].strip()
    if len(line) > 220:
        rel_start = max(0, start - line_start - 60)
        line = line[rel_start : rel_start + 220].strip()
    return line[:280]


def extract_wikilinks(content: str) -> list[ParsedWikiLink]:
    """Extract unique `[[Note]]`, `[[Note|Alias]]`, `[[kb:Doc]]`, `[[kb:id|Alias]]` links."""
    if not content or "[[" not in content:
        return []
    masked = _mask_code_spans(content)
    seen: set[tuple[str, str, str | None]] = set()
    results: list[ParsedWikiLink] = []

    for match in _WIKILINK_RE.finditer(masked):
        raw = match.group(1).strip()
        if not raw:
            continue
        if "|" in raw:
            ref_part, alias_part = raw.split("|", 1)
            ref_part = ref_part.strip()
            alias: str | None = alias_part.strip() or None
        else:
            ref_part = raw
            alias = None

        if not ref_part:
            continue

        # Strip optional heading anchor [[Note#Section]] for note target resolution
        target_type = "note"
        lower_ref = ref_part.lower()
        if lower_ref.startswith("kb:"):
            target_type = "knowledge"
            ref_part = ref_part[3:].strip()
        elif lower_ref.startswith("note:"):
            target_type = "note"
            ref_part = ref_part[5:].strip()
        else:
            ref_part = ref_part.split("#", 1)[0].strip()

        if not ref_part:
            continue
        ref_part = ref_part[:255]
        if alias:
            alias = alias[:255]

        dedup_key = (target_type, ref_part.lower(), alias)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        snippet = _extract_snippet(content, match.start(), match.end())
        results.append(
            ParsedWikiLink(
                target_type=target_type,
                target_ref=ref_part,
                display_text=alias,
                context_snippet=snippet,
            )
        )
    return results


def _normalize_title_key(value: str) -> str:
    v = value.strip().lower()
    if v.endswith(".md"):
        v = v[:-3].strip()
    return v


async def sync_note_links(db: AsyncSession, note: Note) -> None:
    """Rebuild all outgoing NoteLink rows for `note` inside its owner tenant."""
    await db.execute(delete(NoteLink).where(NoteLink.source_note_id == note.id))

    if note.deleted_at is not None:
        return

    parsed = extract_wikilinks(note.content or "")
    if not parsed:
        return

    tenant_id = note.tenant_id

    # Load candidate active notes & knowledge docs for fast exact/case-insensitive resolution
    note_refs = [p for p in parsed if p.target_type == "note"]
    kb_refs = [p for p in parsed if p.target_type == "knowledge"]

    notes_by_id: dict[str, str] = {}
    notes_by_key: dict[str, str] = {}
    if note_refs:
        rows = (
            await db.execute(
                select(Note.id, Note.title)
                .where(Note.tenant_id == tenant_id, Note.deleted_at.is_(None))
                .order_by(desc(Note.updated_at))
            )
        ).all()
        for nid, title in rows:
            notes_by_id[nid] = nid
            key = _normalize_title_key(title)
            notes_by_key.setdefault(key, nid)

    kb_by_id: dict[str, str] = {}
    kb_by_key: dict[str, str] = {}
    if kb_refs:
        kb_rows = (
            await db.execute(
                select(KnowledgeDocument.id, KnowledgeDocument.title)
                .where(
                    KnowledgeDocument.tenant_id == tenant_id,
                    KnowledgeDocument.deleted_at.is_(None),
                )
                .order_by(desc(KnowledgeDocument.updated_at))
            )
        ).all()
        for did, title in kb_rows:
            kb_by_id[did] = did
            key = _normalize_title_key(title)
            kb_by_key.setdefault(key, did)

    for link in parsed:
        target_note_id: str | None = None
        target_kb_id: str | None = None
        if link.target_type == "note":
            target_note_id = notes_by_id.get(link.target_ref) or notes_by_key.get(
                _normalize_title_key(link.target_ref)
            )
            if target_note_id == note.id:
                # Ignore self-referential backlinks noise? Keep outlink resolved or allow self
                pass
        else:
            target_kb_id = kb_by_id.get(link.target_ref) or kb_by_key.get(
                _normalize_title_key(link.target_ref)
            )

        db.add(
            NoteLink(
                tenant_id=tenant_id,
                source_note_id=note.id,
                target_type=link.target_type,
                target_note_id=target_note_id,
                target_knowledge_doc_id=target_kb_id,
                target_ref=link.target_ref,
                display_text=link.display_text,
                context_snippet=link.context_snippet,
            )
        )


async def relink_broken_links_for_note(db: AsyncSession, note: Note) -> None:
    """Resolve previously broken note links that now match `note.id` or `note.title`."""
    if note.deleted_at is not None:
        return
    key = _normalize_title_key(note.title)
    rows = (
        await db.execute(
            select(NoteLink).where(
                NoteLink.tenant_id == note.tenant_id,
                NoteLink.target_type == "note",
                NoteLink.target_note_id.is_(None),
            )
        )
    ).scalars().all()
    for link in rows:
        if link.target_ref == note.id or _normalize_title_key(link.target_ref) == key:
            link.target_note_id = note.id


async def clear_inbound_links_for_note(db: AsyncSession, note_id: str) -> None:
    """When a note is soft-deleted, mark inbound links as unresolved (broken)."""
    rows = (
        await db.execute(select(NoteLink).where(NoteLink.target_note_id == note_id))
    ).scalars().all()
    for link in rows:
        link.target_note_id = None


async def relink_broken_links_for_knowledge_doc(db: AsyncSession, doc: KnowledgeDocument) -> None:
    if doc.deleted_at is not None:
        return
    key = _normalize_title_key(doc.title)
    rows = (
        await db.execute(
            select(NoteLink).where(
                NoteLink.tenant_id == doc.tenant_id,
                NoteLink.target_type == "knowledge",
                NoteLink.target_knowledge_doc_id.is_(None),
            )
        )
    ).scalars().all()
    for link in rows:
        if link.target_ref == doc.id or _normalize_title_key(link.target_ref) == key:
            link.target_knowledge_doc_id = doc.id


async def get_note_links(db: AsyncSession, viewer_id: str, note_id: str) -> NoteLinksOut:
    note, _, _ = await resolve_note_access(db, viewer_id, note_id)

    # Outlinks from this note
    out_rows = (
        await db.execute(
            select(NoteLink)
            .where(NoteLink.source_note_id == note.id)
            .order_by(NoteLink.created_at, NoteLink.id)
        )
    ).scalars().all()

    target_note_ids = [r.target_note_id for r in out_rows if r.target_note_id]
    target_kb_ids = [r.target_knowledge_doc_id for r in out_rows if r.target_knowledge_doc_id]

    target_notes_map: dict[str, Note] = {}
    if target_note_ids:
        for n in (
            await db.execute(
                select(Note).where(Note.id.in_(target_note_ids), Note.deleted_at.is_(None))
            )
        ).scalars().all():
            target_notes_map[n.id] = n

    target_kb_map: dict[str, KnowledgeDocument] = {}
    if target_kb_ids:
        for d in (
            await db.execute(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.id.in_(target_kb_ids),
                    KnowledgeDocument.deleted_at.is_(None),
                )
            )
        ).scalars().all():
            target_kb_map[d.id] = d

    outlinks: list[NoteLinkOut] = []
    cited_sources: list[CitedSourceOut] = []
    seen_kb_ids: set[str] = set()

    for r in out_rows:
        if r.target_type == "note":
            tn = target_notes_map.get(r.target_note_id) if r.target_note_id else None
            outlinks.append(
                NoteLinkOut(
                    id=r.id,
                    target_type="note",
                    target_note_id=tn.id if tn else None,
                    target_ref=r.target_ref,
                    display_text=r.display_text,
                    resolved_title=tn.title if tn else None,
                    is_broken=(tn is None),
                    context_snippet=r.context_snippet,
                )
            )
        else:
            kd = target_kb_map.get(r.target_knowledge_doc_id) if r.target_knowledge_doc_id else None
            outlinks.append(
                NoteLinkOut(
                    id=r.id,
                    target_type="knowledge",
                    target_knowledge_doc_id=kd.id if kd else None,
                    target_ref=r.target_ref,
                    display_text=r.display_text,
                    resolved_title=kd.title if kd else None,
                    is_broken=(kd is None),
                    context_snippet=r.context_snippet,
                )
            )
            if kd and kd.id not in seen_kb_ids and kd.tenant_id == viewer_id:
                seen_kb_ids.add(kd.id)
                cited_sources.append(
                    CitedSourceOut(
                        document_id=kd.id,
                        base_id=kd.base_id,
                        title=kd.title,
                        kind=kd.kind,  # type: ignore[arg-type]
                        source_url=kd.source_url,
                        display_text=r.display_text,
                        context_snippet=r.context_snippet,
                    )
                )

    # Inbound backlinks (restricted to active notes in the same tenant as viewer)
    back_rows = (
        await db.execute(
            select(Note, NoteLink.context_snippet)
            .join(NoteLink, NoteLink.source_note_id == Note.id)
            .where(
                NoteLink.target_note_id == note.id,
                Note.tenant_id == viewer_id,
                Note.deleted_at.is_(None),
                Note.id != note.id,
            )
            .order_by(desc(Note.updated_at))
        )
    ).all()

    seen_back_ids: set[str] = set()
    backlinks: list[BacklinkOut] = []
    for src_note, snippet in back_rows:
        if src_note.id in seen_back_ids:
            continue
        seen_back_ids.add(src_note.id)
        backlinks.append(
            BacklinkOut(
                note_id=src_note.id,
                title=src_note.title,
                group_id=src_note.group_id,
                context_snippet=snippet or "",
                updated_at=src_note.updated_at,
            )
        )

    return NoteLinksOut(
        outlinks=outlinks,
        backlinks=backlinks,
        cited_sources=cited_sources,
    )


async def get_knowledge_doc_citations(
    db: AsyncSession, actor: ActorContext, doc_id: str
) -> list[KnowledgeCitationOut]:
    doc = (
        await db.execute(
            select(KnowledgeDocument).where(
                KnowledgeDocument.id == doc_id,
                KnowledgeDocument.tenant_id == actor.tenant_id,
                KnowledgeDocument.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="知识库文档不存在")

    rows = (
        await db.execute(
            select(Note, NoteLink.display_text, NoteLink.context_snippet)
            .join(NoteLink, NoteLink.source_note_id == Note.id)
            .where(
                NoteLink.tenant_id == actor.tenant_id,
                NoteLink.target_knowledge_doc_id == doc.id,
                Note.deleted_at.is_(None),
            )
            .order_by(desc(Note.updated_at))
        )
    ).all()

    cfg_gid = await db.scalar(
        select(WikiConfig.wiki_group_id).where(WikiConfig.tenant_id == actor.tenant_id)
    )
    wiki_subtree = (
        await _collect_subtree_group_ids(db, actor.tenant_id, cfg_gid) if cfg_gid else set()
    )

    seen: set[str] = set()
    out: list[KnowledgeCitationOut] = []
    for note, display_text, snippet in rows:
        if note.id in seen:
            continue
        seen.add(note.id)
        out.append(
            KnowledgeCitationOut(
                note_id=note.id,
                title=note.title,
                group_id=note.group_id,
                is_wiki=bool(note.group_id and note.group_id in wiki_subtree),
                display_text=display_text,
                context_snippet=snippet or "",
                updated_at=note.updated_at,
            )
        )
    return out


async def _collect_subtree_group_ids(
    db: AsyncSession, tenant_id: str, root_group_id: str
) -> set[str]:
    groups = (
        await db.execute(
            select(NoteGroup.id, NoteGroup.parent_id).where(
                NoteGroup.tenant_id == tenant_id,
                NoteGroup.deleted_at.is_(None),
            )
        )
    ).all()
    children_map: dict[str | None, list[str]] = {}
    for gid, pid in groups:
        children_map.setdefault(pid, []).append(gid)
    result: set[str] = set()
    stack = [root_group_id]
    while stack:
        curr = stack.pop()
        if curr in result:
            continue
        result.add(curr)
        stack.extend(children_map.get(curr, []))
    return result


async def lint_wiki_graph(
    db: AsyncSession,
    tenant_id: str,
    group_id: str | None = None,
) -> WikiLintOut:
    """Inspect Wiki graph health: broken links, orphan notes, and uncompiled KB documents."""
    note_stmt = select(Note).where(Note.tenant_id == tenant_id, Note.deleted_at.is_(None))
    if group_id:
        subtree_ids = await _collect_subtree_group_ids(db, tenant_id, group_id)
        note_stmt = note_stmt.where(Note.group_id.in_(subtree_ids))

    notes = list((await db.execute(note_stmt.order_by(desc(Note.updated_at)))).scalars().all())
    notes_by_id = {n.id: n for n in notes}
    note_ids = list(notes_by_id.keys())

    links: list[NoteLink] = []
    if note_ids:
        links = list(
            (
                await db.execute(
                    select(NoteLink).where(
                        NoteLink.tenant_id == tenant_id,
                        NoteLink.source_note_id.in_(note_ids),
                    )
                )
            )
            .scalars()
            .all()
        )

    # All active note ids & kb doc ids for verifying resolution accurately
    active_note_ids = set(
        (
            await db.execute(
                select(Note.id).where(Note.tenant_id == tenant_id, Note.deleted_at.is_(None))
            )
        )
        .scalars()
        .all()
    )
    all_kb_docs = list(
        (
            await db.execute(
                select(KnowledgeDocument)
                .where(
                    KnowledgeDocument.tenant_id == tenant_id,
                    KnowledgeDocument.deleted_at.is_(None),
                )
                .order_by(desc(KnowledgeDocument.updated_at))
            )
        )
        .scalars()
        .all()
    )
    active_kb_ids = {d.id for d in all_kb_docs}
    ready_kb_docs = [d for d in all_kb_docs if d.status == "ready"]

    broken_links: list[WikiBrokenLinkOut] = []
    for link in links:
        src = notes_by_id.get(link.source_note_id)
        if not src:
            continue
        is_broken = (
            (link.target_type == "note" and (not link.target_note_id or link.target_note_id not in active_note_ids))
            or (
                link.target_type == "knowledge"
                and (not link.target_knowledge_doc_id or link.target_knowledge_doc_id not in active_kb_ids)
            )
        )
        if is_broken:
            broken_links.append(
                WikiBrokenLinkOut(
                    source_note_id=src.id,
                    source_note_title=src.title,
                    target_type=link.target_type,  # type: ignore[arg-type]
                    target_ref=link.target_ref,
                    display_text=link.display_text,
                    context_snippet=link.context_snippet,
                )
            )

    # Inbound note links from anywhere in the tenant
    inbound_note_ids: set[str] = set()
    if note_ids:
        inbound_note_ids = set(
            (
                await db.execute(
                    select(NoteLink.target_note_id)
                    .join(Note, Note.id == NoteLink.source_note_id)
                    .where(
                        NoteLink.tenant_id == tenant_id,
                        NoteLink.target_note_id.in_(note_ids),
                        NoteLink.source_note_id != NoteLink.target_note_id,
                        Note.deleted_at.is_(None),
                    )
                    .distinct()
                )
            )
            .scalars()
            .all()
        )

    orphan_notes: list[WikiOrphanNoteOut] = []
    for n in notes:
        if n.id in inbound_note_ids:
            continue
        if _normalize_title_key(n.title) in _INDEX_LIKE_TITLES:
            continue
        orphan_notes.append(
            WikiOrphanNoteOut(
                note_id=n.id,
                title=n.title,
                group_id=n.group_id,
                updated_at=n.updated_at,
            )
        )

    # Cited knowledge documents across all active notes (or scoped notes)
    cited_kb_ids = set(
        (
            await db.execute(
                select(NoteLink.target_knowledge_doc_id)
                .join(Note, Note.id == NoteLink.source_note_id)
                .where(
                    NoteLink.tenant_id == tenant_id,
                    NoteLink.target_knowledge_doc_id.is_not(None),
                    Note.deleted_at.is_(None),
                )
                .distinct()
            )
        )
        .scalars()
        .all()
    )
    # Entries cite a long document from its first part on, but the rest is still to be compiled.
    cited_kb_ids -= set(
        await db.scalars(
            select(WikiCompileJob.item_id).where(
                WikiCompileJob.tenant_id == tenant_id,
                WikiCompileJob.kind == "document",
                WikiCompileJob.state != "done",
                WikiCompileJob.progress.is_not(None),
            )
        )
    )

    uncompiled_docs: list[WikiUncompiledDocOut] = [
        WikiUncompiledDocOut(
            document_id=d.id,
            base_id=d.base_id,
            title=d.title,
            kind=d.kind,  # type: ignore[arg-type]
            char_count=d.char_count,
            updated_at=d.updated_at,
        )
        for d in ready_kb_docs
        if d.id not in cited_kb_ids
    ]

    return WikiLintOut(
        group_id=group_id,
        stats=WikiLintStatsOut(
            total_notes=len(notes),
            total_links=len(links),
            broken_link_count=len(broken_links),
            orphan_note_count=len(orphan_notes),
            cited_document_count=len(cited_kb_ids & active_kb_ids),
            uncompiled_document_count=len(uncompiled_docs),
        ),
        broken_links=broken_links[:100],
        orphan_notes=orphan_notes[:100],
        uncompiled_documents=uncompiled_docs[:100],
        semantic_issues=[],
    )
