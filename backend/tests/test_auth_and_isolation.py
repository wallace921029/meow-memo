from __future__ import annotations

from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core import database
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


@pytest.mark.asyncio
async def test_profile_presets_and_nickname_are_private_and_persistent(client):
    headers, initial = await register_and_headers(client, "alice", "alice@example.com")
    assert initial["user"]["nickname"] is None
    assert initial["user"]["avatar"] == "lilac"
    invite = (await client.get("/api/v1/admin/invite-code", headers=headers)).json()
    other, bob = await register_and_headers(
        client, "bob", "bob@example.com", invite_code=invite["invite_code"]
    )

    user_uuid = initial["user"]["uuid"]
    assert UUID(user_uuid).version == 4
    assert user_uuid != initial["user"]["id"]
    assert user_uuid != bob["user"]["uuid"]
    refreshed = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": initial["refresh_token"]}
    )
    assert refreshed.json()["user"]["uuid"] == user_uuid
    assert refreshed.json()["user"]["public_id"] == initial["user"]["public_id"]

    url = "/api/v1/auth/me"
    profile = {"nickname": "  小团子 🐾  ", "avatar": "ginger"}
    assert (await client.put(url, json=profile)).status_code == 401
    saved = await client.put(url, headers=headers, json=profile)
    assert saved.status_code == 200
    expected = {**initial["user"], "nickname": "小团子 🐾", "avatar": "ginger"}
    assert saved.json() == expected

    for invalid in (
        {"avatar": "https://example.com/cat.jpg"},
        {"avatar": "data:image/png;base64,AAAA"},
        {"avatar": "unknown"},
        {"nickname": "   "},
        {"nickname": "猫" * 33},
        {"id": bob["user"]["id"]},
        {"uuid": bob["user"]["uuid"]},
        {"public_id": bob["user"]["public_id"]},
        {"avatar_url": "cat.jpg"},
    ):
        response = await client.put(url, headers=headers, json={**profile, **invalid})
        assert response.status_code == 422

    assert (await client.get(url, headers=headers)).json() == expected
    assert (await client.get(url, headers=other)).json() == bob["user"]
    login = await client.post(
        "/api/v1/auth/login", json={"identifier": "alice", "password": "secret123"}
    )
    assert login.json()["user"] == expected
    cleared = await client.put(url, headers=headers, json={"nickname": None, "avatar": "royal"})
    assert cleared.json()["nickname"] is None
    assert cleared.json()["avatar"] == "royal"


@pytest.mark.asyncio
async def test_signup_retries_colliding_public_id(client):
    with patch("app.core.public_ids.secrets.randbelow", side_effect=[0, 0, 89_999_999]):
        headers, alice = await register_and_headers(client, "alice", "alice@example.com")
        invite = (await client.get("/api/v1/admin/invite-code", headers=headers)).json()
        _, bob = await register_and_headers(
            client, "bob", "bob@example.com", invite_code=invite["invite_code"]
        )
    assert alice["user"]["public_id"] == "10000000"
    assert bob["user"]["public_id"] == "99999999"


@pytest.mark.asyncio
async def test_sqlite_backfills_user_ids_once_and_enforces_uniqueness():
    engine = database.build_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE TABLE users (id VARCHAR(36) PRIMARY KEY)"))
            await conn.execute(text("INSERT INTO users (id) VALUES ('a'), ('b')"))

        with patch("app.core.public_ids.secrets.randbelow", side_effect=[5, 5, 6]):
            await database.init_db(engine)
        query = text("SELECT id, uuid, public_id FROM users ORDER BY id")
        async with engine.connect() as conn:
            before = (await conn.execute(query)).all()
        assert [row.id for row in before] == ["a", "b"]
        assert all(UUID(row.uuid).version == 4 for row in before)
        assert before[0].uuid != before[1].uuid
        assert {row.public_id for row in before} == {"10000005", "10000006"}

        await database.init_db(engine)
        async with engine.connect() as conn:
            assert (await conn.execute(query)).all() == before
            with pytest.raises(IntegrityError):
                await conn.execute(
                    text("UPDATE users SET public_id = :new_id WHERE id = 'b'"),
                    {"new_id": before[0].public_id},
                )
            with pytest.raises(IntegrityError):
                await conn.execute(
                    text("UPDATE users SET uuid = :uuid WHERE id = 'b'"), {"uuid": before[0].uuid}
                )
    finally:
        await engine.dispose()
