from __future__ import annotations

import json
from datetime import timedelta

import pytest
from sqlalchemy import update

from app.core import database
from app.core.database import utcnow
from app.models.models import NoteShare
from tests.conftest import register_and_headers


async def _mcp_rpc(client, api_key: str, method: str, params: dict | None = None, req_id: int = 1):
    payload: dict = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        payload["params"] = params
    return await client.post(
        "/mcp",
        json=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json, text/event-stream",
        },
    )


def _tool_json(resp) -> dict:
    assert resp.status_code == 200, resp.text
    result = resp.json()["result"]
    assert not result.get("isError", False), result
    return json.loads(result["content"][0]["text"])


@pytest.mark.asyncio
async def test_public_note_share_anonymous_read_password_expiry_trash_and_privacy(client):
    headers_a, user_a = await register_and_headers(client, "sharea", "sharea@example.com")
    invite_code = (await client.get("/api/v1/admin/invite-code", headers=headers_a)).json()[
        "invite_code"
    ]
    headers_b, _ = await register_and_headers(
        client, "shareb", "shareb@example.com", invite_code=invite_code
    )

    # Set nickname & avatar so author display uses nickname (NEVER email!)
    prof_resp = await client.put(
        "/api/v1/auth/me",
        json={"nickname": "旅行喵", "avatar": "ginger"},
        headers=headers_a,
    )
    assert prof_resp.status_code == 200, prof_resp.text

    note = (
        await client.post(
            "/api/v1/notes",
            json={
                "title": "京都 5 日旅行攻略",
                "content": "---\ntags:\n  - travel\n  - kyoto\nstatus: private-draft\n---\n\n# Day 1 伏见稻荷\n早起出发避开人流。\n\n## 美食清单\n- 抹茶芭菲\n",
                "tags": ["travel"],
            },
            headers=headers_a,
        )
    ).json()
    assert note["is_shared"] is False

    # Initially no share configured
    none_share = await client.get(f"/api/v1/notes/{note['id']}/share", headers=headers_a)
    assert none_share.status_code == 200
    assert none_share.json() is None

    # Enable public share
    share = (
        await client.put(
            f"/api/v1/notes/{note['id']}/share",
            json={"is_enabled": True, "show_author": True},
            headers=headers_a,
        )
    ).json()
    assert share["is_enabled"] is True
    assert share["has_password"] is False
    assert share["share_path"] == f"/s/{share['share_token']}"
    assert share["view_count"] == 0

    # Note list & detail now report is_shared=True
    notes_list = (await client.get("/api/v1/notes", headers=headers_a)).json()
    assert notes_list[0]["is_shared"] is True
    note_detail = (await client.get(f"/api/v1/notes/{note['id']}", headers=headers_a)).json()
    assert note_detail["is_shared"] is True

    # 1. Anonymous visitor (NO Authorization header!) reads the note directly
    pub_resp = await client.get(f"/api/v1/public/shares/{share['share_token']}")
    assert pub_resp.status_code == 200, pub_resp.text
    pub = pub_resp.json()
    assert pub["requires_password"] is False
    assert pub["title"] == "京都 5 日旅行攻略"
    assert "# Day 1 伏见稻荷" in pub["content"]
    # Frontmatter stripped & private fields never leaked!
    assert "private-draft" not in pub["content"]
    assert "sharea@example.com" not in json.dumps(pub)
    assert user_a["user"]["id"] not in json.dumps(pub)
    assert pub["author_name"] == "旅行喵"
    assert pub["author_avatar"] == "ginger"
    assert pub["view_count"] == 1

    # 2. Live View: editing note immediately updates what anonymous reader sees
    await client.patch(
        f"/api/v1/notes/{note['id']}",
        json={"content": "# Day 1 伏见稻荷\n新增：岚山小火车预约提醒"},
        headers=headers_a,
    )
    pub2 = (await client.get(f"/api/v1/public/shares/{share['share_token']}")).json()
    assert "岚山小火车预约提醒" in pub2["content"]
    assert pub2["view_count"] == 2

    # 3. Password protection + verify + signed access token reuse + wrong password 403
    pw_share = (
        await client.put(
            f"/api/v1/notes/{note['id']}/share",
            json={"password": "meow2026"},
            headers=headers_a,
        )
    ).json()
    assert pw_share["has_password"] is True

    locked = (await client.get(f"/api/v1/public/shares/{share['share_token']}")).json()
    assert locked["requires_password"] is True
    assert locked["content"] is None

    wrong_pw = await client.post(
        f"/api/v1/public/shares/{share['share_token']}/verify",
        json={"password": "wrong"},
    )
    assert wrong_pw.status_code == 403

    unlocked_resp = await client.post(
        f"/api/v1/public/shares/{share['share_token']}/verify",
        json={"password": "meow2026"},
    )
    assert unlocked_resp.status_code == 200
    unlocked = unlocked_resp.json()
    assert unlocked["requires_password"] is False
    assert unlocked["access_token"]
    assert "岚山小火车预约提醒" in unlocked["content"]

    # Reuse X-Share-Token header without re-entering password
    reused = (
        await client.get(
            f"/api/v1/public/shares/{share['share_token']}",
            headers={"X-Share-Token": unlocked["access_token"]},
        )
    ).json()
    assert reused["requires_password"] is False
    assert "岚山小火车预约提醒" in reused["content"]

    # Changing password immediately invalidates old access_token!
    await client.put(
        f"/api/v1/notes/{note['id']}/share",
        json={"password": "newpass999"},
        headers=headers_a,
    )
    after_pw_change = (
        await client.get(
            f"/api/v1/public/shares/{share['share_token']}",
            headers={"X-Share-Token": unlocked["access_token"]},
        )
    ).json()
    assert after_pw_change["requires_password"] is True
    assert after_pw_change["content"] is None

    # Clear password & regenerate token -> old token returns 404, new token works anonymously
    regen = (
        await client.put(
            f"/api/v1/notes/{note['id']}/share",
            json={"password": "", "regenerate_token": True, "show_author": False},
            headers=headers_a,
        )
    ).json()
    assert regen["has_password"] is False
    assert regen["show_author"] is False
    assert regen["share_token"] != share["share_token"]

    assert (await client.get(f"/api/v1/public/shares/{share['share_token']}")).status_code == 404
    new_pub = (await client.get(f"/api/v1/public/shares/{regen['share_token']}")).json()
    assert new_pub["requires_password"] is False
    assert new_pub["author_name"] is None

    # 4. List my shares & multi-tenant isolation
    my_shares_a = (await client.get("/api/v1/note-shares", headers=headers_a)).json()
    assert len(my_shares_a) == 1
    assert my_shares_a[0]["note_id"] == note["id"]
    assert (await client.get("/api/v1/note-shares", headers=headers_b)).json() == []
    assert (
        await client.put(
            f"/api/v1/notes/{note['id']}/share", json={"is_enabled": False}, headers=headers_b
        )
    ).status_code == 404

    # 5. Soft-deleting note to Trash immediately blocks public access (404), restoring re-enables it
    assert (await client.delete(f"/api/v1/notes/{note['id']}", headers=headers_a)).status_code == 204
    assert (await client.get(f"/api/v1/public/shares/{regen['share_token']}")).status_code == 404

    assert (
        await client.post(f"/api/v1/trash/note/{note['id']}/restore", headers=headers_a)
    ).status_code == 204
    assert (await client.get(f"/api/v1/public/shares/{regen['share_token']}")).status_code == 200

    # 6. Expiry returns 410 Gone
    async with database.AsyncSessionLocal() as db:
        await db.execute(
            update(NoteShare)
            .where(NoteShare.note_id == note["id"])
            .values(expires_at=utcnow() - timedelta(minutes=5))
        )
        await db.commit()
    assert (await client.get(f"/api/v1/public/shares/{regen['share_token']}")).status_code == 410

    # Clear expiry with expires_in_days=0 -> accessible again; then delete share completely
    await client.put(
        f"/api/v1/notes/{note['id']}/share", json={"expires_in_days": 0}, headers=headers_a
    )
    assert (await client.get(f"/api/v1/public/shares/{regen['share_token']}")).status_code == 200

    assert (await client.delete(f"/api/v1/notes/{note['id']}/share", headers=headers_a)).status_code == 204
    assert (await client.get(f"/api/v1/public/shares/{regen['share_token']}")).status_code == 404


