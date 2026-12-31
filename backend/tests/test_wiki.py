"""Tests for LLM Wiki: wikilinks, KB citations, revisions, surgical patch, LLM config, Wiki engine, and MCP."""

from __future__ import annotations

import json

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.core import database
from app.core.security import VALID_MCP_SCOPES
from app.models.models import EmbeddingChunk
from app.services import embedding as embedding_service
from app.services import knowledge_worker
from app.services import llm as llm_service
from app.services.wiki_links import extract_wikilinks
from tests.conftest import register_and_headers, turn_on_vectors


def test_extract_wikilinks_ignores_code_and_parses_kb():
    md = (
        "参考 [[水温控制]] 和 [[耶加雪菲|浅烘豆]]，来源见 [[kb:doc-1|水温指南]]。\n"
        "行内代码 `[[不应解析]]` 与代码块：\n"
        "```\n[[代码块内不解析]]\n[[kb:ignored]]\n```\n"
    )
    links = extract_wikilinks(md)
    assert [(l.target_type, l.target_ref, l.display_text) for l in links] == [
        ("note", "水温控制", None),
        ("note", "耶加雪菲", "浅烘豆"),
        ("knowledge", "doc-1", "水温指南"),
    ]


async def test_wikilinks_backlinks_citations_revisions_and_patch(client):
    headers, _ = await register_and_headers(client, "wikier", "wikier@example.com")

    # 1. Create a knowledge base & text document
    base_res = await client.post(
        "/api/v1/knowledge/bases", json={"name": "手冲咖啡"}, headers=headers
    )
    assert base_res.status_code == 201
    base_id = base_res.json()["id"]

    doc_res = await client.post(
        "/api/v1/knowledge/documents/text",
        json={
            "base_id": base_id,
            "title": "手冲水温指南",
            "text": "浅烘豆建议 90°C 水温，深烘豆建议 86°C 水温。",
        },
        headers=headers,
    )
    assert doc_res.status_code == 201
    doc_id = doc_res.json()["id"]

    # 2. Create Note A referencing Note B (not yet created -> broken) and KB doc
    note_a_res = await client.post(
        "/api/v1/notes",
        json={
            "title": "耶加雪菲",
            "content": f"参考 [[水温控制]]，原文出处 [[kb:{doc_id}|水温指南]]。",
        },
        headers=headers,
    )
    assert note_a_res.status_code == 201
    note_a = note_a_res.json()

    links_a = (await client.get(f"/api/v1/notes/{note_a['id']}/links", headers=headers)).json()
    assert len(links_a["cited_sources"]) == 1
    assert links_a["cited_sources"][0]["document_id"] == doc_id
    broken_before = [l for l in links_a["outlinks"] if l["target_type"] == "note" and l["is_broken"]]
    assert len(broken_before) == 1
    assert broken_before[0]["target_ref"] == "水温控制"

    # Knowledge doc reverse citation
    cites = (
        await client.get(f"/api/v1/knowledge/documents/{doc_id}/citations", headers=headers)
    ).json()
    assert [c["note_id"] for c in cites] == [note_a["id"]]

    # 3. Create missing Note B -> broken link auto-heals!
    note_b_res = await client.post(
        "/api/v1/notes",
        json={"title": "水温控制", "content": "浅烘 90°C，详见 [[耶加雪菲]]。"},
        headers=headers,
    )
    assert note_b_res.status_code == 201
    note_b = note_b_res.json()

    links_b = (await client.get(f"/api/v1/notes/{note_b['id']}/links", headers=headers)).json()
    assert [bl["note_id"] for bl in links_b["backlinks"]] == [note_a["id"]]

    links_a_after = (
        await client.get(f"/api/v1/notes/{note_a['id']}/links", headers=headers)
    ).json()
    assert not any(l["is_broken"] for l in links_a_after["outlinks"])

    # 4. Surgical patch creates a revision snapshot
    patch_bad = await client.post(
        f"/api/v1/notes/{note_b['id']}/patch",
        json={"old_text": "不存在的片段", "new_text": "x"},
        headers=headers,
    )
    assert patch_bad.status_code == 400

    patch_ok = await client.post(
        f"/api/v1/notes/{note_b['id']}/patch",
        json={
            "old_text": "浅烘 90°C",
            "new_text": "浅烘 90°C~92°C",
            "change_summary": "微调浅烘水温区间",
        },
        headers=headers,
    )
    assert patch_ok.status_code == 200
    assert "浅烘 90°C~92°C" in patch_ok.json()["content"]
    assert patch_ok.json()["version"] == 2

    revs = (
        await client.get(f"/api/v1/notes/{note_b['id']}/revisions", headers=headers)
    ).json()
    assert len(revs) == 1
    assert revs[0]["version"] == 1
    assert "浅烘 90°C，" in revs[0]["content"]
    assert revs[0]["change_summary"] == "微调浅烘水温区间"

    # 5. Restore revision v1 -> content restored and v2 saved as snapshot
    restored = await client.post(
        f"/api/v1/notes/{note_b['id']}/revisions/{revs[0]['id']}/restore",
        headers=headers,
    )
    assert restored.status_code == 200
    assert "浅烘 90°C，" in restored.json()["content"]
    revs_after = (
        await client.get(f"/api/v1/notes/{note_b['id']}/revisions", headers=headers)
    ).json()
    assert len(revs_after) == 2
    assert revs_after[0]["change_source"] == "restore"


