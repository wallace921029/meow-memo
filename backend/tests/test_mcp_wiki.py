"""What an external agent needs to keep the Wiki, and what its key does not let it see."""

from __future__ import annotations

import json

import pytest

from app.mcp.server import MAX_NOTE_CHUNK_CHARS, NOTE_CHUNK_CHARS, mcp_server
from app.services import knowledge_worker, wiki_compile, wiki_worker
from app.services import llm as llm_service
from tests.conftest import register_and_headers
from tests.test_long_sources import _account, _switch_on, _work, long_text
from tests.test_long_sources import queue_only as queue_only
from tests.test_mcp_alignment import _err, _key, _ok

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("file_database")]


async def _setup(client):
    headers, _ = await register_and_headers(client, "agent", "agent@example.com")
    return headers, await _key(client, headers)


async def _document(client, key, title: str, text: str) -> str:
    base = await _ok(client, key, "manage_knowledge", action="create_base", name="资料")
    document = await _ok(
        client, key, "manage_knowledge",
        action="add_text", base_id=base["id"], title=title, text=text,
    )
    while await knowledge_worker.process_next():
        pass
    return document["id"]


async def test_agents_write_the_wiki_without_the_built_in_model(client, monkeypatch):
    async def no_model(*args, **kwargs):
        raise AssertionError("the built-in model was called")

    monkeypatch.setattr(llm_service, "chat_completion", no_model)
    monkeypatch.setattr(llm_service, "chat_with_tools", no_model)
    headers, key = await _setup(client)
    document = await _document(client, key, "水温指南", "浅烘用 93 度。")

    tools = {t.name: t.input_schema["properties"] for t in await mcp_server.list_tools()}
    assert set(tools["query_wiki"]) == {"view", "group_id"}
    assert not {"compile", "start_held", "skip_held"} & set(tools["manage_wiki"]["action"]["enum"])

    # No Wiki yet: the first entry brings the folder, the index and the log.
    first = await _ok(
        client, key, "manage_wiki", action="create_entry", title="手冲水温", tags=["咖啡"],
        summary="不同烘焙度\n的水温", content=f"浅烘 93 度，见 [[kb:{document}|水温指南]]。",
    )
    assert first["tags"] == ["咖啡"] and "status: wiki" in first["content"]
    config = await _ok(client, key, "query_wiki", view="config")
    root = config["wiki_group_id"]
    assert root == first["group_id"] and "[[kb:" in config["effective_schema"]

    topic = await _ok(
        client, key, "manage_note_group", action="create", name="冲煮", parent_id=root
    )
    second = await _ok(
        client, key, "manage_wiki", action="create_entry", title="研磨度",
        topic_id=topic["id"], content="与 [[手冲水温]] 一起调整。",
    )
    assert second["group_id"] == topic["id"]

    # Both are in the one index and log of the Wiki, not in pages of the topic.
    pages = (await _ok(client, key, "list_notes", group_id=root))["items"]
    by_title = {page["title"]: page["id"] for page in pages}
    assert set(by_title) == {"index", "log", "手冲水温"}
    index = (await _ok(client, key, "get_note", note_id=by_title["index"]))["content"]
    assert "不同烘焙度 的水温" in index
    assert index.index("## 冲煮") < index.index("[[研磨度]]")
    log = (await _ok(client, key, "get_note", note_id=by_title["log"]))["content"]
    assert "[[手冲水温]]" in log and "[[研磨度]]" in log

    report = await _ok(client, key, "query_wiki")
    assert report["uncompiled_documents"] == [] and report["broken_links"] == []
    assert not {"semantic_issues", "next_cursor"} & set(report)

    # Topics are subfolders, and a search in the Wiki covers them.
    found = await _ok(client, key, "unified_search", query="手冲水温", note_group_id=root)
    assert {"手冲水温", "研磨度"} <= {hit["title"] for hit in found["hits"]}
    found = await _ok(client, key, "unified_search", query="手冲水温", note_group_id=topic["id"])
    assert [hit["title"] for hit in found["hits"]] == ["研磨度"]

    entry = {"action": "create_entry", "content": "x"}
    assert first["id"] in await _err(client, key, "manage_wiki", **entry, title=" 手冲水温 ")
    assert "系统页面" in await _err(client, key, "manage_wiki", **entry, title="Index")
    other = await _ok(client, key, "manage_note_group", action="create", name="日记")
    assert "主题" in await _err(
        client, key, "manage_wiki", **entry, title="新", topic_id=other["id"]
    )


