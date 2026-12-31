"""Keeps the MCP tools aligned with the REST API and covers the cross-module tools."""

from __future__ import annotations

import base64
import json

import pytest

from app.core.config import get_settings
from app.core.security import VALID_MCP_SCOPES
from app.main import create_app
from app.mcp.server import TOOL_REQUIRED_SCOPES, mcp_server
from tests.conftest import new_invite_code, register_and_headers

V1 = "/api/v1"

# REST endpoint -> MCP tool, or tool:action. A new endpoint must be added here or to NOT_EXPOSED.
COVERED = {
    "POST /search": "unified_search",
    "GET /notes": "list_notes",
    "GET /notes/tree": "list_notes",
    "GET /note-groups": "list_notes",
    "GET /note-shares": "list_notes",
    "GET /notes/{note_id}": "get_note",
    "GET /notes/{note_id}/export": "get_note",
    "GET /notes/{note_id}/share": "get_note",
    "GET /notes/{note_id}/links": "get_note",
    "GET /notes/{note_id}/revisions": "get_note",
    "POST /notes": "manage_note:create",
    "POST /notes/import": "manage_note:create",
    "PATCH /notes/{note_id}": "manage_note:update",
    "POST /notes/{note_id}/patch": "manage_note:patch",
    "POST /notes/{note_id}/revisions/{revision_id}/restore": "manage_note:restore_revision",
    "DELETE /notes/{note_id}": "manage_note:delete",
    "PUT /notes/{note_id}/share": "manage_note:share",
    "DELETE /notes/{note_id}/share": "manage_note:unshare",
    "POST /note-groups": "manage_note_group:create",
    "PATCH /note-groups/{group_id}": "manage_note_group:update",
    "DELETE /note-groups/{group_id}": "manage_note_group:delete",
    "GET /todos": "list_todos",
    "GET /todos/{todo_id}": "list_todos",
    "GET /todo-lists": "list_todos",
    "POST /todos": "manage_todo:create",
    "PATCH /todos/{todo_id}": "manage_todo:update",
    "DELETE /todos/{todo_id}": "manage_todo:delete",
    "POST /todo-lists": "manage_todo_list:create",
    "PATCH /todo-lists/{list_id}": "manage_todo_list:update",
    "DELETE /todo-lists/{list_id}": "manage_todo_list:delete",
    "POST /todos/{todo_id}/subtasks": "manage_subtask:create",
    "PATCH /todos/{todo_id}/subtasks/{subtask_id}": "manage_subtask:update",
    "DELETE /todos/{todo_id}/subtasks/{subtask_id}": "manage_subtask:delete",
    "GET /task-projects/templates": "query_tasks",
    "GET /task-projects": "query_tasks",
    "GET /task-projects/{project_id}/board": "query_tasks",
    "GET /tasks": "query_tasks",
    "GET /tasks/{task_id}": "query_tasks",
    "POST /task-projects": "manage_task_project:create",
    "PATCH /task-projects/{project_id}": "manage_task_project:update",
    "DELETE /task-projects/{project_id}": "manage_task_project:delete",
    "POST /task-projects/{project_id}/columns": "manage_task_project:create_column",
    "PATCH /task-projects/{project_id}/columns/{column_id}": "manage_task_project:update_column",
    "DELETE /task-projects/{project_id}/columns/{column_id}": "manage_task_project:delete_column",
    "POST /task-projects/{project_id}/columns/reorder": "manage_task_project:reorder_columns",
    "POST /tasks": "manage_task:create",
    "PATCH /tasks/{task_id}": "manage_task:update",
    "POST /tasks/{task_id}/move": "manage_task:move",
    "DELETE /tasks/{task_id}": "manage_task:delete",
    "POST /tasks/{task_id}/subtasks": "manage_subtask:create",
    "PATCH /tasks/{task_id}/subtasks/{subtask_id}": "manage_subtask:update",
    "DELETE /tasks/{task_id}/subtasks/{subtask_id}": "manage_subtask:delete",
    "GET /memories": "list_memories",
    "GET /memories/page": "list_memories",
    "GET /memories/{memory_id}": "list_memories",
    "POST /memories": "manage_memory:create",
    "PATCH /memories/{memory_id}": "manage_memory:update",
    "POST /memories/{memory_id}/archive": "manage_memory:update",
    "POST /memories/promote": "manage_memory:promote",
    "DELETE /memories/{memory_id}": "manage_memory:delete",
    "GET /files": "list_files",
    "GET /files/{file_id}/content": "list_files",
    "POST /files/upload": "manage_file:upload",
    "POST /files/upload-by-ticket": "manage_file:create_upload_url",
    "DELETE /files/{file_id}": "manage_file:delete",
    "GET /trash": "list_trash",
    "POST /trash/{resource_type}/{item_id}/restore": "manage_note:restore",
    "GET /friends": "list_people",
    "GET /friends/summary": "list_people",
    "GET /friends/search": "list_people",
    "GET /friends/requests": "list_people",
    "POST /friends/requests": "manage_friend:request",
    "POST /friends/requests/{request_id}/accept": "manage_friend:accept",
    "POST /friends/requests/{request_id}/reject": "manage_friend:reject",
    "POST /friends/requests/{request_id}/cancel": "manage_friend:cancel",
    "PATCH /friends/{friend_user_id}/remark": "manage_friend:set_remark",
    "DELETE /friends/{friend_user_id}": "manage_friend:remove",
    "GET /collaborations/{resource_type}/{resource_id}": "list_people",
    "POST /collaborations/{resource_type}/{resource_id}": "manage_collaborator:set",
    "PATCH /collaborations/{resource_type}/{resource_id}/{target_user_id}": "manage_collaborator:set",
    "DELETE /collaborations/{resource_type}/{resource_id}/{target_user_id}": "manage_collaborator:remove",
}

