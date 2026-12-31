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
async def test_todos_lists_subtasks_views_trash_search_and_isolation(client):
    headers_a, _ = await register_and_headers(client, "todoa", "todoa@example.com")
    invite_code = await new_invite_code(client, headers_a)
    headers_b, _ = await register_and_headers(
        client, "todob", "todob@example.com", invite_code=invite_code
    )

    today = date.today()
    yesterday = (today - timedelta(days=1)).isoformat()
    today_str = today.isoformat()
    next_week = (today + timedelta(days=7)).isoformat()

    # 1. Create a custom todo list + a note to link
    lst = (
        await client.post(
            "/api/v1/todo-lists",
            json={"name": "Sprint Q4", "color": "violet"},
            headers=headers_a,
        )
    ).json()
    note = (
        await client.post(
            "/api/v1/notes",
            json={"title": "Release Checklist", "content": "# Checklist"},
            headers=headers_a,
        )
    ).json()

    # 2. Create todos across views (overdue, today, upcoming, inbox)
    overdue_todo = (
        await client.post(
            "/api/v1/todos",
            json={
                "title": "Fix migration script",
                "description": "Ensure SQLite and Postgres parity",
                "priority": "high",
                "due_date": yesterday,
                "list_id": lst["id"],
                "tags": ["backend", "urgent"],
                "linked_note_id": note["id"],
                "subtasks": ["Check alembic head", "Run pytest"],
            },
            headers=headers_a,
        )
    ).json()
    assert overdue_todo["is_overdue"] is True
    assert len(overdue_todo["subtasks"]) == 2
    assert overdue_todo["linked_note_id"] == note["id"]

    upcoming_todo = (
        await client.post(
            "/api/v1/todos",
            json={
                "title": "Plan roadmap",
                "priority": "low",
                "due_date": next_week,
                "list_id": lst["id"],
            },
            headers=headers_a,
        )
    ).json()
    inbox_todo = (
        await client.post(
            "/api/v1/todos",
            json={"title": "Buy cat treats", "priority": "medium"},
            headers=headers_a,
        )
    ).json()

    # 3. Verify smart views & live counts
    all_page = (
        await client.get("/api/v1/todos", params={"view": "all", "today": today_str}, headers=headers_a)
    ).json()
    assert all_page["total"] == 3
    assert all_page["counts"] == {
        "inbox": 1,
        "today": 1,
        "upcoming": 1,
        "all": 3,
        "completed": 0,
    }

    today_page = (
        await client.get(
            "/api/v1/todos", params={"view": "today", "today": today_str}, headers=headers_a
        )
    ).json()
    assert [t["id"] for t in today_page["items"]] == [overdue_todo["id"]]

    upcoming_page = (
        await client.get(
            "/api/v1/todos", params={"view": "upcoming", "today": today_str}, headers=headers_a
        )
    ).json()
    assert [t["id"] for t in upcoming_page["items"]] == [upcoming_todo["id"]]

    inbox_page = (
        await client.get("/api/v1/todos", params={"view": "inbox"}, headers=headers_a)
    ).json()
    assert [t["id"] for t in inbox_page["items"]] == [inbox_todo["id"]]

    # 4. Subtasks CRUD
    first_sub = overdue_todo["subtasks"][0]
    toggled_sub = (
        await client.patch(
            f"/api/v1/todos/{overdue_todo['id']}/subtasks/{first_sub['id']}",
            json={"is_completed": True},
            headers=headers_a,
        )
    ).json()
    assert toggled_sub["is_completed"] is True

    added_sub = (
        await client.post(
            f"/api/v1/todos/{overdue_todo['id']}/subtasks",
            json={"title": "Verify docker build"},
            headers=headers_a,
        )
    ).json()
    assert added_sub["title"] == "Verify docker build"

    # Global search finds todo by subtask title too
    search_res = (
        await client.post(
            "/api/v1/search",
            json={"query": "docker build", "scope": "todos"},
            headers=headers_a,
        )
    ).json()
    assert len(search_res["hits"]) == 1
    assert search_res["hits"][0]["resource_type"] == "todo"
    assert search_res["hits"][0]["id"] == overdue_todo["id"]

    # Delete added subtask
    del_sub = await client.delete(
        f"/api/v1/todos/{overdue_todo['id']}/subtasks/{added_sub['id']}", headers=headers_a
    )
    assert del_sub.status_code == 204

    # 5. Complete a todo -> moves to completed view
    done = (
        await client.patch(
            f"/api/v1/todos/{inbox_todo['id']}",
            json={"is_completed": True},
            headers=headers_a,
        )
    ).json()
    assert done["is_completed"] is True
    assert done["completed_at"] is not None

    completed_page = (
        await client.get("/api/v1/todos", params={"view": "completed"}, headers=headers_a)
    ).json()
    assert [t["id"] for t in completed_page["items"]] == [inbox_todo["id"]]

    # 6. Multi-tenant isolation
    assert (await client.get(f"/api/v1/todos/{overdue_todo['id']}", headers=headers_b)).status_code == 404
    assert (await client.get("/api/v1/todos", headers=headers_b)).json()["total"] == 0

    # 7. A list takes its todos to the Trash, and brings them back
    todo_url, list_url = f"/api/v1/todos/{overdue_todo['id']}", f"/api/v1/todo-lists/{lst['id']}"
    assert (await client.delete(list_url, headers=headers_a)).status_code == 204
    assert (await client.get(todo_url, headers=headers_a)).status_code == 404
    restored = await client.post(f"/api/v1/trash/todo_list/{lst['id']}/restore", headers=headers_a)
    assert restored.status_code == 204
    assert (await client.get(todo_url, headers=headers_a)).json()["list_id"] == lst["id"]

    # A todo that was deleted before the list stays in the Trash
    await client.delete(todo_url, headers=headers_a)
    await client.delete(list_url, headers=headers_a)
    await client.post(f"/api/v1/trash/todo_list/{lst['id']}/restore", headers=headers_a)
    assert (await client.get(todo_url, headers=headers_a)).status_code == 404

    # Alone, a todo comes back without the list. The list can also leave its todos alone
    await client.delete(list_url, headers=headers_a)
    trash = (await client.get("/api/v1/trash", headers=headers_a)).json()
    trash_types = {(item["resource_type"], item["id"]) for item in trash}
    assert ("todo", overdue_todo["id"]) in trash_types
    assert ("todo_list", lst["id"]) in trash_types

    assert (
        await client.post(f"/api/v1/trash/todo/{overdue_todo['id']}/restore", headers=headers_a)
    ).status_code == 204
    assert (await client.get(todo_url, headers=headers_a)).json()["list_id"] is None
    await client.post(f"/api/v1/trash/todo_list/{lst['id']}/restore", headers=headers_a)
    await client.patch(todo_url, json={"list_id": lst["id"]}, headers=headers_a)
    await client.delete(list_url, params={"delete_todos": False}, headers=headers_a)
    assert (await client.get(todo_url, headers=headers_a)).json()["list_id"] is None


