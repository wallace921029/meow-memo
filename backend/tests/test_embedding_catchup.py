"""Missing vectors are computed in the background, without anybody asking for it."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import httpx
import pytest
import pytest_asyncio

from app.core.database import ensure_utc, utcnow
from app.services import embedding as embedding_service
from app.services import wiki_worker
from tests.conftest import register_and_headers, turn_on_vectors

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("file_database")]

URL = "/api/v1/settings/embedding"
MODEL = {"provider": "openrouter", "api_key": "sk-or-v1-abc", "model": "one"}


class Provider:
    def __init__(self) -> None:
        self.texts: list[tuple[str, str]] = []
        self.fail = False

    async def __call__(self, target, texts, timeout=12.0):
        self.texts += [(target.model, text) for text in texts]
        if self.fail:
            raise httpx.ConnectError("down")
        return [[1.0, 0.0] for _ in texts]


@pytest_asyncio.fixture
async def provider(monkeypatch):
    fake = Provider()
    monkeypatch.setattr(embedding_service, "fetch_embeddings", fake)
    yield fake
    wiki_worker._EMBED_STATES.clear()


@pytest_asyncio.fixture
async def headers(client, provider):
    """An account with two notes from before it had a model."""
    headers, _ = await register_and_headers(client, "auto", "auto@example.com")
    for title in ("first", "second"):
        await client.post("/api/v1/notes", json={"title": title, "content": title}, headers=headers)
    await turn_on_vectors(client, headers)
    return headers


async def _add(client, headers, model="one") -> str:
    resp = await client.post(f"{URL}/models", json={**MODEL, "model": model}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _status(client, headers) -> dict:
    return (await client.get("/api/v1/wiki/automation", headers=headers)).json()


async def _settled(client, headers) -> dict:
    async with asyncio.timeout(5):
        while (status := await _status(client, headers))["embedding_running"]:
            await asyncio.sleep(0.01)
    return status


async def _switch(client, headers, on: bool) -> None:
    resp = await client.put("/api/v1/wiki/config", json={"auto_embedding": on}, headers=headers)
    assert resp.status_code == 200, resp.text


async def _until_indexed(client, headers, count: int) -> None:
    async with asyncio.timeout(5):
        while (await _status(client, headers))["embedding_indexed_count"] != count:
            await asyncio.sleep(0.01)


async def test_a_start_computes_what_is_missing_once(client, headers, provider):
    await _add(client, headers)
    assert provider.texts == []
    for _ in range(2):
        async with wiki_worker.run_automation_workers():
            await _until_indexed(client, headers, 2)
    assert len(provider.texts) == 2


async def test_adding_and_changing_the_model_computes_new_vectors(client, headers, provider):
    async with wiki_worker.run_automation_workers():
        first = await _add(client, headers)
        assert (await _settled(client, headers))["embedding_indexed_count"] == 2

        changed = await client.put(
            f"{URL}/models/{first}", json={**MODEL, "model": "two"}, headers=headers
        )
        assert changed.status_code == 200, changed.text
        assert (await _settled(client, headers))["embedding_indexed_count"] == 2
    assert [model for model, _ in provider.texts] == ["one", "one", "two", "two"]


async def test_choosing_a_model_starts_nothing_while_automatic_vectors_are_off(client, headers, provider):
    await _switch(client, headers, False)
    async with wiki_worker.run_automation_workers():
        await _add(client, headers)
        second = await _add(client, headers, "two")
        await wiki_worker._embed_due_accounts()
        assert (await _settled(client, headers))["embedding_indexed_count"] == 0
        assert provider.texts == []

        await client.put(f"{URL}/active", json={"model_id": second}, headers=headers)
        assert (await _settled(client, headers))["embedding_indexed_count"] == 0
        assert provider.texts == []

        await _switch(client, headers, True)
        assert (await _settled(client, headers))["embedding_indexed_count"] == 2
        assert {model for model, _ in provider.texts} == {"two"}


async def test_missing_vectors_can_be_asked_for_while_it_is_off(client, headers, provider):
    await _switch(client, headers, False)
    async with wiki_worker.run_automation_workers():
        await _add(client, headers)
        resp = await client.post(f"{URL}/catch-up", headers=headers)
        assert resp.status_code == 204
        assert (await _settled(client, headers))["embedding_indexed_count"] == 2


async def test_a_failure_is_shown_and_tried_again_later(client, headers, provider):
    provider.fail = True
    async with wiki_worker.run_automation_workers():
        await _add(client, headers)
        status = await _settled(client, headers)
        assert status["embedding_last_error"] and status["embedding_retry_at"]

        # Not before its time, and less often after every failure.
        asked = len(provider.texts)
        await wiki_worker._embed_due_accounts()
        await _settled(client, headers)
        assert len(provider.texts) == asked
        [state] = wiki_worker._EMBED_STATES.values()
        state.retry_at = utcnow() - timedelta(seconds=1)
        await wiki_worker._embed_due_accounts()
        await _settled(client, headers)
        assert len(provider.texts) > asked
        [state] = wiki_worker._EMBED_STATES.values()
        assert ensure_utc(state.retry_at) - utcnow() > timedelta(minutes=50)

        provider.fail = False
        state.retry_at = utcnow() - timedelta(seconds=1)
        await wiki_worker._embed_due_accounts()
        status = await _settled(client, headers)
        assert status["embedding_indexed_count"] == 2
        assert status["embedding_last_error"] is None and status["embedding_retry_at"] is None


async def test_a_new_account_has_automatic_vectors_off(client, provider):
    headers, _ = await register_and_headers(client, "new", "new@example.com")
    async with wiki_worker.run_automation_workers():
        await _add(client, headers)
        note = {"title": "t", "content": "c"}
        await client.post("/api/v1/notes", json=note, headers=headers)
        await wiki_worker._embed_due_accounts()
        status = await _settled(client, headers)
    assert status["auto_embedding"] is False and provider.texts == []
