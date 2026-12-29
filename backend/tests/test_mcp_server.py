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

    # Initialize & list tools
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
    tool_names = {t["name"] for t in tools_resp.json()["result"]["tools"]}
    assert {"create_note", "get_memory_context", "promote_memory", "unified_search"} <= tool_names

    # Add a short memory via MCP
    add_resp = await _mcp_rpc(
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
    assert add_resp.status_code == 200
    add_result = add_resp.json()["result"]
    assert not add_result.get("isError", False)
    created_mem = json.loads(add_result["content"][0]["text"])
    assert created_mem["source_type"] == "mcp"
    assert created_mem["source_label"] == "Memory Bot"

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

    # Promote memory via MCP & fetch get_memory_context
    promo_resp = await _mcp_rpc(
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
    assert not promo_resp.json()["result"].get("isError", False)

    ctx_resp = await _mcp_rpc(
        client,
        mem_raw_key,
        "tools/call",
        {"name": "get_memory_context", "arguments": {"query": "FastAPI"}},
    )
    ctx_data = json.loads(ctx_resp.json()["result"]["content"][0]["text"])
    assert len(ctx_data["long_term"]) == 1
    assert len(ctx_data["recalled"]) >= 1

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

    # 3. Full-scope key creates, appends, and soft-deletes a note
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

    cn_resp = await _mcp_rpc(
        client,
        full_key,
        "tools/call",
        {
            "name": "create_note",
            "arguments": {"title": "Agent Spec", "content": "# Intro", "note_type": "md"},
        },
    )
    note_data = json.loads(cn_resp.json()["result"]["content"][0]["text"])
    assert note_data["source_label"] == "Cursor Agent"

    upd_resp = await _mcp_rpc(
        client,
        full_key,
        "tools/call",
        {
            "name": "update_note",
            "arguments": {"note_id": note_data["id"], "append_content": "## Details\nAdded by AI"},
        },
    )
    updated_note = json.loads(upd_resp.json()["result"]["content"][0]["text"])
    assert "Added by AI" in updated_note["content"]

    await _mcp_rpc(
        client,
        full_key,
        "tools/call",
        {"name": "delete_note", "arguments": {"note_id": note_data["id"]}},
    )

    # Verify soft-deleted note is recoverable in user's trash & recorded in audit logs
    trash = (await client.get("/api/v1/trash", headers=headers)).json()
    assert any(item["id"] == note_data["id"] for item in trash)

    audit_logs = (
        await client.get("/api/v1/audit-logs", params={"actor_type": "mcp"}, headers=headers)
    ).json()
    actions = {log["action"] for log in audit_logs}
    assert {"create_memory", "promote_memory", "create_note", "update_note", "delete_note"} <= actions

    # 4. Delete key -> removed from list & immediately rejected with 401
    await client.delete(f"/api/v1/mcp-keys/{mem_key['id']}", headers=headers)
    remaining_keys = (await client.get("/api/v1/mcp-keys", headers=headers)).json()
    assert all(k["id"] != mem_key["id"] for k in remaining_keys)
    deleted_resp = await _mcp_rpc(client, mem_raw_key, "tools/list", {})
    assert deleted_resp.status_code == 401