@pytest.mark.asyncio
async def test_mcp_todo_tools_scopes_and_today_resource(client):
    headers, _ = await register_and_headers(client, "mcptodo", "mcptodo@example.com")

    # Read-only todo key
    ro_key = (
        await client.post(
            "/api/v1/mcp-keys",
            json={"name": "Todo Reader", "scopes": ["todos:read"]},
            headers=headers,
        )
    ).json()["raw_key"]

    # Full todo key
    rw_key = (
        await client.post(
            "/api/v1/mcp-keys",
            json={"name": "Todo Agent", "scopes": ["todos:read", "todos:write"]},
            headers=headers,
        )
    ).json()["raw_key"]

    # Verify dynamic scope filtering on tools/list: read-only key only sees read tools
    ro_tools_resp = await _mcp_rpc(client, ro_key, "tools/list", {})
    ro_tools = {t["name"]: t for t in ro_tools_resp.json()["result"]["tools"]}
    assert set(ro_tools) == {"list_todos", "unified_search", *SHARED_READ_TOOLS}
    assert ro_tools["list_todos"]["annotations"]["readOnlyHint"] is True

    rw_tools_resp = await _mcp_rpc(client, rw_key, "tools/list", {})
    rw_tools = {t["name"]: t for t in rw_tools_resp.json()["result"]["tools"]}
    assert set(rw_tools) == {
        "list_todos",
        "manage_todo",
        "manage_todo_list",
        "manage_subtask",
        "manage_file",
        "unified_search",
        *SHARED_READ_TOOLS,
    }
    assert rw_tools["manage_todo"]["annotations"]["destructiveHint"] is True

    # Read-only key cannot call manage_todo
    denied = await _mcp_rpc(
        client,
        ro_key,
        "tools/call",
        {"name": "manage_todo", "arguments": {"action": "create", "title": "Blocked"}},
    )
    assert denied.json()["result"]["isError"] is True
    assert "todos:write" in denied.json()["result"]["content"][0]["text"]

    # Create list + todo with today due date + subtasks via consolidated MCP tools
    lst = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_todo_list",
                "arguments": {"action": "create", "name": "AI Tasks", "color": "sky"},
            },
        )
    )
    today_str = date.today().isoformat()
    todo = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_todo",
                "arguments": {
                    "action": "create",
                    "title": "Review PR #42",
                    "priority": "high",
                    "due_date": today_str,
                    "list_id": lst["id"],
                    "subtasks": ["Check tests"],
                },
            },
        )
    )
    assert todo["source_type"] == "mcp"
    assert todo["source_label"] == "Todo Agent"
    assert len(todo["subtasks"]) == 1

    # list_todos(include_lists=True) returns custom lists too
    with_lists = _tool_json(
        await _mcp_rpc(
            client,
            ro_key,
            "tools/call",
            {"name": "list_todos", "arguments": {"include_lists": True}},
        )
    )
    assert len(with_lists["lists"]) == 1
    assert with_lists["lists"][0]["id"] == lst["id"]

    # Manage subtask via MCP
    sub2 = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_subtask",
                "arguments": {"parent_type": "todo", "parent_id": todo["id"], "action": "create", "titles": ["Merge to main"]},
            },
        )
    )
    toggled = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_subtask",
                "arguments": {
                    "parent_type": "todo", "parent_id": todo["id"],
                    "action": "update",
                    "subtask_id": sub2["created"][0]["id"],
                    "is_completed": True,
                },
            },
        )
    )
    assert toggled["is_completed"] is True

    # Read meow://todos/today resource
    today_res = await _mcp_rpc(client, ro_key, "resources/read", {"uri": "meow://todos/today"})
    assert today_res.status_code == 200
    today_data = json.loads(today_res.json()["result"]["contents"][0]["text"])
    assert today_data["total"] == 1
    assert today_data["items"][0]["id"] == todo["id"]

    # Unified search with todos:read only key works on scope="all" without failing on missing notes/memories scopes
    uni = _tool_json(
        await _mcp_rpc(
            client,
            ro_key,
            "tools/call",
            {"name": "unified_search", "arguments": {"query": "PR #42", "scope": "all"}},
        )
    )
    assert len(uni["hits"]) == 1
    assert uni["hits"][0]["resource_type"] == "todo"

    # Update todo: clear list_id & due_date with "" and complete it
    updated = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_todo",
                "arguments": {
                    "action": "update",
                    "todo_id": todo["id"],
                    "list_id": "",
                    "due_date": "",
                    "is_completed": True,
                },
            },
        )
    )
    assert updated["list_id"] is None
    assert updated["list_name"] is None
    assert updated["due_date"] is None
    assert updated["is_completed"] is True


