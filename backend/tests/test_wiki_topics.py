"""Topics of the Wiki: groups below its folder, and sections of its table of contents."""

from __future__ import annotations

import json

import pytest

from app.services import llm as llm_service
from app.services.wiki_topics import IndexEntry, arrange_index
from tests.conftest import register_and_headers


def _entry(title: str, topic: str | None, summary: str | None = None) -> IndexEntry:
    return IndexEntry(title, topic, summary)


def test_flat_index_is_divided_into_topics():
    content = "# Wiki 总目录\n\n- [[甲]] — 一\n- [[乙]] — 二\n  补充说明\n- [[丙]] — 三\n"
    entries = [_entry("甲", "编程"), _entry("乙", "咖啡"), _entry("丙", None)]
    arranged = arrange_index(content, entries, ["编程", "咖啡"])
    assert arranged == (
        "# Wiki 总目录\n\n- [[丙]] — 三\n\n"
        "## 编程\n\n- [[甲]] — 一\n\n"
        "## 咖啡\n\n- [[乙]] — 二\n  补充说明\n"
    )
    assert arrange_index(arranged, entries, ["编程", "咖啡"]) == arranged


def test_moved_entries_leave_no_empty_section():
    content = "# 总目录\n\n## 编程\n\n- [[甲]] — 一\n\n## 咖啡\n\n- [[乙]] — 二\n"
    arranged = arrange_index(content, [_entry("甲", "咖啡"), _entry("乙", "咖啡")], ["编程", "咖啡"])
    assert arranged == "# 总目录\n\n## 咖啡\n\n- [[乙]] — 二\n- [[甲]] — 一\n"
    arranged = arrange_index(content, [_entry("甲", None)], ["编程", "咖啡"])
    assert arranged == "# 总目录\n\n## 咖啡\n\n- [[乙]] — 二\n\n## 未分类\n\n- [[甲]] — 一\n"


def test_text_and_sections_of_the_user_stay():
    content = "# 总目录\n\n我的说明\n\n## 必读\n\n- [[甲]] — 一\n\n## 编程\n\n关于代码。\n\n- [[乙]] — 二\n"
    entries = [_entry("甲", "编程"), _entry("乙", "咖啡"), _entry("丁", "编程"), _entry("戊", "编程", "五")]
    assert arrange_index(content, entries, ["编程", "咖啡"]) == (
        "# 总目录\n\n我的说明\n\n## 必读\n\n- [[甲]] — 一\n\n"
        "## 编程\n\n关于代码。\n- [[戊]] — 五\n\n## 咖啡\n\n- [[乙]] — 二\n"
    )


def test_index_without_topics_stays_flat():
    content = "# 总目录\n\n- [[甲]] — 一\n"
    entries = [_entry("甲", None, "新"), _entry("乙", None, "二")]
    assert arrange_index(content, entries, []) == "# 总目录\n\n- [[甲]] — 一\n- [[乙]] — 二\n"


@pytest.fixture
def model(monkeypatch):
    """Answers with `model["reply"]` and keeps the prompts."""
    state: dict = {"prompts": [], "reply": {}}

    async def complete(db, tenant_id, messages, **kwargs):
        state["prompts"].append(messages[-1]["content"])
        return json.dumps(state["reply"], ensure_ascii=False)

    monkeypatch.setattr(llm_service, "chat_completion", complete)
    return state


async def _account(client, username: str) -> dict[str, str]:
    headers, _ = await register_and_headers(client, username, f"{username}@example.com")
    llm = {"provider": "openai", "api_key": "sk-test-key-12345678", "model": "m"}
    resp = await client.post("/api/v1/settings/llm/models", json=llm, headers=headers)
    assert resp.status_code == 201, resp.text
    return headers