COVERED |= {
    "GET /knowledge/bases": "query_knowledge",
    "GET /knowledge/documents": "query_knowledge",
    "GET /knowledge/documents/{document_id}": "query_knowledge",
    "GET /knowledge/documents/{document_id}/passages": "query_knowledge",
    "GET /knowledge/documents/{document_id}/text": "query_knowledge",
    "GET /knowledge/documents/{document_id}/citations": "query_knowledge",
    "GET /knowledge/search": "query_knowledge",
    "POST /knowledge/bases": "manage_knowledge:create_base",
    "PATCH /knowledge/bases/{base_id}": "manage_knowledge:update_base",
    "DELETE /knowledge/bases/{base_id}": "manage_knowledge:delete_base",
    "POST /knowledge/documents/text": "manage_knowledge:add_text",
    "POST /knowledge/documents/url": "manage_knowledge:add_url",
    "POST /knowledge/documents/upload": "manage_knowledge:upload",
    "POST /knowledge/documents/upload-by-ticket": "manage_knowledge:create_upload_url",
    "PATCH /knowledge/documents/{document_id}": "manage_knowledge:update_document",
    "DELETE /knowledge/documents/{document_id}": "manage_knowledge:delete_document",
    "POST /knowledge/documents/{document_id}/retry": "manage_knowledge:retry_document",
}

COVERED |= {
    "GET /auth/me": "query_account",
    "GET /auth/storage": "query_account",
    "GET /audit-logs": "query_account",
    "GET /audit-logs/page": "query_account",
    "GET /settings/embedding": "query_account",
    "GET /settings/llm": "query_account",
    "GET /mcp-keys": "query_account",
    "GET /admin/users": "query_account",
    "GET /admin/invite-codes": "query_account",
    "PUT /auth/me": "manage_account:update_profile",
    "PUT /auth/password": "manage_account:change_password",
    "POST /settings/embedding/models": "manage_account:add_embedding_model",
    "PUT /settings/embedding/models/{model_id}": "manage_account:update_embedding_model",
    "DELETE /settings/embedding/models/{model_id}": "manage_account:delete_embedding_model",
    "PUT /settings/embedding/active": "manage_account:use_embedding_model",
    "POST /settings/embedding/test": "manage_account:test_embedding_model",
    "POST /settings/embedding/remote-models": "manage_account:fetch_embedding_models",
    "POST /settings/embedding/reindex": "manage_account:reindex_embedding",
    "POST /settings/embedding/catch-up": "manage_account:reindex_embedding",
    "POST /settings/llm/models": "manage_account:add_llm_model",
    "PUT /settings/llm/models/{model_id}": "manage_account:update_llm_model",
    "DELETE /settings/llm/models/{model_id}": "manage_account:delete_llm_model",
    "PUT /settings/llm/active": "manage_account:use_llm_model",
    "POST /settings/llm/test": "manage_account:test_llm_model",
    "POST /settings/llm/remote-models": "manage_account:fetch_llm_models",
    "GET /settings/web-search": "query_account",
    "PUT /settings/web-search": "manage_account:set_web_search",
    "DELETE /settings/web-search": "manage_account:delete_web_search",
    "POST /settings/web-search/test": "manage_account:test_web_search",
    "GET /wiki/config": "query_wiki",
    "GET /wiki/automation": "query_wiki",
    "PUT /wiki/config": "manage_wiki:update_config",
    "GET /wiki/lint": "query_wiki",
    "POST /wiki/save-answer": "manage_wiki:create_entry",
    "POST /wiki/topics/assign": "manage_note:update",
    "PATCH /wiki/topics/{group_id}": "manage_note_group:update",
    "DELETE /wiki/topics/{group_id}": "manage_note_group:delete",
    "POST /mcp-keys": "manage_account:create_mcp_key",
    "DELETE /mcp-keys/{key_id}": "manage_account:delete_mcp_key",
    "POST /admin/invite-codes": "manage_account:create_invite_codes",
    "PUT /admin/registration": "manage_account:set_open_registration",
    "POST /admin/invite-codes/delete": "manage_account:delete_invite_code",
    "PATCH /admin/invite-codes/{code_id}": "manage_account:update_invite_code",
    "DELETE /admin/invite-codes/{code_id}": "manage_account:delete_invite_code",
    "PATCH /admin/users/{user_id}/level": "manage_account:set_user_level",
}

