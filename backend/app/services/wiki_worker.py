"""Gradual sequential background workers for Auto LLM Wiki and Auto Embedding."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import database
from app.core.database import ensure_utc, utcnow
from app.models.models import EmbeddingModel, KnowledgeDocument, Note, WikiCompileJob, WikiConfig
from app.services import embedding as embedding_service
from app.services import embedding_queue
from app.services import llm as llm_service
from app.services import wiki_compile, wiki_jobs
from app.services import wiki_engine as wiki_engine_service
from app.services import wiki_links as wiki_links_service
from app.services import wiki_topics
from app.schemas.wiki import WikiCompileRequest
from app.services.audit import ActorContext

logger = logging.getLogger(__name__)

# How often to look for work of another process, or whether a model has been set up.
POLL_SECONDS = 300.0
PAUSE_SECONDS = 1.0

# The model goes over the topics once a day, if there are new entries.
ORGANIZE_EVERY = timedelta(days=1)
ORGANIZE_RETRY = timedelta(hours=6)
ORGANIZE_CHECK_SECONDS = 900.0
ORGANIZE_NEXT_PART = timedelta(minutes=10)

# Vectors that are missing, whatever the reason, are looked for this often. An account whose
# provider fails is left alone for longer each time.
EMBED_CHECK_SECONDS = 900.0
EMBED_RETRY = (timedelta(minutes=15), timedelta(hours=1), timedelta(hours=6), timedelta(days=1))


@dataclass
class _WikiWorkerState:
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None
    running: bool = False
    current_item: str | None = None
    # The part of a long item, and an estimate of how many there are.
    current_part: tuple[int, int] | None = None


@dataclass
class _EmbedState:
    task: asyncio.Task[None] | None = None
    failures: int = 0
    error: str | None = None
    retry_at: datetime | None = None

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()


_WORKERS_ACTIVE = False
_WIKI_STATES: dict[str, _WikiWorkerState] = {}
_EMBED_STATES: dict[str, _EmbedState] = {}
_CATCHUP_TASK: asyncio.Task[None] | None = None
_ORGANIZE_WAKE: asyncio.Event | None = None


def _get_wiki_state(tenant_id: str) -> _WikiWorkerState:
    st = _WIKI_STATES.get(tenant_id)
    if st is None:
        st = _WikiWorkerState()
        _WIKI_STATES[tenant_id] = st
    return st


def get_automation_runtime(tenant_id: str) -> dict[str, object]:
    st = _WIKI_STATES.get(tenant_id)
    embed = _EMBED_STATES.get(tenant_id) or _EmbedState()
    return {
        "embedding_running": embed.running,
        "embedding_last_error": embed.error,
        "embedding_retry_at": embed.retry_at,
        "wiki_running": bool(st and st.running),
        "wiki_current_item": st.current_item if st else None,
        "wiki_current_part": st.current_part if st else None,
    }


def stop_tenant_wiki_worker(tenant_id: str) -> None:
    st = _WIKI_STATES.get(tenant_id)
    if st is None:
        return
    if st.task and not st.task.done():
        st.task.cancel()
    st.task = None
    st.running = False
    st.current_item = st.current_part = None


def stop_tenant_embedding_worker(tenant_id: str) -> None:
    state = _EMBED_STATES.pop(tenant_id, None)
    if state is not None and state.running:
        state.task.cancel()


def _wake_wiki_worker(tenant_id: str) -> None:
    st = _get_wiki_state(tenant_id)
    st.wake.set()
    if st.task is None or st.task.done():
        st.task = asyncio.create_task(_run_wiki_queue(tenant_id, st))


async def _is_auto_wiki_enabled(db: AsyncSession, tenant_id: str) -> bool:
    return bool(
        await db.scalar(
            select(WikiConfig.auto_wiki_compile).where(WikiConfig.tenant_id == tenant_id)
        )
    )


async def _is_build_requested(db: AsyncSession, tenant_id: str) -> bool:
    return bool(
        await db.scalar(
            select(WikiConfig.wiki_build_requested).where(WikiConfig.tenant_id == tenant_id)
        )
    )


async def _end_build(db: AsyncSession, tenant_id: str) -> None:
    await db.execute(
        update(WikiConfig)
        .where(WikiConfig.tenant_id == tenant_id, WikiConfig.wiki_build_requested.is_(True))
        .values(wiki_build_requested=False)
        .execution_options(synchronize_session=False)
    )
    await db.commit()


async def request_auto_wiki(
    db: AsyncSession, tenant_id: str, kind: wiki_jobs.Kind, item_id: str
) -> None:
    """Call it once the document or note is committed. It commits as well."""
    if not _WORKERS_ACTIVE or not await _is_auto_wiki_enabled(db, tenant_id):
        return
    await wiki_jobs.request(db, tenant_id, kind, [item_id])
    await db.commit()
    _wake_wiki_worker(tenant_id)


async def wiki_group_ids(db: AsyncSession, tenant_id: str) -> set[str]:
    """The Wiki folder and those in it."""
    root_id = await wiki_topics.get_root_id(db, tenant_id)
    if root_id is None:
        return set()
    return await wiki_links_service._collect_subtree_group_ids(db, tenant_id, root_id)


async def resume_auto_wiki(db: AsyncSession, tenant_id: str) -> None:
    """Queue what was missed so far and give failed items another chance."""
    if not _WORKERS_ACTIVE:
        return
    await wiki_jobs.request_missed(db, tenant_id, await wiki_group_ids(db, tenant_id))
    await wiki_jobs.retry_all(db, tenant_id)
    await db.commit()
    _wake_wiki_worker(tenant_id)


async def decide_held(
    db: AsyncSession, tenant_id: str, item_ids: list[str], *, start: bool
) -> None:
    """The user's answer for sources that are too long to be compiled without being asked."""
    await wiki_jobs.decide_held(db, tenant_id, item_ids, start=start)
    if start:
        await db.execute(
            update(WikiConfig)
            .where(WikiConfig.tenant_id == tenant_id, WikiConfig.auto_wiki_compile.is_(False))
            .values(wiki_build_requested=True)
        )
    await db.commit()
    if start and _WORKERS_ACTIVE:
        _wake_wiki_worker(tenant_id)


