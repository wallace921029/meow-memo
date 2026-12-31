"""Vectors of saved notes and memories, computed after the save has been answered.

Every account has its own queue, so a slow provider only delays that account. The queue is kept in
memory: what is lost when the server is killed stays marked as pending for the next index run.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import database
from app.models.models import Memory, Note
from app.services.embedding import (
    EmbeddingText,
    build_memory_texts,
    build_note_texts,
    prepare_item_embedding,
    sync_item_embedding,
)

logger = logging.getLogger(__name__)

Kind = Literal["note", "memory"]

# How long a stopping server waits for vectors that are still computed.
SHUTDOWN_SECONDS = 5.0


@dataclass
class _Queue:
    # Used as an ordered set.
    waiting: dict[tuple[Kind, str], None] = field(default_factory=dict)
    current: tuple[Kind, str] | None = None
    task: asyncio.Task[None] | None = None


_active = False
_queues: dict[str, _Queue] = {}


async def embed_after_save(
    db: AsyncSession, tenant_id: str, kind: Kind, item_id: str, texts: list[EmbeddingText]
) -> None:
    """Call it once the item is committed. Without a running server, the vectors are computed now."""
    if not _active:
        await sync_item_embedding(db, tenant_id, kind, item_id, texts)
        return
    if not await prepare_item_embedding(db, tenant_id, kind, item_id, texts):
        return
    queue = _queues.setdefault(tenant_id, _Queue())
    # An item that is being computed is added again, as its text may have changed since.
    queue.waiting[(kind, item_id)] = None
    if queue.task is None:
        queue.task = asyncio.create_task(_work(tenant_id, queue))


def queued_ids(tenant_id: str, kind: Kind) -> set[str]:
    queue = _queues.get(tenant_id)
    if queue is None:
        return set()
    keys = [*queue.waiting, *([queue.current] if queue.current else [])]
    return {item_id for item_kind, item_id in keys if item_kind == kind}


async def wait_until_idle(tenant_id: str, timeout: float) -> None:
    queue = _queues.get(tenant_id)
    if queue is not None and queue.task is not None:
        await asyncio.wait({queue.task}, timeout=timeout)


async def _work(tenant_id: str, queue: _Queue) -> None:
    try:
        while queue.waiting:
            queue.current = next(iter(queue.waiting))
            del queue.waiting[queue.current]
            try:
                await _embed_item(tenant_id, *queue.current)
            except Exception:
                logger.exception("Embedding of %s:%s failed", *queue.current)
            queue.current = None
    finally:
        # Nothing is awaited since the queue was found empty, so no item can be left behind.
        _queues.pop(tenant_id, None)


async def _embed_item(tenant_id: str, kind: Kind, item_id: str) -> None:
    """Uses the text as it is now, which may be newer than the save that queued the item."""
    async with database.AsyncSessionLocal() as db:
        if kind == "note":
            note = await db.scalar(
                select(Note).where(
                    Note.id == item_id, Note.tenant_id == tenant_id, Note.deleted_at.is_(None)
                )
            )
            texts = build_note_texts(note) if note else None
        else:
            memory = await db.scalar(
                select(Memory).where(
                    Memory.id == item_id,
                    Memory.tenant_id == tenant_id,
                    Memory.deleted_at.is_(None),
                    Memory.status == "active",
                )
            )
            texts = build_memory_texts(memory) if memory else None
        if texts is not None:
            await sync_item_embedding(db, tenant_id, kind, item_id, texts)


@asynccontextmanager
async def run_embedding_queue() -> AsyncIterator[None]:
    global _active
    _active = True
    try:
        yield
    finally:
        _active = False
        tasks = {queue.task for queue in _queues.values() if queue.task is not None}
        if tasks:
            _, unfinished = await asyncio.wait(tasks, timeout=SHUTDOWN_SECONDS)
            for task in unfinished:
                task.cancel()
            await asyncio.gather(*unfinished, return_exceptions=True)
        _queues.clear()
