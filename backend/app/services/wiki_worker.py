"""Gradual sequential background workers for Auto LLM Wiki and Auto Embedding."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from sqlalchemy import select

from app.core import database
from app.models.models import KnowledgeDocument, Note, WikiConfig
from app.services import embedding as embedding_service
from app.services import llm as llm_service
from app.services import wiki_engine as wiki_engine_service
from app.services import wiki_links as wiki_links_service
from app.schemas.wiki import WikiCompileRequest
from app.services.audit import ActorContext

logger = logging.getLogger(__name__)


@dataclass
class _WikiWorkerState:
    queue: deque[tuple[str, str]] = field(default_factory=deque)
    queued_set: set[tuple[str, str]] = field(default_factory=set)
    task: asyncio.Task[None] | None = None
    running: bool = False
    current_item: str | None = None
    last_error: str | None = None


_WORKERS_ACTIVE = False
_WIKI_STATES: dict[str, _WikiWorkerState] = {}
_EMBED_TASKS: dict[str, asyncio.Task[None]] = {}


def _get_wiki_state(tenant_id: str) -> _WikiWorkerState:
    st = _WIKI_STATES.get(tenant_id)
    if st is None:
        st = _WikiWorkerState()
        _WIKI_STATES[tenant_id] = st
    return st


def get_automation_runtime(tenant_id: str) -> dict[str, object]:
    st = _WIKI_STATES.get(tenant_id)
    emb_task = _EMBED_TASKS.get(tenant_id)
    return {
        "embedding_running": bool(emb_task and not emb_task.done()),
        "wiki_queue_pending": len(st.queue) if st else 0,
        "wiki_running": bool(st and st.running),
        "wiki_current_item": st.current_item if st else None,
        "wiki_last_error": st.last_error if st else None,
    }


def stop_tenant_wiki_worker(tenant_id: str) -> None:
    st = _WIKI_STATES.get(tenant_id)
    if st is None:
        return
    st.queue.clear()
    st.queued_set.clear()
    if st.task and not st.task.done():
        st.task.cancel()
    st.task = None
    st.running = False
    st.current_item = None


def stop_tenant_embedding_worker(tenant_id: str) -> None:
    task = _EMBED_TASKS.pop(tenant_id, None)
    if task and not task.done():
        task.cancel()


def _ensure_wiki_task(tenant_id: str) -> None:
    if not _WORKERS_ACTIVE:
        return
    st = _get_wiki_state(tenant_id)
    if st.task is None or st.task.done():
        st.task = asyncio.create_task(_run_wiki_queue(tenant_id))


def schedule_auto_wiki_document(tenant_id: str, document_id: str) -> None:
    if not _WORKERS_ACTIVE:
        return
    st = _get_wiki_state(tenant_id)
    key = ("document", document_id)
    if key in st.queued_set:
        return
    st.queue.append(key)
    st.queued_set.add(key)
    _ensure_wiki_task(tenant_id)


def schedule_auto_wiki_note(tenant_id: str, note_id: str) -> None:
    if not _WORKERS_ACTIVE:
        return
    st = _get_wiki_state(tenant_id)
    key = ("note", note_id)
    if key in st.queued_set:
        return
    st.queue.append(key)
    st.queued_set.add(key)
    _ensure_wiki_task(tenant_id)


async def trigger_auto_wiki_catchup(tenant_id: str) -> int:
    """Queue ready uncompiled Knowledge Base documents for gradual 1-by-1 Wiki compilation."""
    if not _WORKERS_ACTIVE:
        return 0
    async with database.AsyncSessionLocal() as db:
        cfg = (
            await db.execute(select(WikiConfig).where(WikiConfig.tenant_id == tenant_id))
        ).scalar_one_or_none()
        if not cfg or not cfg.auto_wiki_compile:
            return 0
        if await llm_service.get_active_llm_model(db, tenant_id) is None:
            return 0
        lint = await wiki_links_service.lint_wiki_graph(db, tenant_id, group_id=cfg.wiki_group_id)
        doc_ids = [d.document_id for d in lint.uncompiled_documents]
    for doc_id in doc_ids:
        schedule_auto_wiki_document(tenant_id, doc_id)
    return len(doc_ids)


def trigger_auto_embedding_catchup(tenant_id: str) -> None:
    """Gradually vectorize any unindexed notes, memories, and documents in small batches."""
    if not _WORKERS_ACTIVE:
        return
    existing = _EMBED_TASKS.get(tenant_id)
    if existing and not existing.done():
        return
    _EMBED_TASKS[tenant_id] = asyncio.create_task(_run_embedding_catchup(tenant_id))


async def _run_embedding_catchup(tenant_id: str) -> None:
    cursor: str | None = None
    try:
        while _WORKERS_ACTIVE:
            async with database.AsyncSessionLocal() as db:
                if not await embedding_service.is_auto_embedding_enabled(db, tenant_id):
                    break
                if await embedding_service.get_active_target(db, tenant_id) is None:
                    break
                res = await embedding_service.reindex_tenant_embeddings(
                    db, tenant_id, cursor=cursor, limit=5
                )
            if res.stopped or not res.next_cursor:
                break
            cursor = res.next_cursor
            await asyncio.sleep(0.6)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Auto-embedding background catchup failed for tenant %s", tenant_id)
    finally:
        cur = _EMBED_TASKS.get(tenant_id)
        if cur is asyncio.current_task():
            _EMBED_TASKS.pop(tenant_id, None)


async def _run_wiki_queue(tenant_id: str) -> None:
    st = _get_wiki_state(tenant_id)
    st.running = True
    st.last_error = None
    try:
        while _WORKERS_ACTIVE and st.queue:
            kind, item_id = st.queue.popleft()
            st.queued_set.discard((kind, item_id))
            try:
                async with database.AsyncSessionLocal() as db:
                    cfg = (
                        await db.execute(select(WikiConfig).where(WikiConfig.tenant_id == tenant_id))
                    ).scalar_one_or_none()
                    if not cfg or not cfg.auto_wiki_compile:
                        st.queue.clear()
                        st.queued_set.clear()
                        break
                    if await llm_service.get_active_llm_model(db, tenant_id) is None:
                        st.last_error = "未启用内置 AI 大模型，自动编译已暂停"
                        st.queue.clear()
                        st.queued_set.clear()
                        break

                    actor = ActorContext(
                        tenant_id=tenant_id,
                        actor_type="user",
                    )

                    if kind == "document":
                        doc = (
                            await db.execute(
                                select(KnowledgeDocument).where(
                                    KnowledgeDocument.id == item_id,
                                    KnowledgeDocument.tenant_id == tenant_id,
                                    KnowledgeDocument.deleted_at.is_(None),
                                    KnowledgeDocument.status == "ready",
                                )
                            )
                        ).scalar_one_or_none()
                        if doc is None:
                            continue
                        st.current_item = doc.title
                        await wiki_engine_service.compile_sources_to_wiki(
                            db, actor, WikiCompileRequest(document_ids=[doc.id])
                        )
                    else:
                        note = (
                            await db.execute(
                                select(Note).where(
                                    Note.id == item_id,
                                    Note.tenant_id == tenant_id,
                                    Note.deleted_at.is_(None),
                                )
                            )
                        ).scalar_one_or_none()
                        if note is None or not embedding_service.note_has_embeddable_content(
                            note.content
                        ):
                            continue
                        # Never auto-compile notes already living inside the Wiki folder tree!
                        if cfg.wiki_group_id and note.group_id:
                            wiki_subtree = await wiki_links_service._collect_subtree_group_ids(
                                db, tenant_id, cfg.wiki_group_id
                            )
                            if note.group_id in wiki_subtree:
                                continue
                        st.current_item = note.title
                        await wiki_engine_service.compile_sources_to_wiki(
                            db, actor, WikiCompileRequest(note_ids=[note.id])
                        )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "Auto LLM Wiki failed for %s:%s (tenant %s): %s", kind, item_id, tenant_id, exc
                )
                st.last_error = str(getattr(exc, "detail", exc))[:240]
            finally:
                st.current_item = None

            if st.queue:
                await asyncio.sleep(1.0)
    except asyncio.CancelledError:
        raise
    finally:
        st.running = False
        st.current_item = None


@asynccontextmanager
async def run_automation_workers():
    """Enable gradual per-tenant background automation workers during app lifespan."""
    global _WORKERS_ACTIVE
    _WORKERS_ACTIVE = True
    try:
        yield
    finally:
        _WORKERS_ACTIVE = False
        for tid in list(_WIKI_STATES.keys()):
            stop_tenant_wiki_worker(tid)
        for tid in list(_EMBED_TASKS.keys()):
            stop_tenant_embedding_worker(tid)
