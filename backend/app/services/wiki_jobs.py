"""The queue of automatic Wiki compilation, kept in the database so a restart loses nothing."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.models.models import (
    KnowledgeBase,
    KnowledgeDocument,
    Note,
    NoteLink,
    WikiCompileJob,
)

Kind = Literal["document", "note"]

# Waits between the attempts. After the last one the job has failed until it is asked for again.
RETRY_DELAYS = (
    timedelta(minutes=1),
    timedelta(minutes=10),
    timedelta(hours=1),
    timedelta(hours=6),
)
# Longer than one compilation takes. After a crash, the job is taken up again this much later.
CLAIM_EXPIRES = timedelta(minutes=10)


@dataclass(frozen=True)
class JobStatus:
    waiting: int = 0
    failed: int = 0
    retry_at: datetime | None = None
    last_error: str | None = None


async def _upsert(db: AsyncSession, rows: list[dict[str, Any]]) -> None:
    sqlite = db.get_bind().dialect.name == "sqlite"
    insert = sqlite_insert if sqlite else postgresql_insert
    for row in rows:
        statement = insert(WikiCompileJob).values(**row)
        await db.execute(
            statement.on_conflict_do_update(
                index_elements=[WikiCompileJob.kind, WikiCompileJob.item_id],
                set_={k: v for k, v in row.items() if k not in ("kind", "item_id", "tenant_id")},
            )
        )


def _row(tenant_id: str, kind: Kind, item_id: str, state: str) -> dict[str, Any]:
    now = utcnow()
    return {
        "tenant_id": tenant_id,
        "kind": kind,
        "item_id": item_id,
        "state": state,
        "attempts": 0,
        "last_error": None,
        "requested_at": now,
        "run_after": now,
    }


async def request(db: AsyncSession, tenant_id: str, kind: Kind, item_ids: list[str]) -> None:
    await _upsert(db, [_row(tenant_id, kind, item_id, "waiting") for item_id in item_ids])


async def request_missed(db: AsyncSession, tenant_id: str) -> None:
    """Queue the documents that no entry cites and that were never handled."""
    cited = (
        select(NoteLink.target_knowledge_doc_id)
        .join(Note, Note.id == NoteLink.source_note_id)
        .where(
            NoteLink.tenant_id == tenant_id,
            NoteLink.target_knowledge_doc_id.is_not(None),
            Note.deleted_at.is_(None),
        )
    )
    handled = (
        select(WikiCompileJob.item_id)
        .join(KnowledgeDocument, KnowledgeDocument.id == WikiCompileJob.item_id)
        .where(
            WikiCompileJob.tenant_id == tenant_id,
            WikiCompileJob.kind == "document",
            # A document that was changed while automatic compilation was off is due again.
            (WikiCompileJob.state != "done")
            | (WikiCompileJob.requested_at >= KnowledgeDocument.updated_at),
        )
    )
    missed = await db.scalars(
        select(KnowledgeDocument.id)
        .join(KnowledgeBase, KnowledgeBase.id == KnowledgeDocument.base_id)
        .where(
            KnowledgeDocument.tenant_id == tenant_id,
            KnowledgeDocument.status == "ready",
            KnowledgeDocument.deleted_at.is_(None),
            KnowledgeBase.deleted_at.is_(None),
            KnowledgeDocument.id.not_in(cited),
            KnowledgeDocument.id.not_in(handled),
        )
        .order_by(KnowledgeDocument.created_at)
    )
    await request(db, tenant_id, "document", list(missed))


async def retry_all(db: AsyncSession, tenant_id: str) -> None:
    """Try failed jobs, and those that wait for their next attempt, again now."""
    now = utcnow()
    await db.execute(
        update(WikiCompileJob)
        .where(
            WikiCompileJob.tenant_id == tenant_id,
            WikiCompileJob.state != "done",
            WikiCompileJob.attempts > 0,
        )
        .values(state="waiting", attempts=0, last_error=None, requested_at=now, run_after=now)
        .execution_options(synchronize_session=False)
    )


async def next_waiting(db: AsyncSession, tenant_id: str) -> WikiCompileJob | None:
    return await db.scalar(
        select(WikiCompileJob)
        .where(WikiCompileJob.tenant_id == tenant_id, WikiCompileJob.state == "waiting")
        .order_by(WikiCompileJob.run_after, WikiCompileJob.requested_at)
        .limit(1)
        .execution_options(populate_existing=True)
    )


def _unchanged(job: WikiCompileJob):
    """The job, unless its document or note was saved again in the meantime."""
    return (
        (WikiCompileJob.kind == job.kind)
        & (WikiCompileJob.item_id == job.item_id)
        & (WikiCompileJob.requested_at == job.requested_at)
    )


async def claim(db: AsyncSession, job: WikiCompileJob) -> bool:
    """False if another process was faster."""
    result = await db.execute(
        update(WikiCompileJob)
        .where(
            _unchanged(job),
            WikiCompileJob.state == "waiting",
            WikiCompileJob.run_after == job.run_after,
        )
        .values(run_after=utcnow() + CLAIM_EXPIRES)
        .execution_options(synchronize_session=False)
    )
    return bool(result.rowcount)


async def release(db: AsyncSession, job: WikiCompileJob) -> None:
    await db.execute(
        update(WikiCompileJob)
        .where(_unchanged(job), WikiCompileJob.state == "waiting")
        .values(run_after=utcnow())
        .execution_options(synchronize_session=False)
    )


async def record_failure(
    db: AsyncSession, job: WikiCompileJob, error: str, *, final: bool = False
) -> None:
    attempts = job.attempts + 1
    given_up = final or attempts > len(RETRY_DELAYS)
    delay = timedelta() if given_up else RETRY_DELAYS[attempts - 1]
    await db.execute(
        update(WikiCompileJob)
        .where(_unchanged(job))
        .values(
            state="failed" if given_up else "waiting",
            attempts=attempts,
            last_error=error[:300],
            run_after=utcnow() + delay,
        )
        .execution_options(synchronize_session=False)
    )


async def drop(db: AsyncSession, job: WikiCompileJob) -> None:
    await db.execute(
        delete(WikiCompileJob)
        .where(_unchanged(job))
        .execution_options(synchronize_session=False)
    )


async def mark_compiled(
    db: AsyncSession,
    tenant_id: str,
    *,
    document_ids: list[str],
    note_ids: list[str],
    started_at: datetime,
) -> None:
    """Settle the jobs of compiled sources, also when they were compiled by hand."""
    # What was saved since then was not part of it and stays in the queue.
    newer = set(
        await db.scalars(
            select(WikiCompileJob.item_id).where(
                WikiCompileJob.tenant_id == tenant_id,
                WikiCompileJob.item_id.in_([*document_ids, *note_ids]),
                WikiCompileJob.requested_at > started_at,
            )
        )
    )
    done = [_row(tenant_id, "document", i, "done") for i in document_ids if i not in newer]
    await _upsert(db, [{**row, "requested_at": started_at} for row in done])
    await db.execute(
        delete(WikiCompileJob)
        .where(
            WikiCompileJob.kind == "note",
            WikiCompileJob.item_id.in_([i for i in note_ids if i not in newer]),
        )
        .execution_options(synchronize_session=False)
    )


async def delete_orphans(db: AsyncSession) -> None:
    """Forget documents that were deleted for good."""
    await db.execute(
        delete(WikiCompileJob)
        .where(
            WikiCompileJob.kind == "document",
            WikiCompileJob.item_id.not_in(select(KnowledgeDocument.id)),
        )
        .execution_options(synchronize_session=False)
    )


async def get_status(db: AsyncSession, tenant_id: str) -> JobStatus:
    counts = dict(
        (
            await db.execute(
                select(WikiCompileJob.state, func.count())
                .where(WikiCompileJob.tenant_id == tenant_id)
                .group_by(WikiCompileJob.state)
            )
        ).all()
    )
    problem = await db.scalar(
        select(WikiCompileJob)
        .where(
            WikiCompileJob.tenant_id == tenant_id,
            WikiCompileJob.state != "done",
            WikiCompileJob.last_error.is_not(None),
        )
        # One that is tried again soon says more about the present than one that was given up.
        .order_by(WikiCompileJob.state.desc(), WikiCompileJob.run_after)
        .limit(1)
        .execution_options(populate_existing=True)
    )
    return JobStatus(
        waiting=counts.get("waiting", 0),
        failed=counts.get("failed", 0),
        retry_at=ensure_utc(problem.run_after) if problem and problem.state == "waiting" else None,
        last_error=problem.last_error if problem else None,
    )