async def _catch_up_after_start() -> None:
    try:
        async with database.AsyncSessionLocal() as db:
            await wiki_jobs.delete_orphans(db)
            await db.commit()
            tenant_ids = list(
                await db.scalars(
                    select(WikiConfig.tenant_id).where(WikiConfig.auto_wiki_compile.is_(True))
                )
            )
            for tenant_id in tenant_ids:
                await wiki_jobs.request_missed(db, tenant_id, await wiki_group_ids(db, tenant_id))
                await db.commit()
                _wake_wiki_worker(tenant_id)
            # A build that the stop of the server has interrupted.
            building = await db.scalars(
                select(WikiConfig.tenant_id).where(
                    WikiConfig.wiki_build_requested.is_(True),
                    WikiConfig.auto_wiki_compile.is_(False),
                )
            )
            for tenant_id in building:
                _wake_wiki_worker(tenant_id)
    except Exception:
        logger.exception("Looking for uncompiled documents after the start failed")


def start_embedding_catchup(tenant_id: str, *, manual: bool = False) -> None:
    """Compute the missing vectors in small steps. A run in progress starts over, as the model may
    be another one now. `manual` also works while automatic vectors are turned off."""
    if not _WORKERS_ACTIVE:
        return
    stop_tenant_embedding_worker(tenant_id)
    _start_embedding(tenant_id, _EmbedState(), manual)


def _start_embedding(tenant_id: str, state: _EmbedState, manual: bool) -> None:
    _EMBED_STATES[tenant_id] = state
    state.task = asyncio.create_task(_run_embedding_catchup(tenant_id, state, manual))


