from __future__ import annotations

import re

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.core.wiki_pages import is_wiki_system_page
from app.models.models import (
    EmbeddingChunk,
    Memory,
    Note,
    TaskColumn,
    TaskItem,
    TaskProject,
    TaskSubtask,
    TodoItem,
    TodoSubtask,
)
from app.schemas.friends import AccessRole
from app.schemas.search import SearchHit, SearchRequest, SearchResponse
from app.services.embedding import cosine_similarity, embed_query, unpack_vector
from app.services.friends import (
    get_direct_shared_note_roles,
    get_shared_note_group_scope,
    get_shared_task_project_roles,
    get_shared_todo_list_roles,
    load_user_briefs,
    pick_higher_role,
)
from app.services.knowledge import find_passages
from app.services.memories import is_memory_expired

# Collected documents must not push the user's own content out of a search across everything.
MAX_DOCUMENTS_AMONG_ALL = 5


def _tokenize_query(query: str) -> list[str]:
    cleaned = query.strip().lower()
    if not cleaned:
        return []
    parts = [p for p in re.split(r"\s+", cleaned) if p]
    tokens: list[str] = [cleaned]
    for p in parts:
        if p not in tokens:
            tokens.append(p)
    return tokens


def _keyword_score(query: str, title: str, content: str, tags: list[str]) -> float:
    q_lower = query.strip().lower()
    if not q_lower:
        return 0.0
    title_l = title.lower()
    content_l = content.lower()
    tags_l = [t.lower() for t in tags]

    score = 0.0
    if q_lower in title_l:
        score += 1.0 if title_l == q_lower else 0.75
    if any(q_lower in t for t in tags_l):
        score += 0.55
    if q_lower in content_l:
        occurrences = min(content_l.count(q_lower), 5)
        score += 0.4 + occurrences * 0.06

    tokens = _tokenize_query(query)
    if len(tokens) > 1:
        sub_tokens = tokens[1:]
        matched = 0
        for tok in sub_tokens:
            if tok in title_l or tok in content_l or any(tok in t for t in tags_l):
                matched += 1
        if matched:
            score += 0.45 * (matched / len(sub_tokens))

    return min(score, 1.0)


def _extract_snippet(content: str, query: str, max_len: int = 180) -> str:
    compact = " ".join(content.strip().split())
    if not compact:
        return ""
    idx = compact.lower().find(query.strip().lower())
    if idx == -1:
        return compact[: max_len - 1] + "…" if len(compact) > max_len else compact
    start = max(0, idx - 50)
    end = min(len(compact), idx + max_len - 50)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(compact) else ""
    return f"{prefix}{compact[start:end]}{suffix}"


