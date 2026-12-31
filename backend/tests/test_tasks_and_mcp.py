from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from tests.conftest import new_invite_code, register_and_headers

# Cross-module read tools, visible to any key that can read notes, todos or tasks.
SHARED_READ_TOOLS = {"list_files", "list_trash", "list_people"}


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
async def test_tasks_projects_swimlanes_move_subtasks_search_trash_and_isolation(client):
    headers_a, _ = await register_and_headers(client, "taska", "taska@example.com")
    invite_code = await new_invite_code(client, headers_a)
    headers_b, _ = await register_and_headers(
        client, "taskb", "taskb@example.com", invite_code=invite_code
    )

    today = date.today()
    yesterday = (today - timedelta(days=1)).isoformat()
    next_week = (today + timedelta(days=7)).isoformat()

    # 1. Create Jira-style project (auto-creates 4 default swimlanes)
    proj_resp = await client.post(
        "/api/v1/task-projects",
        json={"name": "Meow Core", "template": "software", "key": "MEOW", "color": "violet"},
        headers=headers_a,
    )
    assert proj_resp.status_code == 201, proj_resp.text
    proj = proj_resp.json()
    assert proj["key"] == "MEOW"
    assert len(proj["columns"]) == 4
    col_todo, col_prog, col_review, col_done = proj["columns"]

    # Add a custom 5th lane ("QA") with WIP limit and reorder
    qa_col = (
        await client.post(
            f"/api/v1/task-projects/{proj['id']}/columns",
            json={"name": "QA 测试", "category": "in_progress", "color": "amber", "wip_limit": 2},
            headers=headers_a,
        )
    ).json()
    assert qa_col["wip_limit"] == 2

    reordered = (
        await client.post(
            f"/api/v1/task-projects/{proj['id']}/columns/reorder",
            json={"column_ids": [col_todo["id"], col_prog["id"], col_review["id"], qa_col["id"], col_done["id"]]},
            headers=headers_a,
        )
    ).json()
    assert [c["id"] for c in reordered] == [
        col_todo["id"],
        col_prog["id"],
        col_review["id"],
        qa_col["id"],
        col_done["id"],
    ]

    # 2. Create tasks across swimlanes + subtasks + linked note
    note = (
        await client.post(
            "/api/v1/notes",
            json={"title": "Kanban Spec", "content": "# Kanban Architecture"},
            headers=headers_a,
        )
    ).json()

    t1 = (
        await client.post(
            "/api/v1/tasks",
            json={
                "project_id": proj["id"],
                "column_id": col_todo["id"],
                "issue_type": "story",
                "title": "Build Kanban drag-and-drop",
                "description": "Support moving cards across swimlanes",
                "priority": "urgent",
                "due_date": yesterday,
                "tags": ["frontend", "kanban"],
                "linked_note_id": note["id"],
                "subtasks": ["Design lane header", "Implement drag events"],
            },
            headers=headers_a,
        )
    ).json()
    assert t1["issue_key"] == "MEOW-1"
    assert t1["is_overdue"] is True
    assert t1["is_completed"] is False
    assert len(t1["subtasks"]) == 2

    t2 = (
        await client.post(
            "/api/v1/tasks",
            json={
                "project_id": proj["id"],
                "column_id": qa_col["id"],
                "issue_type": "bug",
                "title": "Fix safari drop shadow glitch",
                "priority": "high",
                "due_date": next_week,
            },
            headers=headers_a,
        )
    ).json()
    assert t2["issue_key"] == "MEOW-2"

    # 3. Move task t1 into Done swimlane -> auto sets completed_at and clears overdue
    moved_done = (
        await client.post(
            f"/api/v1/tasks/{t1['id']}/move",
            json={"target_column_id": col_done["id"], "target_index": 0},
            headers=headers_a,
        )
    ).json()
    assert moved_done["column_id"] == col_done["id"]
    assert moved_done["is_completed"] is True
    assert moved_done["is_overdue"] is False
    assert moved_done["completed_at"] is not None

    # Move back to In Progress -> clears completed_at
    moved_back = (
        await client.post(
            f"/api/v1/tasks/{t1['id']}/move",
            json={"target_column_id": col_prog["id"], "target_index": 0},
            headers=headers_a,
        )
    ).json()
    assert moved_back["is_completed"] is False
    assert moved_back["completed_at"] is None

    # 4. Subtask status progression (todo -> in_progress -> done)
    sub0 = t1["subtasks"][0]
    sub_doing = (
        await client.patch(
            f"/api/v1/tasks/{t1['id']}/subtasks/{sub0['id']}",
            json={"status": "in_progress"},
            headers=headers_a,
        )
    ).json()
    assert sub_doing["status"] == "in_progress"
    assert sub_doing["is_completed"] is False

    sub_done = (
        await client.patch(
            f"/api/v1/tasks/{t1['id']}/subtasks/{sub0['id']}",
            json={"status": "done"},
            headers=headers_a,
        )
    ).json()
    assert sub_done["status"] == "done"
    assert sub_done["is_completed"] is True

    # 5. Deleting QA lane migrates t2 to target_column_id (col_review)
    del_col_resp = await client.delete(
        f"/api/v1/task-projects/{proj['id']}/columns/{qa_col['id']}",
        params={"target_column_id": col_review["id"]},
        headers=headers_a,
    )
    assert del_col_resp.status_code == 204
    t2_after = (await client.get(f"/api/v1/tasks/{t2['id']}", headers=headers_a)).json()
    assert t2_after["column_id"] == col_review["id"]

    # 6. Board view + Global Search (by issue_key AND by subtask title)
    board = (
        await client.get(f"/api/v1/task-projects/{proj['id']}/board", headers=headers_a)
    ).json()
    assert board["total_tasks"] == 2
    assert len(board["lanes"]) == 4

    search_by_key = (
        await client.post(
            "/api/v1/search",
            json={"query": "MEOW-1", "scope": "tasks"},
            headers=headers_a,
        )
    ).json()
    assert len(search_by_key["hits"]) == 1
    assert search_by_key["hits"][0]["resource_type"] == "task"
    assert search_by_key["hits"][0]["issue_key"] == "MEOW-1"

    search_by_sub = (
        await client.post(
            "/api/v1/search",
            json={"query": "drag events", "scope": "tasks"},
            headers=headers_a,
        )
    ).json()
    assert [h["id"] for h in search_by_sub["hits"]] == [t1["id"]]

    # 7. Multi-tenant isolation
    assert (await client.get(f"/api/v1/tasks/{t1['id']}", headers=headers_b)).status_code == 404
    assert (await client.get("/api/v1/task-projects", headers=headers_b)).json() == []

    # 8. Soft-delete task & project -> Trash -> Restore
    assert (await client.delete(f"/api/v1/tasks/{t1['id']}", headers=headers_a)).status_code == 204
    trash = (await client.get("/api/v1/trash", headers=headers_a)).json()
    assert any(item["resource_type"] == "task" and item["id"] == t1["id"] for item in trash)

    assert (
        await client.post(f"/api/v1/trash/task/{t1['id']}/restore", headers=headers_a)
    ).status_code == 204
    assert (await client.get(f"/api/v1/tasks/{t1['id']}", headers=headers_a)).status_code == 200


