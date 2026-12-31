"""Automatic Wiki compilation: its queue survives a restart, and failed items are tried again."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select, update

from app.core import database
from app.core.database import ensure_utc, utcnow
from app.models.models import KnowledgeDocument, User, WikiCompileJob
from app.services import knowledge_worker, wiki_jobs, wiki_worker
from app.services import llm as llm_service
from tests.conftest import register_and_headers

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def file_database(monkeypatch, tmp_path):
    """The worker needs a connection of its own, which a database in memory cannot offer."""
    build_engine = database.build_engine
    url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    monkeypatch.setattr(database, "build_engine", lambda *args: build_engine(url))


class Model:
    """Stands in for the language model."""

    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.error: Exception | None = None
        self.during = None

    async def __call__(self, db, tenant_id, messages, **kwargs) -> str:
        self.prompts.append(messages[-1]["content"])
        if self.during is not None:
            await self.during()
        if self.error is not None:
            raise self.error
        title = f"词条{len(self.prompts)}"
        operation = {"action": "create", "title": title, "content": "没有引用来源的正文"}
        return json.dumps({"summary": "s", "operations": [operation]}, ensure_ascii=False)


@pytest_asyncio.fixture
async def model(monkeypatch):
    fake = Model()
    monkeypatch.setattr(llm_service, "chat_completion", fake)
    monkeypatch.setattr(wiki_worker, "PAUSE_SECONDS", 0)
    return fake


@pytest_asyncio.fixture
async def account(client, model):
    headers, _ = await register_and_headers(client, "auto", "auto@example.com")
    llm = {"provider": "openai", "api_key": "sk-test-key-12345678", "model": "m"}
    resp = await client.post("/api/v1/settings/llm/models", json=llm, headers=headers)
    assert resp.status_code == 201, resp.text
    async with database.AsyncSessionLocal() as db:
        tenant_id = await db.scalar(select(User.id))
    return headers, tenant_id


async def _switch(client, headers, on: bool) -> None:
    resp = await client.put("/api/v1/wiki/config", json={"auto_wiki_compile": on}, headers=headers)
    assert resp.status_code == 200, resp.text


async def _status(client, headers) -> dict:
    return (await client.get("/api/v1/wiki/automation", headers=headers)).json()


async def _add_document(client, headers, title="文档", text="文档正文") -> str:
    base = await client.post("/api/v1/knowledge/bases", json={"name": title}, headers=headers)
    resp = await client.post(
        "/api/v1/knowledge/documents/text",
        json={"base_id": base.json()["id"], "title": title, "text": text},
        headers=headers,
    )
    assert resp.status_code in (200, 201), resp.text
    while await knowledge_worker.process_next():
        pass
    return resp.json()["id"]


async def _jobs() -> dict[str, WikiCompileJob]:
    async with database.AsyncSessionLocal() as db:
        return {job.item_id: job for job in await db.scalars(select(WikiCompileJob))}


async def _make_due() -> None:
    async with database.AsyncSessionLocal() as db:
        await db.execute(update(WikiCompileJob).values(run_after=utcnow() - timedelta(seconds=1)))
        await db.commit()


async def _until(condition) -> None:
    async with asyncio.timeout(5):
        while not await condition():
            await asyncio.sleep(0.01)


async def _settled() -> bool:
    return all(job.state != "waiting" for job in (await _jobs()).values())


async def _step(tenant_id: str) -> float | None:
    return await wiki_worker._process_next(tenant_id, wiki_worker._get_wiki_state(tenant_id))


@pytest.fixture
def queue_only(monkeypatch):
    """Jobs are written, but only `_step` handles them."""
    monkeypatch.setattr(wiki_worker, "_WORKERS_ACTIVE", True)
    monkeypatch.setattr(wiki_worker, "_wake_wiki_worker", lambda tenant_id: None)
    yield
    wiki_worker._WIKI_STATES.clear()


async def test_a_start_compiles_missed_documents_once(client, account, model):
    headers, _ = account
    await _switch(client, headers, True)
    # The worker does not run yet, like a server that stopped right after the import.
    document_id = await _add_document(client, headers)
    assert await _jobs() == {}

    async with wiki_worker.run_automation_workers():
        await _until(lambda: _is_done(document_id))
    assert len(model.prompts) == 1

    # The entry does not cite the document, which still does not make it due again.
    for _ in range(2):
        async with wiki_worker.run_automation_workers():
            await wiki_worker._CATCHUP_TASK
            await _until(_settled)
    assert len(model.prompts) == 1


async def _is_done(item_id: str) -> bool:
    job = (await _jobs()).get(item_id)
    return job is not None and job.state == "done"


async def test_a_start_leaves_accounts_alone_that_switched_it_off(client, account, model):
    headers, _ = account
    await _add_document(client, headers)
    async with wiki_worker.run_automation_workers():
        await wiki_worker._CATCHUP_TASK
    assert await _jobs() == {} and model.prompts == []


async def test_a_note_interrupted_by_a_stop_is_compiled_after_the_start(client, account, model):
    headers, _ = account
    await _switch(client, headers, True)
    started = asyncio.Event()

    async def hang():
        started.set()
        await asyncio.Event().wait()

    model.during = hang
    async with wiki_worker.run_automation_workers():
        resp = await client.post(
            "/api/v1/notes", json={"title": "随笔", "content": "正文"}, headers=headers
        )
        async with asyncio.timeout(5):
            await started.wait()
    job = (await _jobs())[resp.json()["id"]]
    assert (job.state, job.attempts) == ("waiting", 0)
    assert ensure_utc(job.run_after) <= utcnow()

    model.during = None
    async with wiki_worker.run_automation_workers():
        await _until(_no_jobs)
    assert len(model.prompts) == 2


async def _no_jobs() -> bool:
    return not await _jobs()


async def test_a_failed_document_is_tried_again_later(client, account, model, queue_only):
    headers, tenant_id = account
    await _switch(client, headers, True)
    document_id = await _add_document(client, headers)
    model.error = HTTPException(status_code=502, detail="接口繁忙")

    for attempt, wait in enumerate(wiki_jobs.RETRY_DELAYS, start=1):
        assert await _step(tenant_id) == 0
        job = (await _jobs())[document_id]
        assert (job.state, job.attempts, job.last_error) == ("waiting", attempt, "接口繁忙")
        left = ensure_utc(job.run_after) - utcnow()
        assert wait - timedelta(seconds=10) < left <= wait
        # Not tried before it is due.
        assert await _step(tenant_id) > 0
        assert len(model.prompts) == attempt
        await _make_due()

    status = await _status(client, headers)
    assert status["wiki_last_error"] == "接口繁忙"
    assert status["wiki_retry_at"] is not None and status["wiki_failed_count"] == 0

    model.error = None
    assert await _step(tenant_id) == 0
    assert await _is_done(document_id)
    status = await _status(client, headers)
    assert (status["wiki_last_error"], status["wiki_retry_at"]) == (None, None)


async def test_a_given_up_document_waits_for_the_user(client, account, model, queue_only):
    headers, tenant_id = account
    await _switch(client, headers, True)
    document_id = await _add_document(client, headers)
    model.error = HTTPException(status_code=502, detail="接口繁忙")
    for _ in range(len(wiki_jobs.RETRY_DELAYS) + 1):
        await _step(tenant_id)
        await _make_due()
    assert await _step(tenant_id) is None
    status = await _status(client, headers)
    assert (status["wiki_failed_count"], status["wiki_queue_pending"]) == (1, 0)
    assert status["wiki_retry_at"] is None and status["wiki_last_error"] == "接口繁忙"

    # A restart does not spend more requests on it, switching it on again does.
    await wiki_worker._catch_up_after_start()
    assert (await _jobs())[document_id].state == "failed"
    model.error = None
    await _switch(client, headers, True)
    assert await _step(tenant_id) == 0
    assert await _is_done(document_id)


async def test_a_failure_does_not_hold_up_other_documents(client, account, model, queue_only):
    headers, tenant_id = account
    await _switch(client, headers, True)
    first = await _add_document(client, headers, "甲")
    second = await _add_document(client, headers, "乙")
    model.error = HTTPException(status_code=502, detail="接口繁忙")
    await _step(tenant_id)
    model.error = None
    await _step(tenant_id)
    jobs = await _jobs()
    assert (jobs[first].state, jobs[second].state) == ("waiting", "done")


async def test_an_edit_during_the_compilation_is_compiled_as_well(
    client, account, model, queue_only
):
    headers, tenant_id = account
    await _switch(client, headers, True)
    note = (
        await client.post(
            "/api/v1/notes", json={"title": "随笔", "content": "第一版"}, headers=headers
        )
    ).json()

    async def edit():
        model.during = None
        async with database.AsyncSessionLocal() as db:
            await wiki_jobs.request(db, tenant_id, "note", [note["id"]])
            await db.commit()

    model.during = edit
    await _step(tenant_id)
    assert (await _jobs())[note["id"]].state == "waiting"


async def test_compiling_by_hand_settles_the_job(client, account, model, queue_only):
    headers, tenant_id = account
    await _switch(client, headers, True)
    document_id = await _add_document(client, headers)
    resp = await client.post(
        "/api/v1/wiki/compile", json={"document_ids": [document_id]}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    assert await _is_done(document_id)


async def test_without_a_model_jobs_wait_without_using_up_attempts(
    client, account, model, queue_only, monkeypatch
):
    headers, tenant_id = account
    await _switch(client, headers, True)
    document_id = await _add_document(client, headers)

    async def none(*args):
        return None

    with monkeypatch.context() as patch:
        patch.setattr(llm_service, "get_active_llm_model", none)
        assert await _step(tenant_id) == wiki_worker.POLL_SECONDS
    job = (await _jobs())[document_id]
    assert (job.state, job.attempts) == ("waiting", 0)


async def test_wiki_entries_and_deleted_items_leave_the_queue(client, account, model, queue_only):
    headers, tenant_id = account
    await _switch(client, headers, True)
    document_id = await _add_document(client, headers)
    await _step(tenant_id)
    # The entry that was just written has asked for its own compilation.
    while await _step(tenant_id) is not None:
        pass
    assert set(await _jobs()) == {document_id} and len(model.prompts) == 1

    async with database.AsyncSessionLocal() as db:
        await wiki_jobs.request(db, tenant_id, "document", [document_id])
        document = await db.get(KnowledgeDocument, document_id)
        document.deleted_at = utcnow()
        await db.commit()
    await _step(tenant_id)
    assert await _jobs() == {} and len(model.prompts) == 1