@pytest.mark.asyncio
async def test_mcp_note_share_and_unshare_without_adding_extra_tools(client):
    headers, _ = await register_and_headers(client, "mcpshare", "mcpshare@example.com")
    rw_key = (
        await client.post(
            "/api/v1/mcp-keys",
            json={"name": "Share Agent", "scopes": ["notes:read", "notes:write"]},
            headers=headers,
        )
    ).json()["raw_key"]

    # Create note via MCP
    note = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_note",
                "arguments": {
                    "action": "create",
                    "title": "Tokyo Ramen Guide",
                    "content": "# Top 5 Ramen Shops\n1. Ichiran",
                },
            },
        )
    )

    # Enable share via manage_note(action="share")
    shared = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_note",
                "arguments": {
                    "action": "share",
                    "note_id": note["id"],
                    "expires_in_days": 7,
                    "show_author": True,
                },
            },
        )
    )
    assert shared["is_enabled"] is True
    assert shared["share_path"].startswith("/s/")
    assert shared["expires_at"] is not None

    # get_note includes share metadata
    fetched = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {"name": "get_note", "arguments": {"note_id": note["id"]}},
        )
    )
    assert fetched["is_shared"] is True
    assert fetched["share"]["share_token"] == shared["share_token"]

    # Anonymous read works without auth
    pub = await client.get(f"/api/v1/public/shares/{shared['share_token']}")
    assert pub.status_code == 200
    assert pub.json()["title"] == "Tokyo Ramen Guide"

    # Disable via manage_note(action="unshare") -> anonymous read returns 404
    unshared = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {"name": "manage_note", "arguments": {"action": "unshare", "note_id": note["id"]}},
        )
    )
    assert unshared["is_enabled"] is False
    assert (await client.get(f"/api/v1/public/shares/{shared['share_token']}")).status_code == 404
