from __future__ import annotations

import httpx
import pytest

from app.services import embedding as embedding_service
from app.services import search as search_service
from tests.conftest import register_and_headers


@pytest.mark.asyncio
async def test_search_fallback_and_optional_embedding_hybrid(client, monkeypatch):
    headers, _ = await register_and_headers(client, "searcher", "search@example.com")

    # Create note & memory before configuring embedding
    n = (
        await client.post(
            "/api/v1/notes",
            json={
                "title": "Feline Nutrition Guide",
                "content": "Cats need taurine and hydration every day.",
                "tags": ["cats"],
            },
            headers=headers,
        )
    ).json()
    m = (
        await client.post(
            "/api/v1/memories",
            json={
                "tier": "long",
                "summary": "Editor preference",
                "content": "User likes split-pane markdown preview.",
                "tags": ["ui"],
            },
            headers=headers,
        )
    ).json()

    # 1. Without embedding configured -> degrades cleanly to keyword search
    kw_resp = (
        await client.post("/api/v1/search", json={"query": "taurine"}, headers=headers)
    ).json()
    assert kw_resp["search_mode"] == "keyword"
    assert kw_resp["fallback_reason"] == "embedding_not_configured"
    assert len(kw_resp["hits"]) == 1
    assert kw_resp["hits"][0]["id"] == n["id"]

    # 2. Configure OpenRouter-style embedding model
    added = await client.post(
        "/api/v1/settings/embedding/models",
        json={
            "provider": "openrouter",
            "api_key": "sk-or-v1-super-secret-key-1234",
            "model": "openai/text-embedding-3-small",
        },
        headers=headers,
    )
    assert added.status_code == 201
    assert added.json()["has_api_key"] is True
    assert added.json()["is_active"] is True
    assert "super-secret" not in added.text

    # Mock deterministic embeddings: feline/kitty share vector [1, 0], markdown/editor share [0, 1]
    def vector_of(text: str) -> list[float]:
        t = text.lower()
        if any(w in t for w in ("feline", "cats", "taurine", "kitty", "pet food")):
            return [0.99, 0.01, 0.0]
        if any(w in t for w in ("markdown", "editor", "split")):
            return [0.01, 0.99, 0.0]
        return [0.0, 0.0, 1.0]

    async def fake_fetch(target, texts, timeout=12.0):
        return [vector_of(text) for text in texts]

    monkeypatch.setattr(embedding_service, "fetch_embeddings", fake_fetch)
    monkeypatch.setattr(search_service, "fetch_embeddings", fake_fetch)

    # Reindex existing records
    reindex = (await client.post("/api/v1/settings/embedding/reindex", headers=headers)).json()
    assert reindex["ok"] is True
    assert reindex["indexed_notes"] == 1
    assert reindex["indexed_memories"] == 1

    # Semantic search with ZERO keyword overlap ("kitty pet food" -> matches "Feline Nutrition Guide")
    sem_resp = (
        await client.post("/api/v1/search", json={"query": "kitty pet food"}, headers=headers)
    ).json()
    assert sem_resp["search_mode"] == "hybrid"
    assert sem_resp["fallback_reason"] is None
    assert sem_resp["hits"][0]["id"] == n["id"]

    # 3. If embedding provider fails -> gracefully degrades back to keyword search
    async def failing_fetch(*args, **kwargs):
        raise RuntimeError("OpenRouter 503 unavailable")

    monkeypatch.setattr(search_service, "fetch_embeddings", failing_fetch)
    degraded = (
        await client.post("/api/v1/search", json={"query": "split-pane"}, headers=headers)
    ).json()
    assert degraded["search_mode"] == "keyword"
    assert "embedding_error" in (degraded["fallback_reason"] or "")
    assert degraded["hits"][0]["id"] == m["id"]