async def _run_embedding_catchup(tenant_id: str, state: _EmbedState, manual: bool) -> None:
    cursor: str | None = None
    error: str | None = None
    try:
        while _WORKERS_ACTIVE:
            async with database.AsyncSessionLocal() as db:
                if not manual and not await embedding_service.is_auto_embedding_enabled(db, tenant_id):
                    break
                if await embedding_service.get_active_target(db, tenant_id) is None:
                    break
                res = await embedding_service.reindex_tenant_embeddings(
                    db, tenant_id, cursor=cursor, limit=5
                )
            if res.errors or res.stopped:
                error = res.error or error or "部分内容没有生成向量"
            if res.stopped or not res.next_cursor:
                break
            cursor = res.next_cursor
            await asyncio.sleep(0.6)
    except Exception:
        logger.exception("Computing the missing vectors of tenant %s failed", tenant_id)
        error = "处理时出现意外错误"
    state.error = error
    if error is None:
        state.failures, state.retry_at = 0, None
    else:
        state.retry_at = utcnow() + EMBED_RETRY[min(state.failures, len(EMBED_RETRY) - 1)]
        state.failures += 1


async def _embed_regularly() -> None:
    """Covers what a save, a change of the model or a stopped server left without vectors."""
    while True:
        try:
            await _embed_due_accounts()
        except Exception:
            logger.exception("Looking for missing vectors failed")
        await asyncio.sleep(EMBED_CHECK_SECONDS)


async def _embed_due_accounts() -> None:
    async with database.AsyncSessionLocal() as db:
        tenant_ids = list(
            await db.scalars(
                select(EmbeddingModel.tenant_id).where(
                    EmbeddingModel.is_active.is_(True), EmbeddingModel.deleted_at.is_(None)
                )
            )
        )
        for tenant_id in tenant_ids:
            state = _EMBED_STATES.get(tenant_id) or _EmbedState()
            if state.running or (state.retry_at is not None and state.retry_at > utcnow()):
                continue
            # Items that were just saved are being computed already.
            if any(embedding_queue.queued_ids(tenant_id, kind) for kind in ("note", "memory")):
                continue
            if not await embedding_service.is_auto_embedding_enabled(db, tenant_id):
                continue
            overview = await embedding_service.get_embedding_overview(db, tenant_id)
            if overview.indexed_count < overview.indexable_count:
                _start_embedding(tenant_id, state, manual=False)
            else:
                _EMBED_STATES.pop(tenant_id, None)


async def _run_wiki_queue(tenant_id: str, st: _WikiWorkerState) -> None:
    try:
        while True:
            # Cleared before looking, so a job added meanwhile is not missed.
            st.wake.clear()
            try:
                delay = await _process_next(tenant_id, st)
            except Exception:
                logger.exception("Auto LLM Wiki worker failed (tenant %s)", tenant_id)
                delay = POLL_SECONDS
            if delay is None:
                if st.wake.is_set():
                    continue
                break
            if delay <= 0:
                await asyncio.sleep(PAUSE_SECONDS)
                continue
            st.running = False
            try:
                async with asyncio.timeout(min(delay, POLL_SECONDS)):
                    await st.wake.wait()
            except TimeoutError:
                pass
    finally:
        # Nothing is awaited since the queue was found empty, so no job can be left behind.
        if st.task is asyncio.current_task():
            st.task = None
            st.running = False


