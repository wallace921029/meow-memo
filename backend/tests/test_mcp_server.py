from __future__ import annotations

import json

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


@pytest.mark.asyncio
async def test_mcp_streamable_http_auth_scopes_tools_resources_and_audit(client):
    headers, _ = await register_and_headers(client, "mcpuser", "mcp@example.com")

    # 1. Unauthenticated / bad key rejected with 401
    unauth = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert unauth.status_code == 401

    bad = await _mcp_rpc(client, "mm_live_invalid_key", "tools/list")
    assert bad.status_code == 401

    # 2. Create a memory-only MCP key
    mem_key = (
        await client.post(
            "/api/v1/mcp-keys",
            json={"name": "Memory Bot", "scopes": ["memories:read", "memories:write"]},
            headers=headers,
        )
    ).json()
    mem_raw_key = mem_key["raw_key"]

    # Listing MCP keys returns the decrypted raw_key so users can view it repeatedly
    listed_keys = (await client.get("/api/v1/mcp-keys", headers=headers)).json()
    matched = next(k for k in listed_keys if k["id"] == mem_key["id"])
    assert matched["raw_key"] == mem_raw_key

    # Initialize & list tools + verify MCP ToolAnnotations
    init_resp = await _mcp_rpc(
        client,
        mem_raw_key,
        "initialize",
        {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "1.0"},
        },
    )
    assert init_resp.status_code == 200, init_resp.text

    tools_resp = await _mcp_rpc(client, mem_raw_key, "tools/list", {})
    assert tools_resp.status_code == 200
    tools_by_name = {t["name"]: t for t in tools_resp.json()["result"]["tools"]}
    assert {
        "create_note",
        "update_note_group",
        "delete_note_group",
        "get_memory",
        "get_memory_context",
        "promote_memory",
        "unified_search",
    } <= set(tools_by_name)
    assert tools_by_name["list_memories"]["annotations"]["readOnlyHint"] is True
    assert tools_by_name["get_memory"]["annotations"]["readOnlyHint"] is True
    assert tools_by_name["delete_note"]["annotations"]["destructiveHint"] is True
    assert tools_by_name["delete_note_group"]["annotations"]["destructiveHint"] is True
    assert "note_type" not in tools_by_name["create_note"]["inputSchema"].get("properties", {})

    # Add a short memory via MCP
    created_mem = _tool_json(
        await _mcp_rpc(
            client,
            mem_raw_key,
            "tools/call",
            {
                "name": "add_memory",
                "arguments": {
                    "content": "User is building Meow Memo v1 with FastAPI",
                    "tier": "short",
                    "summary": "Current project",
                    "tags": ["meow-memo"],
                    "importance": 4,
                },
            },
        )
    )
    assert created_mem["source_type"] == "mcp"
    assert created_mem["source_label"] == "Memory Bot"

    # Fetch single memory via get_memory & verify 404 converts cleanly to ToolError
    fetched_mem = _tool_json(
        await _mcp_rpc(
            client,
            mem_raw_key,
            "tools/call",
            {"name": "get_memory", "arguments": {"memory_id": created_mem["id"]}},
        )
    )
    assert fetched_mem["id"] == created_mem["id"]

    missing_mem = await _mcp_rpc(
        client,
        mem_raw_key,
        "tools/call",
        {"name": "get_memory", "arguments": {"memory_id": "non-existent-id"}},
    )
    assert missing_mem.json()["result"]["isError"] is True
    assert "记忆不存在" in missing_mem.json()["result"]["content"][0]["text"]

    # Attempt to create_note with memory-only key -> must fail with permission error
    denied_resp = await _mcp_rpc(
        client,
        mem_raw_key,
        "tools/call",
        {"name": "create_note", "arguments": {"title": "Forbidden", "content": "nope"}},
    )
    assert denied_resp.status_code == 200
    assert denied_resp.json()["result"]["isError"] is True
    assert "notes:write" in denied_resp.json()["result"]["content"][0]["text"]

    # Promote memory via MCP & verify get_memory_context deduplicates recalled hits
    promo_data = _tool_json(
        await _mcp_rpc(
            client,
            mem_raw_key,
            "tools/call",
            {
                "name": "promote_memory",
                "arguments": {
                    "source_memory_ids": [created_mem["id"]],
                    "target_tier": "long",
                    "summary": "Core stack",
                    "content": "Meow Memo uses FastAPI + React + MCP.",
                },
            },
        )
    )
    promoted_id = promo_data["promoted_memory"]["id"]

    ctx_data = _tool_json(
        await _mcp_rpc(
            client,
            mem_raw_key,
            "tools/call",
            {"name": "get_memory_context", "arguments": {"query": "FastAPI"}},
        )
    )
    assert len(ctx_data["long_term"]) == 1
    assert ctx_data["long_term"][0]["id"] == promoted_id
    # Since promoted_id is already in long_term, recalled must not duplicate it
    assert all(h["id"] != promoted_id for h in ctx_data["recalled"])

    # When limit_long=0, query recall returns the matching memory in recalled
    ctx_recalled_only = _tool_json(
        await _mcp_rpc(
            client,
            mem_raw_key,
            "tools/call",
            {
                "name": "get_memory_context",
                "arguments": {"query": "FastAPI", "limit_long": 0, "limit_mid": 0, "limit_short": 0},
            },
        )
    )
    assert ctx_recalled_only["long_term"] == []
    assert any(h["id"] == promoted_id for h in ctx_recalled_only["recalled"])

    # Verify MCP list_memories returns unified paginated object with total & has_more
    mcp_list_p1 = _tool_json(
        await _mcp_rpc(
            client,
            mem_raw_key,
            "tools/call",
            {"name": "list_memories", "arguments": {"tier": "long", "limit": 1, "offset": 0}},
        )
    )
    mcp_list_p2 = _tool_json(
        await _mcp_rpc(
            client,
            mem_raw_key,
            "tools/call",
            {"name": "list_memories", "arguments": {"tier": "long", "limit": 1, "offset": 1}},
        )
    )
    assert mcp_list_p1["total"] == 1
    assert mcp_list_p1["has_more"] is False
    assert len(mcp_list_p1["items"]) == 1
    assert mcp_list_p2["total"] == 1
    assert mcp_list_p2["items"] == []

    # Read MCP resource meow://memories/long
    res_resp = await _mcp_rpc(
        client,
        mem_raw_key,
        "resources/read",
        {"uri": "meow://memories/long"},
    )
    assert res_resp.status_code == 200
    long_list = json.loads(res_resp.json()["result"]["contents"][0]["text"])
    assert len(long_list) == 1

    # 3. Full-scope key: group CRUD, note CRUD + move to root, memory linked_note_id, notes pagination & tree resource
    full_key = (
        await client.post(
            "/api/v1/mcp-keys",
            json={
                "name": "Cursor Agent",
                "scopes": ["notes:read", "notes:write", "memories:read", "memories:write"],
            },
            headers=headers,
        )
    ).json()["raw_key"]

    grp = _tool_json(
        await _mcp_rpc(
            client,
            full_key,
            "tools/call",
            {"name": "create_note_group", "arguments": {"name": "Specs"}},
        )
    )
    renamed_grp = _tool_json(
        await _mcp_rpc(
            client,
            full_key,
            "tools/call",
            {"name": "update_note_group", "arguments": {"group_id": grp["id"], "name": "Design Docs"}},
        )
    )
    assert renamed_grp["name"] == "Design Docs"

    note_data = _tool_json(
        await _mcp_rpc(
            client,
            full_key,
            "tools/call",
            {
                "name": "create_note",
                "arguments": {
                    "title": "Agent Spec",
                    "content": "# Intro",
                    "group_id": grp["id"],
                },
            },
        )
    )
    assert note_data["source_label"] == "Cursor Agent"
    assert note_data["group_id"] == grp["id"]

    # Bind & unlink linked_note_id on existing memory via update_memory
    linked_mem = _tool_json(
        await _mcp_rpc(
            client,
            full_key,
            "tools/call",
            {
                "name": "update_memory",
                "arguments": {"memory_id": promoted_id, "linked_note_id": note_data["id"]},
            },
        )
    )
    assert linked_mem["linked_note_id"] == note_data["id"]

    unlinked_mem = _tool_json(
        await _mcp_rpc(
            client,
            full_key,
            "tools/call",
            {
                "name": "update_memory",
                "arguments": {"memory_id": promoted_id, "linked_note_id": ""},
            },
        )
    )
    assert unlinked_mem["linked_note_id"] is None

    # Append content & move note back to root with group_id=""
    updated_note = _tool_json(
        await _mcp_rpc(
            client,
            full_key,
            "tools/call",
            {
                "name": "update_note",
                "arguments": {
                    "note_id": note_data["id"],
                    "append_content": "## Details\nAdded by AI",
                    "group_id": "",
                },
            },
        )
    )
    assert "Added by AI" in updated_note["content"]
    assert updated_note["group_id"] is None

    # Verify paginated list_notes & lightweight meow://notes/tree resource
    notes_page = _tool_json(
        await _mcp_rpc(
            client,
            full_key,
            "tools/call",
            {"name": "list_notes", "arguments": {"limit": 10, "offset": 0}},
        )
    )
    assert notes_page["total"] == 1
    assert notes_page["has_more"] is False
    assert notes_page["items"][0]["id"] == note_data["id"]

    tree_res = await _mcp_rpc(
        client,
        full_key,
        "resources/read",
        {"uri": "meow://notes/tree"},
    )
    assert tree_res.status_code == 200
    tree_payload = json.loads(tree_res.json()["result"]["contents"][0]["text"])
    assert tree_payload["notes"] == [
        {"id": note_data["id"], "group_id": None, "title": "Agent Spec"}
    ]

    # Soft-delete group and note
    _tool_json(
        await _mcp_rpc(
            client,
            full_key,
            "tools/call",
            {"name": "delete_note_group", "arguments": {"group_id": grp["id"]}},
        )
    )
    _tool_json(
        await _mcp_rpc(
            client,
            full_key,
            "tools/call",
            {"name": "delete_note", "arguments": {"note_id": note_data["id"]}},
        )
    )

    # Verify soft-deleted items are recoverable in user's trash & recorded in audit logs
    trash = (await client.get("/api/v1/trash", headers=headers)).json()
    trash_ids = {item["id"] for item in trash}
    assert {note_data["id"], grp["id"]} <= trash_ids

    audit_logs = (
        await client.get("/api/v1/audit-logs", params={"actor_type": "mcp"}, headers=headers)
    ).json()
    actions = {log["action"] for log in audit_logs}
    assert {
        "create_memory",
        "promote_memory",
        "update_memory",
        "create_note_group",
        "update_note_group",
        "delete_note_group",
        "create_note",
        "update_note",
        "delete_note",
    } <= actions

    # 4. Delete key -> removed from list & immediately rejected with 401
    await client.delete(f"/api/v1/mcp-keys/{mem_key['id']}", headers=headers)
    remaining_keys = (await client.get("/api/v1/mcp-keys", headers=headers)).json()
    assert all(k["id"] != mem_key["id"] for k in remaining_keys)
    deleted_resp = await _mcp_rpc(client, mem_raw_key, "tools/list", {})
    assert deleted_resp.status_code == 401
