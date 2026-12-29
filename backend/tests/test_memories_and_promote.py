from __future__ import annotations

from datetime import timedelta

import pytest

from app.core.database import utcnow
from tests.conftest import register_and_headers


@pytest.mark.asyncio
async def test_memories_tiers_ttl_and_promotion(client):
    headers, _ = await register_and_headers(client, "memuser", "mem@example.com")

    # Short memory gets default TTL (~7 days)
    s1 = (
        await client.post(
            "/api/v1/memories",
            json={
                "tier": "short",
                "summary": "DB choice note",
                "content": "User wants SQLite for local dev",
                "tags": ["db"],
                "importance": 3,
            },
            headers=headers,
        )
    ).json()
    assert s1["expires_at"] is not None
    assert s1["is_expired"] is False

    # Another short memory
    s2 = (
        await client.post(
            "/api/v1/memories",
            json={
                "tier": "short",
                "summary": "PG choice note",
                "content": "User wants PostgreSQL for multi-tenant production",
                "tags": ["db", "prod"],
                "importance": 4,
            },
            headers=headers,
        )
    ).json()

    # Expired short memory
    expired = (
        await client.post(
            "/api/v1/memories",
            json={
                "tier": "short",
                "content": "Old temporary reminder",
                "expires_at": (utcnow() - timedelta(hours=2)).isoformat(),
            },
            headers=headers,
        )
    ).json()
    assert expired["is_expired"] is True

    # Default list excludes expired
    active_short = (
        await client.get("/api/v1/memories", params={"tier": "short"}, headers=headers)
    ).json()
    assert {m["id"] for m in active_short} == {s1["id"], s2["id"]}

    expired_list = (
        await client.get(
            "/api/v1/memories", params={"tier": "short", "expired_only": True}, headers=headers
        )
    ).json()
    assert [m["id"] for m in expired_list] == [expired["id"]]

    # Promote & distill s1 + s2 into long-term memory
    promo = (
        await client.post(
            "/api/v1/memories/promote",
            json={
                "source_memory_ids": [s1["id"], s2["id"]],
                "target_tier": "long",
                "summary": "Dual-DB Preference",
                "content": "Always support switchable SQLite and PostgreSQL backends.",
            },
            headers=headers,
        )
    ).json()
    promoted = promo["promoted_memory"]
    assert promoted["tier"] == "long"
    assert promoted["expires_at"] is None
    assert promoted["importance"] == 4
    assert set(promoted["tags"]) == {"db", "prod"}
    assert set(promoted["promoted_from_ids"]) == {s1["id"], s2["id"]}

    # Source memories are now marked promoted and no longer appear in active short list
    active_short_after = (
        await client.get("/api/v1/memories", params={"tier": "short"}, headers=headers)
    ).json()
    assert active_short_after == []

    promoted_sources = (
        await client.get("/api/v1/memories", params={"status": "promoted"}, headers=headers)
    ).json()
    assert {m["id"] for m in promoted_sources} == {s1["id"], s2["id"]}
