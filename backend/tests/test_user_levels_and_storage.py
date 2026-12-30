from __future__ import annotations

import pytest

from app.services import storage as storage_service
from tests.conftest import register_and_headers


@pytest.mark.asyncio
async def test_user_levels_storage_breakdown_admin_upgrade_hidden_lv6_and_quota(
    client, monkeypatch
):
    # First registered user is superadmin -> Hidden Lv.6 (喵星造物主, Unlimited)
    headers_admin, admin_resp = await register_and_headers(client, "boss", "boss@example.com")
    admin_user = admin_resp["user"]
    assert admin_user["is_superadmin"] is True
    assert admin_user["level"] == 6
    assert admin_user["storage_quota_bytes"] is None
    assert admin_user["is_storage_unlimited"] is True

    invite_code = (await client.get("/api/v1/admin/invite-code", headers=headers_admin)).json()[
        "invite_code"
    ]

    # Second registered user is normal -> Lv.1 (揣手小猫, 1 GB)
    headers_u, u_resp = await register_and_headers(
        client, "kitten", "kitten@example.com", invite_code=invite_code
    )
    user = u_resp["user"]
    assert user["is_superadmin"] is False
    assert user["level"] == 1
    assert user["storage_quota_bytes"] == 1 * storage_service.GIB
    assert user["is_storage_unlimited"] is False

    # Create content across modules and verify storage breakdown
    note_text = "喵喵知识库正文内容" * 10
    n_resp = await client.post(
        "/api/v1/notes",
        json={"title": "第一篇笔记", "content": note_text},
        headers=headers_u,
    )
    assert n_resp.status_code == 201

    t_resp = await client.post(
        "/api/v1/todos",
        json={"title": "买猫粮", "description": "准备两袋冻干"},
        headers=headers_u,
    )
    assert t_resp.status_code == 201

    m_resp = await client.post(
        "/api/v1/memories",
        json={"tier": "long", "content": "喜欢喝冰美式"},
        headers=headers_u,
    )
    assert m_resp.status_code == 201

    storage_info = (await client.get("/api/v1/auth/storage", headers=headers_u)).json()
    assert storage_info["level"] == 1
    assert storage_info["level_name_zh"] == "揣手小猫"
    assert storage_info["level_name_en"] == "Loaf Kitten"
    assert storage_info["quota_gb"] == 1
    assert storage_info["is_unlimited"] is False
    assert storage_info["used_bytes"] > 0
    assert storage_info["breakdown"]["notes_bytes"] >= len(note_text.encode("utf-8"))
    assert storage_info["breakdown"]["todos_bytes"] > 0
    assert storage_info["breakdown"]["memories_bytes"] > 0
    # Hidden Lv.6 MUST NOT appear in the public 5-tier roadmap!
    assert [tier["level"] for tier in storage_info["tiers"]] == [1, 2, 3, 4, 5]
    assert [tier["quota_gb"] for tier in storage_info["tiers"]] == [1, 5, 10, 50, 100]

    # Non-superadmin cannot list or change user levels
    assert (await client.get("/api/v1/admin/users", headers=headers_u)).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/admin/users/{user['id']}/level",
            json={"level": 6},
            headers=headers_u,
        )
    ).status_code == 403

    # Superadmin lists users with server-side pagination & per-module breakdown
    page1 = (await client.get("/api/v1/admin/users?limit=1&offset=0", headers=headers_admin)).json()
    assert page1["total"] == 2
    assert page1["has_more"] is True
    assert len(page1["items"]) == 1
    assert page1["summary"]["total_users"] == 2
    assert page1["summary"]["unlimited_users"] == 1

    page2 = (await client.get("/api/v1/admin/users?limit=1&offset=1", headers=headers_admin)).json()
    assert page2["total"] == 2
    assert page2["has_more"] is False
    assert len(page2["items"]) == 1

    all_users_page = (
        await client.get("/api/v1/admin/users?limit=10&offset=0", headers=headers_admin)
    ).json()
    listed_u = next(x for x in all_users_page["items"] if x["id"] == user["id"])
    assert listed_u["storage_used_bytes"] == storage_info["used_bytes"]
    assert listed_u["breakdown"]["notes_bytes"] == storage_info["breakdown"]["notes_bytes"]

    # Invalid level 7 rejected
    assert (
        await client.patch(
            f"/api/v1/admin/users/{user['id']}/level",
            json={"level": 7},
            headers=headers_admin,
        )
    ).status_code == 422

    # Quota enforcement on Lv.1
    tight_spec = storage_service.UserLevelSpec(
        level=1,
        code="loaf_kitten",
        name_zh="揣手小猫",
        name_en="Loaf Kitten",
        quota_gb=1,
        quota_bytes=500,
    )
    monkeypatch.setitem(storage_service.USER_LEVEL_SPECS, 1, tight_spec)

    too_big = await client.post(
        "/api/v1/notes",
        json={"title": "超大笔记", "content": "X" * 1000},
        headers=headers_u,
    )
    assert too_big.status_code == 413

    # Shrinking still succeeds
    shrink = await client.patch(
        f"/api/v1/notes/{n_resp.json()['id']}",
        json={"content": "短"},
        headers=headers_u,
    )
    assert shrink.status_code == 200

    # Superadmin grants hidden Lv.6 (unlimited) -> writes succeed without limit!
    upgraded_lv6 = (
        await client.patch(
            f"/api/v1/admin/users/{user['id']}/level",
            json={"level": 6},
            headers=headers_admin,
        )
    ).json()
    assert upgraded_lv6["level"] == 6
    assert upgraded_lv6["storage_quota_bytes"] is None
    assert upgraded_lv6["is_storage_unlimited"] is True

    u_storage_lv6 = (await client.get("/api/v1/auth/storage", headers=headers_u)).json()
    assert u_storage_lv6["is_unlimited"] is True
    assert u_storage_lv6["is_hidden_tier"] is True
    assert u_storage_lv6["level_name_zh"] == "喵星造物主"

    unblocked = await client.post(
        "/api/v1/notes",
        json={"title": "无限空间测试", "content": "X" * 5000},
        headers=headers_u,
    )
    assert unblocked.status_code == 201
