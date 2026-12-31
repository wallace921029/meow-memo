"""The queue of automatic Wiki compilation, kept in the database so a restart loses nothing."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.core.wiki_pages import WIKI_SYSTEM_TITLES
from app.models.models import (
    KnowledgeBase,
    KnowledgeDocument,
    Note,
    NoteLink,
    WikiCompileJob,
)
from app.services.embedding import note_has_embeddable_content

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
class Progress:
    """How far a source is compiled that takes more than one request."""

    # The Wiki it goes into.
    group_id: str | None = None
    # For each part its end, a digest of the text up to there, and whether the model refused it.
    marks: tuple[tuple[int, str, bool], ...] = ()
    # Entries that the parts went into, latest last.
    entries: tuple[str, ...] = ()
    # Entries that did not exist before.
    created: tuple[str, ...] = ()
    # Of the whole text, once all of it is compiled.
    digest: str | None = None
    # An estimate of all parts.
    parts: int = 0
    # The user agreed to compile it although it is very long.
    approved: bool = False

    @property
    def offset(self) -> int:
        return self.marks[-1][0] if self.marks else 0

    @property
    def refused(self) -> int:
        return sum(refused for _, _, refused in self.marks)

    def add(
        self, text: str, end: int, entries: list[str], *, created: list[str], refused: bool
    ) -> Progress:
        marks = (*self.marks, (end, _digest(text[:end]), refused))
        others = (e for e in self.entries if e not in entries)
        return replace(
            self,
            marks=marks,
            entries=(*others, *entries)[-_MAX_ENTRIES:],
            created=tuple(dict.fromkeys((*self.created, *created))),
            digest=digest_of(text) if end >= len(text) else None,
        )

    def still_valid(self, text: str) -> Progress:
        """Without the parts from the first change of the text on."""
        digest, position, valid = hashlib.sha256(), 0, []
        for mark in self.marks:
            if mark[0] > len(text):
                break
            digest.update(text[position : mark[0]].encode())
            if digest.hexdigest()[:16] != mark[1]:
                break
            position = mark[0]
            valid.append(mark)
        return replace(self, marks=tuple(valid))

    def dump(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "marks": [list(mark) for mark in self.marks],
            "entries": list(self.entries),
            "created": list(self.created),
            "digest": self.digest,
            "parts": self.parts,
            "approved": self.approved,
        }


_MAX_ENTRIES = 60


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def read_progress(job: WikiCompileJob | None) -> Progress:
    saved = (job.progress if job is not None else None) or {}
    return Progress(
        group_id=saved.get("group_id"),
        marks=tuple((int(end), str(digest), bool(refused)) for end, digest, refused in saved.get("marks", [])),
        entries=tuple(saved.get("entries", [])),
        created=tuple(saved.get("created", [])),
        digest=saved.get("digest"),
        parts=int(saved.get("parts", 0)),
        approved=bool(saved.get("approved")),
    )


def digest_of(text: str) -> str:
    return _digest(text.rstrip())


@dataclass(frozen=True)
class HeldItem:
    kind: Kind
    id: str
    title: str
    parts: int


@dataclass(frozen=True)
class JobStatus:
    waiting: int = 0
    failed: int = 0
    retry_at: datetime | None = None
    last_error: str | None = None
    held: list[HeldItem] = field(default_factory=list)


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


async def _find_missed_documents(db: AsyncSession, tenant_id: str) -> list[str]:
    """Documents that no entry cites and that were never handled."""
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
    return list(missed)


async def _find_missed_notes(
    db: AsyncSession, tenant_id: str, wiki_group_ids: set[str]
) -> list[str]:
    """Notes outside of the Wiki that no entry cites, or that were changed since."""
    cited = set(
        await db.scalars(
            select(NoteLink.target_note_id)
            .join(Note, Note.id == NoteLink.source_note_id)
            .where(
                NoteLink.tenant_id == tenant_id,
                NoteLink.target_note_id.is_not(None),
                Note.group_id.in_(wiki_group_ids),
                Note.deleted_at.is_(None),
                func.lower(Note.title).not_in(WIKI_SYSTEM_TITLES),
            )
        )
    )
    rows = await db.execute(
        select(Note.id, Note.group_id, Note.content, WikiCompileJob)
        .outerjoin(
            WikiCompileJob, (WikiCompileJob.kind == "note") & (WikiCompileJob.item_id == Note.id)
        )
        .where(
            Note.tenant_id == tenant_id,
            Note.deleted_at.is_(None),
            WikiCompileJob.state.is_(None)
            | (
                (WikiCompileJob.state == "done") & (WikiCompileJob.requested_at < Note.updated_at)
            ),
        )
        .order_by(Note.created_at)
    )
    missed = []
    for note_id, group_id, content, job in rows:
        if group_id in wiki_group_ids or not note_has_embeddable_content(content):
            continue
        # Moving or pinning a note counts as a change as well, but leaves nothing to compile.
        if job is None:
            due = note_id not in cited
        else:
            due = read_progress(job).digest != digest_of(content)
        if due:
            missed.append(note_id)
    return missed


async def request_missed(db: AsyncSession, tenant_id: str, wiki_group_ids: set[str]) -> None:
    """Queue all documents and notes that are not in the Wiki yet."""
    await request(db, tenant_id, "document", await _find_missed_documents(db, tenant_id))
    await request(db, tenant_id, "note", await _find_missed_notes(db, tenant_id, wiki_group_ids))


async def count_sources(db: AsyncSession, tenant_id: str, wiki_group_ids: set[str]) -> int:
    """All documents and notes that the Wiki can be built from."""
    documents = await db.scalar(
        select(func.count())
        .select_from(KnowledgeDocument)
        .join(KnowledgeBase, KnowledgeBase.id == KnowledgeDocument.base_id)
        .where(
            KnowledgeDocument.tenant_id == tenant_id,
            KnowledgeDocument.status == "ready",
            KnowledgeDocument.deleted_at.is_(None),
            KnowledgeBase.deleted_at.is_(None),
        )
    )
    notes = await db.scalar(
        select(func.count())
        .select_from(Note)
        .where(
            Note.tenant_id == tenant_id,
            Note.deleted_at.is_(None),
            Note.content != "",
            Note.group_id.is_(None) | Note.group_id.not_in(wiki_group_ids),
        )
    )
    return (documents or 0) + (notes or 0)


async def count_unbuilt(db: AsyncSession, tenant_id: str, wiki_group_ids: set[str]) -> int:
    """How much there is to do for `request_missed` and the queue."""
    count = len(await _find_missed_documents(db, tenant_id))
    count += len(await _find_missed_notes(db, tenant_id, wiki_group_ids))
    for kind, model in (("document", KnowledgeDocument), ("note", Note)):
        count += await db.scalar(
            select(func.count())
            .select_from(WikiCompileJob)
            .join(model, model.id == WikiCompileJob.item_id)
            .where(
                WikiCompileJob.tenant_id == tenant_id,
                WikiCompileJob.kind == kind,
                # Also those that failed, or that wait for the user to agree.
                WikiCompileJob.state != "done",
                model.deleted_at.is_(None),
            )
        )
    return count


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


async def find(db: AsyncSession, kind: Kind, item_id: str) -> WikiCompileJob | None:
    return await db.get(WikiCompileJob, (kind, item_id), populate_existing=True)


async def save_progress(
    db: AsyncSession, tenant_id: str, kind: Kind, item_id: str, progress: Progress
) -> None:
    """After some of the parts. If nobody goes on with the rest, the queue does so later."""
    row = _row(tenant_id, kind, item_id, "waiting") | {
        "progress": progress.dump(),
        "run_after": utcnow() + CLAIM_EXPIRES,
    }
    if await find(db, kind, item_id) is not None:
        # Kept, as it tells whether the source was changed meanwhile.
        del row["requested_at"]
        await db.execute(
            update(WikiCompileJob)
            .where(WikiCompileJob.kind == kind, WikiCompileJob.item_id == item_id)
            .values({k: v for k, v in row.items() if k not in ("kind", "item_id", "tenant_id")})
            .execution_options(synchronize_session=False)
        )
    else:
        await _upsert(db, [row])


async def hold(db: AsyncSession, job: WikiCompileJob, progress: Progress) -> None:
    """Wait until the user agrees, as the source takes very many requests."""
    await db.execute(
        update(WikiCompileJob)
        .where(_unchanged(job))
        .values(state="held", attempts=0, last_error=None, progress=progress.dump())
        .execution_options(synchronize_session=False)
    )


async def decide_held(
    db: AsyncSession, tenant_id: str, item_ids: list[str], *, start: bool
) -> None:
    jobs = await db.scalars(
        select(WikiCompileJob)
        .where(
            WikiCompileJob.tenant_id == tenant_id,
            WikiCompileJob.state == "held",
            WikiCompileJob.item_id.in_(item_ids),
        )
        .execution_options(populate_existing=True)
    )
    for job in jobs:
        if start:
            job.progress = replace(read_progress(job), approved=True).dump()
            job.state, job.run_after = "waiting", utcnow()
        else:
            job.state = "done"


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
    compiled: dict[tuple[Kind, str], Progress],
    started_at: datetime,
) -> None:
    """Settle the jobs of compiled sources, also when they were compiled by hand."""
    # What was saved since then was not part of it and stays in the queue.
    newer = set(
        await db.scalars(
            select(WikiCompileJob.item_id).where(
                WikiCompileJob.tenant_id == tenant_id,
                WikiCompileJob.item_id.in_([item_id for _, item_id in compiled]),
                WikiCompileJob.requested_at > started_at,
            )
        )
    )
    for (kind, item_id), progress in compiled.items():
        # Of a long source, only what is changed later has to be compiled again.
        marks = progress.marks if len(progress.marks) > 1 else ()
        saved = replace(progress, approved=False, marks=marks).dump()
        if item_id in newer:
            await db.execute(
                update(WikiCompileJob)
                .where(WikiCompileJob.kind == kind, WikiCompileJob.item_id == item_id)
                .values(progress=saved)
                .execution_options(synchronize_session=False)
            )
        else:
            row = _row(tenant_id, kind, item_id, "done")
            await _upsert(db, [{**row, "requested_at": started_at, "progress": saved}])


async def delete_orphans(db: AsyncSession) -> None:
    """Forget documents and notes that were deleted for good."""
    for kind, model in (("document", KnowledgeDocument), ("note", Note)):
        await db.execute(
            delete(WikiCompileJob)
            .where(WikiCompileJob.kind == kind, WikiCompileJob.item_id.not_in(select(model.id)))
            .execution_options(synchronize_session=False)
        )


async def _list_held(db: AsyncSession, tenant_id: str) -> list[HeldItem]:
    held: list[HeldItem] = []
    for kind, model in (("document", KnowledgeDocument), ("note", Note)):
        rows = await db.execute(
            select(WikiCompileJob, model.title)
            .join(model, model.id == WikiCompileJob.item_id)
            .where(
                WikiCompileJob.tenant_id == tenant_id,
                WikiCompileJob.kind == kind,
                WikiCompileJob.state == "held",
                model.deleted_at.is_(None),
            )
            .order_by(WikiCompileJob.requested_at)
            .execution_options(populate_existing=True)
        )
        for job, title in rows:
            progress = read_progress(job)
            held.append(HeldItem(kind, job.item_id, title, progress.parts - len(progress.marks)))
    return held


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
            WikiCompileJob.state.in_(("waiting", "failed")),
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
        held=await _list_held(db, tenant_id) if counts.get("held") else [],
    )
