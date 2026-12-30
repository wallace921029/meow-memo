from __future__ import annotations

import logging
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.models.models import (
    EmbeddingRecord,
    Memory,
    Note,
    TaskColumn,
    TaskItem,
    TaskProject,
    TaskSubtask,
    TodoItem,
    TodoSubtask,
)
from app.schemas.search import SearchHit, SearchRequest, SearchResponse
from app.services.embedding import (
    build_model_signature,
    cosine_similarity,
    fetch_embedding,
    get_active_embedding_credentials,
    unpack_vector,
)
from app.services.memories import is_memory_expired

logger = logging.getLogger(__name__)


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
) -> SearchResponse:
    now = utcnow()
    query = req.query.strip()

    def _scope_enabled(name: str) -> bool:
        if req.scope not in ("all", name):
            return False
        if allowed_scopes is not None and name not in allowed_scopes:
            return False
        return True

    # Load candidate notes, todos, and memories for this tenant
    notes: list[Note] = []
    if _scope_enabled("notes"):
        stmt = select(Note).where(Note.tenant_id == tenant_id, Note.deleted_at.is_(None))
        if req.note_group_id:
            stmt = stmt.where(Note.group_id == req.note_group_id)
        notes = list((await db.execute(stmt)).scalars().all())
        if req.tag:
            tl = req.tag.strip().lower()
            notes = [n for n in notes if any(t.lower() == tl for t in (n.tags or []))]

    todos: list[TodoItem] = []
    todo_subtasks_text: dict[str, str] = {}
    if _scope_enabled("todos"):
        stmt = select(TodoItem).where(TodoItem.tenant_id == tenant_id, TodoItem.deleted_at.is_(None))
        todos = list((await db.execute(stmt)).scalars().all())
        if req.tag:
            tl = req.tag.strip().lower()
            todos = [t for t in todos if any(tg.lower() == tl for tg in (t.tags or []))]
        if todos:
            sub_res = await db.execute(
                select(TodoSubtask.todo_id, TodoSubtask.title).where(
                    TodoSubtask.tenant_id == tenant_id,
                    TodoSubtask.todo_id.in_([t.id for t in todos]),
                )
            )
            grouped_subs: dict[str, list[str]] = {}
            for tid, stitle in sub_res.all():
                grouped_subs.setdefault(tid, []).append(stitle)
            todo_subtasks_text = {tid: " · ".join(titles) for tid, titles in grouped_subs.items()}

    tasks: list[TaskItem] = []
    task_subtasks_text: dict[str, str] = {}
    task_proj_map: dict[str, TaskProject] = {}
    task_col_map: dict[str, TaskColumn] = {}
    if _scope_enabled("tasks"):
        proj_rows = list(
            (
                await db.execute(
                    select(TaskProject).where(
                        TaskProject.tenant_id == tenant_id, TaskProject.deleted_at.is_(None)
                    )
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
                            TaskColumn.tenant_id == tenant_id,
                            TaskColumn.project_id.in_(list(task_proj_map.keys())),
                        )
                    )
                )
                .scalars()
                .all()
            )
            task_col_map = {c.id: c for c in col_rows}
            stmt = select(TaskItem).where(
                TaskItem.tenant_id == tenant_id,
                TaskItem.project_id.in_(list(task_proj_map.keys())),
                TaskItem.deleted_at.is_(None),
            )
            tasks = list((await db.execute(stmt)).scalars().all())
            if req.tag:
                tl = req.tag.strip().lower()
                tasks = [t for t in tasks if any(tg.lower() == tl for tg in (t.tags or []))]
            if tasks:
                sub_res = await db.execute(
                    select(TaskSubtask.task_id, TaskSubtask.title).where(
                        TaskSubtask.tenant_id == tenant_id,
                        TaskSubtask.task_id.in_([t.id for t in tasks]),
                    )
                )
                grouped_tsubs: dict[str, list[str]] = {}
                for tid, stitle in sub_res.all():
                    grouped_tsubs.setdefault(tid, []).append(stitle)
                task_subtasks_text = {
                    tid: " · ".join(titles) for tid, titles in grouped_tsubs.items()
                }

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

    # Attempt semantic embedding if tenant configured & enabled it
    search_mode = "keyword"
    fallback_reason: str | None = None
    query_vec: list[float] | None = None
    embed_map: dict[tuple[str, str], list[float]] = {}

    creds = await get_active_embedding_credentials(db, tenant_id)
    if creds is None:
        fallback_reason = "embedding_not_configured"
    else:
        cfg, api_key = creds
        model_sig = build_model_signature(cfg)
        try:
            query_vec = await fetch_embedding(
                base_url=cfg.base_url,
                api_key=api_key,
                model=cfg.model,
                text=query,
                dimensions=cfg.dimensions,
                timeout=10.0,
            )
            emb_res = await db.execute(
                select(EmbeddingRecord).where(
                    EmbeddingRecord.tenant_id == tenant_id,
                    EmbeddingRecord.model_signature == model_sig,
                )
            )
            for rec in emb_res.scalars().all():
                if rec.dimensions == len(query_vec):
                    embed_map[(rec.target_type, rec.target_id)] = unpack_vector(
                        rec.vector_bytes, rec.dimensions
                    )
            search_mode = "hybrid"
        except Exception as exc:
            logger.warning("Semantic search failed for tenant %s, falling back to keyword: %s", tenant_id, exc)
            search_mode = "keyword"
            fallback_reason = f"embedding_error: {exc}"

    hits: list[SearchHit] = []

    for note in notes:
        kw = _keyword_score(query, note.title, note.content, list(note.tags or []))
        sem = 0.0
        if query_vec is not None:
            vec = embed_map.get(("note", note.id))
            if vec is not None:
                sem = max(0.0, cosine_similarity(query_vec, vec))

        if search_mode == "hybrid":
            final_score = 0.65 * sem + 0.35 * kw
            if kw == 0.0 and sem < 0.25:
                continue
        else:
            final_score = kw
            if final_score <= 0.0:
                continue

        hits.append(
            SearchHit(
                resource_type="note",
                id=note.id,
                title=note.title,
                snippet=_extract_snippet(note.content, query),
                score=round(final_score, 4),
                tags=list(note.tags or []),
                note_type=note.note_type,
                group_id=note.group_id,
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
                updated_at=task.updated_at,
            )
        )

    for mem in memories:
        title = mem.summary or f"[{mem.tier.upper()}] {mem.content[:48]}"
        kw = _keyword_score(query, mem.summary or "", mem.content, list(mem.tags or []))
        sem = 0.0
        if query_vec is not None:
            vec = embed_map.get(("memory", mem.id))
            if vec is not None:
                sem = max(0.0, cosine_similarity(query_vec, vec))

        if search_mode == "hybrid":
            final_score = 0.65 * sem + 0.35 * kw
            if kw == 0.0 and sem < 0.25:
                continue
        else:
            final_score = kw
            if final_score <= 0.0:
                continue

        # Slight importance boost (up to +0.06)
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
                updated_at=mem.updated_at,
            )
        )

    hits.sort(key=lambda h: (h.score, h.updated_at), reverse=True)
    limited = hits[: req.limit]

    return SearchResponse(
        query=query,
        search_mode=search_mode,  # type: ignore[arg-type]
        fallback_reason=fallback_reason if search_mode == "keyword" else None,
        total=len(hits),
        hits=limited,
    )