@pytest.mark.asyncio
async def test_mcp_task_tools_scopes_board_move_and_batch_subtasks(client):
    headers, _ = await register_and_headers(client, "mcptask", "mcptask@example.com")

    ro_key = (
        await client.post(
            "/api/v1/mcp-keys",
            json={"name": "Task Reader", "scopes": ["tasks:read"]},
            headers=headers,
        )
    ).json()["raw_key"]
    rw_key = (
        await client.post(
            "/api/v1/mcp-keys",
            json={"name": "Jira Agent", "scopes": ["tasks:read", "tasks:write"]},
            headers=headers,
        )
    ).json()["raw_key"]

    # Verify dynamic scope filtering on tools/list & annotations
    ro_tools_resp = await _mcp_rpc(client, ro_key, "tools/list", {})
    ro_tools = {t["name"]: t for t in ro_tools_resp.json()["result"]["tools"]}
    assert set(ro_tools) == {"query_tasks", "unified_search", *SHARED_READ_TOOLS}
    assert ro_tools["query_tasks"]["annotations"]["readOnlyHint"] is True

    rw_tools_resp = await _mcp_rpc(client, rw_key, "tools/list", {})
    rw_tools = {t["name"]: t for t in rw_tools_resp.json()["result"]["tools"]}
    assert set(rw_tools) == {
        "query_tasks",
        "manage_task",
        "manage_task_project",
        "manage_subtask",
        "manage_file",
        "unified_search",
        *SHARED_READ_TOOLS,
    }
    assert rw_tools["manage_subtask"]["annotations"]["destructiveHint"] is True

    # Read-only key denied on manage_task_project
    denied = await _mcp_rpc(
        client,
        ro_key,
        "tools/call",
        {"name": "manage_task_project", "arguments": {"action": "create", "name": "Blocked"}},
    )
    assert denied.json()["result"]["isError"] is True
    assert "tasks:write" in denied.json()["result"]["content"][0]["text"]

    # Create project + task + batch subtasks + move across swimlanes via MCP
    proj = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_task_project",
                "arguments": {"action": "create", "name": "Release Ops", "key": "OPS"},
            },
        )
    )
    todo_col = proj["columns"][0]["id"]
    done_col = proj["columns"][-1]["id"]

    task = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_task",
                "arguments": {
                    "action": "create",
                    "project_id": proj["id"],
                    "column_id": todo_col,
                    "issue_type": "epic",
                    "title": "Zero-downtime deploy pipeline",
                    "priority": "urgent",
                    "tags": ["ci", "release"],
                },
            },
        )
    )
    assert task["issue_key"] == "OPS-1"
    assert task["source_type"] == "mcp"
    assert task["source_label"] == "Jira Agent"

    batch = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_subtask",
                "arguments": {
                    "parent_type": "task", "parent_id": task["id"],
                    "action": "create",
                    "titles": ["Build docker image", "Run smoke test"],
                },
            },
        )
    )
    assert batch["count"] == 2

    moved = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_task",
                "arguments": {
                    "action": "move",
                    "task_id": task["id"],
                    "column_id": done_col,
                },
            },
        )
    )
    assert moved["is_completed"] is True
    assert moved["column_category"] == "done"

    # Read meow://tasks/board resource with read-only key
    res = await _mcp_rpc(client, ro_key, "resources/read", {"uri": "meow://tasks/board"})
    assert res.status_code == 200
    board_data = json.loads(res.json()["result"]["contents"][0]["text"])
    assert len(board_data["projects"]) == 1
    assert board_data["active_board"]["total_tasks"] == 1

    # Unified search with tasks:read only key
    uni = _tool_json(
        await _mcp_rpc(
            client,
            ro_key,
            "tools/call",
            {"name": "unified_search", "arguments": {"query": "OPS-1", "scope": "all"}},
        )
    )
    assert len(uni["hits"]) == 1
    assert uni["hits"][0]["resource_type"] == "task"
    assert uni["hits"][0]["issue_key"] == "OPS-1"

    # Human-friendly keys & lane names directly in MCP tools + custom initial columns + wip_limit=0 clear
    custom_proj = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_task_project",
                "arguments": {
                    "action": "create",
                    "name": "Mobile App",
                    "key": "APP",
                    "columns": [
                        {"name": "需求池", "category": "todo", "color": "slate"},
                        {"name": "开发中", "category": "in_progress", "color": "sky", "wip_limit": 3},
                        {"name": "已发版", "category": "done", "color": "emerald"},
                    ],
                },
            },
        )
    )
    assert [c["name"] for c in custom_proj["columns"]] == ["需求池", "开发中", "已发版"]
    assert custom_proj["columns"][1]["wip_limit"] == 3

    # Clear WIP limit with wip_limit=0 using project key "APP" + lane name "开发中"
    cleared_col = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_task_project",
                "arguments": {
                    "project_id": "APP",
                    "action": "update_column",
                    "column_id": "开发中",
                    "wip_limit": 0,
                },
            },
        )
    )
    assert cleared_col["wip_limit"] is None

    # Create task by project key "APP" and lane name "开发中"
    app_task = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_task",
                "arguments": {
                    "action": "create",
                    "project_id": "APP",
                    "column_id": "开发中",
                    "title": "Add biometric unlock",
                },
            },
        )
    )
    assert app_task["issue_key"] == "APP-1"
    assert app_task["column_name"] == "开发中"

    # Fetch, add subtask, move by issue key "app-1" & lane name "已发版", and inspect board by "APP"
    fetched_by_key = _tool_json(
        await _mcp_rpc(
            client,
            ro_key,
            "tools/call",
            {"name": "query_tasks", "arguments": {"mode": "detail", "task_id": "app-1"}},
        )
    )
    assert fetched_by_key["id"] == app_task["id"]

    sub_by_key = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_subtask",
                "arguments": {"parent_type": "task", "parent_id": "APP-1", "action": "create", "titles": ["FaceID prompt"]},
            },
        )
    )
    assert sub_by_key["created"][0]["title"] == "FaceID prompt"

    moved_by_key = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_task",
                "arguments": {"action": "move", "task_id": "APP-1", "column_id": "已发版"},
            },
        )
    )
    assert moved_by_key["is_completed"] is True
    assert moved_by_key["column_name"] == "已发版"

    board_by_key = _tool_json(
        await _mcp_rpc(
            client,
            ro_key,
            "tools/call",
            {"name": "query_tasks", "arguments": {"mode": "board", "project_id": "APP"}},
        )
    )
    assert board_by_key["total_tasks"] == 1
    assert board_by_key["lanes"][2]["tasks"][0]["issue_key"] == "APP-1"

    projects_list = _tool_json(
        await _mcp_rpc(
            client,
            ro_key,
            "tools/call",
            {"name": "query_tasks", "arguments": {"mode": "projects"}},
        )
    )
    assert {p["key"] for p in projects_list["projects"]} == {"OPS", "APP"}


@pytest.mark.asyncio
async def test_a_restored_plan_has_its_tasks(client):
    headers, _ = await register_and_headers(client, "planback", "planback@example.com")
    plan = (await client.post("/api/v1/task-projects", json={"name": "旅行"}, headers=headers)).json()

    async def add(title: str) -> str:
        data = {"project_id": plan["id"], "title": title}
        resp = await client.post("/api/v1/tasks", json=data, headers=headers)
        assert resp.status_code in (200, 201), resp.text
        return resp.json()["id"]

    kept, gone = await add("订票"), await add("先删")
    await client.delete(f"/api/v1/tasks/{gone}", headers=headers)
    await client.delete(f"/api/v1/task-projects/{plan['id']}", headers=headers)
    assert (await client.get(f"/api/v1/tasks/{kept}", headers=headers)).status_code == 404
    resp = await client.post(f"/api/v1/trash/task_project/{plan['id']}/restore", headers=headers)
    assert resp.status_code == 204, resp.text
    assert (await client.get(f"/api/v1/tasks/{kept}", headers=headers)).status_code == 200
    assert (await client.get(f"/api/v1/tasks/{gone}", headers=headers)).status_code == 404