async def test_llm_config_and_wiki_compile_query_lint_and_mcp(client, monkeypatch):
    headers, _ = await register_and_headers(client, "alice_wiki", "alice_wiki@example.com")

    # 1. Configure an LLM model
    llm_res = await client.post(
        "/api/v1/settings/llm/models",
        json={
            "provider": "bailian",
            "api_key": "sk-test-key-12345678",
            "model": "gpt-4.1-mini",
        },
        headers=headers,
    )
    assert llm_res.status_code == 201
    model_data = llm_res.json()
    assert model_data["is_active"] is True
    assert model_data["api_key_hint"] == "sk-t...5678"

    # 2. Add a knowledge document to compile
    base_id = (
        await client.post("/api/v1/knowledge/bases", json={"name": "研发资料"}, headers=headers)
    ).json()["id"]
    doc = (
        await client.post(
            "/api/v1/knowledge/documents/text",
            json={
                "base_id": base_id,
                "title": "FastAPI 并发实践",
                "text": "AsyncSession 不应跨协程共享，SQLite 推荐启用 WAL 模式。",
            },
            headers=headers,
        )
    ).json()

    # Mock LLM completion for compile & query
    async def fake_chat_completion(db, tenant_id, messages, **kwargs):
        sys_msg = messages[0]["content"]
        if "operations" in sys_msg:
            return json.dumps(
                {
                    "summary": "提炼了 FastAPI 异步数据库并发实践词条",
                    "operations": [
                        {
                            "action": "create",
                            "note_id": None,
                            "title": "FastAPI 异步最佳实践",
                            "tags": ["fastapi", "sqlite"],
                            "content": (
                                "---\ntags:\n  - fastapi\nstatus: wiki\n---\n\n"
                                f"核心要点：AsyncSession 不可跨协程共享 [[kb:{doc['id']}|FastAPI 并发实践]]，"
                                "延伸阅读 [[SQLite WAL 模式]]。"
                            ),
                            "summary": "AsyncSession 并发隔离与 WAL 模式建议",
                        }
                    ],
                    "index_entries": [
                        {"title": "FastAPI 异步最佳实践", "one_liner": "AsyncSession 与 WAL 模式"}
                    ],
                },
                ensure_ascii=False,
            )
        raise AssertionError("not a question")

    async def fake_answer(db, tenant_id, messages, tools, **kwargs):
        return llm_service.ChatReply(
            text="标题：SQLite 并发排查清单\n\n避免跨协程复用 AsyncSession [[FastAPI 异步最佳实践]]，"
            f"出处 [[kb:{doc['id']}|FastAPI 并发实践]]。"
        )

    monkeypatch.setattr(llm_service, "chat_completion", fake_chat_completion)
    monkeypatch.setattr(llm_service, "chat_with_tools", fake_answer)

    # 3. Compile into Wiki
    comp = await client.post(
        "/api/v1/wiki/compile",
        json={"document_ids": [doc["id"]]},
        headers=headers,
    )
    assert comp.status_code == 200, comp.text
    comp_data = comp.json()
    assert len(comp_data["notes"]) == 1
    assert comp_data["notes"][0]["title"] == "FastAPI 异步最佳实践"
    assert comp_data["index_note_id"]
    assert comp_data["log_note_id"]

    # 4. Lint detects broken link [[SQLite WAL 模式]] and 0 uncompiled docs
    lint = (await client.get("/api/v1/wiki/lint", headers=headers)).json()
    assert lint["stats"]["broken_link_count"] == 1
    assert lint["broken_links"][0]["target_ref"] == "SQLite WAL 模式"
    assert lint["stats"]["cited_document_count"] == 1

    # 5. Query Wiki & save answer back to Wiki
    qres = await client.post(
        "/api/v1/wiki/query",
        json={"question": "FastAPI 用 SQLite 要注意什么？"},
        headers=headers,
    )
    assert qres.status_code == 200
    qdata = qres.json()
    assert qdata["suggested_title"] == "SQLite 并发排查清单"
    assert len(qdata["cited_documents"]) == 1

    saved = await client.post(
        "/api/v1/wiki/save-answer",
        json={"title": qdata["suggested_title"], "content": qdata["answer"]},
        headers=headers,
    )
    assert saved.status_code == 201
    assert saved.json()["title"] == "SQLite 并发排查清单"

    # 6. Verify MCP tools & meow://wiki/schema resource
    key_res = await client.post(
        "/api/v1/mcp-keys",
        json={"name": "WikiAgent", "scopes": list(VALID_MCP_SCOPES)},
        headers=headers,
    )
    raw_key = key_res.json()["raw_key"]
    mcp_headers = {
        "Authorization": f"Bearer {raw_key}",
        "Accept": "application/json, text/event-stream",
    }

    wiki_cfg_res = await client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "query_wiki", "arguments": {"view": "config"}},
        },
        headers=mcp_headers,
    )
    assert wiki_cfg_res.status_code == 200
    cfg_payload = json.loads(wiki_cfg_res.json()["result"]["content"][0]["text"])
    assert cfg_payload["has_active_llm"] is True
    assert "[[kb:" in cfg_payload["effective_schema"]

    schema_res = await client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "resources/read",
            "params": {"uri": "meow://wiki/schema"},
        },
        headers=mcp_headers,
    )
    assert schema_res.status_code == 200
    schema_text = schema_res.json()["result"]["contents"][0]["text"]
    assert "Meow Memo LLM Wiki" in schema_text

    # 7. Automation toggles (auto_embedding & auto_wiki_compile)
    auto_before = (await client.get("/api/v1/wiki/automation", headers=headers)).json()
    assert auto_before["auto_embedding"] is False
    assert auto_before["auto_wiki_compile"] is False
    assert auto_before["has_active_llm"] is True

    updated_cfg = (
        await client.put(
            "/api/v1/wiki/config",
            json={"auto_embedding": True, "auto_wiki_compile": True},
            headers=headers,
        )
    ).json()
    assert updated_cfg["auto_embedding"] is True
    assert updated_cfg["auto_wiki_compile"] is True

    auto_after = (await client.get("/api/v1/wiki/automation", headers=headers)).json()
    assert auto_after["auto_embedding"] is True
    assert auto_after["auto_wiki_compile"] is True

    # 8. Standalone Wiki vs Notes isolation filters (exclude_wiki & wiki_only) + citation is_wiki
    raw_note_res = await client.post(
        "/api/v1/notes",
        json={
            "title": "手写随笔",
            "content": f"这是一篇手写普通笔记，引用 [[kb:{doc['id']}|FastAPI 并发实践]]。",
        },
        headers=headers,
    )
    assert raw_note_res.status_code == 201

    raw_notes = (
        await client.get("/api/v1/notes", params={"exclude_wiki": True}, headers=headers)
    ).json()
    wiki_notes = (
        await client.get("/api/v1/notes", params={"wiki_only": True}, headers=headers)
    ).json()
    raw_titles = {n["title"] for n in raw_notes}
    wiki_titles = {n["title"] for n in wiki_notes}
    assert "手写随笔" in raw_titles
    assert "FastAPI 异步最佳实践" not in raw_titles
    assert "index" not in raw_titles
    assert "FastAPI 异步最佳实践" in wiki_titles
    assert "index" in wiki_titles
    assert "手写随笔" not in wiki_titles

    raw_groups = (
        await client.get("/api/v1/note-groups", params={"exclude_wiki": True}, headers=headers)
    ).json()
    wiki_groups = (
        await client.get("/api/v1/note-groups", params={"wiki_only": True}, headers=headers)
    ).json()
    assert all(g["name"] != "Wiki" for g in raw_groups)
    assert any(g["name"] == "Wiki" for g in wiki_groups)

    cites_after = (
        await client.get(f"/api/v1/knowledge/documents/{doc['id']}/citations", headers=headers)
    ).json()
    cite_by_title = {c["title"]: c["is_wiki"] for c in cites_after}
    assert cite_by_title["手写随笔"] is False
    assert cite_by_title["FastAPI 异步最佳实践"] is True