async def test_an_agent_settles_a_document_that_waits_for_the_user(client, monkeypatch, queue_only):
    headers = await _account(client)
    key = await _key(client, headers)
    tenant_id = await _switch_on(client, headers)
    monkeypatch.setattr(wiki_compile, "MAX_AUTOMATIC_PARTS", 3)
    document = await _document(client, key, "巨著", long_text(300))
    await _work(tenant_id)
    status = await _ok(client, key, "query_wiki", view="automation")
    assert [item["id"] for item in status["wiki_held_items"]] == [document]

    done = {"action": "mark_compiled", "document_ids": [document]}
    assert "巨著" in await _err(client, key, "manage_wiki", **done)
    await _ok(
        client, key, "manage_wiki",
        action="create_entry", title="巨著摘要", content=f"见 [[kb:{document}|巨著]]",
    )
    report = await _ok(client, key, "query_wiki")
    assert [d["document_id"] for d in report["uncompiled_documents"]] == [document]

    wiki_key = await _key(client, headers, ["wiki:read", "wiki:write"])
    assert "knowledge:read" in await _err(client, wiki_key, "manage_wiki", **done)
    await _ok(client, key, "manage_wiki", **done)
    assert (await _ok(client, key, "query_wiki"))["uncompiled_documents"] == []
    status = await _ok(client, key, "query_wiki", view="automation")
    assert status["wiki_held_items"] == []
    # A restart does not bring it back.
    await wiki_worker._catch_up_after_start()
    await _work(tenant_id)
    status = await _ok(client, key, "query_wiki", view="automation")
    assert status["wiki_held_items"] == [] and status["wiki_queue_pending"] == 0
    assert "不存在" in await _err(
        client, key, "manage_wiki", action="mark_compiled", document_ids=["nope"]
    )


async def test_a_key_for_notes_does_not_show_documents(client):
    headers, key = await _setup(client)
    document = await _document(client, key, "机密标题", "绝密口令")
    note = await _ok(
        client, key, "manage_note", action="create", title="N", content=f"[[kb:{document}|资料]]"
    )
    await _document(client, key, "机密标题二", "别的内容")

    async def seen(with_key: str) -> str:
        results = [await _ok(client, with_key, "get_note", note_id=note["id"])]
        for view in ("config", "lint", "automation"):
            results.append(await _ok(client, with_key, "query_wiki", view=view))
        return json.dumps(results, ensure_ascii=False)

    assert "机密标题" in await seen(key)
    limited = await seen(await _key(client, headers, ["notes:read", "wiki:read"]))
    assert "机密" not in limited and "资料" in limited


async def test_long_notes_are_read_in_parts(client):
    _, key = await _setup(client)
    text = "".join(f"第{i}行\n" for i in range(9000))
    note = await _ok(client, key, "manage_note", action="create", title="长", content=text)
    assert len(note["content"]) == NOTE_CHUNK_CHARS and "content_notice" in note

    read, start = "", 0
    while start is not None:
        part = await _ok(client, key, "get_note", note_id=note["id"], start=start)
        read, start = read + part["content"], part["content_range"]["next_start"]
    assert read == text

    whole = await _ok(
        client, key, "get_note", note_id=note["id"], max_chars=MAX_NOTE_CHUNK_CHARS
    )
    assert whole["content"] == text and "content_range" not in whole
    beyond = await _ok(client, key, "get_note", note_id=note["id"], start=10**9)
    assert beyond["content"] == "" and beyond["content_range"]["next_start"] is None
    # Editing works on the whole text, not on the part that was returned.
    await _ok(
        client, key, "manage_note",
        action="patch", note_id=note["id"], old_text="第8999行", new_text="结尾",
    )
    whole = await _ok(
        client, key, "get_note", note_id=note["id"], max_chars=MAX_NOTE_CHUNK_CHARS
    )
    assert whole["content"] == text.replace("第8999行", "结尾")


async def test_updating_a_chat_model_keeps_its_settings(client):
    headers, key = await _setup(client)
    saved = (
        await client.post(
            "/api/v1/settings/llm/models",
            json={
                "provider": "custom", "base_url": "http://127.0.0.1:9/v1", "model": "a",
                "temperature": 0.3, "top_p": 0.8, "max_tokens": 900,
                "timeout_seconds": 60, "context_length": 16000,
            },
            headers=headers,
        )
    ).json()
    changed = await _ok(
        client, key, "manage_account",
        action="update_llm_model", embedding_model_id=saved["id"], model="b",
    )
    assert changed["model"] == "b"
    for name in ("temperature", "top_p", "max_tokens", "timeout_seconds", "context_length"):
        assert changed[name] == saved[name], name