IRREVERSIBLE = "irreversible: only a person may do this on the web"
SESSION = "browser sign-in, an MCP key authenticates on its own"
BUILT_IN_MODEL = "runs the built-in model: an agent reads, judges and writes by itself"
NOT_EXPOSED = {
    "POST /task-projects/suggestions": BUILT_IN_MODEL,
    "POST /wiki/lint": BUILT_IN_MODEL,
    "POST /wiki/compile": BUILT_IN_MODEL,
    "POST /wiki/compile/held": BUILT_IN_MODEL,
    "POST /wiki/build": BUILT_IN_MODEL,
    "DELETE /wiki/build": BUILT_IN_MODEL,
    "POST /wiki/query": BUILT_IN_MODEL,
    "POST /wiki/query/stream": BUILT_IN_MODEL,
    "DELETE /trash/empty": IRREVERSIBLE,
    "DELETE /trash/{resource_type}/{item_id}": IRREVERSIBLE,
    "GET /auth/registration-status": SESSION,
    "POST /auth/register": SESSION,
    "POST /auth/login": SESSION,
    "POST /auth/refresh": SESSION,
    "GET /notes/export-all": "binary backup download for the browser",
    "POST /wiki/topics/suggest": BUILT_IN_MODEL,
    "POST /settings/embedding/progress": "polled by the page to update its badges",
    "GET /public/shares/{share_token}": "anonymous visitor page",
    "POST /public/shares/{share_token}/verify": "anonymous visitor page",
}


@pytest.fixture(autouse=True)
def _isolated_storage(monkeypatch, tmp_path):
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def _call(client, api_key: str, tool: str, /, **arguments):
    resp = await client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        },
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json, text/event-stream",
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["result"]


async def _ok(client, api_key: str, tool: str, /, **arguments) -> dict:
    result = await _call(client, api_key, tool, **arguments)
    assert not result.get("isError", False), result
    return json.loads(result["content"][0]["text"])


async def _err(client, api_key: str, tool: str, /, **arguments) -> str:
    result = await _call(client, api_key, tool, **arguments)
    assert result.get("isError") is True, result
    return result["content"][0]["text"]


