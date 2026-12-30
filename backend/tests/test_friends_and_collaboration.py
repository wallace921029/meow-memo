from __future__ import annotations

import json
from datetime import date

import pytest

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


async def _setup_two_friends(client):
    headers_a, user_a_resp = await register_and_headers(client, "alice", "alice@example.com")
    invite_code = (await client.get("/api/v1/admin/invite-code", headers=headers_a)).json()[
        "invite_code"
    ]
    headers_b, user_b_resp = await register_and_headers(
        client, "bob", "bob@example.com", invite_code=invite_code
    )
    user_a = user_a_resp["user"]
    user_b = user_b_resp["user"]

    # Send request from A to B and accept
    req = (
        await client.post(
            "/api/v1/friends/requests",
            json={"target_user_id": user_b["id"], "message": "一起写旅行攻略"},
            headers=headers_a,
        )
    ).json()
    acc = await client.post(f"/api/v1/friends/requests/{req['id']}/accept", headers=headers_b)
    assert acc.status_code == 200
    return (headers_a, user_a), (headers_b, user_b), invite_code


@pytest.mark.asyncio
async def test_friends_search_requests_remarks_and_unfriend_cascade(client):
    headers_a, user_a_resp = await register_and_headers(client, "fa", "fa@example.com")
    invite_code = (await client.get("/api/v1/admin/invite-code", headers=headers_a)).json()[
        "invite_code"
    ]
    headers_b, user_b_resp = await register_and_headers(
        client, "fb", "fb@example.com", invite_code=invite_code
    )
    user_a = user_a_resp["user"]
    user_b = user_b_resp["user"]

    # Fuzzy query does not match
    fuzzy = (await client.get("/api/v1/friends/search?q=fb", headers=headers_a)).json()
    assert fuzzy["found"] is False

    # Exact public_id match works and does NOT leak email
    by_id = (
        await client.get(f"/api/v1/friends/search?q={user_b['public_id']}", headers=headers_a)
    ).json()
    assert by_id["found"] is True
    assert by_id["user"]["id"] == user_b["id"]
    assert "email" not in by_id["user"]
    assert by_id["relation"] == "none"

    # Exact email match works
    by_email = (
        await client.get("/api/v1/friends/search?q=FB@EXAMPLE.COM", headers=headers_a)
    ).json()
    assert by_email["found"] is True
    assert by_email["user"]["id"] == user_b["id"]

    # Cannot share with non-friend
    note = (
        await client.post(
            "/api/v1/notes",
            json={"title": "私密笔记", "content": "内容"},
            headers=headers_a,
        )
    ).json()
    non_friend_share = await client.post(
        f"/api/v1/collaborations/note/{note['id']}",
        json={"user_id": user_b["id"], "role": "editor"},
        headers=headers_a,
    )
    assert non_friend_share.status_code == 400

    # Send friend request, check pending summary count, reject, then resend & accept
    req1 = (
        await client.post(
            "/api/v1/friends/requests",
            json={"target_user_id": user_b["id"], "message": "Hi Bob"},
            headers=headers_a,
        )
    ).json()
    assert req1["status"] == "pending"

    summary_b = (await client.get("/api/v1/friends/summary", headers=headers_b)).json()
    assert summary_b["pending_incoming_count"] == 1
    assert summary_b["friend_count"] == 0

    rej = await client.post(f"/api/v1/friends/requests/{req1['id']}/reject", headers=headers_b)
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"

    req2 = (
        await client.post(
            "/api/v1/friends/requests",
            json={"target_user_id": user_b["id"]},
            headers=headers_a,
        )
    ).json()
    acc = await client.post(f"/api/v1/friends/requests/{req2['id']}/accept", headers=headers_b)
    assert acc.status_code == 200

    # Set custom remark on B for A, and on A for B
    rem = (
        await client.patch(
            f"/api/v1/friends/{user_a['id']}/remark",
            json={"remark": "阿狸搭子"},
            headers=headers_b,
        )
    ).json()
    assert rem["remark"] == "阿狸搭子"
    assert rem["friend"]["display_name"] == "阿狸搭子"

    # Share note with B, verify B sees remark as owner display_name
    collab_resp = await client.post(
        f"/api/v1/collaborations/note/{note['id']}",
        json={"user_id": user_b["id"], "role": "editor"},
        headers=headers_a,
    )
    assert collab_resp.status_code == 200

    b_note = (await client.get(f"/api/v1/notes/{note['id']}", headers=headers_b)).json()
    assert b_note["is_shared_with_me"] is True
    assert b_note["owner"]["display_name"] == "阿狸搭子"

    # Unfriend automatically revokes collaboration in both directions; owner keeps note
    unfriend = await client.delete(f"/api/v1/friends/{user_b['id']}", headers=headers_a)
    assert unfriend.status_code == 204

    b_after = await client.get(f"/api/v1/notes/{note['id']}", headers=headers_b)
    assert b_after.status_code == 404
    a_after = await client.get(f"/api/v1/notes/{note['id']}", headers=headers_a)
    assert a_after.status_code == 200


