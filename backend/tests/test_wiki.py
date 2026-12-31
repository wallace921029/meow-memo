"""Tests for LLM Wiki: wikilinks, KB citations, revisions, surgical patch, LLM config, Wiki engine, and MCP."""

from __future__ import annotations

import json

import pytest

from app.core.security import VALID_MCP_SCOPES
from app.services import llm as llm_service
from app.services.wiki_links import extract_wikilinks
from tests.conftest import register_and_headers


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
            "provider": "openai",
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
        return json.dumps(
            {
                "suggested_title": "SQLite 并发排查清单",
                "answer": f"避免跨协程复用 AsyncSession [[FastAPI 异步最佳实践]]，出处 [[kb:{doc['id']}|FastAPI 并发实践]]。",
            },
            ensure_ascii=False,
        )

    monkeypatch.setattr(llm_service, "chat_completion", fake_chat_completion)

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
    assert auto_before["auto_embedding"] is True
    assert auto_before["auto_wiki_compile"] is False
    assert auto_before["has_active_llm"] is True

    updated_cfg = (
        await client.put(
            "/api/v1/wiki/config",
            json={"auto_embedding": False, "auto_wiki_compile": True},
            headers=headers,
        )
    ).json()
    assert updated_cfg["auto_embedding"] is False
    assert updated_cfg["auto_wiki_compile"] is True

    auto_after = (await client.get("/api/v1/wiki/automation", headers=headers)).json()
    assert auto_after["auto_embedding"] is False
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