EMBEDDING_MODEL = {
    "provider": "openrouter", "api_key": "sk-or-v1-abc", "model": "openai/text-embedding-3-small"
}


async def _setup_wiki(client, monkeypatch, username: str, *, embedding: bool = True):
    """An account with models that answer locally. Returns the headers, prompts and embedded texts."""
    headers, _ = await register_and_headers(client, username, f"{username}@example.com")
    prompts: list[str] = []
    embedded: list[str] = []

    async def by_topic(target, texts, timeout=12.0):
        embedded.extend(texts)
        return [[1.0, 0.0] if "咖啡" in text else [0.0, 1.0] for text in texts]

    async def complete(db, tenant_id, messages, **kwargs):
        prompts.append(messages[-1]["content"])
        operation = {"action": "create", "title": "新词条", "content": "关于数据库的正文"}
        return json.dumps({"summary": "s", "operations": [operation]}, ensure_ascii=False)

    monkeypatch.setattr(embedding_service, "fetch_embeddings", by_topic)
    async def answer(db, tenant_id, messages, tools, **kwargs):
        prompts.append(messages[-1]["content"])
        return llm_service.ChatReply(text="标题：答\n\n答案")

    monkeypatch.setattr(llm_service, "chat_completion", complete)
    monkeypatch.setattr(llm_service, "chat_with_tools", answer)
    llm = {"provider": "bailian", "api_key": "sk-test-key-12345678", "model": "m"}
    resp = await client.post("/api/v1/settings/llm/models", json=llm, headers=headers)
    assert resp.status_code == 201, resp.text
    if embedding:
        await turn_on_vectors(client, headers)
        resp = await client.post(
            "/api/v1/settings/embedding/models", json=EMBEDDING_MODEL, headers=headers
        )
        assert resp.status_code == 201, resp.text
    return headers, prompts, embedded