async def unified_search(
    db: AsyncSession,
    tenant_id: str,
    req: SearchRequest,
    allowed_scopes: set[str] | None = None,
    *,
    exclude_wiki_system_pages: bool = False,
) -> SearchResponse:
    now = utcnow()
    query = req.query.strip()

    def _scope_enabled(name: str) -> bool:
        if req.scope not in ("all", name):
            return False
        if allowed_scopes is not None and name not in allowed_scopes:
            return False
        return True

    owner_ids_needed: set[str] = set()

    # Load candidate notes (own + shared)
    notes: list[Note] = []
    note_roles: dict[str, AccessRole] = {}
    note_visible_groups: dict[str, str | None] = {}
    if _scope_enabled("notes"):
        group_scope = await get_shared_note_group_scope(db, tenant_id)
        direct_note_roles = await get_direct_shared_note_roles(db, tenant_id)

        access_filters = [Note.tenant_id == tenant_id]
        if direct_note_roles:
            access_filters.append(Note.id.in_(list(direct_note_roles.keys())))
        if group_scope.group_roles:
            access_filters.append(Note.group_id.in_(list(group_scope.group_roles.keys())))

        stmt = select(Note).where(Note.deleted_at.is_(None), or_(*access_filters))
        if req.note_group_id:
            stmt = stmt.where(Note.group_id == req.note_group_id)
        notes = list((await db.execute(stmt)).scalars().all())
        if req.tag:
            tl = req.tag.strip().lower()
            notes = [n for n in notes if any(t.lower() == tl for t in (n.tags or []))]
        if exclude_wiki_system_pages:
            notes = [n for n in notes if not is_wiki_system_page(n.title, n.tags)]
        for n in notes:
            if n.tenant_id == tenant_id:
                note_roles[n.id] = "owner"
                note_visible_groups[n.id] = n.group_id
            else:
                owner_ids_needed.add(n.tenant_id)
                d_r = direct_note_roles.get(n.id)
                g_r = group_scope.group_roles.get(n.group_id) if n.group_id else None
                note_roles[n.id] = pick_higher_role(d_r, g_r) or "viewer"  # type: ignore[arg-type]
                note_visible_groups[n.id] = (
                    n.group_id if (n.group_id and n.group_id in group_scope.group_roles) else None
                )

    # Load candidate todos (own + shared lists)
    todos: list[TodoItem] = []
    todo_subtasks_text: dict[str, str] = {}
    shared_todo_list_roles: dict[str, str] = {}
    if _scope_enabled("todos"):
        shared_todo_list_roles = await get_shared_todo_list_roles(db, tenant_id)
        todo_access = (
            or_(
                TodoItem.tenant_id == tenant_id,
                TodoItem.list_id.in_(list(shared_todo_list_roles.keys())),
            )
            if shared_todo_list_roles
            else (TodoItem.tenant_id == tenant_id)
        )
        stmt = select(TodoItem).where(todo_access, TodoItem.deleted_at.is_(None))
        todos = list((await db.execute(stmt)).scalars().all())
        if req.tag:
            tl = req.tag.strip().lower()
            todos = [t for t in todos if any(tg.lower() == tl for tg in (t.tags or []))]
        for t in todos:
            if t.tenant_id != tenant_id:
                owner_ids_needed.add(t.tenant_id)
        if todos:
            sub_res = await db.execute(
                select(TodoSubtask.todo_id, TodoSubtask.title).where(
                    TodoSubtask.todo_id.in_([t.id for t in todos]),
                    TodoSubtask.deleted_at.is_(None),
                )
            )
            grouped_subs: dict[str, list[str]] = {}
            for tid, stitle in sub_res.all():
                grouped_subs.setdefault(tid, []).append(stitle)
            todo_subtasks_text = {tid: " · ".join(titles) for tid, titles in grouped_subs.items()}

    # Load candidate tasks (own + shared projects)
    tasks: list[TaskItem] = []
    task_subtasks_text: dict[str, str] = {}
    task_proj_map: dict[str, TaskProject] = {}
    task_col_map: dict[str, TaskColumn] = {}
    shared_task_proj_roles: dict[str, str] = {}
    if _scope_enabled("tasks"):
        shared_task_proj_roles = await get_shared_task_project_roles(db, tenant_id)
        proj_access = (
            or_(
                TaskProject.tenant_id == tenant_id,
                TaskProject.id.in_(list(shared_task_proj_roles.keys())),
            )
            if shared_task_proj_roles
            else (TaskProject.tenant_id == tenant_id)
        )
        proj_rows = list(
            (
                await db.execute(
                    select(TaskProject).where(proj_access, TaskProject.deleted_at.is_(None))
                )
            )
            .scalars()
            .all()
        )
        task_proj_map = {p.id: p for p in proj_rows}
        if task_proj_map:
            col_rows = list(
                (
                    await db.execute(
                        select(TaskColumn).where(
                            TaskColumn.project_id.in_(list(task_proj_map.keys())),
                            TaskColumn.deleted_at.is_(None),
                        )
                    )
                )
                .scalars()
                .all()
            )
            task_col_map = {c.id: c for c in col_rows}
            stmt = select(TaskItem).where(
                TaskItem.project_id.in_(list(task_proj_map.keys())),
                TaskItem.deleted_at.is_(None),
            )
            tasks = list((await db.execute(stmt)).scalars().all())
            if req.tag:
                tl = req.tag.strip().lower()
                tasks = [t for t in tasks if any(tg.lower() == tl for tg in (t.tags or []))]
            for t in tasks:
                if t.tenant_id != tenant_id:
                    owner_ids_needed.add(t.tenant_id)
            if tasks:
                sub_res = await db.execute(
                    select(TaskSubtask.task_id, TaskSubtask.title).where(
                        TaskSubtask.task_id.in_([t.id for t in tasks]),
                        TaskSubtask.deleted_at.is_(None),
                    )
                )
                grouped_tsubs: dict[str, list[str]] = {}
                for tid, stitle in sub_res.all():
                    grouped_tsubs.setdefault(tid, []).append(stitle)
                task_subtasks_text = {
                    tid: " · ".join(titles) for tid, titles in grouped_tsubs.items()
                }

    # Memories are strictly private (never shared)
    memories: list[Memory] = []
    if _scope_enabled("memories"):
        stmt = select(Memory).where(
            Memory.tenant_id == tenant_id,
            Memory.deleted_at.is_(None),
            Memory.status == "active",
        )
        if req.memory_tier:
            stmt = stmt.where(Memory.tier == req.memory_tier)
        raw_memories = list((await db.execute(stmt)).scalars().all())
        for m in raw_memories:
            if is_memory_expired(m, now):
                continue
            if req.tag:
                tl = req.tag.strip().lower()
                if not any(t.lower() == tl for t in (m.tags or [])):
                    continue
            memories.append(m)

    owner_briefs = await load_user_briefs(db, tenant_id, owner_ids_needed)

    # Without an embedding model, or when it fails, only keywords are compared.
    query_vec, signature, fallback_reason = await embed_query(db, tenant_id, query)
    search_mode = "keyword" if query_vec is None else "hybrid"
    # The closest chunk of every item: similarity and its place in the content.
    closest: dict[tuple[str, str], tuple[float, int, int]] = {}
    if query_vec is not None and (notes or memories):
        emb_res = await db.execute(
            select(EmbeddingChunk).where(
                EmbeddingChunk.tenant_id == tenant_id,
                EmbeddingChunk.model_signature == signature,
            )
        )
        for rec in emb_res.scalars().all():
            if rec.dimensions == len(query_vec):
                similarity = cosine_similarity(
                    query_vec, unpack_vector(rec.vector_bytes, rec.dimensions)
                )
                key = (rec.target_type, rec.target_id)
                if key not in closest or similarity > closest[key][0]:
                    closest[key] = (similarity, rec.start_offset, rec.end_offset)

    hits: list[SearchHit] = []

    for note in notes:
        kw = _keyword_score(query, note.title, note.content, list(note.tags or []))
        sem = 0.0
        excerpt = note.content
        if note.tenant_id == tenant_id and (found := closest.get(("note", note.id))):
            sem = max(0.0, found[0])
            # Without a literal match, show the part of the note that matched by meaning.
            if query.strip().lower() not in note.content.lower():
                excerpt = note.content[found[1] : found[2] or None].strip() or note.content

        if search_mode == "hybrid" and note.tenant_id == tenant_id:
            final_score = 0.65 * sem + 0.35 * kw
            if kw == 0.0 and sem < 0.25:
                continue
        else:
            final_score = kw
            if final_score <= 0.0:
                continue

        is_shared = note.tenant_id != tenant_id
        owner_b = owner_briefs.get(note.tenant_id) if is_shared else None
        hits.append(
            SearchHit(
                resource_type="note",
                id=note.id,
                title=note.title,
                snippet=_extract_snippet(excerpt, query),
                score=round(final_score, 4),
                tags=list(note.tags or []),
                note_type=note.note_type,
                group_id=note_visible_groups.get(note.id),
                is_shared_with_me=is_shared,
                my_role=note_roles.get(note.id, "owner"),
                owner_name=owner_b.display_name if owner_b else None,
                updated_at=note.updated_at,
            )
        )

    for todo in todos:
        combined_body = "\n".join(
            part for part in (todo.description or "", todo_subtasks_text.get(todo.id, "")) if part
        )
        kw = _keyword_score(query, todo.title, combined_body, list(todo.tags or []))
        if kw <= 0.0:
            continue
        final_score = kw if not todo.is_completed else kw * 0.85
        is_shared = todo.tenant_id != tenant_id
        owner_b = owner_briefs.get(todo.tenant_id) if is_shared else None
        role: AccessRole = (
            "owner"
            if not is_shared
            else (shared_todo_list_roles.get(todo.list_id or "", "viewer"))  # type: ignore[assignment]
        )
        hits.append(
            SearchHit(
                resource_type="todo",
                id=todo.id,
                title=todo.title,
                snippet=_extract_snippet(combined_body, query),
                score=round(final_score, 4),
                tags=list(todo.tags or []),
                priority=todo.priority,
                is_completed=todo.is_completed,
                due_date=todo.due_date.isoformat() if todo.due_date else None,
                is_shared_with_me=is_shared,
                my_role=role,
                owner_name=owner_b.display_name if owner_b else None,
                updated_at=todo.updated_at,
            )
        )

    for task in tasks:
        proj = task_proj_map.get(task.project_id)
        col = task_col_map.get(task.column_id)
        if proj is None or col is None:
            continue
        issue_key = f"{proj.key}-{task.issue_number}"
        combined_title = f"{issue_key} {task.title}"
        combined_body = "\n".join(
            part for part in (task.description or "", task_subtasks_text.get(task.id, "")) if part
        )
        kw = _keyword_score(query, combined_title, combined_body, list(task.tags or []))
        if kw <= 0.0:
            continue
        is_done = col.category == "done"
        final_score = kw if not is_done else kw * 0.85
        is_shared = task.tenant_id != tenant_id
        owner_b = owner_briefs.get(task.tenant_id) if is_shared else None
        role = (
            "owner"
            if not is_shared
            else (shared_task_proj_roles.get(task.project_id, "viewer"))  # type: ignore[assignment]
        )
        hits.append(
            SearchHit(
                resource_type="task",
                id=task.id,
                title=task.title,
                snippet=_extract_snippet(combined_body, query),
                score=round(final_score, 4),
                tags=list(task.tags or []),
                priority=task.priority,
                is_completed=is_done,
                due_date=task.due_date.isoformat() if task.due_date else None,
                issue_key=issue_key,
                project_id=task.project_id,
                column_name=col.name,
                issue_type=task.issue_type,
                is_shared_with_me=is_shared,
                my_role=role,
                owner_name=owner_b.display_name if owner_b else None,
                updated_at=task.updated_at,
            )
        )

    for mem in memories:
        title = mem.summary or f"[{mem.tier.upper()}] {mem.content[:48]}"
        kw = _keyword_score(query, mem.summary or "", mem.content, list(mem.tags or []))
        sem = max(0.0, closest.get(("memory", mem.id), (0.0, 0, 0))[0])

        if search_mode == "hybrid":
            final_score = 0.65 * sem + 0.35 * kw
            if kw == 0.0 and sem < 0.25:
                continue
        else:
            final_score = kw
            if final_score <= 0.0:
                continue

        final_score = min(1.0, final_score + (mem.importance - 3) * 0.015)

        hits.append(
            SearchHit(
                resource_type="memory",
                id=mem.id,
                title=title,
                snippet=_extract_snippet(mem.content, query),
                score=round(final_score, 4),
                tags=list(mem.tags or []),
                tier=mem.tier,
                is_shared_with_me=False,
                my_role="owner",
                owner_name=None,
                updated_at=mem.updated_at,
            )
        )

    if _scope_enabled("knowledge"):
        passages = await find_passages(
            db, tenant_id, query, query_vec, signature, tag=req.tag
        )
        # Best first, so the first passage of a document is its best.
        best = {p.document_id: p for p in reversed(passages)}
        documents = sorted(best.values(), key=lambda p: p.score, reverse=True)
        if req.scope == "all":
            documents = documents[:MAX_DOCUMENTS_AMONG_ALL]
        hits.extend(
            SearchHit(
                resource_type="knowledge",
                id=passage.document_id,
                title=passage.title,
                snippet=_extract_snippet(passage.text, query),
                score=passage.score,
                tags=passage.tags,
                base_name=passage.base_name,
                passage_index=passage.passage_index,
                page=passage.page,
                headings=passage.headings or None,
                updated_at=passage.updated_at,
            )
            for passage in documents
        )

    hits.sort(key=lambda h: (h.score, h.updated_at), reverse=True)
    limited = hits[: req.limit]

    return SearchResponse(
        query=query,
        search_mode=search_mode,  # type: ignore[arg-type]
        fallback_reason=fallback_reason,
        total=len(hits),
        hits=limited,
    )
