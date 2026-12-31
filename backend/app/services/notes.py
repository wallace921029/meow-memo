from __future__ import annotations

import io
import re
import zipfile
from collections import defaultdict

from fastapi import HTTPException, status
from sqlalchemy import asc, delete, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.core.note_images import inline_image_ids
from app.models.models import FileAsset, Note, NoteGroup, NoteRevision, NoteShare, WikiConfig
from app.schemas.friends import AccessRole, UserBriefOut
from app.schemas.wiki import NotePatchRequest, NoteRevisionOut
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
from typing import Literal

from app.services.embedding import (
    build_note_texts,
    get_vectorized_target_ids,
    note_has_embeddable_content,
    note_is_embeddable,
)
from app.services.embedding_queue import embed_after_save
from app.services.friends import (
    get_direct_shared_note_roles,
    get_shared_note_group_scope,
    load_collaborator_counts,
    load_user_briefs,
    pick_higher_role,
    resolve_note_access,
    resolve_note_group_access,
    role_at_least,
)
from app.services.frontmatter import extract_frontmatter_tags, parse_frontmatter
from app.services.storage import check_storage_quota, text_bytes
from app.services.wiki_links import (
    clear_inbound_links_for_note,
    relink_broken_links_for_note,
    sync_note_links,
)

MAX_REVISIONS_PER_NOTE = 30


async def _record_note_revision(
    db: AsyncSession,
    note: Note,
    *,
    prev_version: int,
    prev_title: str,
    prev_content: str,
    change_source: str,
    change_summary: str | None,
    created_by_user_id: str | None,
) -> None:
    """Save a snapshot of the note's previous state and prune older snapshots beyond MAX_REVISIONS_PER_NOTE."""
    rev = NoteRevision(
        tenant_id=note.tenant_id,
        note_id=note.id,
        version=prev_version,
        title=prev_title,
        content=prev_content,
        change_source=change_source,
        change_summary=(change_summary[:300] if change_summary else None),
        created_by_user_id=created_by_user_id,
    )
    db.add(rev)
    await db.flush()

    old_ids = list(
        (
            await db.execute(
                select(NoteRevision.id)
                .where(NoteRevision.note_id == note.id)
                .order_by(desc(NoteRevision.created_at), desc(NoteRevision.version))
                .offset(MAX_REVISIONS_PER_NOTE)
            )
        )
        .scalars()
        .all()
    )
    if old_ids:
        await db.execute(delete(NoteRevision).where(NoteRevision.id.in_(old_ids)))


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
        line = re.sub(r"^#{1,6}\s+", "", line)
        line = re.sub(r"^>\s+", "", line)
        line = re.sub(r"^-\s+\[[ xX]\]\s+", "", line)
        line = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", line)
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