@pytest.mark.asyncio
async def test_notes_and_recursive_folders_permissions_and_optimistic_lock(client):
    (headers_a, user_a), (headers_b, user_b), _ = await _setup_two_friends(client)

    # Create single note & share as viewer first
    single_note = (
        await client.post(
            "/api/v1/notes",
            json={"title": "日本攻略", "content": "# Day 1\n东京"},
            headers=headers_a,
        )
    ).json()
    assert single_note["version"] == 1

    await client.post(
        f"/api/v1/collaborations/note/{single_note['id']}",
        json={"user_id": user_b["id"], "role": "viewer"},
        headers=headers_a,
    )

    # Viewer can read, cannot edit or delete or enable public link
    r_read = await client.get(f"/api/v1/notes/{single_note['id']}", headers=headers_b)
    assert r_read.status_code == 200
    assert r_read.json()["my_role"] == "viewer"

    r_edit = await client.patch(
        f"/api/v1/notes/{single_note['id']}",
        json={"content": "hacked"},
        headers=headers_b,
    )
    assert r_edit.status_code == 403

    r_del = await client.delete(f"/api/v1/notes/{single_note['id']}", headers=headers_b)
    assert r_del.status_code == 403

    r_pub = await client.put(
        f"/api/v1/notes/{single_note['id']}/share",
        json={"is_enabled": True},
        headers=headers_b,
    )
    assert r_pub.status_code == 404

    # Upgrade to editor
    await client.patch(
        f"/api/v1/collaborations/note/{single_note['id']}/{user_b['id']}",
        json={"role": "editor"},
        headers=headers_a,
    )

    # Editor edits with expected_version=1 -> succeeds and bumps version to 2
    r_ok = await client.patch(
        f"/api/v1/notes/{single_note['id']}",
        json={"content": "# Day 1\n东京 + 浅草寺", "expected_version": 1},
        headers=headers_b,
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["version"] == 2
    assert r_ok.json()["last_edited_by"]["id"] == user_b["id"]

    # Owner tries saving with stale expected_version=1 -> 409 conflict with latest_note
    r_conflict = await client.patch(
        f"/api/v1/notes/{single_note['id']}",
        json={"content": "stale overwrite", "expected_version": 1},
        headers=headers_a,
    )
    assert r_conflict.status_code == 409
    detail = r_conflict.json()["detail"]
    assert detail["code"] == "NOTE_VERSION_CONFLICT"
    assert detail["current_version"] == 2
    assert "浅草寺" in detail["latest_note"]["content"]

    # Editor still cannot delete standalone shared note
    r_del_standalone = await client.delete(f"/api/v1/notes/{single_note['id']}", headers=headers_b)
    assert r_del_standalone.status_code == 403

    # Recursive folder sharing
    root_folder = (
        await client.post("/api/v1/note-groups", json={"name": "旅行资料"}, headers=headers_a)
    ).json()
    sub_folder = (
        await client.post(
            "/api/v1/note-groups",
            json={"name": "京都", "parent_id": root_folder["id"]},
            headers=headers_a,
        )
    ).json()
    nested_note = (
        await client.post(
            "/api/v1/notes",
            json={"title": "京都美食", "content": "抹茶", "group_id": sub_folder["id"]},
            headers=headers_a,
        )
    ).json()

    await client.post(
        f"/api/v1/collaborations/note_group/{root_folder['id']}",
        json={"user_id": user_b["id"], "role": "editor"},
        headers=headers_a,
    )

    # B sees folder tree recursively + nested note
    b_groups = (await client.get("/api/v1/note-groups", headers=headers_b)).json()
    shared_roots = [g for g in b_groups if g["is_shared_with_me"]]
    assert len(shared_roots) == 1
    assert shared_roots[0]["id"] == root_folder["id"]
    assert shared_roots[0]["children"][0]["id"] == sub_folder["id"]

    # B creates new note inside sub_folder -> automatically owned by A and visible to A!
    b_created = (
        await client.post(
            "/api/v1/notes",
            json={"title": "大阪攻略", "content": "道顿堀", "group_id": sub_folder["id"]},
            headers=headers_b,
        )
    ).json()
    assert b_created["is_shared_with_me"] is True
    a_sees_b_note = await client.get(f"/api/v1/notes/{b_created['id']}", headers=headers_a)
    assert a_sees_b_note.status_code == 200
    assert a_sees_b_note.json()["my_role"] == "owner"

    # B cannot delete shared root folder, CAN delete nested note (enters A's trash!)
    r_del_root = await client.delete(
        f"/api/v1/note-groups/{root_folder['id']}", headers=headers_b
    )
    assert r_del_root.status_code == 403

    r_del_nested = await client.delete(f"/api/v1/notes/{nested_note['id']}", headers=headers_b)
    assert r_del_nested.status_code == 204

    a_trash = (await client.get("/api/v1/trash", headers=headers_a)).json()
    b_trash = (await client.get("/api/v1/trash", headers=headers_b)).json()
    assert any(item["resource_type"] == "note" and item["id"] == nested_note["id"] for item in a_trash)
    assert not any(item["resource_type"] == "note" and item["id"] == nested_note["id"] for item in b_trash)


@pytest.mark.asyncio
async def test_todos_tasks_search_and_mcp_collaboration(client):
    (headers_a, user_a), (headers_b, user_b), _ = await _setup_two_friends(client)
    today_str = date.today().isoformat()

    # 1. Shared TodoList created directly with collaborator_ids
    shared_list = (
        await client.post(
            "/api/v1/todo-lists",
            json={"name": "周末露营采购", "color": "emerald", "collaborator_ids": [user_b["id"]]},
            headers=headers_a,
        )
    ).json()
    assert shared_list["collaborator_count"] == 1

    # B creates todo in shared list assigned to A with due_date=today
    todo = (
        await client.post(
            "/api/v1/todos",
            json={
                "title": "买天幕和炭火",
                "list_id": shared_list["id"],
                "due_date": today_str,
                "assignee_user_id": user_a["id"],
                "subtasks": ["3x4 天幕", "机制炭"],
            },
            headers=headers_b,
        )
    ).json()
    assert todo["is_shared_with_me"] is True
    assert todo["assignee"]["id"] == user_a["id"]
    assert len(todo["subtasks"]) == 2

    # Shared todo appears in B's "today" smart view and counts!
    b_today = (
        await client.get(f"/api/v1/todos?view=today&today={today_str}", headers=headers_b)
    ).json()
    assert b_today["counts"]["today"] == 1
    assert any(t["id"] == todo["id"] for t in b_today["items"])

    # Collaborator cannot delete or rename the shared list itself
    assert (
        await client.patch(
            f"/api/v1/todo-lists/{shared_list['id']}", json={"name": "改名"}, headers=headers_b
        )
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/todo-lists/{shared_list['id']}", headers=headers_b)
    ).status_code == 403

    # 2. Shared TaskProject with swimlanes & assignee
    shared_proj = (
        await client.post(
            "/api/v1/task-projects",
            json={"name": "合作项目", "key": "COOP", "collaborator_ids": [user_b["id"]]},
            headers=headers_a,
        )
    ).json()
    cols = shared_proj["columns"]

    # B creates a task & moves it to "进行中" & adds a new lane
    task = (
        await client.post(
            "/api/v1/tasks",
            json={
                "project_id": shared_proj["id"],
                "title": "设计联调接口",
                "assignee_user_id": user_b["id"],
            },
            headers=headers_b,
        )
    ).json()
    assert task["issue_key"] == "COOP-1"
    assert task["assignee"]["id"] == user_b["id"]

    moved = await client.post(
        f"/api/v1/tasks/{task['id']}/move",
        json={"target_column_id": cols[1]["id"]},
        headers=headers_b,
    )
    assert moved.status_code == 200
    assert moved.json()["column_id"] == cols[1]["id"]

    new_lane = await client.post(
        f"/api/v1/task-projects/{shared_proj['id']}/columns",
        json={"name": "待验收", "category": "in_progress"},
        headers=headers_b,
    )
    assert new_lane.status_code == 201

    # B cannot delete the project
    assert (
        await client.delete(f"/api/v1/task-projects/{shared_proj['id']}", headers=headers_b)
    ).status_code == 403

    # 3. Memories are strictly private: A's memory NEVER leaks to B's search
    await client.post(
        "/api/v1/memories",
        json={"tier": "long", "content": "天幕露营私密记忆密码12345"},
        headers=headers_a,
    )

    search_b = (
        await client.post(
            "/api/v1/search",
            json={"query": "天幕", "scope": "all"},
            headers=headers_b,
        )
    ).json()
    hit_types = {h["resource_type"] for h in search_b["hits"]}
    assert "todo" in hit_types
    assert "memory" not in hit_types
    todo_hit = next(h for h in search_b["hits"] if h["resource_type"] == "todo")
    assert todo_hit["is_shared_with_me"] is True

    # 4. MCP respects shared read/write & viewer readonly permissions
    key_b = (
        await client.post(
            "/api/v1/mcp-keys",
            json={
                "name": "Bob Agent",
                "scopes": [
                    "notes:read",
                    "notes:write",
                    "todos:read",
                    "todos:write",
                    "tasks:read",
                    "tasks:write",
                ],
            },
            headers=headers_b,
        )
    ).json()["raw_key"]

    mcp_tasks = _tool_json(
        await _mcp_rpc(
            client,
            key_b,
            "tools/call",
            {"name": "query_tasks", "arguments": {"mode": "detail", "task_id": "COOP-1"}},
        )
    )
    assert mcp_tasks["id"] == task["id"]
    assert mcp_tasks["is_shared_with_me"] is True
    assert mcp_tasks["my_role"] == "editor"

    # Downgrade B on COOP project to viewer -> MCP write must fail with isError=True
    await client.patch(
        f"/api/v1/collaborations/task_project/{shared_proj['id']}/{user_b['id']}",
        json={"role": "viewer"},
        headers=headers_a,
    )
    mcp_write_err = await _mcp_rpc(
        client,
        key_b,
        "tools/call",
        {
            "name": "manage_task",
            "arguments": {"action": "update", "task_id": "COOP-1", "title": "不应成功"},
        },
    )
    assert mcp_write_err.status_code == 200
    assert mcp_write_err.json()["result"]["isError"] is True

    # Collaborator self-leave works
    leave = await client.delete(
        f"/api/v1/collaborations/task_project/{shared_proj['id']}/{user_b['id']}",
        headers=headers_b,
    )
    assert leave.status_code == 204
    assert (await client.get(f"/api/v1/tasks/{task['id']}", headers=headers_b)).status_code == 404