async def _add_note(client, headers, title: str, content: str, **fields) -> dict:
    body = {"title": title, "content": content, **fields}
    resp = await client.post("/api/v1/notes", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _compile(client, headers, **sources) -> dict:
    resp = await client.post("/api/v1/wiki/compile", json=sources, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def test_wiki_index_and_log_are_not_embedded_or_retrieved(client, monkeypatch):
    headers, prompts, embedded = await _setup_wiki(client, monkeypatch, "sys_pages")
    source = await _add_note(client, headers, "素材", "关于数据库的素材")
    compiled = await _compile(client, headers, note_ids=[source["id"]])

    # Only the source and the new entry have vectors.
    assert not any("总目录" in text or "变更日志" in text for text in embedded)
    for key in ("index_note_id", "log_note_id"):
        page = (await client.get(f"/api/v1/notes/{compiled[key]}", headers=headers)).json()
        assert page["embedding_status"] == "disabled"
    overview = (await client.get("/api/v1/settings/embedding", headers=headers)).json()
    assert (overview["indexed_count"], overview["indexable_count"]) == (2, 2)

    # The index names every entry, but does not take the place of one in an answer.
    resp = await client.post("/api/v1/wiki/query", json={"question": "新词条"}, headers=headers)
    assert resp.status_code == 200
    assert "[[新词条]]\n" in prompts[-1]
    assert "Wiki 总目录" not in prompts[-1] and "Wiki 变更日志" not in prompts[-1]

    # A global search still finds the page by its name.
    found = await client.post(
        "/api/v1/search", json={"query": "index", "scope": "notes"}, headers=headers
    )
    assert compiled["index_note_id"] in [hit["id"] for hit in found.json()["hits"]]

    # An ordinary note may have the same title.
    ordinary = await _add_note(client, headers, "index", "数据库索引的笔记")
    assert ordinary["embedding_status"] == "indexed"


async def test_untagged_index_loses_its_vectors_with_the_next_compile(client, monkeypatch):
    headers, _, _ = await _setup_wiki(client, monkeypatch, "old_index")
    source = await _add_note(client, headers, "素材", "关于数据库的素材")
    group = await client.post("/api/v1/note-groups", json={"name": "Wiki"}, headers=headers)
    index = await _add_note(
        client, headers, "index", "手工目录", group_id=group.json()["id"], tags=["目录"]
    )
    assert index["embedding_status"] == "indexed"

    compiled = await _compile(client, headers, note_ids=[source["id"]])
    assert compiled["index_note_id"] == index["id"]
    page = (await client.get(f"/api/v1/notes/{index['id']}", headers=headers)).json()
    assert page["embedding_status"] == "disabled"
    assert page["tags"] == ["目录", "wiki-index"]
    async with database.AsyncSessionLocal() as db:
        left = select(func.count()).where(EmbeddingChunk.target_id == index["id"])
        assert await db.scalar(left) == 0


@pytest.mark.parametrize("source_kind", ["note", "document"])
async def test_compile_shows_related_entries_of_a_large_wiki(client, monkeypatch, source_kind):
    headers, prompts, _ = await _setup_wiki(client, monkeypatch, f"large_{source_kind}")
    group = await client.post("/api/v1/note-groups", json={"name": "Wiki"}, headers=headers)
    group_id = group.json()["id"]
    # The oldest entry is the only one about the topic of the source.
    await _add_note(client, headers, "手冲参数", "咖啡的水温与粉水比", group_id=group_id)
    for i in range(45):
        await _add_note(client, headers, f"条目{i:02d}", "关于数据库", group_id=group_id)

    if source_kind == "note":
        source = await _add_note(client, headers, "素材", "新买的咖啡豆")
        await _compile(client, headers, note_ids=[source["id"]])
    else:
        base = await client.post(
            "/api/v1/knowledge/bases", json={"name": "资料"}, headers=headers
        )
        document = await client.post(
            "/api/v1/knowledge/documents/text",
            json={"base_id": base.json()["id"], "title": "素材", "text": "新买的咖啡豆"},
            headers=headers,
        )
        while await knowledge_worker.process_next():
            pass
        await _compile(client, headers, document_ids=[document.json()["id"]])

    catalog = prompts[-1].split("## 本次待编译的原始资料")[0]
    assert catalog.count("- id=") == 40
    assert "title=手冲参数" in catalog
    # The other places go to the latest entries.
    assert "title=条目44" in catalog and "title=条目00" not in catalog


async def test_compile_without_vectors_shows_named_and_recent_entries(client, monkeypatch):
    headers, prompts, _ = await _setup_wiki(client, monkeypatch, "no_vectors", embedding=False)
    group = await client.post("/api/v1/note-groups", json={"name": "Wiki"}, headers=headers)
    group_id = group.json()["id"]
    for title in ("手冲参数", "未提到的旧词条"):
        await _add_note(client, headers, title, "正文", group_id=group_id)
    for i in range(45):
        await _add_note(client, headers, f"条目{i:02d}", "关于数据库", group_id=group_id)
    source = await _add_note(client, headers, "素材", "补充手冲参数的内容")
    await _compile(client, headers, note_ids=[source["id"]])

    catalog = prompts[-1].split("## 本次待编译的原始资料")[0]
    assert catalog.count("- id=") == 40
    assert "title=手冲参数" in catalog and "title=条目44" in catalog
    assert "未提到的旧词条" not in catalog


# --- Merging into existing entries -------------------------------------------

LONG_ENTRY = (
    "---\ntags:\n  - coffee\nstatus: wiki\n---\n\n# 手冲参数\n\n"
    + "这是开头的概述。" * 30
    + "\n\n## 水温\n\n浅烘豆建议 90°C [[kb:old|旧指南]]。\n\n## 水质\n\n结尾处的旧事实：TDS 约 150。\n"
)


async def _update_entry(client, monkeypatch, username: str, merge_reply, *, before_reply=None):
    """Compile a source into LONG_ENTRY. Returns the response, the entry before and after, and
    the merge prompt."""
    headers, _, _ = await _setup_wiki(client, monkeypatch, username, embedding=False)
    group = await client.post("/api/v1/note-groups", json={"name": "Wiki"}, headers=headers)
    entry = await _add_note(
        client, headers, "手冲参数", LONG_ENTRY, group_id=group.json()["id"], tags=["我的标签"]
    )
    source = await _add_note(client, headers, "素材", "浅烘豆 92°C 更好，闷蒸 30 秒")
    merge_prompts: list[str] = []

    async def complete(db, tenant_id, messages, **kwargs):
        if '"operations"' in messages[0]["content"]:
            operation = {
                "action": "update", "note_id": entry["id"], "title": "手冲参数",
                "tags": ["手冲"], "content": "浅烘豆 92°C 更好；闷蒸 30 秒 [[素材]]",
            }
            return json.dumps({"summary": "s", "operations": [operation]}, ensure_ascii=False)
        merge_prompts.append(messages[-1]["content"])
        if before_reply:
            await before_reply(headers, entry)
        if not isinstance(merge_reply, dict):
            return merge_reply
        reply = {"entries": [{"note_id": entry["id"], **merge_reply}]}
        return json.dumps(reply, ensure_ascii=False)

    monkeypatch.setattr(llm_service, "chat_completion", complete)
    resp = await client.post(
        "/api/v1/wiki/compile", json={"note_ids": [source["id"]]}, headers=headers
    )
    after = (await client.get(f"/api/v1/notes/{entry['id']}", headers=headers)).json()
    return resp, entry, after, merge_prompts[0]


async def test_updating_an_entry_changes_only_the_edited_parts(client, monkeypatch):
    old = "浅烘豆建议 90°C [[kb:old|旧指南]]。"
    new = "浅烘豆建议 90~92°C [[kb:old|旧指南]] [[素材]]。"
    reply = {
        "edits": [{"old_text": old, "new_text": new}],
        "append": "## 闷蒸\n\n30 秒 [[素材]]\n\n```\nbloom = 30\n```",
    }
    resp, _, after, prompt = await _update_entry(client, monkeypatch, "merge_ok", reply)
    assert resp.status_code == 200, resp.text
    assert [n["action"] for n in resp.json()["notes"]] == ["updated"]
    # The model reads the end of the entry too, not only the excerpt of the catalog.
    assert "TDS 约 150" in prompt and "闷蒸 30 秒" in prompt
    assert after["content"] == f"{LONG_ENTRY.replace(old, new)}\n{reply['append']}\n"
    assert set(after["tags"]) == {"我的标签", "coffee", "手冲"}


@pytest.mark.parametrize(
    ("name", "reply", "added"),
    [
        ("broken_json", '{"entries": [{"note_id": "', "闷蒸 30 秒 [[素材]]"),
        ("other_entry", '{"entries": []}', "闷蒸 30 秒 [[素材]]"),
        ("no_match", {"edits": [{"old_text": "原文没有", "new_text": "新事实"}]}, "新事实"),
        ("ambiguous", {"edits": [{"old_text": "这是开头的概述。", "new_text": "新事实更多"}]}, "新事实"),
        ("shortened", {"edits": [{"old_text": LONG_ENTRY, "new_text": "新事实"}]}, "新事实"),
    ],
)
async def test_unusable_edits_keep_the_entry_and_the_new_text(
    client, monkeypatch, name, reply, added
):
    resp, _, after, _ = await _update_entry(client, monkeypatch, name, reply)
    assert resp.status_code == 200, resp.text
    kept = LONG_ENTRY.rstrip()
    assert after["content"].startswith(kept)
    assert added in after["content"][len(kept):]


async def test_a_deletion_leaves_the_text_alone(client, monkeypatch):
    reply = {"edits": [{"old_text": "TDS 约 150", "new_text": ""}], "append": ""}
    resp, _, after, _ = await _update_entry(client, monkeypatch, "deletion", reply)
    assert resp.status_code == 200, resp.text
    assert after["content"] == LONG_ENTRY


async def test_an_edit_made_during_the_merge_is_kept(client, monkeypatch):
    async def edit(headers, entry):
        body = {"content": LONG_ENTRY + "\n用户刚写的一段\n"}
        resp = await client.patch(f"/api/v1/notes/{entry['id']}", json=body, headers=headers)
        assert resp.status_code == 200, resp.text

    resp, _, after, _ = await _update_entry(
        client, monkeypatch, "concurrent", {"append": "闷蒸 30 秒"}, before_reply=edit
    )
    assert resp.status_code == 200, resp.text
    assert after["content"] == LONG_ENTRY + "\n用户刚写的一段\n\n闷蒸 30 秒\n"


async def test_a_failed_merge_request_writes_nothing(client, monkeypatch):
    async def fail(headers, entry):
        raise HTTPException(status_code=502, detail="服务商不可用")

    resp, entry, after, _ = await _update_entry(
        client, monkeypatch, "merge_down", {}, before_reply=fail
    )
    assert resp.status_code == 502
    assert (after["content"], after["version"]) == (LONG_ENTRY, entry["version"])


async def test_an_entry_without_news_is_not_written(client, monkeypatch):
    headers, _, _ = await _setup_wiki(client, monkeypatch, "no_news", embedding=False)
    group = await client.post("/api/v1/note-groups", json={"name": "Wiki"}, headers=headers)
    entry = await _add_note(client, headers, "词条", "已有事实", group_id=group.json()["id"])
    source = await _add_note(client, headers, "素材", "已有事实")

    async def complete(db, tenant_id, messages, **kwargs):
        if '"operations"' in messages[0]["content"]:
            operation = {"action": "update", "title": "词条", "content": "已有事实"}
            return json.dumps({"operations": [operation]}, ensure_ascii=False)
        return json.dumps({"entries": [{"note_id": entry["id"], "edits": [], "append": ""}]})

    monkeypatch.setattr(llm_service, "chat_completion", complete)
    compiled = await _compile(client, headers, note_ids=[source["id"]])
    assert [n["action"] for n in compiled["notes"]] == ["unchanged"]
    after = (await client.get(f"/api/v1/notes/{entry['id']}", headers=headers)).json()
    assert after["version"] == entry["version"]
