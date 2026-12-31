"""Vectors computed after a save was answered, on a database file as in production."""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import database
from app.models.models import EmbeddingChunk, Note
from app.services import embedding as embedding_service
from app.services import embedding_queue, wiki_compile, wiki_jobs
from tests.conftest import new_invite_code, register_and_headers, turn_on_vectors

MODEL = {"provider": "openrouter", "api_key": "sk-or-v1-abc", "model": "m"}


class Provider:
    """Answers once `release` is set. Texts with `hold` in them wait, all others do not."""

    def __init__(self) -> None:
        self.release = asyncio.Event()
        self.asked = asyncio.Event()
        self.texts: list[str] = []
        self.hold = "slow"
        self.fail = False

    async def __call__(self, target, texts, timeout=12.0):
        self.texts += texts
        if self.fail:
            raise httpx.ConnectError("down")
        if any(self.hold in text for text in texts):
            self.asked.set()
            await self.release.wait()
        return [[1.0, 0.0] for _ in texts]


@pytest_asyncio.fixture
async def provider(client, tmp_path, monkeypatch):
    engine = database.build_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    await database.init_db(engine)
    sessions = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    monkeypatch.setattr(database, "AsyncSessionLocal", sessions)
    fake = Provider()
    monkeypatch.setattr(embedding_service, "fetch_embeddings", fake)
    async with embedding_queue.run_embedding_queue():
        yield fake
        fake.release.set()
    await engine.dispose()


async def _account(client, name: str, invite_code: str | None = None) -> dict:
    headers, _ = await register_and_headers(
        client, name, f"{name}@example.com", invite_code=invite_code
    )
    await turn_on_vectors(client, headers)
    resp = await client.post("/api/v1/settings/embedding/models", json=MODEL, headers=headers)
    assert resp.status_code == 201, resp.text
    return headers


