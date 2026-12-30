from __future__ import annotations

import io
import re
import zipfile
from collections import defaultdict

from fastapi import HTTPException, status
from sqlalchemy import asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.models.models import Note, NoteGroup, NoteShare
from app.schemas.notes import (
    NoteCreate,
    NoteGroupCreate,
    NoteGroupOut,
    NoteGroupUpdate,
    NoteOut,
    NotePageOut,
    NoteSummaryOut,
    NoteTreeItem,
    NoteTreeOut,
    NoteUpdate,
)
from app.services.audit import ActorContext, record_audit
from app.services.embedding import build_note_embed_text, sync_item_embedding
from app.services.frontmatter import extract_frontmatter_tags, parse_frontmatter


def normalize_tags(tags: list[str] | None) -> list[str]:
    if not tags:
        return []
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in tags:
        t = raw.strip()
        if t and t not in seen:
            seen.add(t)
            cleaned.append(t)
    return cleaned


DEFAULT_UNTITLED_TITLES = {"", "未命名笔记", "无标题笔记", "未命名文本"}


def derive_title_from_content(content: str, max_len: int = 80) -> str | None:
    meta, body = parse_frontmatter(content)
    fm_title = meta.get("title")
    if isinstance(fm_title, str) and fm_title.strip():
        return fm_title.strip()[:max_len]

    for raw_line in (body or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # Strip common Markdown prefixes (# headings, quotes, todo checkboxes, list bullets)
        line = re.sub(r"^#{1,6}\s+", "", line)
        line = re.sub(r"^>\s+", "", line)
        line = re.sub(r"^-\s+\[[ xX]\]\s+", "", line)
        line = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", line)
        # Strip simple inline emphasis / backticks
        line = re.sub(r"[*_`~]+", "", line).strip()
        if line:
            return line[:max_len]
    return None


def resolve_note_title(title: str | None, content: str) -> str:
    cleaned = (title or "").strip()
    if cleaned and cleaned not in DEFAULT_UNTITLED_TITLES:
        return cleaned[:255]
    derived = derive_title_from_content(content)
    if derived:
        return derived
    return "未命名笔记"


def make_excerpt(content: str, max_len: int = 160) -> str:
    _, body = parse_frontmatter(content)
    compact = " ".join(body.strip().split())
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 1] + "…"


