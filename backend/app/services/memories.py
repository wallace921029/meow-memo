from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import ensure_utc, utcnow
from app.models.models import Memory, Note
from app.schemas.memories import (
    MemoryCreate,
    MemoryOut,
    MemoryPageOut,
    MemoryPromoteRequest,
    MemoryPromoteResponse,
    MemoryUpdate,
)
from app.services.audit import ActorContext, record_audit
from app.services.embedding import (
    build_memory_texts,
    get_vectorized_target_ids,
)
from app.services.embedding_queue import embed_after_save
from app.services.notes import normalize_tags
from app.services.storage import check_storage_quota, text_bytes


def is_memory_expired(memory: Memory, now: datetime | None = None) -> bool:
    exp = ensure_utc(memory.expires_at)
    if exp is None:
        return False
    ref = now or utcnow()
    return exp <= ref


def _resolve_memory_embedding_status(
    memory: Memory,
    semantic_enabled: bool,
    vectorized_ids: set[str],
) -> Literal["indexed", "pending", "disabled"]:
    if not semantic_enabled:
        return "disabled"
    if memory.id in vectorized_ids:
        return "indexed"
    return "pending" if memory.status == "active" else "disabled"


def to_memory_out(
    memory: Memory,
    now: datetime | None = None,
    *,
    embedding_status: Literal["indexed", "pending", "disabled"] = "disabled",
) -> MemoryOut:
    return MemoryOut(
        id=memory.id,
        tier=memory.tier,  # type: ignore[arg-type]
        summary=memory.summary,
        content=memory.content,
        importance=memory.importance,
        tags=list(memory.tags or []),
        status=memory.status,  # type: ignore[arg-type]
        is_expired=is_memory_expired(memory, now),
        expires_at=ensure_utc(memory.expires_at),
        linked_note_id=memory.linked_note_id,
        promoted_from_ids=list(memory.promoted_from_ids or []),
        embedding_status=embedding_status,
        source_type=memory.source_type,
        source_label=memory.source_label,
        access_count=memory.access_count,
        last_accessed_at=ensure_utc(memory.last_accessed_at),
        created_at=ensure_utc(memory.created_at) or memory.created_at,
        updated_at=ensure_utc(memory.updated_at) or memory.updated_at,
    )


def _compute_expires_at(
    tier: str, ttl_days: int | None, explicit_expires_at: datetime | None
) -> datetime | None:
    if tier == "long":
        return None
    if explicit_expires_at is not None:
        return ensure_utc(explicit_expires_at)
    if ttl_days is not None:
        if ttl_days == 0:
            return None
        return utcnow() + timedelta(days=ttl_days)
    if tier == "short":
        settings = get_settings()
        return utcnow() + timedelta(days=settings.default_short_memory_ttl_days)
    return None


async def _validate_linked_note(db: AsyncSession, tenant_id: str, note_id: str | None) -> None:
    if not note_id:
        return
    res = await db.execute(
        select(Note.id).where(
            Note.id == note_id, Note.tenant_id == tenant_id, Note.deleted_at.is_(None)
        )
    )
    if res.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="关联笔记不存在")


def _now_for_db(db: AsyncSession, now: datetime) -> datetime:
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "sqlite":
        return now.replace(tzinfo=None)
    return now