async def _compile(client, headers, model, *operations: dict) -> dict:
    source = await client.post(
        "/api/v1/notes", json={"title": "素材", "content": "资料"}, headers=headers
    )
    model["reply"] = {"summary": "s", "operations": list(operations)}
    resp = await client.post(
        "/api/v1/wiki/compile", json={"note_ids": [source.json()["id"]]}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _create(title: str, topic: str | None = None, **fields) -> dict:
    return {"action": "create", "title": title, "content": f"{title}的正文", "topic": topic, **fields}


async def _wiki(client, headers) -> tuple[dict[str, str | None], dict[str, dict]]:
    """The topic of each entry, and the entries by title."""
    groups = await client.get(
        "/api/v1/note-groups", params={"wiki_only": True}, headers=headers
    )
    names = {g["id"]: g["name"] for g in groups.json()[0]["children"]}
    notes = await client.get("/api/v1/notes", params={"wiki_only": True}, headers=headers)
    by_title = {n["title"]: n for n in notes.json()}
    topics = {t: names.get(n["group_id"]) for t, n in by_title.items() if t not in ("index", "log")}
    return topics, by_title


async def _index(client, headers) -> str:
    _, notes = await _wiki(client, headers)
    note = await client.get(f"/api/v1/notes/{notes['index']['id']}", headers=headers)
    return note.json()["content"].split("# Wiki 总目录")[1].strip()


@pytest.mark.asyncio
async def test_compile_sorts_new_entries_and_reuses_topics(client, model):
    headers = await _account(client, "topics")
    await _compile(client, headers, model, _create("协程", "Python 编程"), _create("随想"))
    assert "（还没有主题）" in model["prompts"][-1]
    await _compile(client, headers, model, _create("装饰器", " python  编程"), _create("手冲", "咖啡"))
    assert "- Python 编程（1 篇）" in model["prompts"][-1]
    topics, _ = await _wiki(client, headers)
    assert topics == {"协程": "Python 编程", "随想": None, "装饰器": "Python 编程", "手冲": "咖啡"}
    assert await _index(client, headers) == (
        "## Python 编程\n\n- [[协程]] — Wiki 词条\n- [[装饰器]] — Wiki 词条\n\n"
        "## 未分类\n\n- [[随想]] — Wiki 词条\n\n## 咖啡\n\n- [[手冲]] — Wiki 词条"
    )


@pytest.mark.asyncio
async def test_an_entry_sorted_by_hand_stays_there(client, model):
    headers = await _account(client, "manual")
    await _compile(client, headers, model, _create("协程", "编程"))
    _, notes = await _wiki(client, headers)
    before = notes["协程"]
    resp = await client.post(
        "/api/v1/wiki/topics/assign",
        json={"assignments": [{"note_id": before["id"], "topic": "并发"}]},
        headers=headers,
    )
    assert resp.json() == {"changed": 1}
    topics, notes = await _wiki(client, headers)
    assert topics == {"协程": "并发"}
    assert notes["协程"]["updated_at"] == before["updated_at"]
    assert await _index(client, headers) == "## 并发\n\n- [[协程]] — Wiki 词条"

    update = {"action": "update", "note_id": before["id"], "title": "协程", "content": "更多", "topic": "编程"}
    await _compile(client, headers, model, update)
    topics, _ = await _wiki(client, headers)
    assert topics == {"协程": "并发"}


@pytest.mark.asyncio
async def test_suggested_topics_change_nothing_until_assigned(client, model):
    headers = await _account(client, "suggest")
    await _compile(client, headers, model, _create("协程", "编程"))
    await _compile(client, headers, model, _create("手冲"), _create("装饰器"), _create("杂记"))
    _, notes = await _wiki(client, headers)
    # The entries are numbered from the latest to the oldest.
    listing = model_numbers = {}
    model["reply"] = {"topics": [{"name": "x", "entries": [1]}]}
    await client.post("/api/v1/wiki/topics/suggest", headers=headers)
    for line in model["prompts"][-1].split("## 待归类词条\n")[1].splitlines():
        number, rest = line.split(". ", 1)
        listing[rest.split(" | ")[0]] = int(number)
    assert set(listing) == {"手冲", "装饰器", "杂记"}
    model["reply"] = {
        "topics": [
            {"name": "编程", "entries": [model_numbers["装饰器"], 99]},
            {"name": "咖啡", "entries": [str(model_numbers["手冲"]), "x"]},
            {"name": "未分类", "entries": [model_numbers["杂记"]]},
        ]
    }
    resp = await client.post("/api/v1/wiki/topics/suggest", headers=headers)
    body = resp.json()
    assert body["remaining"] == 0
    assert {s["title"]: s["topic"] for s in body["suggestions"]} == {
        "手冲": "咖啡", "装饰器": "编程", "杂记": None,
    }
    topics, _ = await _wiki(client, headers)
    assert topics["手冲"] is None

    resp = await client.post(
        "/api/v1/wiki/topics/assign",
        json={
            "assignments": [
                {"note_id": s["note_id"], "topic": s["topic"]} for s in body["suggestions"]
            ]
        },
        headers=headers,
    )
    assert resp.json() == {"changed": 2}
    topics, _ = await _wiki(client, headers)
    assert topics == {"协程": "编程", "装饰器": "编程", "手冲": "咖啡", "杂记": None}


@pytest.mark.asyncio
async def test_rename_topic(client, model):
    headers = await _account(client, "rename")
    await _compile(client, headers, model, _create("协程", "编程"), _create("手冲", "咖啡"))
    _, notes = await _wiki(client, headers)
    url = f"/api/v1/wiki/topics/{notes['协程']['group_id']}"
    assert (await client.patch(url, json={"name": "咖啡"}, headers=headers)).status_code == 409
    resp = await client.patch(url, json={"name": "软件开发"}, headers=headers)
    assert resp.json() == {"changed": 1}
    topics, _ = await _wiki(client, headers)
    assert topics["协程"] == "软件开发"
    assert "## 软件开发\n\n- [[协程]]" in await _index(client, headers)
    assert "## 编程" not in await _index(client, headers)
    # The Wiki folder itself is no topic.
    url = f"/api/v1/wiki/topics/{notes['index']['group_id']}"
    assert (await client.patch(url, json={"name": "x"}, headers=headers)).status_code == 404


@pytest.mark.asyncio
async def test_topics_of_another_account_are_out_of_reach(client, model):
    from tests.conftest import new_invite_code

    headers = await _account(client, "first")
    await _compile(client, headers, model, _create("协程", "编程"))
    _, notes = await _wiki(client, headers)
    code = await new_invite_code(client, headers)
    other, _ = await register_and_headers(client, "second", "second@example.com", invite_code=code)
    await client.post("/api/v1/note-groups", json={"name": "Wiki"}, headers=other)
    group = (await client.get("/api/v1/note-groups", headers=other)).json()[0]
    await client.put("/api/v1/wiki/config", json={"wiki_group_id": group["id"]}, headers=other)
    resp = await client.post(
        "/api/v1/wiki/topics/assign",
        json={"assignments": [{"note_id": notes["协程"]["id"], "topic": "偷走"}]},
        headers=other,
    )
    assert resp.status_code == 404
    url = f"/api/v1/wiki/topics/{notes['协程']['group_id']}"
    assert (await client.patch(url, json={"name": "x"}, headers=other)).status_code == 404