def to_note_summary(note: Note, is_shared: bool = False) -> NoteSummaryOut:
    return NoteSummaryOut(
        id=note.id,
        group_id=note.group_id,
        title=note.title,
        note_type=note.note_type,  # type: ignore[arg-type]
        excerpt=make_excerpt(note.content),
        tags=list(note.tags or []),
        is_pinned=note.is_pinned,
        is_shared=is_shared,
        source_type=note.source_type,
        source_label=note.source_label,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


def to_note_out(note: Note, is_shared: bool = False) -> NoteOut:
    return NoteOut(
        id=note.id,
        group_id=note.group_id,
        title=note.title,
        note_type=note.note_type,  # type: ignore[arg-type]
        content=note.content,
        tags=list(note.tags or []),
        is_pinned=note.is_pinned,
        is_shared=is_shared,
        source_type=note.source_type,
        source_label=note.source_label,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


async def _load_active_shared_note_ids(
    db: AsyncSession, tenant_id: str, note_ids: list[str]
) -> set[str]:
    if not note_ids:
        return set()
    now = utcnow()
    res = await db.execute(
        select(NoteShare.note_id, NoteShare.expires_at).where(
            NoteShare.tenant_id == tenant_id,
            NoteShare.note_id.in_(note_ids),
            NoteShare.is_enabled.is_(True),
        )
    )
    active: set[str] = set()
    for nid, exp in res.all():
        exp_utc = ensure_utc(exp)
        if exp_utc is None or exp_utc > now:
            active.add(nid)
    return active


async def _ensure_group_exists(db: AsyncSession, tenant_id: str, group_id: str) -> NoteGroup:
    res = await db.execute(
        select(NoteGroup).where(
            NoteGroup.id == group_id,
            NoteGroup.tenant_id == tenant_id,
            NoteGroup.deleted_at.is_(None),
        )
    )
    group = res.scalar_one_or_none()
    if group is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分组不存在")
    return group


async def list_group_tree(db: AsyncSession, tenant_id: str) -> list[NoteGroupOut]:
    groups_res = await db.execute(
        select(NoteGroup)
        .where(NoteGroup.tenant_id == tenant_id, NoteGroup.deleted_at.is_(None))
        .order_by(asc(NoteGroup.sort_order), asc(NoteGroup.created_at))
    )
    groups = list(groups_res.scalars().all())

    counts_res = await db.execute(
        select(Note.group_id, func.count(Note.id))
        .where(Note.tenant_id == tenant_id, Note.deleted_at.is_(None), Note.group_id.is_not(None))
        .group_by(Note.group_id)
    )
    counts = {gid: int(cnt) for gid, cnt in counts_res.all()}

    nodes: dict[str, NoteGroupOut] = {}
    for g in groups:
        nodes[g.id] = NoteGroupOut(
            id=g.id,
            parent_id=g.parent_id,
            name=g.name,
            sort_order=g.sort_order,
            note_count=counts.get(g.id, 0),
            created_at=g.created_at,
            updated_at=g.updated_at,
            children=[],
        )

    roots: list[NoteGroupOut] = []
    for g in groups:
        node = nodes[g.id]
        if g.parent_id and g.parent_id in nodes:
            nodes[g.parent_id].children.append(node)
        else:
            roots.append(node)

    return roots


async def get_note_tree(db: AsyncSession, tenant_id: str) -> NoteTreeOut:
    groups = await list_group_tree(db, tenant_id)
    rows = await db.execute(
        select(Note.id, Note.group_id, Note.title)
        .where(Note.tenant_id == tenant_id, Note.deleted_at.is_(None))
        .order_by(desc(Note.is_pinned), desc(Note.updated_at), Note.id)
    )
    return NoteTreeOut(
        groups=groups,
        notes=[NoteTreeItem.model_validate(row) for row in rows.mappings()],
    )


async def create_group(
    db: AsyncSession, actor: ActorContext, data: NoteGroupCreate
) -> NoteGroupOut:
    if data.parent_id:
        await _ensure_group_exists(db, actor.tenant_id, data.parent_id)

    group = NoteGroup(
        tenant_id=actor.tenant_id,
        parent_id=data.parent_id,
        name=data.name.strip(),
        sort_order=data.sort_order,
    )
    db.add(group)
    await db.flush()
    await record_audit(
        db, actor, "create_note_group", "note_group", group.id, f"创建分组「{group.name}」"
    )
    await db.commit()
    await db.refresh(group)
    return NoteGroupOut(
        id=group.id,
        parent_id=group.parent_id,
        name=group.name,
        sort_order=group.sort_order,
        note_count=0,
        created_at=group.created_at,
        updated_at=group.updated_at,
        children=[],
    )


async def update_group(
    db: AsyncSession, actor: ActorContext, group_id: str, data: NoteGroupUpdate
) -> NoteGroupOut:
    group = await _ensure_group_exists(db, actor.tenant_id, group_id)

    fields_set = data.model_fields_set
    if "parent_id" in fields_set:
        if data.parent_id == group_id:
            raise HTTPException(status_code=400, detail="不能将分组设为自身的子分组")
        if data.parent_id is not None:
            await _ensure_group_exists(db, actor.tenant_id, data.parent_id)
            # Cycle detection: walk up from target parent
            all_res = await db.execute(
                select(NoteGroup.id, NoteGroup.parent_id).where(
                    NoteGroup.tenant_id == actor.tenant_id, NoteGroup.deleted_at.is_(None)
                )
            )
            parent_map = {gid: pid for gid, pid in all_res.all()}
            cur = data.parent_id
            while cur is not None:
                if cur == group_id:
                    raise HTTPException(status_code=400, detail="不能形成循环嵌套分组")
                cur = parent_map.get(cur)
        group.parent_id = data.parent_id

    if "name" in fields_set and data.name is not None:
        group.name = data.name.strip()
    if "sort_order" in fields_set and data.sort_order is not None:
        group.sort_order = data.sort_order

    await record_audit(
        db, actor, "update_note_group", "note_group", group.id, f"更新分组「{group.name}」"
    )
    await db.commit()
    await db.refresh(group)
    return NoteGroupOut(
        id=group.id,
        parent_id=group.parent_id,
        name=group.name,
        sort_order=group.sort_order,
        note_count=0,
        created_at=group.created_at,
        updated_at=group.updated_at,
        children=[],
    )


async def delete_group(
    db: AsyncSession, actor: ActorContext, group_id: str, delete_notes: bool = False
) -> None:
    group = await _ensure_group_exists(db, actor.tenant_id, group_id)
    now = utcnow()

    # Collect descendant groups too
    all_res = await db.execute(
        select(NoteGroup).where(
            NoteGroup.tenant_id == actor.tenant_id, NoteGroup.deleted_at.is_(None)
        )
    )
    all_groups = list(all_res.scalars().all())
    children_map: dict[str | None, list[NoteGroup]] = defaultdict(list)
    for g in all_groups:
        children_map[g.parent_id].append(g)

    to_delete_ids: list[str] = []
    stack = [group_id]
    while stack:
        gid = stack.pop()
        to_delete_ids.append(gid)
        for child in children_map.get(gid, []):
            stack.append(child.id)

    for g in all_groups:
        if g.id in to_delete_ids:
            g.deleted_at = now

    notes_res = await db.execute(
        select(Note).where(
            Note.tenant_id == actor.tenant_id,
            Note.group_id.in_(to_delete_ids),
            Note.deleted_at.is_(None),
        )
    )
    for note in notes_res.scalars().all():
        if delete_notes:
            note.deleted_at = now
        else:
            note.group_id = None

    await record_audit(
        db, actor, "delete_note_group", "note_group", group.id, f"软删除分组「{group.name}」"
    )
    await db.commit()


async def list_notes_page(
    db: AsyncSession,
    tenant_id: str,
    group_id: str | None = None,
    ungrouped_only: bool = False,
    note_type: str | None = None,
    tag: str | None = None,
    q: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> NotePageOut:
    conditions = [Note.tenant_id == tenant_id, Note.deleted_at.is_(None)]
    if ungrouped_only:
        conditions.append(Note.group_id.is_(None))
    elif group_id:
        conditions.append(Note.group_id == group_id)
    if note_type in ("md", "txt"):
        conditions.append(Note.note_type == note_type)

    order_by = (desc(Note.is_pinned), desc(Note.updated_at), Note.id)
    has_text_filter = bool((tag and tag.strip()) or (q and q.strip()))

    if not has_text_filter:
        total_res = await db.execute(select(func.count()).select_from(Note).where(*conditions))
        total = int(total_res.scalar_one() or 0)
        res = await db.execute(
            select(Note).where(*conditions).order_by(*order_by).limit(limit).offset(offset)
        )
        sliced_rows = list(res.scalars().all())
        shared_ids = await _load_active_shared_note_ids(
            db, tenant_id, [n.id for n in sliced_rows]
        )
        items = [to_note_summary(n, is_shared=(n.id in shared_ids)) for n in sliced_rows]
        return NotePageOut(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            has_more=(offset + len(items)) < total,
        )

    res = await db.execute(select(Note).where(*conditions).order_by(*order_by))
    notes = list(res.scalars().all())

    if tag and tag.strip():
        tag_lower = tag.strip().lower()
        notes = [n for n in notes if any(t.lower() == tag_lower for t in (n.tags or []))]
    if q and q.strip():
        ql = q.strip().lower()
        notes = [
            n
            for n in notes
            if ql in n.title.lower()
            or ql in n.content.lower()
            or any(ql in t.lower() for t in (n.tags or []))
        ]

    total = len(notes)
    sliced = notes[offset : offset + limit]
    shared_ids = await _load_active_shared_note_ids(db, tenant_id, [n.id for n in sliced])
    items = [to_note_summary(n, is_shared=(n.id in shared_ids)) for n in sliced]
    return NotePageOut(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )


async def list_notes(
    db: AsyncSession,
    tenant_id: str,
    group_id: str | None = None,
    ungrouped_only: bool = False,
    note_type: str | None = None,
    tag: str | None = None,
    q: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[NoteSummaryOut]:
    page = await list_notes_page(
        db,
        tenant_id=tenant_id,
        group_id=group_id,
        ungrouped_only=ungrouped_only,
        note_type=note_type,
        tag=tag,
        q=q,
        limit=limit,
        offset=offset,
    )
    return page.items


async def get_note(db: AsyncSession, tenant_id: str, note_id: str) -> NoteOut:
    res = await db.execute(
        select(Note).where(
            Note.id == note_id, Note.tenant_id == tenant_id, Note.deleted_at.is_(None)
        )
    )
    note = res.scalar_one_or_none()
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="笔记不存在")
    shared_ids = await _load_active_shared_note_ids(db, tenant_id, [note.id])
    return to_note_out(note, is_shared=(note.id in shared_ids))


async def create_note(db: AsyncSession, actor: ActorContext, data: NoteCreate) -> NoteOut:
    if data.group_id:
        await _ensure_group_exists(db, actor.tenant_id, data.group_id)

    meta, _ = parse_frontmatter(data.content)
    fm_tags = extract_frontmatter_tags(meta)
    resolved_title = resolve_note_title(data.title, data.content)
    note = Note(
        tenant_id=actor.tenant_id,
        group_id=data.group_id,
        title=resolved_title,
        note_type=data.note_type,
        content=data.content,
        tags=normalize_tags([*(data.tags or []), *fm_tags]),
        is_pinned=data.is_pinned,
        source_type=actor.source_type,
        source_label=actor.source_label,
        source_key_id=actor.api_key_id,
    )
    db.add(note)
    await db.flush()
    await record_audit(
        db, actor, "create_note", "note", note.id, f"创建笔记「{note.title}」({note.note_type})"
    )
    await db.commit()
    await db.refresh(note)

    await sync_item_embedding(db, actor.tenant_id, "note", note.id, build_note_embed_text(note))
    return to_note_out(note)


async def update_note(
    db: AsyncSession,
    actor: ActorContext,
    note_id: str,
    data: NoteUpdate,
    append_content: str | None = None,
) -> NoteOut:
    res = await db.execute(
        select(Note).where(
            Note.id == note_id, Note.tenant_id == actor.tenant_id, Note.deleted_at.is_(None)
        )
    )
    note = res.scalar_one_or_none()
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="笔记不存在")

    fields_set = data.model_fields_set
    if "group_id" in fields_set:
        if data.group_id is not None:
            await _ensure_group_exists(db, actor.tenant_id, data.group_id)
        note.group_id = data.group_id
    if "note_type" in fields_set and data.note_type is not None:
        note.note_type = data.note_type
    if "content" in fields_set and data.content is not None:
        note.content = data.content
    if append_content:
        sep = "\n\n" if note.content and not note.content.endswith("\n") else ""
        note.content = f"{note.content}{sep}{append_content}"
    if "title" in fields_set:
        note.title = resolve_note_title(data.title, note.content)
    elif note.title in DEFAULT_UNTITLED_TITLES and ("content" in fields_set or append_content):
        note.title = resolve_note_title(note.title, note.content)
    if "tags" in fields_set and data.tags is not None:
        note.tags = normalize_tags(data.tags)
    elif "content" in fields_set or append_content:
        meta, _ = parse_frontmatter(note.content)
        fm_tags = extract_frontmatter_tags(meta)
        if fm_tags:
            note.tags = normalize_tags([*(note.tags or []), *fm_tags])
    if "is_pinned" in fields_set and data.is_pinned is not None:
        note.is_pinned = data.is_pinned

    if actor.actor_type == "mcp":
        note.source_type = "mcp"
        note.source_label = actor.source_label
        note.source_key_id = actor.api_key_id

    note.updated_at = utcnow()
    await record_audit(
        db, actor, "update_note", "note", note.id, f"更新笔记「{note.title}」"
    )
    await db.commit()
    await db.refresh(note)

    await sync_item_embedding(db, actor.tenant_id, "note", note.id, build_note_embed_text(note))
    return to_note_out(note)


async def soft_delete_note(db: AsyncSession, actor: ActorContext, note_id: str) -> None:
    res = await db.execute(
        select(Note).where(
            Note.id == note_id, Note.tenant_id == actor.tenant_id, Note.deleted_at.is_(None)
        )
    )
    note = res.scalar_one_or_none()
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="笔记不存在")
    note.deleted_at = utcnow()
    await record_audit(
        db, actor, "delete_note", "note", note.id, f"软删除笔记「{note.title}」"
    )
    await db.commit()


async def export_all_notes_zip(db: AsyncSession, tenant_id: str) -> bytes:
    groups_res = await db.execute(
        select(NoteGroup).where(NoteGroup.tenant_id == tenant_id, NoteGroup.deleted_at.is_(None))
    )
    groups = {g.id: g for g in groups_res.scalars().all()}

    def group_path(gid: str | None) -> str:
        parts: list[str] = []
        seen: set[str] = set()
        cur = gid
        while cur and cur in groups and cur not in seen:
            seen.add(cur)
            safe_name = groups[cur].name.replace("/", "_").replace("\\", "_")
            parts.append(safe_name)
            cur = groups[cur].parent_id
        parts.reverse()
        return "/".join(parts)

    notes_res = await db.execute(
        select(Note).where(Note.tenant_id == tenant_id, Note.deleted_at.is_(None))
    )
    buf = io.BytesIO()
    used_paths: set[str] = set()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for note in notes_res.scalars().all():
            folder = group_path(note.group_id)
            safe_title = (note.title.replace("/", "_").replace("\\", "_").strip() or "untitled")
            ext = "txt" if note.note_type == "txt" else "md"
            base_path = f"{folder}/{safe_title}" if folder else safe_title
            full_path = f"{base_path}.{ext}"
            counter = 1
            while full_path in used_paths:
                full_path = f"{base_path}_{counter}.{ext}"
                counter += 1
            used_paths.add(full_path)
            zf.writestr(full_path, note.content or "")

    return buf.getvalue()