async def list_memories_page(
    db: AsyncSession,
    tenant_id: str,
    tier: str | None = None,
    status_filter: str | None = "active",
    tag: str | None = None,
    min_importance: int | None = None,
    include_expired: bool = False,
    expired_only: bool = False,
    q: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> MemoryPageOut:
    now = utcnow()
    now_db = _now_for_db(db, now)

    conditions = [Memory.tenant_id == tenant_id, Memory.deleted_at.is_(None)]
    if tier in ("short", "mid", "long"):
        conditions.append(Memory.tier == tier)
    if status_filter in ("active", "promoted", "archived"):
        conditions.append(Memory.status == status_filter)
    if min_importance is not None:
        conditions.append(Memory.importance >= min_importance)

    if expired_only:
        conditions.append(Memory.expires_at.is_not(None))
        conditions.append(Memory.expires_at <= now_db)
    elif not include_expired:
        conditions.append(or_(Memory.expires_at.is_(None), Memory.expires_at > now_db))

    order_by = (desc(Memory.importance), desc(Memory.updated_at), Memory.id)

    has_text_filter = bool((tag and tag.strip()) or (q and q.strip()))
    if not has_text_filter:
        total_res = await db.execute(select(func.count()).select_from(Memory).where(*conditions))
        total = int(total_res.scalar_one() or 0)

        rows_res = await db.execute(
            select(Memory).where(*conditions).order_by(*order_by).limit(limit).offset(offset)
        )
        sliced = list(rows_res.scalars().all())
        semantic_enabled, vectorized_ids = await get_vectorized_target_ids(
            db, tenant_id, "memory", [m.id for m in sliced]
        )
        items = [
            to_memory_out(
                m,
                now,
                embedding_status=_resolve_memory_embedding_status(
                    m, semantic_enabled, vectorized_ids
                ),
            )
            for m in sliced
        ]
        return MemoryPageOut(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            has_more=(offset + len(items)) < total,
        )

    res = await db.execute(select(Memory).where(*conditions).order_by(*order_by))
    all_rows = list(res.scalars().all())

    filtered: list[Memory] = []
    tl = tag.strip().lower() if tag and tag.strip() else None
    ql = q.strip().lower() if q and q.strip() else None
    for m in all_rows:
        if tl and not any(t.lower() == tl for t in (m.tags or [])):
            continue
        if ql and (
            ql not in m.content.lower()
            and ql not in (m.summary or "").lower()
            and not any(ql in t.lower() for t in (m.tags or []))
        ):
            continue
        filtered.append(m)

    total = len(filtered)
    sliced = filtered[offset : offset + limit]
    semantic_enabled, vectorized_ids = await get_vectorized_target_ids(
        db, tenant_id, "memory", [m.id for m in sliced]
    )
    items = [
        to_memory_out(
            m,
            now,
            embedding_status=_resolve_memory_embedding_status(m, semantic_enabled, vectorized_ids),
        )
        for m in sliced
    ]
    return MemoryPageOut(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )


async def list_memories(
    db: AsyncSession,
    tenant_id: str,
    tier: str | None = None,
    status_filter: str | None = "active",
    tag: str | None = None,
    min_importance: int | None = None,
    include_expired: bool = False,
    expired_only: bool = False,
    q: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[MemoryOut]:
    page = await list_memories_page(
        db,
        tenant_id=tenant_id,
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
    return page.items


async def get_memory(db: AsyncSession, tenant_id: str, memory_id: str) -> MemoryOut:
    res = await db.execute(
        select(Memory).where(
            Memory.id == memory_id, Memory.tenant_id == tenant_id, Memory.deleted_at.is_(None)
        )
    )
    mem = res.scalar_one_or_none()
    if mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="记忆不存在")
    semantic_enabled, vectorized_ids = await get_vectorized_target_ids(
        db, tenant_id, "memory", [mem.id]
    )
    return to_memory_out(
        mem,
        embedding_status=_resolve_memory_embedding_status(mem, semantic_enabled, vectorized_ids),
    )


async def create_memory(db: AsyncSession, actor: ActorContext, data: MemoryCreate) -> MemoryOut:
    await _validate_linked_note(db, actor.tenant_id, data.linked_note_id)
    await check_storage_quota(db, actor.tenant_id, text_bytes(data.summary, data.content))
    expires_at = _compute_expires_at(data.tier, data.ttl_days, data.expires_at)

    mem = Memory(
        tenant_id=actor.tenant_id,
        tier=data.tier,
        summary=data.summary.strip() if data.summary else None,
        content=data.content.strip(),
        importance=data.importance,
        tags=normalize_tags(data.tags),
        status="active",
        expires_at=expires_at,
        linked_note_id=data.linked_note_id,
        promoted_from_ids=[],
        source_type=actor.source_type,
        source_label=actor.source_label,
        source_key_id=actor.api_key_id,
    )
    db.add(mem)
    await db.flush()
    await record_audit(
        db,
        actor,
        "create_memory",
        "memory",
        mem.id,
        f"新增 {mem.tier} 记忆: {(mem.summary or mem.content)[:80]}",
    )
    await db.commit()
    await db.refresh(mem)

    await embed_after_save(db, actor.tenant_id, "memory", mem.id, build_memory_texts(mem))
    semantic_enabled, vectorized_ids = await get_vectorized_target_ids(
        db, actor.tenant_id, "memory", [mem.id]
    )
    return to_memory_out(
        mem,
        embedding_status=_resolve_memory_embedding_status(mem, semantic_enabled, vectorized_ids),
    )


async def update_memory(
    db: AsyncSession, actor: ActorContext, memory_id: str, data: MemoryUpdate
) -> MemoryOut:
    res = await db.execute(
        select(Memory).where(
            Memory.id == memory_id, Memory.tenant_id == actor.tenant_id, Memory.deleted_at.is_(None)
        )
    )
    mem = res.scalar_one_or_none()
    if mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="记忆不存在")

    fields_set = data.model_fields_set
    if "linked_note_id" in fields_set:
        await _validate_linked_note(db, actor.tenant_id, data.linked_note_id)
        mem.linked_note_id = data.linked_note_id
    tier_changed = data.tier is not None and data.tier != mem.tier
    if data.tier is not None:
        mem.tier = data.tier
    old_bytes = text_bytes(mem.summary, mem.content)
    if "summary" in fields_set:
        mem.summary = data.summary.strip() if data.summary else None
    if "content" in fields_set and data.content is not None:
        mem.content = data.content.strip()
    new_bytes = text_bytes(mem.summary, mem.content)
    if new_bytes > old_bytes:
        await check_storage_quota(db, actor.tenant_id, new_bytes - old_bytes)
    if "importance" in fields_set and data.importance is not None:
        mem.importance = data.importance
    if "tags" in fields_set and data.tags is not None:
        mem.tags = normalize_tags(data.tags)
    if "status" in fields_set and data.status is not None:
        mem.status = data.status
    if mem.tier == "long":
        mem.expires_at = None
    elif "expires_at" in fields_set:
        mem.expires_at = ensure_utc(data.expires_at)
    elif tier_changed or data.ttl_days is not None:
        mem.expires_at = _compute_expires_at(mem.tier, data.ttl_days, None)

    if actor.actor_type == "mcp":
        mem.source_type = "mcp"
        mem.source_label = actor.source_label
        mem.source_key_id = actor.api_key_id

    mem.updated_at = utcnow()
    await record_audit(
        db,
        actor,
        "update_memory",
        "memory",
        mem.id,
        f"更新 {mem.tier} 记忆: {(mem.summary or mem.content)[:80]}",
    )
    await db.commit()
    await db.refresh(mem)

    if mem.status == "active":
        await embed_after_save(db, actor.tenant_id, "memory", mem.id, build_memory_texts(mem))
    semantic_enabled, vectorized_ids = await get_vectorized_target_ids(
        db, actor.tenant_id, "memory", [mem.id]
    )
    return to_memory_out(
        mem,
        embedding_status=_resolve_memory_embedding_status(mem, semantic_enabled, vectorized_ids),
    )


async def promote_memories(
    db: AsyncSession, actor: ActorContext, req: MemoryPromoteRequest
) -> MemoryPromoteResponse:
    unique_ids = list(dict.fromkeys(req.source_memory_ids))
    res = await db.execute(
        select(Memory).where(
            Memory.tenant_id == actor.tenant_id,
            Memory.id.in_(unique_ids),
            Memory.deleted_at.is_(None),
        )
    )
    sources = list(res.scalars().all())
    if len(sources) != len(unique_ids):
        raise HTTPException(status_code=404, detail="部分源记忆不存在或无权访问")

    if len(sources) > 1 and not (req.content and req.content.strip()):
        raise HTTPException(status_code=400, detail="合并提炼多条记忆时必须提供提炼后的正文内容")

    if req.linked_note_id:
        await _validate_linked_note(db, actor.tenant_id, req.linked_note_id)

    final_content = (req.content.strip() if req.content and req.content.strip() else sources[0].content)
    final_summary = (
        req.summary.strip()
        if req.summary and req.summary.strip()
        else (sources[0].summary if len(sources) == 1 else None)
    )
    final_importance = (
        req.importance if req.importance is not None else max(m.importance for m in sources)
    )
    if req.tags is not None:
        final_tags = normalize_tags(req.tags)
    else:
        merged_tags: list[str] = []
        for m in sources:
            merged_tags.extend(m.tags or [])
        final_tags = normalize_tags(merged_tags)

    linked_note_id = req.linked_note_id or (sources[0].linked_note_id if len(sources) == 1 else None)
    expires_at = _compute_expires_at(req.target_tier, req.ttl_days, None)

    promoted = Memory(
        tenant_id=actor.tenant_id,
        tier=req.target_tier,
        summary=final_summary,
        content=final_content,
        importance=final_importance,
        tags=final_tags,
        status="active",
        expires_at=expires_at,
        linked_note_id=linked_note_id,
        promoted_from_ids=unique_ids,
        source_type=actor.source_type,
        source_label=actor.source_label,
        source_key_id=actor.api_key_id,
    )
    db.add(promoted)
    await db.flush()

    now = utcnow()
    for src in sources:
        src.status = "promoted"
        src.updated_at = now

    await record_audit(
        db,
        actor,
        "promote_memory",
        "memory",
        promoted.id,
        f"将 {len(sources)} 条记忆提炼升级为 {req.target_tier}: {(promoted.summary or promoted.content)[:80]}",
    )
    await db.commit()
    await db.refresh(promoted)
    for src in sources:
        await db.refresh(src)

    await embed_after_save(
        db, actor.tenant_id, "memory", promoted.id, build_memory_texts(promoted)
    )
    all_ids = [promoted.id, *[s.id for s in sources]]
    semantic_enabled, vectorized_ids = await get_vectorized_target_ids(
        db, actor.tenant_id, "memory", all_ids
    )
    return MemoryPromoteResponse(
        promoted_memory=to_memory_out(
            promoted,
            embedding_status=_resolve_memory_embedding_status(
                promoted, semantic_enabled, vectorized_ids
            ),
        ),
        source_memories=[
            to_memory_out(
                s,
                embedding_status=_resolve_memory_embedding_status(
                    s, semantic_enabled, vectorized_ids
                ),
            )
            for s in sources
        ],
    )


async def archive_memory(db: AsyncSession, actor: ActorContext, memory_id: str) -> MemoryOut:
    return await update_memory(db, actor, memory_id, MemoryUpdate(status="archived"))


async def soft_delete_memory(db: AsyncSession, actor: ActorContext, memory_id: str) -> None:
    res = await db.execute(
        select(Memory).where(
            Memory.id == memory_id, Memory.tenant_id == actor.tenant_id, Memory.deleted_at.is_(None)
        )
    )
    mem = res.scalar_one_or_none()
    if mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="记忆不存在")
    mem.deleted_at = utcnow()
    await record_audit(
        db,
        actor,
        "delete_memory",
        "memory",
        mem.id,
        f"软删除 {mem.tier} 记忆: {(mem.summary or mem.content)[:80]}",
    )
    await db.commit()


async def bump_memory_access(db: AsyncSession, tenant_id: str, memory_ids: list[str]) -> None:
    if not memory_ids:
        return
    res = await db.execute(
        select(Memory).where(Memory.tenant_id == tenant_id, Memory.id.in_(memory_ids))
    )
    now = utcnow()
    for m in res.scalars().all():
        m.access_count += 1
        m.last_accessed_at = now
    await db.commit()