@pytest.mark.asyncio
async def test_mcp_todo_optimizations_filters_batch_validation_and_source(client):
    headers, _ = await register_and_headers(client, "todoopt", "todoopt@example.com")
    rw_key = (
        await client.post(
            "/api/v1/mcp-keys",
            json={"name": "Todo Optimizer", "scopes": ["todos:read", "todos:write"]},
            headers=headers,
        )
    ).json()["raw_key"]

    # 1. Verify updated manage_subtask annotations (destructive + non-idempotent)
    tools_resp = await _mcp_rpc(client, rw_key, "tools/list", {})
    tools = {t["name"]: t for t in tools_resp.json()["result"]["tools"]}
    sub_ann = tools["manage_subtask"]["annotations"]
    assert sub_ann["destructiveHint"] is True
    assert sub_ann["idempotentHint"] is False

    # 2. Validation errors become clean ToolError (color + whitespace-only name/title)
    bad_color = await _mcp_rpc(
        client,
        rw_key,
        "tools/call",
        {
            "name": "manage_todo_list",
            "arguments": {"action": "create", "name": "Work", "color": "not-a-color"},
        },
    )
    assert bad_color.json()["result"]["isError"] is True
    assert "无效的清单颜色" in bad_color.json()["result"]["content"][0]["text"]

    blank_title = await _mcp_rpc(
        client,
        rw_key,
        "tools/call",
        {"name": "manage_todo", "arguments": {"action": "create", "title": "   "}},
    )
    assert blank_title.json()["result"]["isError"] is True
    assert "title" in blank_title.json()["result"]["content"][0]["text"]

    # Valid custom hex color normalized to lowercase
    list_a = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_todo_list",
                "arguments": {"action": "create", "name": "Backend", "color": "#AA55FF"},
            },
        )
    )
    assert list_a["color"] == "#aa55ff"
    list_b = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_todo_list",
                "arguments": {"action": "create", "name": "Personal", "color": "teal"},
            },
        )
    )

    # 3. Create manual todo via REST, then update via MCP -> original source_type="human" preserved!
    manual_todo = (
        await client.post(
            "/api/v1/todos",
            json={
                "title": "Manual task",
                "due_date": "2026-12-28",
                "list_id": list_a["id"],
            },
            headers=headers,
        )
    ).json()
    assert manual_todo["source_type"] == "human"
    assert manual_todo["list_name"] == "Backend"

    patched = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_todo",
                "arguments": {
                    "action": "update",
                    "todo_id": manual_todo["id"],
                    "tags": ["triaged"],
                },
            },
        )
    )
    assert patched["source_type"] == "human"
    assert patched["list_name"] == "Backend"
    assert patched["tags"] == ["triaged"]

    # Create additional todos across dates & lists
    t_today_a = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_todo",
                "arguments": {
                    "action": "create",
                    "title": "Today in Backend",
                    "due_date": "2026-12-29",
                    "list_id": list_a["id"],
                },
            },
        )
    )
    assert t_today_a["list_name"] == "Backend"

    t_future_a = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_todo",
                "arguments": {
                    "action": "create",
                    "title": "Next week in Backend",
                    "due_date": "2027-01-05",
                    "list_id": list_a["id"],
                },
            },
        )
    )
    t_today_b = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_todo",
                "arguments": {
                    "action": "create",
                    "title": "Today in Personal",
                    "due_date": "2026-12-29",
                    "list_id": list_b["id"],
                },
            },
        )
    )

    # 4. Local today param on list_todos(todo_id=...) changes is_overdue accurately
    as_29 = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {"name": "list_todos", "arguments": {"todo_id": t_today_a["id"], "today": "2026-12-29"}},
        )
    )
    assert as_29["is_overdue"] is False
    assert as_29["list_name"] == "Backend"

    as_30 = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {"name": "list_todos", "arguments": {"todo_id": t_today_a["id"], "today": "2026-12-30"}},
        )
    )
    assert as_30["is_overdue"] is True

    # 5. Composable list_id + view filtering
    backend_today = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "list_todos",
                "arguments": {
                    "view": "today",
                    "list_id": list_a["id"],
                    "today": "2026-12-29",
                },
            },
        )
    )
    assert {item["id"] for item in backend_today["items"]} == {manual_todo["id"], t_today_a["id"]}
    assert all(item["list_name"] == "Backend" for item in backend_today["items"])

    backend_upcoming = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "list_todos",
                "arguments": {
                    "view": "upcoming",
                    "list_id": list_a["id"],
                    "today": "2026-12-29",
                },
            },
        )
    )
    assert [item["id"] for item in backend_upcoming["items"]] == [t_future_a["id"]]

    # 6. overdue_only & due_from / due_to date range filtering
    overdue_res = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "list_todos",
                "arguments": {"overdue_only": True, "today": "2026-12-29"},
            },
        )
    )
    assert [item["id"] for item in overdue_res["items"]] == [manual_todo["id"]]

    range_res = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "list_todos",
                "arguments": {
                    "due_from": "2026-12-29",
                    "due_to": "2026-12-31",
                    "today": "2026-12-29",
                },
            },
        )
    )
    assert {item["id"] for item in range_res["items"]} == {t_today_a["id"], t_today_b["id"]}

    bad_range = await _mcp_rpc(
        client,
        rw_key,
        "tools/call",
        {
            "name": "list_todos",
            "arguments": {"due_from": "2027-01-10", "due_to": "2027-01-01"},
        },
    )
    assert bad_range.json()["result"]["isError"] is True
    assert "due_from" in bad_range.json()["result"]["content"][0]["text"]

    # 7. Batch subtask creation via manage_subtask(action="create", titles=[...])
    batch = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {
                "name": "manage_subtask",
                "arguments": {
                    "parent_type": "todo", "parent_id": t_today_a["id"],
                    "action": "create",
                    "titles": ["Step 1", "  ", "Step 2", "Step 3"],
                },
            },
        )
    )
    assert batch["count"] == 3
    assert [s["title"] for s in batch["created"]] == ["Step 1", "Step 2", "Step 3"]
    assert [s["sort_order"] for s in batch["created"]] == [0, 1, 2]

    refetched = _tool_json(
        await _mcp_rpc(
            client,
            rw_key,
            "tools/call",
            {"name": "list_todos", "arguments": {"todo_id": t_today_a["id"]}},
        )
    )
    assert [s["title"] for s in refetched["subtasks"]] == ["Step 1", "Step 2", "Step 3"]
