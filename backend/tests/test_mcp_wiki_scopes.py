"""A key for the Wiki does not reach the other notes, and the other way round."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.core import database
from app.core.mcp_scopes import split_note_scopes
from app.core.security import VALID_MCP_SCOPES
from app.mcp.server import mcp_server
from tests.conftest import register_and_headers
from tests.test_mcp_alignment import _call, _err, _key, _ok, _two_users

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("file_database")]

# Words that are in everything of one part, and nowhere else.
NOTE, WIKI = "蓝鲸", "红杉"


def _scopes(*, without: str) -> list[str]:
    """Everything else is allowed, so that no other scope hides a leak. The audit log of an
    account tells of all parts."""
    return [s for s in VALID_MCP_SCOPES if not s.startswith((f"{without}:", "account:"))]


async def _part(client, key: str, word: str, folder: dict, document: str) -> SimpleNamespace:
    async def note(title: str) -> dict:
        return await _ok(
            client, key, "manage_note", action="create", title=f"{word}{title}",
            group_id=folder["id"], tags=[word], content=f"共同话题 {word}正文 [[kb:{document}|来源]]",
        )

    sub = await _ok(
        client, key, "manage_note_group", action="create", name=f"{word}子", parent_id=folder["id"]
    )
    kept, gone = await note("留"), await note("删")
    file = await _ok(
        client, key, "manage_file", action="upload", resource_type="note",
        resource_id=kept["id"], filename=f"{word}.txt", text=f"{word}附件",
    )
    gone_file = await _ok(
        client, key, "manage_file", action="upload", resource_type="note",
        resource_id=kept["id"], filename=f"{word}旧.txt", text="x",
    )
    await _ok(client, key, "manage_file", action="delete", file_id=gone_file["id"])
    await _ok(client, key, "manage_note", action="share", note_id=kept["id"])
    await _ok(client, key, "manage_note", action="delete", note_id=gone["id"])
    old = await _ok(
        client, key, "manage_note_group", action="create", name=f"{word}旧", parent_id=folder["id"]
    )
    await _ok(client, key, "manage_note_group", action="delete", group_id=old["id"], delete_notes=True)
    return SimpleNamespace(
        folder=folder["id"], sub=sub["id"], note=kept["id"], gone=gone["id"],
        file=file["id"], gone_file=gone_file["id"], old=old["id"], title=kept["title"],
    )


async def _space(client, headers) -> SimpleNamespace:
    """The Wiki is inside of an ordinary folder. Both parts link to each other."""
    key = await _key(client, headers)
    outer = await _ok(client, key, "manage_note_group", action="create", name=f"{NOTE}外层")
    root = await _ok(
        client, key, "manage_note_group", action="create", name=f"{WIKI}百科", parent_id=outer["id"]
    )
    await _ok(client, key, "manage_wiki", action="update_config", wiki_group_id=root["id"])
    base = await _ok(client, key, "manage_knowledge", action="create_base", name="资料")
    document = await _ok(
        client, key, "manage_knowledge", action="add_text", base_id=base["id"], title="来源", text="t"
    )
    notes = await _part(client, key, NOTE, outer, document["id"])
    wiki = await _part(client, key, WIKI, root, document["id"])
    for one, other in ((notes, wiki), (wiki, notes)):
        # By id, so that the text itself does not name the other part.
        await _ok(
            client, key, "manage_note", action="update", note_id=one.note,
            append_content=f"[[{other.note}]]",
        )
    return SimpleNamespace(key=key, notes=notes, wiki=wiki, outer=outer["id"], document=document["id"])


async def _read_everything(client, key: str, space: SimpleNamespace) -> dict[str, str]:
    calls: list[tuple[str, dict]] = [
        *(("list_notes", {"view": v, "include_groups": True}) for v in ("all", "ungrouped", "public_shares")),
        *(("list_notes", {"q": word}) for word in (NOTE, WIKI)),
        *(("list_notes", {"tag": word}) for word in (NOTE, WIKI)),
        ("list_files", {}), ("list_files", {"resource_type": "note"}),
        ("list_trash", {}), ("list_trash", {"resource_type": "note"}),
        ("list_trash", {"resource_type": "note_group"}), ("list_trash", {"resource_type": "file"}),
        *(("query_knowledge", {"view": v, "document_id": space.document}) for v in ("documents", "citations", "read")),
        *(("query_wiki", {"view": v}) for v in ("config", "lint", "automation")),
        ("list_todos", {}), ("query_tasks", {}), ("list_memories", {}), ("get_memory_context", {"query": "共同话题"}),
        ("list_people", {}),
    ]
    for word in (NOTE, WIKI, "共同话题"):
        calls += [("unified_search", {"query": word, "scope": s}) for s in ("all", "notes")]
    for part in (space.notes, space.wiki):
        calls += [
            ("get_note", {"note_id": part.note, "include_revisions": True}),
            ("list_files", {"file_id": part.file}),
            ("list_files", {"resource_type": "note", "resource_id": part.note}),
            ("list_people", {"resource_type": "note", "resource_id": part.note}),
        ]
        for folder in (part.folder, part.sub):
            calls += [
                ("list_notes", {"group_id": folder}),
                ("unified_search", {"query": "共同话题", "note_group_id": folder}),
                ("query_wiki", {"view": "lint", "group_id": folder}),
                ("list_people", {"resource_type": "note_group", "resource_id": folder}),
            ]
    seen = {}
    for tool, args in calls:
        content = (await _call(client, key, tool, **args))["content"]
        # What was asked for is part of some answers.
        seen[f"{tool} {args}"] = content[0]["text"].replace(f'"query":"{args.get("query")}"', "")
    for uri in ("meow://notes/tree", "meow://wiki/schema"):
        response = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": uri}},
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json, text/event-stream"},
        )
        seen[uri] = json.dumps(response.json(), ensure_ascii=False)
    return seen


async def test_nothing_of_the_other_part_can_be_read(client):
    headers, _ = await register_and_headers(client, "scopes", "scopes@example.com")
    space = await _space(client, headers)
    everything = await _read_everything(client, space.key, space)
    for hidden, shown, without in ((NOTE, WIKI, "notes"), (WIKI, NOTE, "wiki")):
        seen = await _read_everything(client, await _key(client, headers, _scopes(without=without)), space)
        assert {call for call, answer in seen.items() if hidden in answer} == set()
        # The filter is not simply hiding everything.
        reads = {call for call, answer in seen.items() if shown in answer}
        assert len(reads) >= 15, reads
        assert any("list_trash" in call for call in reads) and any("list_files {}" in call for call in reads)
        assert any("citations" in call for call in reads) and any("public_shares" in call for call in reads)
    assert any(NOTE in answer and WIKI in answer for answer in everything.values())

    # The link is there and not broken, but does not tell where it leads.
    key = await _key(client, headers, ["wiki:read"])
    links = (await _ok(client, key, "get_note", note_id=space.wiki.note))["links"]
    link = next(link for link in links["outlinks"] if link["target_type"] == "note")
    assert (link["is_broken"], link["target_note_id"], link["resolved_title"]) == (False, None, None)
    assert links["backlinks"] == []
    assert (await _ok(client, key, "query_wiki"))["broken_links"] == []


async def test_nothing_of_the_other_part_can_be_changed(client):
    headers, _ = await register_and_headers(client, "scopes", "scopes@example.com")
    space = await _space(client, headers)

    async def state() -> str:
        async with database.AsyncSessionLocal() as db:
            rows = [
                (await db.execute(text(f"SELECT {columns} FROM {table} ORDER BY id"))).all()
                for table, columns in (
                    ("notes", "id, title, content, group_id, version, deleted_at"),
                    ("note_groups", "id, name, parent_id, sort_order, deleted_at"),
                    ("file_assets", "id, deleted_at"),
                    ("note_shares", "id, is_enabled"),
                    ("resource_collaborators", "id"),
                    ("wiki_configs", "id, wiki_group_id, auto_wiki_compile"),
                )
            ]
            return repr(rows)

    before = await state()
    for without, own, other in (("notes", space.wiki, space.notes), ("wiki", space.notes, space.wiki)):
        key = await _key(client, headers, _scopes(without=without))
        revision = (await _ok(client, space.key, "get_note", note_id=other.note, include_revisions=True))["revisions"][0]
        note, folder = {"note_id": other.note}, {"group_id": other.sub}
        attempts: list[tuple[str, dict]] = [
            ("manage_note", {"action": "create", "title": "x", "group_id": other.folder}),
            ("manage_note", {"action": "update", **note, "title": "x"}),
            ("manage_note", {"action": "patch", **note, "old_text": "正文", "new_text": "x"}),
            ("manage_note", {"action": "restore_revision", **note, "revision_id": revision["id"]}),
            ("manage_note", {"action": "delete", **note}),
            ("manage_note", {"action": "restore", "note_id": other.gone}),
            ("manage_note", {"action": "share", **note}),
            ("manage_note", {"action": "unshare", **note}),
            # Across the border, in both directions.
            ("manage_note", {"action": "update", "note_id": own.note, "group_id": other.sub}),
            ("manage_note", {"action": "update", **note, "group_id": own.sub}),
            ("manage_note_group", {"action": "create", "name": "x", "parent_id": other.folder}),
            ("manage_note_group", {"action": "update", **folder, "name": "x"}),
            ("manage_note_group", {"action": "update", **folder, "parent_id": own.folder}),
            ("manage_note_group", {"action": "update", "group_id": own.sub, "parent_id": other.sub}),
            ("manage_note_group", {"action": "delete", **folder}),
            ("manage_note_group", {"action": "delete", **folder, "delete_notes": False}),
            ("manage_note_group", {"action": "restore", "group_id": other.old}),
            ("manage_file", {"action": "upload", "resource_type": "note", "resource_id": other.note, "filename": "a.txt", "text": "x"}),
            ("manage_file", {"action": "create_upload_url", "resource_type": "note", "resource_id": other.note}),
            ("manage_file", {"action": "delete", "file_id": other.file}),
            ("manage_file", {"action": "restore", "file_id": other.gone_file}),
            ("manage_collaborator", {"action": "set", "resource_type": "note", "resource_id": other.note, "user": "u"}),
            ("manage_collaborator", {"action": "set", "resource_type": "note_group", "resource_id": other.sub, "user": "u"}),
            ("manage_collaborator", {"action": "remove", "resource_type": "note", "resource_id": other.note, "user": "u"}),
        ]
        if without == "notes":
            attempts += [
                ("manage_note", {"action": "create", "title": "x"}),
                ("manage_note", {"action": "update", "note_id": own.note, "group_id": ""}),
                ("manage_note_group", {"action": "create", "name": "x"}),
                ("manage_note_group", {"action": "update", "group_id": own.sub, "parent_id": ""}),
                # Its notes would be put outside of all folders.
                ("manage_note_group", {"action": "delete", "group_id": own.folder, "delete_notes": False}),
                # Which folder is the Wiki decides what this key may read.
                ("manage_wiki", {"action": "update_config", "wiki_group_id": space.outer}),
                ("manage_wiki", {"action": "update_config", "wiki_group_id": ""}),
                ("manage_wiki", {"action": "update_config", "auto_wiki_compile": True}),
                ("manage_wiki", {"action": "create_entry", "title": "x", "content": "x", "topic_id": space.outer}),
            ]
        else:
            # The Wiki is in this folder, so that all of this would be done to the Wiki too.
            attempts += [
                ("manage_note_group", {"action": "delete", "group_id": space.outer, "delete_notes": False}),
                ("manage_note_group", {"action": "delete", "group_id": space.outer}),
                ("manage_note_group", {"action": "update", "group_id": space.outer, "parent_id": ""}),
                ("manage_collaborator", {"action": "set", "resource_type": "note_group", "resource_id": space.outer, "user": "u"}),
                ("manage_wiki", {"action": "create_entry", "title": "x", "content": "x"}),
            ]
        for tool, args in attempts:
            message = await _err(client, key, tool, **args)
            assert "Scope: " in message or "没有这个主题" in message, (tool, args, message)
            assert await state() == before, (tool, args)


async def test_each_key_does_its_own_work(client):
    headers, _ = await register_and_headers(client, "scopes", "scopes@example.com")
    space = await _space(client, headers)
    for scopes, own in ((["wiki:read", "wiki:write"], space.wiki), (["notes:read", "notes:write"], space.notes)):
        key = await _key(client, headers, scopes)
        note = {"note_id": own.note}
        await _ok(client, key, "manage_note", action="patch", **note, old_text="正文", new_text="新文")
        await _ok(client, key, "manage_note", action="update", **note, group_id=own.sub)
        await _ok(client, key, "manage_note", action="restore", note_id=own.gone)
        await _ok(client, key, "manage_note_group", action="update", group_id=own.sub, name="改名")
        await _ok(client, key, "manage_note_group", action="restore", group_id=own.old)
        link = await _ok(client, key, "manage_file", action="create_upload_url", resource_type="note", resource_id=own.note)
        sent = await client.post(link["upload_url"], files={"file": ("a.txt", b"x")})
        assert sent.status_code == 201, sent.text
        await _ok(client, key, "manage_file", action="delete", file_id=own.file)
        # What the services work out does not depend on what the key may see.
        links = (await _ok(client, space.key, "get_note", **note))["links"]["outlinks"]
        assert all(link["resolved_title"] for link in links)

    # A link for uploads is of no use once the note has left the part of the key.
    key = await _key(client, headers, ["wiki:read", "wiki:write"])
    link = await _ok(
        client, key, "manage_file", action="create_upload_url",
        resource_type="note", resource_id=space.wiki.note,
    )
    await _ok(client, space.key, "manage_note", action="update", note_id=space.wiki.note, group_id="")
    assert (await client.post(link["upload_url"], files={"file": ("a.txt", b"x")})).status_code == 403


async def test_a_deleted_topic_leaves_its_entries_in_the_wiki(client):
    headers, _ = await register_and_headers(client, "scopes", "scopes@example.com")
    key = await _key(client, headers, ["wiki:read", "wiki:write"])
    assert "还没有 Wiki 目录" in await _err(client, key, "query_wiki")
    first = await _ok(client, key, "manage_wiki", action="create_entry", title="甲", content="a")
    root = first["group_id"]
    topic = await _ok(client, key, "manage_note_group", action="create", name="主题", parent_id=root)
    entry = await _ok(
        client, key, "manage_wiki", action="create_entry", title="乙", content="b", topic_id=topic["id"]
    )

    async def index() -> str:
        pages = (await _ok(client, key, "list_notes", group_id=root))["items"]
        page = next(p for p in pages if p["title"] == "index")
        return (await _ok(client, key, "get_note", note_id=page["id"]))["content"]

    assert "## 主题" in await index()
    await _ok(client, key, "manage_note_group", action="delete", group_id=topic["id"], delete_notes=False)
    assert (await _ok(client, key, "get_note", note_id=entry["id"]))["group_id"] == root
    assert "## 主题" not in await index() and "[[乙]]" in await index()


async def test_shared_notes_are_ordinary_notes(client):
    headers_a, _, headers_b, bob = await _two_users(client)
    space = await _space(client, headers_a)
    sent = await client.post("/api/v1/friends/requests", json={"target": bob["email"]}, headers=headers_a)
    if sent.status_code >= 400:
        await _ok(client, space.key, "manage_friend", action="request", user=bob["email"])
    key_b = await _key(client, headers_b)
    request = (await _ok(client, key_b, "list_people"))["pending_requests"][0]
    await _ok(client, key_b, "manage_friend", action="accept", request_id=request["id"])
    await _ok(
        client, space.key, "manage_collaborator",
        action="set", resource_type="note_group", resource_id=space.wiki.folder, user=bob["email"],
    )
    # The Wiki of a friend is not one's own.
    notes_key = await _key(client, headers_b, ["notes:read"])
    wiki_key = await _key(client, headers_b, ["wiki:read"])
    assert (await _ok(client, notes_key, "get_note", note_id=space.wiki.note))["is_shared_with_me"]
    assert WIKI in json.dumps(await _ok(client, notes_key, "unified_search", query=WIKI, scope="notes"), ensure_ascii=False)
    assert "notes:read" in await _err(client, wiki_key, "get_note", note_id=space.wiki.note)
    assert (await _ok(client, wiki_key, "list_notes"))["items"] == []


async def test_tools_follow_the_scopes(client):
    headers, _ = await register_and_headers(client, "scopes", "scopes@example.com")

    async def tools(scopes: list[str]) -> set[str]:
        key = await _key(client, headers, scopes)
        response = await client.post(
            "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json, text/event-stream"},
        )
        return {tool["name"] for tool in response.json()["result"]["tools"]}

    shared = {"list_notes", "get_note", "manage_note", "manage_note_group"}
    wiki = await tools(["wiki:read", "wiki:write"])
    assert shared | {"query_wiki", "manage_wiki", "unified_search"} <= wiki
    notes = await tools(["notes:read", "notes:write"])
    assert shared <= notes and not {"query_wiki", "manage_wiki"} & notes
    assert not {"get_note", "query_wiki"} & await tools(["todos:read", "knowledge:read"])
    assert len(await mcp_server.list_tools()) == 27


async def test_older_keys_keep_their_access_once(client):
    headers, _ = await register_and_headers(client, "scopes", "scopes@example.com")
    for scopes in (["notes:read", "todos:read"], ["notes:read", "notes:write"], ["todos:read"]):
        await _key(client, headers, scopes)

    async def scopes() -> list[list[str]]:
        keys = (await client.get("/api/v1/mcp-keys", headers=headers)).json()
        return sorted(sorted(key["scopes"]) for key in keys)

    before = await scopes()
    async with database.engine.begin() as conn:
        # Nothing happens to keys that were made with the scopes as they are now.
        await conn.run_sync(split_note_scopes)
    assert await scopes() == before
    async with database.engine.begin() as conn:
        await conn.execute(text("ALTER TABLE mcp_api_keys DROP COLUMN scope_version"))
        await conn.run_sync(split_note_scopes)
        await conn.run_sync(split_note_scopes)
    assert await scopes() == [
        ["notes:read", "notes:write", "wiki:read", "wiki:write"],
        ["notes:read", "todos:read", "wiki:read"],
        ["todos:read"],
    ]