async def _process_next(tenant_id: str, st: _WikiWorkerState) -> float | None:
    """Handle the next job. Returns the seconds until another look, or None if nothing waits."""
    async with database.AsyncSessionLocal() as db:
        automatic = await _is_auto_wiki_enabled(db, tenant_id)
        if not automatic and not await _is_build_requested(db, tenant_id):
            return None
        job = await wiki_jobs.next_waiting(db, tenant_id)
        if job is None:
            await _end_build(db, tenant_id)
            return None
        if await llm_service.get_active_llm_model(db, tenant_id) is None:
            return POLL_SECONDS
        delay = (ensure_utc(job.run_after) - utcnow()).total_seconds()
        if delay > 0:
            if not automatic and job.attempts > 0:
                # The rest has failed. Without automatic building, the user decides when to retry.
                await _end_build(db, tenant_id)
                return None
            return delay
        # Used after rollbacks as well, when the attributes of a loaded row are gone.
        db.expunge(job)
        try:
            # Within the try, as a stop may come right after the claim was written.
            claimed = await wiki_jobs.claim(db, job)
            await db.commit()
            if not claimed:
                return 0
            st.running = True
            result = await _compile_job(db, job, st)
            if result is None:
                await wiki_jobs.drop(db, job)
            elif not result:
                # The next part has its turn once the others that wait had theirs.
                await wiki_jobs.release(db, job)
            await db.commit()
        except wiki_compile.TooLongForAutomatic as exc:
            await db.rollback()
            await wiki_jobs.hold(db, job, exc.progress)
            await db.commit()
        except asyncio.CancelledError:
            # The server is stopping: let the next start take over at once.
            await asyncio.shield(_release(job))
            raise
        except Exception as exc:
            logger.warning(
                "Auto LLM Wiki failed for %s:%s (tenant %s): %s",
                job.kind,
                job.item_id,
                tenant_id,
                exc,
            )
            await db.rollback()
            # 400 is about the source itself, such as a document without text.
            final = isinstance(exc, HTTPException) and exc.status_code == 400
            await wiki_jobs.record_failure(
                db, job, str(getattr(exc, "detail", exc)) or type(exc).__name__, final=final
            )
            await db.commit()
        finally:
            st.current_item = st.current_part = None
        return 0


async def _release(job: WikiCompileJob) -> None:
    async with database.AsyncSessionLocal() as db:
        await wiki_jobs.release(db, job)
        await db.commit()


async def _compile_job(
    db: AsyncSession, job: WikiCompileJob, st: _WikiWorkerState
) -> bool | None:
    """Whether the job is done, which a compilation notes itself. None if there is nothing to do."""
    actor = ActorContext(tenant_id=job.tenant_id, actor_type="user")
    if job.kind == "document":
        doc = await db.scalar(
            select(KnowledgeDocument).where(
                KnowledgeDocument.id == job.item_id,
                KnowledgeDocument.tenant_id == job.tenant_id,
                KnowledgeDocument.deleted_at.is_(None),
                KnowledgeDocument.status == "ready",
            )
        )
        if doc is None:
            return None
        st.current_item = doc.title
        request = WikiCompileRequest(document_ids=[doc.id])
    else:
        note = await db.scalar(
            select(Note).where(
                Note.id == job.item_id,
                Note.tenant_id == job.tenant_id,
                Note.deleted_at.is_(None),
            )
        )
        if note is None or not embedding_service.note_has_embeddable_content(note.content):
            return None
        # Never auto-compile notes already living inside the Wiki folder tree!
        wiki_group_id = await db.scalar(
            select(WikiConfig.wiki_group_id).where(WikiConfig.tenant_id == job.tenant_id)
        )
        if wiki_group_id and note.group_id:
            wiki_subtree = await wiki_links_service._collect_subtree_group_ids(
                db, job.tenant_id, wiki_group_id
            )
            if note.group_id in wiki_subtree:
                return None
        st.current_item = note.title
        request = WikiCompileRequest(note_ids=[note.id])
    progress = wiki_jobs.read_progress(job)
    if progress.marks and progress.parts > len(progress.marks):
        st.current_part = (len(progress.marks) + 1, progress.parts)
    result = await wiki_compile.compile_sources_to_wiki(db, actor, request, automatic=True)
    return result.complete