async def _key(client, headers, scopes=VALID_MCP_SCOPES) -> str:
    resp = await client.post(
        "/api/v1/mcp-keys", json={"name": "Agent", "scopes": list(scopes)}, headers=headers
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["raw_key"]


async def _two_users(client):
    headers_a, a = await register_and_headers(client, "alice", "alice@example.com")
    invite = await new_invite_code(client, headers_a)
    headers_b, b = await register_and_headers(
        client, "bob", "bob@example.com", invite_code=invite
    )
    return headers_a, a["user"], headers_b, b["user"]


async def test_every_rest_endpoint_is_covered_or_deliberately_excluded():
    tools = {t.name: t for t in await mcp_server.list_tools()}
    endpoints = {
        f"{method.upper()} {path.removeprefix(V1)}"
        for path, operations in create_app().openapi()["paths"].items()
        if path.startswith(V1)
        for method in operations
    }
    assert endpoints - set(COVERED) - set(NOT_EXPOSED) == set(), "map new endpoints to a tool"
    assert (set(COVERED) | set(NOT_EXPOSED)) - endpoints == set(), "remove stale endpoints"

    for target in COVERED.values():
        name, _, action = target.partition(":")
        if action:
            assert action in tools[name].input_schema["properties"]["action"]["enum"], target
        else:
            assert name in tools

    # Everything that can be soft-deleted can be restored where it was deleted.
    for name, tool in tools.items():
        actions = tool.input_schema["properties"].get("action", {}).get("enum", [])
        if "delete" in actions:
            assert "restore" in actions, name
        if "delete_invite_code" in actions:
            assert "restore_invite_code" in actions, name


async def test_tools_are_documented_compact_and_scoped():
    tools = await mcp_server.list_tools()
    assert {t.name for t in tools} == set(TOOL_REQUIRED_SCOPES)
    for tool in tools:
        assert tool.description
        assert tool.output_schema is None
        for name, prop in tool.input_schema["properties"].items():
            assert prop.get("description"), f"{tool.name}.{name} has no description"
            assert "anyOf" not in prop, f"{tool.name}.{name}"
    for required in TOOL_REQUIRED_SCOPES.values():
        scopes = (required,) if isinstance(required, str) else required
        assert set(scopes) <= set(VALID_MCP_SCOPES)


async def test_files_upload_read_embed_and_scope_isolation(client):
    headers, _ = await register_and_headers(client, "files", "files@example.com")
    key = await _key(client, headers)
    notes_key = await _key(client, headers, ["notes:read"])
    memory_key = await _key(client, headers, ["memories:read"])

    note = await _ok(client, key, "manage_note", action="create", title="Trip", content="hi")
    await _ok(client, key, "manage_task_project", action="create", name="Ops", key="OPS")
    task = await _ok(client, key, "manage_task", action="create", project_id="OPS", title="Ship")

    csv = await _ok(
        client, key, "manage_file", action="upload",
        resource_type="task", resource_id="OPS-1", filename="数据.csv", text="a,b\n1,2",
    )
    assert csv["resource_id"] == task["id"]
    assert "storage_backend" not in csv and "signed_url" not in csv

    read = await _ok(client, key, "list_files", file_id=csv["id"])
    assert read["text_content"] == "a,b\n1,2"
    assert read["download_url"].startswith("http://testserver/api/v1/files/")
    assert (await client.get(read["download_url"])).content == b"a,b\n1,2"

    png = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()
    image = await _ok(
        client, key, "manage_file", action="upload",
        resource_type="note", resource_id=note["id"], filename="a.png", base64=png,
    )
    assert "text_content" not in await _ok(client, key, "list_files", file_id=image["id"])
    await _ok(
        client, key, "manage_note",
        action="update", note_id=note["id"], append_content=f"![]({image['content_url']})",
    )
    attached = await _ok(
        client, key, "list_files", resource_type="note", resource_id=note["id"]
    )
    assert attached["items"] == []
    assert [f["id"] for f in attached["inline_images"]] == [image["id"]]

    by_task = await _ok(client, key, "list_files", resource_type="task", resource_id="ops-1")
    assert [f["id"] for f in by_task["items"]] == [csv["id"]]
    assert (await _ok(client, key, "list_files"))["summary"]["total_files"] == 2

    # A notes-only key sees neither task files nor their totals.
    limited = await _ok(client, notes_key, "list_files")
    assert [f["id"] for f in limited["items"]] == [image["id"]]
    assert limited["summary"]["total_files"] == 1
    assert "tasks:read" in await _err(client, notes_key, "list_files", file_id=csv["id"])
    assert "tasks:read" in await _err(client, notes_key, "list_files", resource_type="task")
    assert "notes:read" in await _err(client, memory_key, "list_files", file_id=image["id"])
    upload = {"resource_type": "note", "resource_id": note["id"], "filename": "x.txt"}
    assert "notes:write" in await _err(client, notes_key, "manage_file", action="upload", **upload, text="x")
    assert "只能提供一个" in await _err(client, key, "manage_file", action="upload", **upload)
    assert "base64" in await _err(client, key, "manage_file", action="upload", **upload, base64="@@@")


async def test_trash_lists_by_scope_and_restores_every_type(client):
    headers, _ = await register_and_headers(client, "trash", "trash@example.com")
    key = await _key(client, headers)
    todos_key = await _key(client, headers, ["todos:read", "todos:write"])

    created = {
        "note": ("manage_note", "note_id", {"title": "N", "content": "x"}),
        "note_group": ("manage_note_group", "group_id", {"name": "G"}),
        "todo": ("manage_todo", "todo_id", {"title": "T"}),
        "todo_list": ("manage_todo_list", "list_id", {"name": "L"}),
        "task_project": ("manage_task_project", "project_id", {"name": "P", "key": "PRJ"}),
        "memory": ("manage_memory", "memory_id", {"content": "M"}),
    }
    ids = {
        kind: (await _ok(client, key, tool, action="create", **args))["id"]
        for kind, (tool, _, args) in created.items()
    }
    task = await _ok(client, key, "manage_task", action="create", project_id="PRJ", title="K")
    await _ok(client, key, "manage_task", action="delete", task_id="PRJ-1")
    for kind, (tool, id_field, _) in created.items():
        await _ok(client, key, tool, action="delete", **{id_field: ids[kind]})

    trash = await _ok(client, key, "list_trash")
    assert {(i["resource_type"], i["id"]) for i in trash["items"]} == {
        *ids.items(),
        ("task", task["id"]),
    }
    first = await _ok(client, key, "list_trash", limit=3)
    assert (len(first["items"]), first["total"], first["has_more"]) == (3, 7, True)

    visible = await _ok(client, todos_key, "list_trash")
    assert {i["resource_type"] for i in visible["items"]} == {"todo", "todo_list"}
    assert "notes:read" in await _err(client, todos_key, "list_trash", resource_type="note")
    assert "notes:write" in await _err(
        client, todos_key, "manage_note", action="restore", note_id=ids["note"]
    )

    for kind, (tool, id_field, _) in created.items():
        restored = await _ok(client, key, tool, action="restore", **{id_field: ids[kind]})
        assert restored == {"status": "restored", "resource_type": kind, "id": ids[kind]}
    await _ok(client, key, "manage_task", action="restore", task_id=task["id"])
    assert (await _ok(client, key, "list_trash"))["total"] == 0
    assert (await _ok(client, key, "query_tasks", task_id="PRJ-1"))["title"] == "K"


async def test_friends_collaboration_and_assignment(client):
    headers_a, alice, headers_b, bob = await _two_users(client)
    key_a, key_b = await _key(client, headers_a), await _key(client, headers_b)
    content_scopes = [s for s in VALID_MCP_SCOPES if not s.startswith("friends")]
    no_friends_key = await _key(client, headers_a, content_scopes)

    # Friend request by public id, accepted on the other side.
    found = await _ok(client, key_a, "list_people", lookup="bob@example.com")
    assert found["user"]["id"] == bob["id"] and found["relation"] == "none"
    await _ok(client, key_a, "manage_friend", action="request", user=found["user"]["public_id"])
    pending = (await _ok(client, key_b, "list_people"))["pending_requests"]
    assert pending[0]["direction"] == "incoming"
    await _ok(client, key_b, "manage_friend", action="accept", request_id=pending[0]["id"])
    remark = await _ok(
        client, key_a, "manage_friend", action="set_remark", user=bob["id"], remark="老鲍"
    )
    assert remark["remark"] == "老鲍"

    # Share a project by key, then assign to a member and to "me".
    project = await _ok(client, key_a, "manage_task_project", action="create", name="Co", key="CO")
    share = {"resource_type": "task_project", "resource_id": "co"}
    members = await _ok(
        client, key_a, "manage_collaborator", action="set", **share, user=bob["id"], role="viewer"
    )
    assert members["resource_id"] == project["id"]
    assert members["collaborators"][0]["role"] == "viewer"
    listed = await _ok(client, no_friends_key, "list_people", **share)
    assert [c["user"]["id"] for c in listed["collaborators"]] == [bob["id"]]

    for title, who in (("for bob", bob["id"]), ("for me", "me")):
        await _ok(
            client, key_a, "manage_task",
            action="create", project_id="CO", title=title, assignee_user_id=who,
        )
    mine = await _ok(client, key_b, "query_tasks", assignee_user_id="me")
    assert [t["title"] for t in mine["items"]] == ["for bob"]
    board = await _ok(
        client, key_a, "query_tasks", mode="board", project_id="CO", assignee_user_id="me"
    )
    assert board["total_tasks"] == 1
    cleared = await _ok(client, key_a, "manage_task", action="update", task_id="CO-1", assignee_user_id="")
    assert cleared["assignee_user_id"] is None

    todo = await _ok(client, key_a, "manage_todo", action="create", title="x", assignee_user_id="me")
    assert todo["assignee_user_id"] == alice["id"]
    assert (await _ok(client, key_a, "list_todos", assignee_user_id="me"))["total"] == 1

    # Social actions need the opt-in friends scope, plus write access to the shared module.
    assert "friends:write" in await _err(
        client, no_friends_key, "manage_collaborator", action="remove", **share, user=bob["id"]
    )
    assert "friends:read" in await _err(client, no_friends_key, "list_people")
    friends_only = await _key(client, headers_a, ["friends:read", "friends:write"])
    assert "tasks:write" in await _err(
        client, friends_only, "manage_collaborator", action="remove", **share, user=bob["id"]
    )

    # Leaving, then unfriending.
    await _ok(client, key_b, "manage_collaborator", action="remove", **share, user="me")
    assert (await _ok(client, key_b, "query_tasks", mode="projects"))["projects"] == []
    await _ok(client, key_a, "manage_friend", action="remove", user=bob["public_id"])
    assert (await _ok(client, key_a, "list_people"))["friends"] == []


async def test_note_views_versions_and_subtask_guards(client):
    headers, _ = await register_and_headers(client, "views", "views@example.com")
    key = await _key(client, headers)
    todos_key = await _key(client, headers, ["todos:read", "todos:write"])

    group = await _ok(client, key, "manage_note_group", action="create", name="G")
    loose = await _ok(client, key, "manage_note", action="create", title="Loose")
    grouped = await _ok(
        client, key, "manage_note", action="create", title="In", group_id=group["id"]
    )
    ungrouped = await _ok(client, key, "list_notes", view="ungrouped")
    assert [n["id"] for n in ungrouped["items"]] == [loose["id"]]

    await _ok(client, key, "manage_note", action="share", note_id=loose["id"])
    shares = await _ok(client, key, "list_notes", view="public_shares")
    assert [s["note_id"] for s in shares["shares"]] == [loose["id"]]

    edit = {"action": "update", "note_id": loose["id"], "expected_version": loose["version"]}
    await _ok(client, key, "manage_note", **edit, content="v2")
    assert "NOTE_VERSION_CONFLICT" in await _err(client, key, "manage_note", **edit, content="v3")

    await _ok(
        client, key, "manage_note_group", action="delete", group_id=group["id"], delete_notes=True
    )
    assert "笔记不存在" in await _err(client, key, "get_note", note_id=grouped["id"])

    todo = await _ok(client, key, "manage_todo", action="create", title="T", subtasks=["a"])
    parent = {"parent_type": "todo", "parent_id": todo["id"]}
    sub_id = todo["subtasks"][0]["id"]
    assert "manage_subtask" in await _err(
        client, key, "manage_todo", action="update", todo_id=todo["id"], subtasks=["b"]
    )
    assert "is_completed" in await _err(
        client, key, "manage_subtask", **parent, action="update", subtask_id=sub_id, status="done"
    )
    done = await _ok(
        client, todos_key, "manage_subtask",
        **parent, action="update", subtask_id=sub_id, is_completed=True,
    )
    assert done["is_completed"] is True
    await _ok(client, key, "manage_subtask", **parent, action="delete", subtask_id=sub_id)
    assert "tasks:write" in await _err(
        client, todos_key, "manage_subtask",
        parent_type="task", parent_id="X-1", action="create", titles=["x"],
    )

    await _ok(client, key, "manage_memory", action="create", content="low", importance=1)
    await _ok(client, key, "manage_memory", action="create", content="high", importance=5)
    important = await _ok(client, key, "list_memories", min_importance=4)
    assert [m["content"] for m in important["items"]] == ["high"]
    assert "source_memory_ids" in await _err(client, key, "manage_memory", action="promote")


async def test_files_subtasks_and_columns_go_through_trash(client):
    headers, _ = await register_and_headers(client, "soft", "soft@example.com")
    key = await _key(client, headers)
    todos_key = await _key(client, headers, ["todos:read", "todos:write"])

    todo = await _ok(client, key, "manage_todo", action="create", title="T", subtasks=["a", "b"])
    await _ok(client, key, "manage_task_project", action="create", name="P", key="PRJ", template="software")
    task = await _ok(
        client, key, "manage_task",
        action="create", project_id="PRJ", title="K", subtasks=["s"], column_id="评审中",
    )
    file = await _ok(
        client, key, "manage_file", action="upload",
        resource_type="task", resource_id="PRJ-1", filename="a.txt", text="hello",
    )
    note = await _ok(client, key, "manage_note", action="create", title="N")
    shared = await _ok(
        client, key, "manage_file", action="upload",
        resource_type="note", resource_id=note["id"], filename="b.txt", text="shared",
    )
    share = await _ok(client, key, "manage_note", action="share", note_id=note["id"])
    public = f"/api/v1/public/shares/{share['share_token']}"
    assert len((await client.get(public)).json()["attachments"]) == 1

    in_todo = {"parent_type": "todo", "parent_id": todo["id"], "subtask_id": todo["subtasks"][0]["id"]}
    in_task = {"parent_type": "task", "parent_id": "PRJ-1", "subtask_id": task["subtasks"][0]["id"]}
    column = {"project_id": "PRJ", "column_id": task["column_id"]}
    await _ok(client, key, "manage_subtask", action="delete", **in_todo)
    await _ok(client, key, "manage_subtask", action="delete", **in_task)
    await _ok(client, key, "manage_task_project", action="delete_column", **column)
    await _ok(client, key, "manage_file", action="delete", file_id=file["id"])
    # The web API follows the same rule.
    assert (await client.delete(f"/api/v1/files/{shared['id']}", headers=headers)).status_code == 204

    # Gone everywhere while in the trash, including links that were already handed out.
    left = await _ok(client, key, "list_todos", todo_id=todo["id"])
    assert [s["title"] for s in left["subtasks"]] == ["b"]
    moved = await _ok(client, key, "query_tasks", task_id="PRJ-1")
    assert moved["subtasks"] == [] and moved["column_name"] == "待规划"
    board = await _ok(client, key, "query_tasks", mode="board", project_id="PRJ")
    assert "评审中" not in [lane["column"]["name"] for lane in board["lanes"]]
    assert (await _ok(client, key, "list_files"))["items"] == []
    assert (await client.get(file["download_url"])).status_code == 404
    assert (await client.get(public)).json()["attachments"] == []
    assert "文件不存在" in await _err(client, key, "list_files", file_id=file["id"])
    assert "不存在" in await _err(
        client, key, "manage_subtask", action="update", **in_todo, is_completed=True
    )

    trash = await _ok(client, key, "list_trash")
    assert {i["resource_type"] for i in trash["items"]} == {
        "todo_subtask", "task_subtask", "task_column", "file",
    }
    limited = await _ok(client, todos_key, "list_trash")
    assert [i["resource_type"] for i in limited["items"]] == ["todo_subtask"]
    assert limited["items"][0]["extra"]["parent_id"] == todo["id"]
    assert "tasks:write" in await _err(
        client, todos_key, "manage_file", action="restore", file_id=file["id"]
    )

    await _ok(client, key, "manage_subtask", action="restore", **in_todo)
    await _ok(client, key, "manage_subtask", action="restore", **in_task)
    await _ok(client, key, "manage_task_project", action="restore_column", **column)
    await _ok(client, key, "manage_file", action="restore", file_id=file["id"])
    again = await _ok(client, key, "list_todos", todo_id=todo["id"])
    assert [s["title"] for s in again["subtasks"]] == ["a", "b"]
    assert (await _ok(client, key, "list_files", file_id=file["id"]))["text_content"] == "hello"
    board = await _ok(client, key, "query_tasks", mode="board", project_id="PRJ")
    assert len(board["lanes"]) == 4

    # Emptying handles a deleted child together with its deleted parent, and frees the storage.
    await _ok(client, key, "manage_file", action="delete", file_id=file["id"])
    await _ok(client, key, "manage_subtask", action="delete", **in_task)
    await _ok(client, key, "manage_task", action="delete", task_id="PRJ-1")
    assert (await client.delete("/api/v1/trash/empty", headers=headers)).json() == {"purged": 4}
    storage = (await client.get("/api/v1/auth/storage", headers=headers)).json()
    assert storage["breakdown"]["files_bytes"] == 0


async def test_upload_url_works_without_the_key_and_dies_with_it(client):
    headers, _ = await register_and_headers(client, "ticket", "ticket@example.com")
    key = await _key(client, headers)
    limited_key = await _key(client, headers, ["notes:read", "notes:write"])
    note = await _ok(client, key, "manage_note", action="create", title="N")
    target = {"resource_type": "note", "resource_id": note["id"]}

    link = await _ok(client, limited_key, "manage_file", action="create_upload_url", **target)
    big = b"x" * (5 * 1024 * 1024)  # over the 4 MB cap on MCP request bodies
    sent = await client.post(link["upload_url"], files={"file": ("big.bin", big)})
    assert sent.status_code == 201, sent.text
    assert (sent.json()["resource_id"], sent.json()["size_bytes"]) == (note["id"], len(big))

    assert (
        await client.post(link["upload_url"][:-3] + "abc", files={"file": ("a.txt", b"x")})
    ).status_code == 401
    session = headers["Authorization"].removeprefix("Bearer ")
    assert (
        await client.post(
            "/api/v1/files/upload-by-ticket", params={"ticket": session}, files={"file": ("a.txt", b"x")}
        )
    ).status_code == 401
    # The ticket is no session token either.
    ticket = link["upload_url"].partition("ticket=")[2]
    assert (
        await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {ticket}"})
    ).status_code == 401

    keys = (await client.get("/api/v1/mcp-keys", headers=headers)).json()
    limited_id = next(k["id"] for k in keys if k["raw_key"] == limited_key)
    await client.delete(f"/api/v1/mcp-keys/{limited_id}", headers=headers)
    assert (
        await client.post(link["upload_url"], files={"file": ("a.txt", b"x")})
    ).status_code == 401


async def test_account_and_platform_administration(client):
    headers_a, _, headers_b, bob = await _two_users(client)
    admin_key, user_key = await _key(client, headers_a), await _key(client, headers_b)
    content_key = await _key(client, headers_a, ["notes:read", "notes:write"])
    assert "account:read" in await _err(client, content_key, "query_account")

    await _ok(client, admin_key, "manage_account", action="update_profile", nickname="Ali")
    profile = await _ok(
        client, admin_key, "manage_account", action="update_profile", avatar="panda"
    )
    assert (profile["nickname"], profile["avatar"]) == ("Ali", "panda")
    profile = await _ok(client, admin_key, "query_account")
    assert profile["storage"]["breakdown"]["files_bytes"] == 0

    change = {"action": "change_password", "new_password": "newsecret"}
    assert "当前密码" in await _err(
        client, user_key, "manage_account", **change, current_password="wrong"
    )
    await _ok(client, user_key, "manage_account", **change, current_password="secret123")
    login = {"identifier": "bob@example.com", "password": "newsecret"}
    assert (await client.post("/api/v1/auth/login", json=login)).status_code == 200

    # Several embedding models, one in use. A stored key is never returned or sent elsewhere.
    async def embedding(action, call=_ok, **args):
        return await call(client, admin_key, "manage_account", action=action, **args)

    assert "provider" in await embedding("add_embedding_model", _err, model="m1")
    first = await embedding(
        "add_embedding_model", provider="custom", base_url="https://one.example/v1", model="m1",
        embedding_api_key="sk-secret-value", dimensions=512,
    )
    assert first["is_active"] and "sk-secret-value" not in json.dumps(first)
    ref = {"embedding_model_id": first["id"]}
    for action in ("update_embedding_model", "test_embedding_model"):
        assert "API Key" in await embedding(action, _err, **ref, base_url="https://two.example/v1")
        assert "API Key" in await embedding(action, _err, **ref, provider="bailian")
    same = await embedding("update_embedding_model", **ref, model="m1")
    assert (same["dimensions"], same["base_url"]) == (512, "https://one.example/v1")
    # A size chosen for one model does not carry over to another.
    kept = await embedding("update_embedding_model", **ref, model="m2")
    assert (kept["model"], kept["dimensions"], kept["has_api_key"]) == ("m2", None, True)
    second = await embedding(
        "add_embedding_model", provider="bailian", model="text-embedding-v4", embedding_api_key="sk-b"
    )
    used = await embedding("use_embedding_model", embedding_model_id=second["id"])
    assert [m["id"] for m in used["models"] if m["is_active"]] == [second["id"]]
    used = await embedding("use_embedding_model", embedding_model_id="")
    assert not any(m["is_active"] for m in used["models"])
    assert (await embedding("reindex_embedding"))["ok"] is False
    await embedding("delete_embedding_model", **ref)
    trashed = await _ok(client, admin_key, "list_trash", resource_type="embedding_model")
    assert [item["id"] for item in trashed["items"]] == [first["id"]]
    await embedding("restore_embedding_model", **ref)
    overview = await _ok(client, admin_key, "query_account", section="embedding")
    assert {m["id"] for m in overview["models"]} == {first["id"], second["id"]}

    # Keys are listed without secrets, and a key cannot issue a stronger or longer-lived one.
    listed = await _ok(client, admin_key, "query_account", section="mcp_keys")
    assert admin_key not in json.dumps(listed)
    narrow = (
        await client.post(
            "/api/v1/mcp-keys",
            json={"name": "n", "scopes": ["account:write", "notes:read"], "expires_in_days": 5},
            headers=headers_a,
        )
    ).json()
    issue = {"action": "create_mcp_key", "key_name": "child"}
    assert "notes:write" in await _err(
        client, narrow["raw_key"], "manage_account", **issue, scopes=["notes:write"], expires_in_days=1
    )
    assert "有效期" in await _err(client, narrow["raw_key"], "manage_account", **issue)
    child = await _ok(client, narrow["raw_key"], "manage_account", **issue, expires_in_days=1)
    assert child["scopes"] == ["notes:read", "account:write"]
    await _ok(client, admin_key, "manage_account", action="delete_mcp_key", key_id=child["id"])

    # Platform administration belongs to the superadmin only.
    made = await _ok(
        client, admin_key, "manage_account",
        action="create_invite_codes", count=3, max_uses=1, expires_in_days=7, note="群友",
    )
    assert len({c["code"] for c in made["items"]}) == 3
    code = {"invite_code_id": made["items"][0]["id"]}
    edited = await _ok(
        client, admin_key, "manage_account",
        action="update_invite_code", **code, max_uses=0, expires_in_days=0,
    )
    assert (edited["max_uses"], edited["expires_at"], edited["note"]) == (None, None, "群友")
    await _ok(client, admin_key, "manage_account", action="delete_invite_code", **code)
    listed = await _ok(client, admin_key, "query_account", section="invite_codes", q="群友", limit=1)
    assert (len(listed["items"]), listed["total"], listed["has_more"]) == (1, 2, True)
    trash = await _ok(client, admin_key, "list_trash", resource_type="invite_code")
    assert [i["id"] for i in trash["items"]] == [code["invite_code_id"]]
    await _ok(client, admin_key, "manage_account", action="restore_invite_code", **code)
    active = await _ok(client, admin_key, "query_account", section="invite_codes", status="active")
    assert active["total"] == 4  # including the one Bob registered with
    assert active["open_registration"] is False
    for value in (True, False):
        opened = await _ok(
            client, admin_key, "manage_account",
            action="set_open_registration", open_registration=value,
        )
        assert opened == {"open_registration": value}
    assert "open_registration" in await _err(
        client, admin_key, "manage_account", action="set_open_registration"
    )
    gone = await _ok(
        client, admin_key, "manage_account",
        action="delete_invite_code", invite_code_ids=[c["id"] for c in made["items"]],
    )
    assert gone["deleted"] == 3
    leveled = await _ok(
        client, admin_key, "manage_account", action="set_user_level", user_id=bob["id"], level=3
    )
    assert leveled["level"] == 3
    assert (await _ok(client, admin_key, "query_account", section="users"))["total"] == 2
    for section in ("users", "invite_codes"):
        assert "超级管理员" in await _err(client, user_key, "query_account", section=section)
    for action in (
        "create_invite_codes", "update_invite_code", "delete_invite_code",
        "restore_invite_code", "set_open_registration", "set_user_level",
    ):
        assert "超级管理员" in await _err(
            client, user_key, "manage_account",
            action=action, user_id=bob["id"], level=6, **code,
        )

    logs = await _ok(
        client, admin_key, "query_account", section="audit_logs", actor_type="mcp", limit=100
    )
    assert {
        "update_profile", "update_embedding_model", "use_embedding_model", "delete_mcp_key",
        "create_invite_codes", "update_invite_code", "delete_invite_code",
        "restore_invite_code", "update_user_level",
    } <= {log["action"] for log in logs["items"]}


async def test_soft_delete_columns_are_added_to_existing_databases():
    from sqlalchemy import create_engine, inspect, text

    from app.core.soft_delete import SOFT_DELETE_TABLES, ensure_soft_delete_columns

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        for table in SOFT_DELETE_TABLES:
            conn.execute(text(f"CREATE TABLE {table} (id VARCHAR(36))"))
        ensure_soft_delete_columns(conn)
        ensure_soft_delete_columns(conn)
        for table in SOFT_DELETE_TABLES:
            assert "deleted_at" in {c["name"] for c in inspect(conn).get_columns(table)}
