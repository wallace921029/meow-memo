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
                "ttl_days": 5,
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


@pytest.mark.asyncio
async def test_memory_expiry_follows_tier_changes(client):
    headers, _ = await register_and_headers(client, "tiers", "tiers@example.com")
    res = await client.post(
        "/api/v1/memories",
        json={"content": "Project schedule", "tier": "mid", "ttl_days": 20},
        headers=headers,
    )
    original = res.json()
    assert original["expires_at"]
    url = f"/api/v1/memories/{original['id']}"

    async def update(**fields):
        result = await client.patch(url, json=fields, headers=headers)
        assert result.status_code == 200, result.text
        return result.json()["expires_at"]

    assert await update(tier="mid", content="Updated") == original["expires_at"]
    assert await update(ttl_days=0) is None
    assert await update(tier="short") is not None
    assert await update(tier="mid") is None
    assert await update(ttl_days=10) is not None
    assert await update(tier="long", ttl_days=2) is None
    assert await update(expires_at=original["expires_at"]) is None
    assert await update(ttl_days=2) is None

    permanent = await client.post(
        "/api/v1/memories",
        json={"content": "Preference", "tier": "long", "expires_at": original["expires_at"]},
        headers=headers,
    )
    assert permanent.json()["expires_at"] is None


@pytest.mark.asyncio
async def test_memories_pagination_and_expiry_sql_filter(client):
    headers, _ = await register_and_headers(client, "pager", "pager@example.com")

    # Create 25 active memories + 2 expired memories
    created_ids: list[str] = []
    for i in range(25):
        res = await client.post(
            "/api/v1/memories",
            json={
                "tier": "mid" if i % 2 == 0 else "short",
                "summary": f"Memory #{i:02d}",
                "content": f"Paginated memory body {i:02d}",
                "importance": (i % 5) + 1,
                "tags": ["batch", "even" if i % 2 == 0 else "odd"],
            },
            headers=headers,
        )
        assert res.status_code == 201
        created_ids.append(res.json()["id"])

    for i in range(2):
        res = await client.post(
            "/api/v1/memories",
            json={
                "tier": "short",
                "content": f"Expired entry {i}",
                "expires_at": (utcnow() - timedelta(hours=3)).isoformat(),
            },
            headers=headers,
        )
        assert res.status_code == 201

    # Page 1 (limit=10, offset=0)
    p1 = (
        await client.get("/api/v1/memories/page", params={"limit": 10, "offset": 0}, headers=headers)
    ).json()
    assert p1["total"] == 25
    assert p1["limit"] == 10
    assert p1["offset"] == 0
    assert p1["has_more"] is True
    assert len(p1["items"]) == 10

    # Page 2 (limit=10, offset=10)
    p2 = (
        await client.get(
            "/api/v1/memories/page", params={"limit": 10, "offset": 10}, headers=headers
        )
    ).json()
    assert p2["total"] == 25
    assert p2["has_more"] is True
    assert len(p2["items"]) == 10

    # Page 3 (limit=10, offset=20)
    p3 = (
        await client.get(
            "/api/v1/memories/page", params={"limit": 10, "offset": 20}, headers=headers
        )
    ).json()
    assert p3["total"] == 25
    assert p3["has_more"] is False
    assert len(p3["items"]) == 5

    # Zero overlap and complete coverage across all 3 pages
    all_paged_ids = [m["id"] for m in (*p1["items"], *p2["items"], *p3["items"])]
    assert len(all_paged_ids) == 25
    assert set(all_paged_ids) == set(created_ids)

    # Expired-only page returns exactly the 2 expired entries
    expired_page = (
        await client.get(
            "/api/v1/memories/page",
            params={"expired_only": True, "limit": 10, "offset": 0},
            headers=headers,
        )
    ).json()
    assert expired_page["total"] == 2
    assert expired_page["has_more"] is False
    assert len(expired_page["items"]) == 2

    # Filtered search pagination (tag=even -> 13 items)
    even_p1 = (
        await client.get(
            "/api/v1/memories/page",
            params={"q": "even", "limit": 6, "offset": 0},
            headers=headers,
        )
    ).json()
    even_p3 = (
        await client.get(
            "/api/v1/memories/page",
            params={"q": "even", "limit": 6, "offset": 12},
            headers=headers,
        )
    ).json()
    assert even_p1["total"] == 13
    assert even_p1["has_more"] is True
    assert len(even_p1["items"]) == 6
    assert even_p3["total"] == 13
    assert even_p3["has_more"] is False
    assert len(even_p3["items"]) == 1