def check_topics_soon() -> None:
    if _ORGANIZE_WAKE is not None:
        _ORGANIZE_WAKE.set()


async def _organize_regularly(wake: asyncio.Event) -> None:
    while True:
        wake.clear()
        try:
            await _organize_due_accounts()
        except Exception:
            logger.exception("Looking for Wikis to organize failed")
        try:
            async with asyncio.timeout(ORGANIZE_CHECK_SECONDS):
                await wake.wait()
        except TimeoutError:
            pass


async def _organize_due_accounts() -> None:
    async with database.AsyncSessionLocal() as db:
        accounts = (
            await db.execute(
                select(WikiConfig.tenant_id, WikiConfig.topics_next_at).where(
                    WikiConfig.auto_wiki_organize.is_(True)
                )
            )
        ).all()
    for tenant_id, next_at in accounts:
        try:
            await _organize_account(tenant_id, next_at)
        except Exception as exc:
            logger.warning("Organizing the Wiki of tenant %s failed: %s", tenant_id, exc)


async def _organize_account(tenant_id: str, next_at: datetime | None) -> None:
    now = utcnow()
    if next_at is not None and ensure_utc(next_at) > now:
        return
    # New entries are still being written, the next check is soon enough.
    if (state := _WIKI_STATES.get(tenant_id)) is not None and state.running:
        return
    async with database.AsyncSessionLocal() as db:
        # Taken before the work, so that neither another process nor an early retry repeats it.
        # An account that is new to this starts a day later.
        delay = ORGANIZE_EVERY if next_at is None else ORGANIZE_RETRY
        claimed = await db.execute(
            update(WikiConfig)
            .where(WikiConfig.tenant_id == tenant_id, WikiConfig.topics_next_at == next_at)
            .values(topics_next_at=now + delay, updated_at=WikiConfig.updated_at)
            .execution_options(synchronize_session=False)
        )
        await db.commit()
        if next_at is None or not claimed.rowcount:
            return
        if await llm_service.get_active_llm_model(db, tenant_id) is None:
            return
        if await wiki_topics.is_due(db, tenant_id):
            actor = ActorContext(tenant_id=tenant_id, actor_type="user")
            await wiki_engine_service.organize_topics(db, actor)
        # The model could not see all entries of a large Wiki at once: it goes on soon.
        left = await wiki_topics.is_unfinished(db, tenant_id)
        await db.execute(
            update(WikiConfig)
            .where(WikiConfig.tenant_id == tenant_id)
            .values(
                topics_next_at=now + (ORGANIZE_NEXT_PART if left else ORGANIZE_EVERY),
                updated_at=WikiConfig.updated_at,
            )
            .execution_options(synchronize_session=False)
        )
        await db.commit()


@asynccontextmanager
async def run_automation_workers():
    """Enable gradual per-tenant background automation workers during app lifespan."""
    global _WORKERS_ACTIVE, _CATCHUP_TASK, _ORGANIZE_WAKE
    _WORKERS_ACTIVE = True
    _ORGANIZE_WAKE = asyncio.Event()
    _CATCHUP_TASK = asyncio.create_task(_catch_up_after_start())
    organize_task = asyncio.create_task(_organize_regularly(_ORGANIZE_WAKE))
    embed_task = asyncio.create_task(_embed_regularly())
    try:
        yield
    finally:
        _WORKERS_ACTIVE = False
        tasks = [_CATCHUP_TASK, organize_task, embed_task, *(st.task for st in _WIKI_STATES.values() if st.task is not None)]
        for task in tasks:
            task.cancel()
        embed_tasks = [st.task for st in _EMBED_STATES.values() if st.task is not None]
        for tid in list(_EMBED_STATES):
            stop_tenant_embedding_worker(tid)
        await asyncio.gather(*tasks, *embed_tasks, return_exceptions=True)
        _WIKI_STATES.clear()
        _CATCHUP_TASK = _ORGANIZE_WAKE = None
