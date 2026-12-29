from __future__ import annotations

import pytest

from app.core.config import Settings
from tests.conftest import register_and_headers


def test_database_url_normalization_sqlite_and_postgres():
    s1 = Settings(database_url="sqlite:///./data/test.db")
    assert s1.normalized_database_url == "sqlite+aiosqlite:///./data/test.db"
    assert s1.is_sqlite is True

    s2 = Settings(database_url="postgresql://user:pass@db:5432/meow")
    assert s2.normalized_database_url == "postgresql+asyncpg://user:pass@db:5432/meow"
    assert s2.is_sqlite is False

    s3 = Settings(database_url="postgres://user:pass@db:5432/meow")
    assert s3.normalized_database_url == "postgresql+asyncpg://user:pass@db:5432/meow"
    assert s3.is_sqlite is False


@pytest.mark.asyncio
async def test_auth_superadmin_reusable_invite_code_and_multi_tenant_isolation(client):
    # Before first user: no invite code required
    status_before = (await client.get("/api/v1/auth/registration-status")).json()
    assert status_before["has_users"] is False
    assert status_before["requires_invite_code"] is False

    # First user registers with email + password only -> automatically superadmin
    headers_a, body_a = await register_and_headers(client, "alice", "alice@example.com")
    assert body_a["user"]["is_superadmin"] is True
    assert body_a["user"]["email"] == "alice@example.com"

    # After first user: invite code is required
    status_after = (await client.get("/api/v1/auth/registration-status")).json()
    assert status_after["has_users"] is True
    assert status_after["requires_invite_code"] is True

    # Missing or wrong invite code rejected
    no_code = await client.post(
        "/api/v1/auth/register",
        json={"email": "bob@example.com", "password": "secret123"},
    )
    assert no_code.status_code == 400

    bad_code = await client.post(
        "/api/v1/auth/register",
        json={"email": "bob@example.com", "password": "secret123", "invite_code": "WRONG-CODE"},
    )
    assert bad_code.status_code == 400

    # Superadmin fetches invite code
    invite_info = (await client.get("/api/v1/admin/invite-code", headers=headers_a)).json()
    code_v1 = invite_info["invite_code"]
    assert code_v1.startswith("MEOW-")
    assert invite_info["usage_count"] == 0

    # Reusable invite code: Bob AND Carol can both register using code_v1
    headers_b, body_b = await register_and_headers(
        client, "bob", "bob@example.com", invite_code=code_v1
    )
    assert body_b["user"]["is_superadmin"] is False

    _, body_c = await register_and_headers(
        client, "carol", "carol@example.com", invite_code=code_v1.lower()
    )
    assert body_c["user"]["is_superadmin"] is False

    invite_after_two = (await client.get("/api/v1/admin/invite-code", headers=headers_a)).json()
    assert invite_after_two["usage_count"] == 2

    # Non-superadmin cannot view or refresh invite code
    assert (await client.get("/api/v1/admin/invite-code", headers=headers_b)).status_code == 403
    assert (
        await client.post("/api/v1/admin/invite-code/refresh", headers=headers_b)
    ).status_code == 403

    # Superadmin refreshes invite code -> old code stops working, new code works
    refreshed = (
        await client.post("/api/v1/admin/invite-code/refresh", headers=headers_a)
    ).json()
    code_v2 = refreshed["invite_code"]
    assert code_v2 != code_v1
    assert refreshed["usage_count"] == 0

    old_code_attempt = await client.post(
        "/api/v1/auth/register",
        json={"email": "dave@example.com", "password": "secret123", "invite_code": code_v1},
    )
    assert old_code_attempt.status_code == 400

    _, body_d = await register_and_headers(
        client, "dave", "dave@example.com", invite_code=code_v2
    )
    assert body_d["user"]["is_superadmin"] is False

    # Login by email & refresh token
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "alice@example.com", "password": "secret123"},
    )
    assert login_resp.status_code == 200
    refresh_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": body_a["refresh_token"]},
    )
    assert refresh_resp.status_code == 200
    assert refresh_resp.json()["user"]["email"] == "alice@example.com"

    # Multi-tenant isolation: Alice creates resources; Bob cannot access them
    g = (await client.post("/api/v1/note-groups", json={"name": "Private"}, headers=headers_a)).json()
    n = (
        await client.post(
            "/api/v1/notes",
            json={"title": "Alice Secret", "content": "top secret data", "group_id": g["id"]},
            headers=headers_a,
        )
    ).json()
    m = (
        await client.post(
            "/api/v1/memories",
            json={"tier": "long", "content": "Alice prefers dark mode"},
            headers=headers_a,
        )
    ).json()

    assert (await client.get(f"/api/v1/notes/{n['id']}", headers=headers_b)).status_code == 404
    assert (
        await client.patch(f"/api/v1/notes/{n['id']}", json={"title": "Hacked"}, headers=headers_b)
    ).status_code == 404
    assert (await client.delete(f"/api/v1/notes/{n['id']}", headers=headers_b)).status_code == 404
    assert (await client.get(f"/api/v1/memories/{m['id']}", headers=headers_b)).status_code == 404
    assert (await client.get("/api/v1/note-groups", headers=headers_b)).json() == []
    assert (await client.get("/api/v1/notes", headers=headers_b)).json() == []
    assert (await client.get("/api/v1/memories", headers=headers_b)).json() == []

    search_b = (
        await client.post("/api/v1/search", json={"query": "secret"}, headers=headers_b)
    ).json()
    assert search_b["total"] == 0