def to_note_summary(
    note: Note,
    *,
    is_shared: bool = False,
    group_id_override: str | None = ...,  # type: ignore[assignment]
    owner: UserBriefOut | None = None,
    my_role: AccessRole = "owner",
    is_shared_with_me: bool = False,
    collaborator_count: int = 0,
    last_edited_by: UserBriefOut | None = None,
    embedding_status: Literal["indexed", "pending", "disabled"] = "disabled",
) -> NoteSummaryOut:
    resolved_group_id = note.group_id if group_id_override is ... else group_id_override
    return NoteSummaryOut(
        id=note.id,
        group_id=resolved_group_id,
        title=note.title,
        note_type=note.note_type,  # type: ignore[arg-type]
        excerpt=make_excerpt(note.content),
        tags=list(note.tags or []),
        is_pinned=note.is_pinned,
        is_shared=is_shared,
        version=int(note.version or 1),
        owner=owner,
        my_role=my_role,
        is_shared_with_me=is_shared_with_me,
        collaborator_count=collaborator_count,
        last_edited_by=last_edited_by,
        embedding_status=embedding_status,
        source_type=note.source_type,
        source_label=note.source_label,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


def to_note_out(
    note: Note,
    *,
    is_shared: bool = False,
    group_id_override: str | None = ...,  # type: ignore[assignment]
    owner: UserBriefOut | None = None,
    my_role: AccessRole = "owner",
    is_shared_with_me: bool = False,
    collaborator_count: int = 0,
    last_edited_by: UserBriefOut | None = None,
    embedding_status: Literal["indexed", "pending", "disabled"] = "disabled",
) -> NoteOut:
    resolved_group_id = note.group_id if group_id_override is ... else group_id_override
    return NoteOut(
        id=note.id,
        group_id=resolved_group_id,
        title=note.title,
        note_type=note.note_type,  # type: ignore[arg-type]
        content=note.content,
        tags=list(note.tags or []),
        is_pinned=note.is_pinned,
        is_shared=is_shared,
        version=int(note.version or 1),
        owner=owner,
        my_role=my_role,
        is_shared_with_me=is_shared_with_me,
        collaborator_count=collaborator_count,
        last_edited_by=last_edited_by,
        embedding_status=embedding_status,
        source_type=note.source_type,
        source_label=note.source_label,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


async def _load_active_shared_note_ids(
    db: AsyncSession, note_ids: list[str]
) -> set[str]:
    if not note_ids:
        return set()
    now = utcnow()
    res = await db.execute(
        select(NoteShare.note_id, NoteShare.expires_at).where(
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


async def _enrich_notes_meta(
    db: AsyncSession,
    viewer_id: str,
    notes: list[Note],
    direct_note_roles: dict[str, str],
    shared_group_roles: dict[str, str],
) -> tuple[
    set[str],
    dict[str, int],
    dict[str, UserBriefOut],
    dict[str, AccessRole],
    dict[str, str | None],
]:
    note_ids = [n.id for n in notes]
    public_shared_ids = await _load_active_shared_note_ids(db, note_ids)
    collab_counts = await load_collaborator_counts(db, "note", note_ids)

    user_ids: set[str] = set()
    roles_map: dict[str, AccessRole] = {}
    visible_group_map: dict[str, str | None] = {}

    for n in notes:
        user_ids.add(n.tenant_id)
        if n.updated_by_user_id:
            user_ids.add(n.updated_by_user_id)
        if n.created_by_user_id:
            user_ids.add(n.created_by_user_id)

        if n.tenant_id == viewer_id:
            roles_map[n.id] = "owner"
            visible_group_map[n.id] = n.group_id
        else:
            d_role = direct_note_roles.get(n.id)
            g_role = shared_group_roles.get(n.group_id) if n.group_id else None
            eff = pick_higher_role(d_role, g_role) or "viewer"  # type: ignore[arg-type]
            roles_map[n.id] = eff
            visible_group_map[n.id] = n.group_id if (n.group_id and n.group_id in shared_group_roles) else None

    briefs = await load_user_briefs(db, viewer_id, user_ids)
    return public_shared_ids, collab_counts, briefs, roles_map, visible_group_map


async def _get_wiki_subtree_ids(db: AsyncSession, tenant_id: str) -> set[str]:
    cfg_gid = await db.scalar(
        select(WikiConfig.wiki_group_id).where(WikiConfig.tenant_id == tenant_id)
    )
    if not cfg_gid:
        return set()
    rows = (
        await db.execute(
            select(NoteGroup.id, NoteGroup.parent_id).where(
                NoteGroup.tenant_id == tenant_id, NoteGroup.deleted_at.is_(None)
            )
        )
    ).all()
    children_map: dict[str | None, list[str]] = defaultdict(list)
    active_ids: set[str] = set()
    for gid, pid in rows:
        active_ids.add(gid)
        children_map[pid].append(gid)
    if cfg_gid not in active_ids:
        return set()
    result: set[str] = set()
    stack = [cfg_gid]
    while stack:
        cur = stack.pop()
        if cur in result:
            continue
        result.add(cur)
        stack.extend(children_map.get(cur, []))
    return result


async def list_group_tree(
    db: AsyncSession,
    tenant_id: str,
    *,
    exclude_wiki: bool = False,
    wiki_only: bool = False,
) -> list[NoteGroupOut]:
    wiki_ids = await _get_wiki_subtree_ids(db, tenant_id) if (exclude_wiki or wiki_only) else set()
    if wiki_only and not wiki_ids:
        return []

    own_groups = list(
        (
            await db.execute(
                select(NoteGroup)
                .where(NoteGroup.tenant_id == tenant_id, NoteGroup.deleted_at.is_(None))
                .order_by(asc(NoteGroup.sort_order), asc(NoteGroup.created_at), NoteGroup.id)
            )
        )
        .scalars()
        .all()
    )
    if exclude_wiki and wiki_ids:
        own_groups = [g for g in own_groups if g.id not in wiki_ids]
    elif wiki_only:
        own_groups = [g for g in own_groups if g.id in wiki_ids]

    scope = await get_shared_note_group_scope(db, tenant_id)
    shared_groups = [] if wiki_only else list(scope.groups_by_id.values())
    all_group_ids = [g.id for g in own_groups] + [g.id for g in shared_groups]

    counts: dict[str, int] = {}
    if all_group_ids:
        counts_res = await db.execute(
            select(Note.group_id, func.count(Note.id))
            .where(Note.deleted_at.is_(None), Note.group_id.in_(all_group_ids))
            .group_by(Note.group_id)
        )
        counts = {gid: int(cnt) for gid, cnt in counts_res.all() if gid}

    collab_counts = await load_collaborator_counts(db, "note_group", all_group_ids)
    owner_ids = [tenant_id, *[g.tenant_id for g in shared_groups]]
    briefs = await load_user_briefs(db, tenant_id, owner_ids)

    # Build own tree
    own_nodes: dict[str, NoteGroupOut] = {}
    for g in own_groups:
        own_nodes[g.id] = NoteGroupOut(
            id=g.id,
            parent_id=g.parent_id,
            name=g.name,
            sort_order=g.sort_order,
            note_count=counts.get(g.id, 0),
            owner=briefs.get(g.tenant_id),
            my_role="owner",
            is_shared_with_me=False,
            collaborator_count=collab_counts.get(g.id, 0),
            created_at=g.created_at,
            updated_at=g.updated_at,
            children=[],
        )

    roots: list[NoteGroupOut] = []
    for g in own_groups:
        node = own_nodes[g.id]
        if g.parent_id and g.parent_id in own_nodes:
            own_nodes[g.parent_id].children.append(node)
        else:
            roots.append(node)

    # Build shared tree
    shared_nodes: dict[str, NoteGroupOut] = {}
    for g in shared_groups:
        visible_parent = g.parent_id if (g.parent_id and g.parent_id in scope.groups_by_id) else None
        shared_nodes[g.id] = NoteGroupOut(
            id=g.id,
            parent_id=visible_parent,
            name=g.name,
            sort_order=g.sort_order,
            note_count=counts.get(g.id, 0),
            owner=briefs.get(g.tenant_id),
            my_role=scope.group_roles.get(g.id, "viewer"),
            is_shared_with_me=True,
            collaborator_count=collab_counts.get(g.id, 0),
            created_at=g.created_at,
            updated_at=g.updated_at,
            children=[],
        )

    shared_roots: list[NoteGroupOut] = []
    for g in shared_groups:
        node = shared_nodes[g.id]
        if node.parent_id and node.parent_id in shared_nodes:
            shared_nodes[node.parent_id].children.append(node)
        else:
            shared_roots.append(node)

    return roots + shared_roots


async def get_note_tree(db: AsyncSession, tenant_id: str) -> NoteTreeOut:
    groups = await list_group_tree(db, tenant_id)
    scope = await get_shared_note_group_scope(db, tenant_id)
    direct_roles = await get_direct_shared_note_roles(db, tenant_id)

    access_filters = [Note.tenant_id == tenant_id]
    if direct_roles:
        access_filters.append(Note.id.in_(list(direct_roles.keys())))
    if scope.group_roles:
        access_filters.append(Note.group_id.in_(list(scope.group_roles.keys())))

    rows = (
        await db.execute(
            select(Note.id, Note.tenant_id, Note.group_id, Note.title)
            .where(Note.deleted_at.is_(None), or_(*access_filters))
            .order_by(desc(Note.is_pinned), desc(Note.updated_at), Note.id)
        )
    ).all()

    tree_notes: list[NoteTreeItem] = []
    for nid, n_tenant, gid, title in rows:
        if n_tenant == tenant_id:
            tree_notes.append(NoteTreeItem(id=nid, group_id=gid, title=title))
        else:
            vis_gid = gid if (gid and gid in scope.group_roles) else None
            tree_notes.append(NoteTreeItem(id=nid, group_id=vis_gid, title=title))

    return NoteTreeOut(groups=groups, notes=tree_notes)


async def create_group(
    db: AsyncSession, actor: ActorContext, data: NoteGroupCreate
) -> NoteGroupOut:
    owner_tenant_id = actor.tenant_id
    my_role: AccessRole = "owner"
    if data.parent_id:
        parent_group, parent_role, _ = await resolve_note_group_access(
            db, actor.tenant_id, data.parent_id
        )
        if not role_at_least(parent_role, "editor"):
            raise HTTPException(status_code=403, detail="当前为只读权限，无法新建子分组")
        owner_tenant_id = parent_group.tenant_id
        my_role = parent_role

    group = NoteGroup(
        tenant_id=owner_tenant_id,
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
    briefs = await load_user_briefs(db, actor.tenant_id, [owner_tenant_id])
    return NoteGroupOut(
        id=group.id,
        parent_id=group.parent_id,
        name=group.name,
        sort_order=group.sort_order,
        note_count=0,
        owner=briefs.get(owner_tenant_id),
        my_role=my_role,
        is_shared_with_me=(owner_tenant_id != actor.tenant_id),
        collaborator_count=0,
        created_at=group.created_at,
        updated_at=group.updated_at,
        children=[],
    )


async def update_group(
    db: AsyncSession, actor: ActorContext, group_id: str, data: NoteGroupUpdate
) -> NoteGroupOut:
    group, role, root_gid = await resolve_note_group_access(db, actor.tenant_id, group_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法修改分组")
    if role != "owner" and root_gid == group.id:
        raise HTTPException(status_code=403, detail="只有所有者可以修改共享根文件夹")

    fields_set = data.model_fields_set
    if "parent_id" in fields_set:
        if data.parent_id == group_id:
            raise HTTPException(status_code=400, detail="不能将分组设为自身的子分组")
        if data.parent_id is not None:
            if role == "owner":
                await _ensure_group_exists(db, group.tenant_id, data.parent_id)
            else:
                target_parent, target_role, target_root = await resolve_note_group_access(
                    db, actor.tenant_id, data.parent_id
                )
                if not role_at_least(target_role, "editor") or target_root != root_gid:
                    raise HTTPException(status_code=403, detail="只能在当前共享文件夹内移动子分组")
            # Cycle detection
            all_res = await db.execute(
                select(NoteGroup.id, NoteGroup.parent_id).where(
                    NoteGroup.tenant_id == group.tenant_id, NoteGroup.deleted_at.is_(None)
                )
            )
            parent_map = {gid: pid for gid, pid in all_res.all()}
            cur = data.parent_id
            while cur is not None:
                if cur == group_id:
                    raise HTTPException(status_code=400, detail="不能形成循环嵌套分组")
                cur = parent_map.get(cur)
        elif role != "owner":
            raise HTTPException(status_code=403, detail="不能将共享子分组移出共享文件夹")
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
    briefs = await load_user_briefs(db, actor.tenant_id, [group.tenant_id])
    collab_counts = await load_collaborator_counts(db, "note_group", [group.id])
    return NoteGroupOut(
        id=group.id,
        parent_id=group.parent_id,
        name=group.name,
        sort_order=group.sort_order,
        note_count=0,
        owner=briefs.get(group.tenant_id),
        my_role=role,
        is_shared_with_me=(group.tenant_id != actor.tenant_id),
        collaborator_count=collab_counts.get(group.id, 0),
        created_at=group.created_at,
        updated_at=group.updated_at,
        children=[],
    )


async def delete_group(
    db: AsyncSession,
    actor: ActorContext,
    group_id: str,
    delete_notes: bool = True,
    *,
    keep_notes_in: str | None = None,
) -> list[Note]:
    """Move the folder to the trash, with the folders and notes in it. Returns these notes.

    All of them get the same `deleted_at`, by which restoring the folder finds them again.
    Without `delete_notes`, the notes go to `keep_notes_in`, by default outside of all folders.
    """
    group, role, root_gid = await resolve_note_group_access(db, actor.tenant_id, group_id)
    if role != "owner":
        if not role_at_least(role, "editor") or root_gid == group.id:
            raise HTTPException(status_code=403, detail="只有所有者可以删除该共享文件夹")

    now = utcnow()
    all_res = await db.execute(
        select(NoteGroup).where(
            NoteGroup.tenant_id == group.tenant_id, NoteGroup.deleted_at.is_(None)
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

    notes_res = await db.execute(
        select(Note).where(
            Note.tenant_id == group.tenant_id,
            Note.group_id.in_(to_delete_ids),
            Note.deleted_at.is_(None),
        )
    )
    fallback_parent = group.parent_id if role != "owner" else keep_notes_in
    notes = list(notes_res.scalars().all())
    dropped: list[str] = []
    if delete_notes:
        from app.services import wiki_sources

        # Its own entries, if the folder is in the Wiki, are deleted anyway.
        deleted = {("note", note.id) for note in notes}
        # Before anything is changed here, as it reads the folders again.
        dropped = await wiki_sources.trash_entries(db, actor, group.tenant_id, deleted, now)
    for g in all_groups:
        if g.id in to_delete_ids:
            g.deleted_at = now
    for note in notes:
        if delete_notes:
            note.deleted_at = now
            note.updated_by_user_id = actor.tenant_id
            await sync_note_links(db, note)
            await clear_inbound_links_for_note(db, note.id)
        else:
            note.group_id = fallback_parent

    await record_audit(
        db, actor, "delete_note_group", "note_group", group.id, f"软删除分组「{group.name}」"
    )
    await db.commit()
    if dropped:
        await wiki_sources.update_index(db, group.tenant_id, dropped)
    return notes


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
    exclude_wiki: bool = False,
    wiki_only: bool = False,
) -> NotePageOut:
    scope = await get_shared_note_group_scope(db, tenant_id)
    direct_roles = await get_direct_shared_note_roles(db, tenant_id)
    wiki_ids = await _get_wiki_subtree_ids(db, tenant_id) if (exclude_wiki or wiki_only) else set()
    if wiki_only and not wiki_ids:
        return NotePageOut(items=[], total=0, limit=limit, offset=offset, has_more=False)

    conditions = [Note.deleted_at.is_(None)]
    if wiki_only:
        conditions.append(Note.tenant_id == tenant_id)
        conditions.append(Note.group_id.in_(wiki_ids))
        if group_id and group_id in wiki_ids:
            conditions.append(Note.group_id == group_id)
    elif ungrouped_only:
        conditions.append(Note.tenant_id == tenant_id)
        conditions.append(Note.group_id.is_(None))
    elif group_id:
        group, _, _ = await resolve_note_group_access(db, tenant_id, group_id)
        conditions.append(Note.group_id == group.id)
    else:
        access_filters = [Note.tenant_id == tenant_id]
        if direct_roles:
            access_filters.append(Note.id.in_(list(direct_roles.keys())))
        if scope.group_roles:
            access_filters.append(Note.group_id.in_(list(scope.group_roles.keys())))
        conditions.append(or_(*access_filters))

    if exclude_wiki and wiki_ids and not wiki_only:
        conditions.append(
            or_(
                Note.tenant_id != tenant_id,
                Note.group_id.is_(None),
                Note.group_id.notin_(wiki_ids),
            )
        )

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
    else:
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
        sliced_rows = notes[offset : offset + limit]

    public_ids, collab_counts, briefs, roles_map, vis_group_map = await _enrich_notes_meta(
        db, tenant_id, sliced_rows, direct_roles, scope.group_roles
    )
    own_note_ids = [n.id for n in sliced_rows if n.tenant_id == tenant_id]
    semantic_enabled, vectorized_ids = await get_vectorized_target_ids(
        db, tenant_id, "note", own_note_ids
    )
    items = [
        to_note_summary(
            n,
            is_shared=(n.id in public_ids),
            group_id_override=vis_group_map[n.id],
            owner=briefs.get(n.tenant_id),
            my_role=roles_map[n.id],
            is_shared_with_me=(n.tenant_id != tenant_id),
            collaborator_count=collab_counts.get(n.id, 0),
            last_edited_by=briefs.get(n.updated_by_user_id or n.tenant_id),
            embedding_status=(
                "disabled"
                if (
                    not semantic_enabled
                    or n.tenant_id != tenant_id
                    or not note_is_embeddable(n)
                )
                else ("indexed" if n.id in vectorized_ids else "pending")
            ),
        )
        for n in sliced_rows
    ]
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
    exclude_wiki: bool = False,
    wiki_only: bool = False,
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
        exclude_wiki=exclude_wiki,
        wiki_only=wiki_only,
    )
    return page.items


async def _build_single_note_out(
    db: AsyncSession, viewer_id: str, note: Note, my_role: AccessRole
) -> NoteOut:
    public_ids = await _load_active_shared_note_ids(db, [note.id])
    collab_counts = await load_collaborator_counts(db, "note", [note.id])
    briefs = await load_user_briefs(
        db, viewer_id, [note.tenant_id, note.updated_by_user_id, note.created_by_user_id]
    )
    visible_gid = note.group_id
    if note.tenant_id != viewer_id and note.group_id:
        scope = await get_shared_note_group_scope(db, viewer_id)
        if note.group_id not in scope.group_roles:
            visible_gid = None
    embedding_status: Literal["indexed", "pending", "disabled"] = "disabled"
    if note.tenant_id == viewer_id and note_is_embeddable(note):
        semantic_enabled, vectorized_ids = await get_vectorized_target_ids(
            db, viewer_id, "note", [note.id]
        )
        if semantic_enabled:
            embedding_status = "indexed" if note.id in vectorized_ids else "pending"
    return to_note_out(
        note,
        is_shared=(note.id in public_ids),
        group_id_override=visible_gid,
        owner=briefs.get(note.tenant_id),
        my_role=my_role,
        is_shared_with_me=(note.tenant_id != viewer_id),
        collaborator_count=collab_counts.get(note.id, 0),
        last_edited_by=briefs.get(note.updated_by_user_id or note.tenant_id),
        embedding_status=embedding_status,
    )


async def get_note(db: AsyncSession, tenant_id: str, note_id: str) -> NoteOut:
    note, role, _ = await resolve_note_access(db, tenant_id, note_id)
    return await _build_single_note_out(db, tenant_id, note, role)


async def create_note(db: AsyncSession, actor: ActorContext, data: NoteCreate) -> NoteOut:
    owner_tenant_id = actor.tenant_id
    my_role: AccessRole = "owner"
    if data.group_id:
        group, role, _ = await resolve_note_group_access(db, actor.tenant_id, data.group_id)
        if not role_at_least(role, "editor"):
            raise HTTPException(status_code=403, detail="当前为只读权限，无法在该分组中新建笔记")
        owner_tenant_id = group.tenant_id
        my_role = role

    meta, _ = parse_frontmatter(data.content)
    fm_tags = extract_frontmatter_tags(meta)
    resolved_title = resolve_note_title(data.title, data.content)
    await check_storage_quota(db, owner_tenant_id, text_bytes(resolved_title, data.content))
    note = Note(
        tenant_id=owner_tenant_id,
        group_id=data.group_id,
        title=resolved_title,
        note_type=data.note_type,
        content=data.content,
        tags=normalize_tags([*(data.tags or []), *fm_tags]),
        is_pinned=data.is_pinned,
        version=1,
        created_by_user_id=actor.tenant_id,
        updated_by_user_id=actor.tenant_id,
        source_type=actor.source_type,
        source_label=actor.source_label,
        source_key_id=actor.api_key_id,
    )
    db.add(note)
    await db.flush()
    await sync_note_links(db, note)
    await relink_broken_links_for_note(db, note)
    await record_audit(
        db, actor, "create_note", "note", note.id, f"创建笔记「{note.title}」({note.note_type})"
    )
    await db.commit()
    await db.refresh(note)

    await embed_after_save(db, owner_tenant_id, "note", note.id, build_note_texts(note))
    if note_has_embeddable_content(note.content):
        from app.services.wiki_worker import request_auto_wiki

        await request_auto_wiki(db, owner_tenant_id, "note", note.id)
    return await _build_single_note_out(db, actor.tenant_id, note, my_role)


async def update_note(
    db: AsyncSession,
    actor: ActorContext,
    note_id: str,
    data: NoteUpdate,
    append_content: str | None = None,
    *,
    change_source: str | None = None,
    change_summary: str | None = None,
) -> NoteOut:
    note, role, inherited_root_id = await resolve_note_access(db, actor.tenant_id, note_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法编辑该笔记")

    # Optimistic locking check
    current_ver = int(note.version or 1)
    if data.expected_version is not None and data.expected_version != current_ver:
        latest_out = await _build_single_note_out(db, actor.tenant_id, note, role)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "NOTE_VERSION_CONFLICT",
                "message": "笔记已被其他协作者更新，请加载最新版或选择覆盖保存",
                "current_version": current_ver,
                "updated_at": (ensure_utc(note.updated_at) or note.updated_at).isoformat(),
                "last_edited_by": (
                    latest_out.last_edited_by.model_dump(mode="json")
                    if latest_out.last_edited_by
                    else None
                ),
                "latest_note": latest_out.model_dump(mode="json"),
            },
        )

    fields_set = data.model_fields_set
    if "group_id" in fields_set:
        if role == "owner":
            if data.group_id is not None:
                await _ensure_group_exists(db, note.tenant_id, data.group_id)
            note.group_id = data.group_id
        else:
            if data.group_id is None or inherited_root_id is None:
                raise HTTPException(status_code=403, detail="只有所有者可以移动该笔记的所属分组")
            _, target_role, target_root = await resolve_note_group_access(
                db, actor.tenant_id, data.group_id
            )
            if not role_at_least(target_role, "editor") or target_root != inherited_root_id:
                raise HTTPException(status_code=403, detail="只能在当前共享文件夹内移动笔记")
            note.group_id = data.group_id

    prev_title = note.title
    prev_content = note.content
    old_bytes = text_bytes(note.title, note.content)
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
    new_bytes = text_bytes(note.title, note.content)
    if new_bytes > old_bytes:
        await check_storage_quota(db, note.tenant_id, new_bytes - old_bytes)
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

    if "content" in fields_set or append_content:
        ids = inline_image_ids(note.content)
        images = await db.scalars(
            select(FileAsset).where(
                FileAsset.tenant_id == note.tenant_id,
                FileAsset.resource_type == "note",
                FileAsset.resource_id == note.id,
                FileAsset.category == "image",
            )
        )
        for image in images:
            if image.id in ids:
                image.placement = "inline"
            elif image.placement == "inline":
                # Removing a reference must not expose the image as a shared attachment.
                image.placement = "unlinked"

    if note.title != prev_title or note.content != prev_content:
        resolved_source = change_source or ("mcp" if actor.actor_type == "mcp" else "human")
        await _record_note_revision(
            db,
            note,
            prev_version=current_ver,
            prev_title=prev_title,
            prev_content=prev_content,
            change_source=resolved_source,
            change_summary=change_summary,
            created_by_user_id=actor.tenant_id,
        )

    note.version = current_ver + 1
    note.updated_by_user_id = actor.tenant_id
    note.updated_at = utcnow()
    if note.content != prev_content:
        await sync_note_links(db, note)
    if note.title != prev_title:
        await relink_broken_links_for_note(db, note)
    await record_audit(
        db, actor, "update_note", "note", note.id, f"更新笔记「{note.title}」"
    )
    await db.commit()
    await db.refresh(note)

    await embed_after_save(db, note.tenant_id, "note", note.id, build_note_texts(note))
    if (
        change_source != "llm_wiki"
        and note_has_embeddable_content(note.content)
        and (note.content != prev_content or note.title != prev_title)
    ):
        from app.services.wiki_worker import request_auto_wiki

        await request_auto_wiki(db, note.tenant_id, "note", note.id)
    return await _build_single_note_out(db, actor.tenant_id, note, role)


async def patch_note(
    db: AsyncSession,
    actor: ActorContext,
    note_id: str,
    payload: NotePatchRequest,
    *,
    change_source: str | None = None,
) -> NoteOut:
    """Surgically replace `old_text` with `new_text` inside a note without re-sending full content."""
    note, role, _ = await resolve_note_access(db, actor.tenant_id, note_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法编辑该笔记")

    current_content = note.content or ""
    count = current_content.count(payload.old_text)
    if count == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="未在笔记正文找到要替换的 old_text，请先读取最新正文后重试",
        )
    if count > 1 and not payload.replace_all:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"old_text 在正文中匹配到 {count} 处，请提供更多上下文以唯一定位，或开启 replace_all",
        )

    new_content = (
        current_content.replace(payload.old_text, payload.new_text)
        if payload.replace_all
        else current_content.replace(payload.old_text, payload.new_text, 1)
    )
    summary = payload.change_summary or "局部精准替换"
    return await update_note(
        db,
        actor,
        note_id,
        NoteUpdate(content=new_content, expected_version=payload.expected_version),
        change_source=change_source,
        change_summary=summary,
    )


async def list_note_revisions(
    db: AsyncSession, viewer_id: str, note_id: str, limit: int = 30
) -> list[NoteRevisionOut]:
    note, _, _ = await resolve_note_access(db, viewer_id, note_id)
    rows = (
        await db.execute(
            select(NoteRevision)
            .where(NoteRevision.note_id == note.id)
            .order_by(desc(NoteRevision.created_at), desc(NoteRevision.version))
            .limit(max(1, min(limit, MAX_REVISIONS_PER_NOTE)))
        )
    ).scalars().all()
    return [
        NoteRevisionOut(
            id=r.id,
            note_id=r.note_id,
            version=r.version,
            title=r.title,
            content=r.content,
            change_source=r.change_source,  # type: ignore[arg-type]
            change_summary=r.change_summary,
            created_at=r.created_at,
        )
        for r in rows
    ]


async def restore_note_revision(
    db: AsyncSession, actor: ActorContext, note_id: str, revision_id: str
) -> NoteOut:
    note, role, _ = await resolve_note_access(db, actor.tenant_id, note_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法恢复历史版本")

    rev = (
        await db.execute(
            select(NoteRevision).where(
                NoteRevision.id == revision_id, NoteRevision.note_id == note.id
            )
        )
    ).scalar_one_or_none()
    if rev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="历史版本不存在")

    return await update_note(
        db,
        actor,
        note_id,
        NoteUpdate(title=rev.title, content=rev.content),
        change_source="restore",
        change_summary=f"恢复自 v{rev.version}",
    )


async def soft_delete_note(db: AsyncSession, actor: ActorContext, note_id: str) -> None:
    note, role, inherited_root_id = await resolve_note_access(db, actor.tenant_id, note_id)
    if role != "owner":
        if not (role == "editor" and inherited_root_id is not None):
            raise HTTPException(status_code=403, detail="只有所有者可以删除该共享笔记")
    from app.services import wiki_sources

    now = utcnow()
    dropped = await wiki_sources.trash_entries(
        db, actor, note.tenant_id, {("note", note.id)}, now
    )
    note.deleted_at = now
    note.updated_by_user_id = actor.tenant_id
    await sync_note_links(db, note)
    await clear_inbound_links_for_note(db, note.id)
    await record_audit(
        db, actor, "delete_note", "note", note.id, f"软删除笔记「{note.title}」"
    )
    await db.commit()
    await wiki_sources.update_index(db, note.tenant_id, dropped)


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
