"""Topics of the Wiki: groups below its folder, and sections of its table of contents."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core import database
from app.core.database import ensure_utc, utcnow
from app.models.models import WikiConfig
from app.services import llm as llm_service
from app.services import wiki_worker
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


def test_the_last_topic_leaves_a_flat_index():
    content = "# 总目录\n\n## 必读\n\n看这里\n\n## 编程\n\n- [[甲]] — 一\n- [[已删]] — 二\n"
    arranged = arrange_index(content, [_entry("甲", None)], [], ["编程"])
    assert arranged == "# 总目录\n\n- [[甲]] — 一\n- [[已删]] — 二\n\n## 必读\n\n看这里\n"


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
    llm = {"provider": "bailian", "api_key": "sk-test-key-12345678", "model": "m"}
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


def _numbers(model) -> dict[str, int]:
    """The numbers of the entries in the latest list for the model, by title."""
    lines = [line for line in model["prompts"][-1].splitlines() if line[:1].isdigit()]
    return {line.split(". ", 1)[1].split(" | ")[0]: int(line.split(". ")[0]) for line in lines}


async def _suggest(client, headers, model, *, topics=(), moves=None) -> dict[str, tuple]:
    """The current and proposed topics, for `moves` with titles by topic."""
    url = "/api/v1/wiki/topics/suggest"
    model["reply"] = {"topics": [], "moves": []}
    assert (await client.post(url, headers=headers)).status_code == 200
    numbers = _numbers(model)
    model["reply"] = {
        "topics": [{"from": old, "to": new} for old, new in topics],
        "moves": [
            {"topic": topic, "entries": [numbers.get(t, t) for t in titles]}
            for topic, titles in (moves or {}).items()
        ],
    }
    resp = await client.post(url, headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    model["suggestions"] = body["suggestions"]
    return {s["title"]: (s["current"], s["topic"]) for s in body["suggestions"]}


async def _assign(client, headers, notes, *, pinned=True, **topic_by_title) -> dict:
    assignments = [
        {"note_id": notes[title]["id"], "topic": topic, "pinned": pinned}
        for title, topic in topic_by_title.items()
    ]
    resp = await client.post(
        "/api/v1/wiki/topics/assign", json={"assignments": assignments}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_suggested_topics_change_nothing_until_assigned(client, model):
    headers = await _account(client, "suggest")
    await _compile(client, headers, model, _create("协程", "编程"))
    await _compile(client, headers, model, _create("手冲"), _create("装饰器"), _create("杂记"))
    suggested = await _suggest(
        client, headers, model, moves={"编程": ["装饰器", 99, "x"], "咖啡": ["手冲"], "未分类": ["杂记"]}
    )
    assert suggested == {"手冲": (None, "咖啡"), "装饰器": (None, "编程"), "杂记": (None, None)}
    topics, _ = await _wiki(client, headers)
    assert topics["手冲"] is None

    assignments = [{"note_id": s["note_id"], "topic": s["topic"]} for s in model["suggestions"]]
    resp = await client.post(
        "/api/v1/wiki/topics/assign",
        json={"assignments": assignments, "reviewed": True},
        headers=headers,
    )
    assert resp.json() == {"changed": 2}
    topics, _ = await _wiki(client, headers)
    assert topics == {"协程": "编程", "装饰器": "编程", "手冲": "咖啡", "杂记": None}


@pytest.mark.asyncio
async def test_topics_can_be_merged_renamed_and_split(client, model):
    headers = await _account(client, "dynamic")
    await _compile(
        client, headers, model,
        _create("协程", "Python"), _create("生命周期", "Rust"), _create("手冲", "生活"),
        _create("跑步", "生活"), _create("随想", "杂项"),
    )
    suggested = await _suggest(
        client, headers, model,
        topics=[("Python", "编程"), ("rust", "编程"), ("没有的", "x"), ("杂项", "")],
        moves={"咖啡": ["手冲"]},
    )
    assert suggested == {
        "协程": ("Python", "编程"), "生命周期": ("Rust", "编程"), "手冲": ("生活", "咖啡"),
    }
    _, notes = await _wiki(client, headers)
    await _assign(client, headers, notes, pinned=False, 协程="编程", 生命周期="编程", 手冲="咖啡")
    topics, _ = await _wiki(client, headers)
    assert topics == {
        "协程": "编程", "生命周期": "编程", "手冲": "咖啡", "跑步": "生活", "随想": "杂项",
    }
    # The topics without entries are gone, from the table of contents as well.
    groups = await client.get("/api/v1/note-groups", params={"wiki_only": True}, headers=headers)
    names = {g["name"] for g in groups.json()[0]["children"]}
    assert names == {"编程", "咖啡", "生活", "杂项"}
    index = await _index(client, headers)
    assert {line for line in index.splitlines() if line.startswith("## ")} == {
        "## 编程", "## 咖啡", "## 生活", "## 杂项",
    }


@pytest.mark.asyncio
async def test_entries_placed_by_hand_only_move_with_their_topic(client, model):
    headers = await _account(client, "pins")
    await _compile(client, headers, model, _create("协程", "编程"), _create("手冲", "编程"), _create("草稿"))
    _, notes = await _wiki(client, headers)
    await _assign(client, headers, notes, 协程="并发", 草稿=None)
    suggested = await _suggest(client, headers, model, moves={"编程": ["协程"], "咖啡": ["手冲"]})
    assert suggested == {"手冲": ("编程", "咖啡")}
    assert "协程 | 标签: 无 | 手动" in model["prompts"][-1]
    assert "草稿" not in model["prompts"][-1]
    assert await _suggest(client, headers, model, topics=[("并发", "编程")]) == {
        "协程": ("并发", "编程")
    }


@pytest.mark.asyncio
async def test_an_unusable_answer_is_an_error(client, model):
    headers = await _account(client, "broken")
    await _compile(client, headers, model, _create("协程"))
    model["reply"] = {"answer": "?"}
    resp = await client.post("/api/v1/wiki/topics/suggest", headers=headers)
    assert resp.status_code == 502


@pytest.mark.asyncio
async def test_delete_topic(client, model):
    headers = await _account(client, "delete")
    await _compile(client, headers, model, _create("协程", "编程"), _create("旧文", "编程"))
    _, notes = await _wiki(client, headers)
    await _assign(client, headers, notes, 协程="编程")
    await client.delete(f"/api/v1/notes/{notes['旧文']['id']}", headers=headers)
    url = f"/api/v1/wiki/topics/{notes['协程']['group_id']}"
    assert (await client.delete(url, headers=headers)).json() == {"changed": 1}
    assert (await client.delete(url, headers=headers)).status_code == 404
    entry = notes["协程"]
    assert (await _wiki(client, headers))[0] == {}
    index = await _index(client, headers)
    assert "编程" not in index and "协程" not in index
    trash = (await client.get("/api/v1/trash", headers=headers)).json()
    items = {i["title"]: i for i in (trash["items"] if isinstance(trash, dict) else trash)}
    assert set(items) == {"旧文", "协程", "编程"}

    async def restore(title: str) -> None:
        item = items[title]
        resp = await client.post(
            f"/api/v1/trash/{item['resource_type']}/{item['id']}/restore", headers=headers
        )
        assert resp.status_code in (200, 204), resp.text

    # Alone, an entry comes back to the Wiki. The topic brings what was deleted with it.
    await restore("旧文")
    assert (await _wiki(client, headers))[0] == {"旧文": None}
    await restore("编程")
    topics, notes = await _wiki(client, headers)
    assert topics == {"旧文": None, "协程": "编程"}
    assert notes["协程"]["id"] == entry["id"]
    index = await _index(client, headers)
    assert "## 编程" in index and index.count("[[协程]]") == 1


async def _next_run(value) -> None:
    async with database.AsyncSessionLocal() as db:
        await db.execute(update(WikiConfig).values(topics_next_at=value))
        await db.commit()


async def _config() -> WikiConfig:
    async with database.AsyncSessionLocal() as db:
        return await db.scalar(select(WikiConfig))


@pytest.mark.asyncio
async def test_topics_are_organized_every_day_if_there_is_something_new(client, model):
    headers = await _account(client, "daily")
    await _compile(client, headers, model, _create("协程", "编程"), _create("手冲"))
    run = wiki_worker._organize_due_accounts
    past = utcnow() - timedelta(minutes=1)
    count = len(model["prompts"])
    model["reply"] = {"topics": [{"from": "编程", "to": "软件"}], "moves": [{"topic": "咖啡", "entries": [1]}]}
    await _next_run(past)
    await run()
    assert len(model["prompts"]) == count, "it is switched off"

    config = {"auto_wiki_organize": True}
    out = await client.put("/api/v1/wiki/config", json=config, headers=headers)
    assert out.json()["auto_wiki_organize"] is True
    await run()
    assert len(model["prompts"]) == count + 1
    topics, notes = await _wiki(client, headers)
    assert topics == {"协程": "软件", "手冲": "咖啡"}
    log = await client.get(f"/api/v1/notes/{notes['log']['id']}", headers=headers)
    assert "[[手冲]] → 咖啡" in log.json()["content"]
    assert ensure_utc((await _config()).topics_next_at) > utcnow() + timedelta(hours=23)
    status = await client.get("/api/v1/wiki/automation", headers=headers)
    assert status.json()["wiki_organized_at"]

    await run()
    await _next_run(past)
    await run()
    assert len(model["prompts"]) == count + 1, "nothing is new"

    await _compile(client, headers, model, _create("跑步"))
    count = len(model["prompts"])
    model["reply"] = {"oops": 1}
    await _next_run(past)
    await run()
    await run()
    assert len(model["prompts"]) == count + 1, "a failure is not tried again at once"
    assert ensure_utc((await _config()).topics_next_at) < utcnow() + timedelta(hours=7)

    # An account from before this feature starts a day later.
    await _next_run(None)
    await run()
    assert len(model["prompts"]) == count + 1
    assert ensure_utc((await _config()).topics_next_at) > utcnow() + timedelta(hours=23)


@pytest.mark.asyncio
async def test_a_move_of_the_user_during_the_daily_run_wins(client, model, monkeypatch):
    headers = await _account(client, "race")
    await _compile(client, headers, model, _create("协程", "编程"), _create("手冲", "编程"))
    _, notes = await _wiki(client, headers)

    async def move_meanwhile(db, tenant_id, messages, **kwargs):
        await _assign(client, headers, notes, 协程="并发")
        return json.dumps({"topics": [{"from": "编程", "to": "软件"}], "moves": []})

    monkeypatch.setattr(llm_service, "chat_completion", move_meanwhile)
    await client.put("/api/v1/wiki/config", json={"auto_wiki_organize": True}, headers=headers)
    await wiki_worker._organize_due_accounts()
    topics, _ = await _wiki(client, headers)
    assert topics == {"协程": "并发", "手冲": "软件"}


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