async def _create(client, headers, content: str, kind: str = "note") -> dict:
    body = {"title": "t", "content": content} if kind == "note" else {"tier": "long", "content": content}
    url = "/api/v1/notes" if kind == "note" else "/api/v1/memories"
    resp = await asyncio.wait_for(client.post(url, json=body, headers=headers), 5)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _progress(client, headers, *ids: str, kind: str = "note") -> tuple[list, list]:
    resp = await client.post(
        "/api/v1/settings/embedding/progress", json={"kind": kind, "ids": list(ids)}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["queued_ids"], resp.json()["indexed_ids"]


async def _idle() -> None:
    async with asyncio.timeout(10):
        while embedding_queue._queues:
            await asyncio.gather(*[q.task for q in embedding_queue._queues.values() if q.task])


@pytest.mark.parametrize("kind", ["note", "memory"])
async def test_a_save_does_not_wait_for_the_provider(client, provider, kind):
    headers = await _account(client, "saver")
    item = await _create(client, headers, "slow text", kind)
    assert item["embedding_status"] == "pending"
    await asyncio.wait_for(provider.asked.wait(), 5)
    assert await _progress(client, headers, item["id"], kind=kind) == ([item["id"]], [])

    provider.release.set()
    await _idle()
    assert await _progress(client, headers, item["id"], kind=kind) == ([], [item["id"]])
    url = f"/api/v1/{'notes' if kind == 'note' else 'memories'}/{item['id']}"
    assert (await client.get(url, headers=headers)).json()["embedding_status"] == "indexed"


async def test_an_edit_while_vectors_are_computed_gets_its_own(client, provider):
    headers = await _account(client, "editor")
    note = await _create(client, headers, "slow text")
    await asyncio.wait_for(provider.asked.wait(), 5)
    url = f"/api/v1/notes/{note['id']}"
    # The server must neither wait nor fail while the first text is computed.
    results = await asyncio.gather(
        *[client.patch(url, json={"content": f"text {i}"}, headers=headers) for i in range(8)]
    )
    assert {r.status_code for r in results} == {200}
    assert (await client.patch(url, json={"content": "final"}, headers=headers)).status_code == 200
    provider.release.set()
    await _idle()
    async with database.AsyncSessionLocal() as db:
        (row,) = await db.scalars(select(EmbeddingChunk))
    assert row.source_hash == embedding_service.compute_content_hash("t\nfinal")


async def test_a_changed_text_is_pending_until_its_vector_is_there(client, provider):
    headers = await _account(client, "changer")
    note = await _create(client, headers, "first")
    await _idle()
    url = f"/api/v1/notes/{note['id']}"
    saved = (await client.patch(url, json={"content": "slow text"}, headers=headers)).json()
    assert saved["embedding_status"] == "pending"
    provider.release.set()
    await _idle()
    # Saving the same text again needs nothing.
    asked = len(provider.texts)
    saved = (await client.patch(url, json={"content": "slow text"}, headers=headers)).json()
    assert saved["embedding_status"] == "indexed" and not embedding_queue._queues
    assert len(provider.texts) == asked


async def test_empty_notes_and_failures_leave_nothing_queued(client, provider):
    headers = await _account(client, "failing")
    empty = await _create(client, headers, "# t\n\n")
    assert empty["embedding_status"] == "disabled" and not embedding_queue._queues

    provider.fail = True
    note = await _create(client, headers, "text")
    await _idle()
    # Not queued and not indexed, so the page stops asking.
    assert await _progress(client, headers, note["id"]) == ([], [])


async def test_accounts_do_not_wait_for_or_see_each_other(client, provider):
    slow = await _account(client, "slow_one")
    fast = await _account(client, "fast_one", await new_invite_code(client, slow))
    held = await _create(client, slow, "slow text")
    await asyncio.wait_for(provider.asked.wait(), 5)
    note = await _create(client, fast, "quick")
    async with asyncio.timeout(5):
        while (await _progress(client, fast, note["id"], held["id"])) != ([], [note["id"]]):
            await asyncio.sleep(0.01)
    assert await _progress(client, slow, held["id"], note["id"]) == ([held["id"]], [])


async def test_a_deleted_note_is_skipped_and_a_restored_one_is_not(client, provider):
    headers = await _account(client, "deleter")
    await _create(client, headers, "slow text")
    await asyncio.wait_for(provider.asked.wait(), 5)
    note = await _create(client, headers, "gone")
    assert (await client.delete(f"/api/v1/notes/{note['id']}", headers=headers)).status_code < 300
    provider.release.set()
    await _idle()
    assert not any("gone" in text for text in provider.texts)

    resp = await client.post(f"/api/v1/trash/note/{note['id']}/restore", headers=headers)
    assert resp.status_code < 300, resp.text
    await _idle()
    assert await _progress(client, headers, note["id"]) == ([], [note["id"]])


async def test_a_stopping_server_finishes_or_gives_up_soon(client, provider, monkeypatch):
    headers = await _account(client, "stopping")
    note = await _create(client, headers, "slow text")
    await asyncio.wait_for(provider.asked.wait(), 5)
    asyncio.get_running_loop().call_later(0.1, provider.release.set)
    async with embedding_queue.run_embedding_queue():
        pass
    assert (await _progress(client, headers, note["id"]))[1] == [note["id"]]

    provider.release.clear()
    provider.asked.clear()
    monkeypatch.setattr(embedding_queue, "SHUTDOWN_SECONDS", 0.1)
    started = time.monotonic()
    async with embedding_queue.run_embedding_queue():
        stuck = await _create(client, headers, "slow again")
        await asyncio.wait_for(provider.asked.wait(), 5)
    assert time.monotonic() - started < 3
    # It stays marked for the next index run.
    assert await _progress(client, headers, stuck["id"]) == ([], [])


async def test_a_compile_waits_for_vectors_of_the_source(client, provider, monkeypatch):
    headers = await _account(client, "compiler")
    tenant_id = (await client.get("/api/v1/auth/me", headers=headers)).json()["id"]
    group = await client.post("/api/v1/note-groups", json={"name": "Wiki"}, headers=headers)
    for _ in range(2):
        body = {"title": "e", "content": "entry", "group_id": group.json()["id"]}
        await client.post("/api/v1/notes", json=body, headers=headers)
    await _idle()
    source = await _create(client, headers, "slow source")
    monkeypatch.setattr(wiki_compile, "_MAX_CATALOG_NOTES", 1)
    scores: list[dict] = []
    score = embedding_service.score_notes_by_sources

    async def record(*args, **kwargs):
        scores.append(await score(*args, **kwargs))
        return scores[-1]

    monkeypatch.setattr(embedding_service, "score_notes_by_sources", record)
    asyncio.get_running_loop().call_later(0.2, provider.release.set)
    async with database.AsyncSessionLocal() as db:
        entries = list(await db.scalars(select(Note).where(Note.group_id == group.json()["id"])))
        text = "slow source"
        new = wiki_compile._Source(
            "note", source["id"], "", "", text, None, wiki_jobs.Progress()
        )
        part = wiki_compile._Part(new, len(text), 1)
        picked = await wiki_compile._pick_catalog_notes(db, tenant_id, entries, [part])
    assert len(picked) == 1 and len(scores[0]) == 2
