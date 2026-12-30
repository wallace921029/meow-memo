from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, text, update

from app.core import database
from app.core.database import Base, utcnow
from app.core.invite_codes import move_platform_invite_code
from app.models.models import InviteCode
from app.services.invite_codes import check_invite_code, claim_invite_code
from tests.conftest import register_and_headers

URL = "/api/v1/admin/invite-codes"


async def _create(client, headers, **body) -> list[dict]:
    resp = await client.post(URL, json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _list(client, headers, **params) -> dict:
    resp = await client.get(URL, params=params, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _register(client, email: str, code: str | None):
    return await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secret123", "invite_code": code},
    )


async def _expire(code_id: str) -> None:
    async with database.AsyncSessionLocal() as db:
        await db.execute(
            update(InviteCode)
            .where(InviteCode.id == code_id)
            .values(expires_at=utcnow() - timedelta(seconds=1))
        )
        await db.commit()


async def test_batch_create_paging_search_and_status_filter(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    assert (await _list(client, headers))["summary"] == {
        "total_codes": 0, "active_codes": 0, "total_registrations": 0,
    }

    batch = await _create(client, headers, count=12, max_uses=2, expires_in_days=7, note=" 群友 ")
    assert len({c["code"] for c in batch}) == 12
    assert all((c["max_uses"], c["note"], c["status"]) == (2, "群友", "active") for c in batch)
    assert all(c["expires_at"] for c in batch)
    (single,) = await _create(client, headers)
    assert (single["max_uses"], single["expires_at"], single["note"]) == (None, None, None)

    first, second = await _list(client, headers), await _list(client, headers, offset=10)
    assert (len(first["items"]), first["total"], first["has_more"]) == (10, 13, True)
    assert (len(second["items"]), second["has_more"]) == (3, False)
    assert first["items"][0]["id"] == single["id"]
    paged = [c["id"] for c in first["items"] + second["items"]]
    assert paged == [single["id"], *(c["id"] for c in batch)]

    assert (await _list(client, headers, q="群友"))["total"] == 12
    assert (await _list(client, headers, q=single["code"].lower()))["total"] == 1

    for i in range(2):
        assert (await _register(client, f"u{i}@example.com", batch[0]["code"])).status_code == 201
    await _expire(batch[0]["id"])  # expired wins over used up
    assert (await _register(client, "u2@example.com", batch[1]["code"])).status_code == 201
    assert (await _register(client, "u3@example.com", batch[1]["code"])).status_code == 201
    for status, ids in {"expired": [batch[0]["id"]], "used_up": [batch[1]["id"]]}.items():
        page = await _list(client, headers, status=status)
        assert [(c["id"], c["status"]) for c in page["items"]] == [(i, status) for i in ids]
    assert (await _list(client, headers, status="active"))["total"] == 11
    assert (await _list(client, headers))["summary"] == {
        "total_codes": 13, "active_codes": 11, "total_registrations": 4,
    }

    for bad in ({"count": 0}, {"count": 101}, {"max_uses": 0}, {"expires_in_days": 0}):
        assert (await client.post(URL, json=bad, headers=headers)).status_code == 422
    assert (await client.get(URL, params={"status": "nope"}, headers=headers)).status_code == 422


async def test_limits_are_enforced_and_can_be_changed(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    (code,) = await _create(client, headers, max_uses=1, expires_in_days=1, note="x")
    item = f"{URL}/{code['id']}"

    # A signup that fails for another reason does not use up the code.
    assert (await _register(client, "admin@example.com", code["code"])).status_code == 409
    assert (await _register(client, "a@example.com", code["code"])).status_code == 201
    refused = await _register(client, "b@example.com", code["code"])
    assert (refused.status_code, refused.json()["detail"]) == (400, "邀请码已达使用次数上限")

    # Only the fields that were sent change.
    edited = (await client.patch(item, json={"max_uses": 2}, headers=headers)).json()
    assert (edited["max_uses"], edited["status"], edited["note"]) == (2, "active", "x")
    assert edited["expires_at"] == code["expires_at"]
    await _expire(code["id"])
    refused = await _register(client, "b@example.com", code["code"])
    assert (refused.status_code, refused.json()["detail"]) == (400, "邀请码已过期")

    edited = (
        await client.patch(item, json={"max_uses": None, "expires_in_days": None}, headers=headers)
    ).json()
    assert (edited["max_uses"], edited["expires_at"], edited["used_count"]) == (None, None, 1)
    assert (await _register(client, "b@example.com", code["code"])).status_code == 201


async def test_last_use_cannot_be_claimed_twice(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    (code,) = await _create(client, headers, max_uses=1)
    async with database.AsyncSessionLocal() as db:
        # Two signups passed the check before either of them was counted.
        first = await check_invite_code(db, code["code"])
        second = await check_invite_code(db, code["code"])
        await claim_invite_code(db, first)
        with pytest.raises(HTTPException):
            await claim_invite_code(db, second)
        await db.commit()
    assert (await _list(client, headers))["items"][0]["used_count"] == 1


async def test_deleted_codes_go_to_trash_and_only_superadmins_manage_them(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    code, other = await _create(client, headers, count=2)
    item = f"{URL}/{code['id']}"
    user = (await _register(client, "user@example.com", other["code"])).json()
    user_headers = {"Authorization": f"Bearer {user['access_token']}"}

    for method, url in (("GET", URL), ("POST", URL), ("PATCH", item), ("DELETE", item)):
        body = {"json": {}} if method in ("POST", "PATCH") else {}
        resp = await client.request(method, url, headers=user_headers, **body)
        assert resp.status_code == 403, method

    assert (await client.delete(item, headers=headers)).status_code == 204
    assert (await client.delete(item, headers=headers)).status_code == 404
    assert (await client.patch(item, json={}, headers=headers)).status_code == 404
    refused = await _register(client, "late@example.com", code["code"])
    assert (refused.status_code, refused.json()["detail"]) == (400, "邀请码无效")
    assert (await _list(client, headers))["total"] == 1

    trash = (await client.get("/api/v1/trash", headers=headers)).json()
    assert [(i["resource_type"], i["title"]) for i in trash] == [("invite_code", code["code"])]
    assert (await client.get("/api/v1/trash", headers=user_headers)).json() == []
    in_trash = f"/api/v1/trash/invite_code/{code['id']}"
    assert (await client.post(f"{in_trash}/restore", headers=user_headers)).status_code == 404
    assert (await client.post(f"{in_trash}/restore", headers=headers)).status_code == 204
    assert (await _register(client, "late@example.com", code["code"])).status_code == 201

    await client.delete(item, headers=headers)
    assert (await client.delete(in_trash, headers=headers)).status_code == 204
    await client.delete(f"{URL}/{other['id']}", headers=headers)
    emptied = await client.delete("/api/v1/trash/empty", headers=headers)
    assert emptied.json() == {"purged": 1}
    # Accounts outlive the code they registered with.
    assert (await client.get("/api/v1/auth/me", headers=user_headers)).status_code == 200


async def test_batch_delete_moves_only_the_given_codes_to_trash(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    *batch, kept = await _create(client, headers, count=4)
    user = (await _register(client, "user@example.com", kept["code"])).json()
    ids = [c["id"] for c in batch]

    async def delete(value, auth=headers):
        return await client.post(f"{URL}/delete", json={"ids": value}, headers=auth)

    user_headers = {"Authorization": f"Bearer {user['access_token']}"}
    assert (await delete(ids, user_headers)).status_code == 403
    assert (await delete([])).status_code == 422
    assert (await delete(["x"] * 1001)).status_code == 422

    await client.delete(f"{URL}/{ids[0]}", headers=headers)
    # Repeated, unknown and already deleted ids do not count.
    assert (await delete([*ids, ids[1], "missing"])).json() == {"deleted": 2}
    assert (await delete(ids)).json() == {"deleted": 0}
    assert [c["id"] for c in (await _list(client, headers))["items"]] == [kept["id"]]
    refused = await _register(client, "late@example.com", batch[1]["code"])
    assert refused.status_code == 400

    trash = (await client.get("/api/v1/trash", headers=headers)).json()
    assert {i["id"] for i in trash} == set(ids)
    restored = await client.post(f"/api/v1/trash/invite_code/{ids[2]}/restore", headers=headers)
    assert restored.status_code == 204
    assert (await _list(client, headers))["total"] == 2


async def test_open_registration_needs_no_code_until_it_is_closed_again(client):
    async def status() -> dict:
        return (await client.get("/api/v1/auth/registration-status")).json()

    async def switch(value: bool, auth):
        return await client.put(
            "/api/v1/admin/registration", json={"open_registration": value}, headers=auth
        )

    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    (code,) = await _create(client, headers, max_uses=1)
    assert (await _list(client, headers))["open_registration"] is False
    assert (await status())["requires_invite_code"] is True

    assert (await switch(True, headers)).json() == {"open_registration": True}
    assert (await _list(client, headers))["open_registration"] is True
    assert await status() == {"has_users": True, "requires_invite_code": False}
    joined = await _register(client, "open@example.com", None)
    assert joined.status_code == 201
    assert (joined.json()["user"]["is_superadmin"], joined.json()["user"]["level"]) == (False, 1)
    # Codes are neither checked nor used up while they are not needed.
    assert (await _register(client, "open2@example.com", code["code"])).status_code == 201
    assert (await _register(client, "open3@example.com", "WRONG")).status_code == 201
    assert (await _list(client, headers))["items"][0]["used_count"] == 0

    user_headers = {"Authorization": f"Bearer {joined.json()['access_token']}"}
    assert (await switch(False, user_headers)).status_code == 403

    assert (await switch(False, headers)).json() == {"open_registration": False}
    assert (await status())["requires_invite_code"] is True
    assert (await _register(client, "late@example.com", None)).status_code == 400
    assert (await _register(client, "late@example.com", code["code"])).status_code == 201


def test_former_platform_code_becomes_a_regular_code_once():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        Base.metadata.create_all(conn)
        conn.execute(
            text(
                "CREATE TABLE platform_settings (id INTEGER PRIMARY KEY, invite_code VARCHAR(64),"
                " invite_code_usage_count INTEGER, invite_code_updated_at DATETIME,"
                " invite_code_updated_by VARCHAR(36))"
            )
        )
        conn.execute(
            text(
                "INSERT INTO users (id, uuid, public_id, username, avatar, email, password_hash,"
                " is_superadmin, level, created_at, updated_at) VALUES ('u', 'u', '10000001', 'a',"
                " 'lilac', 'a@example.com', 'x', 1, 6, '2026-01-01', '2026-01-01')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO platform_settings VALUES"
                " (1, 'MEOW-OLD1-CODE', 5, '2026-01-02 03:04:05', NULL)"
            )
        )
        move_platform_invite_code(conn)
        move_platform_invite_code(conn)
        assert "platform_settings" not in inspect(conn).get_table_names()
        rows = conn.execute(
            text("SELECT tenant_id, code, used_count, max_uses, expires_at, deleted_at FROM invite_codes")
        ).all()
        assert [tuple(row) for row in rows] == [("u", "MEOW-OLD1-CODE", 5, None, None, None)]
