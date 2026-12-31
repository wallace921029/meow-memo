"""Texts that are longer than what the model can take: nothing may be lost without a word."""

from __future__ import annotations

import json
import re

import httpx
import pytest
from sqlalchemy import select, update

from app.core import database
from app.models.models import LlmModel, User, WikiCompileJob
from app.services import knowledge_worker, llm_limits, wiki_compile, wiki_jobs, wiki_worker
from app.services import llm as llm_service
from app.services.source_parts import cut_part, heading_path, relevant_excerpt
from tests.conftest import register_and_headers

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("file_database")]

_CLIENT = httpx.AsyncClient
_FACT = re.compile(r"事实\d{4}")


def long_text(sections: int, *, start: int = 0) -> str:
    """About 260 tokens a section, each with a fact of its own."""
    return "\n\n".join(
        f"## 第 {i} 节\n\n事实{i:04d}：" + "这里说明了与它有关的背景和细节。" * 15
        for i in range(start, start + sections)
    )


class Provider:
    """A server with a real limit: it refuses, or cuts off, what is too long."""

    def __init__(self, monkeypatch, *, context: int = 32_000, words: str = "openai") -> None:
        self.context = context
        self.words = words
        self.requests: list[dict] = []
        self.refused = 0
        self.answer = self.compile
        self.finish = "stop"
        monkeypatch.setattr(
            llm_service.httpx,
            "AsyncClient",
            lambda **options: _CLIENT(transport=httpx.MockTransport(self.handle), **options),
        )

    async def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent = sum(llm_limits.count_tokens(json.dumps(m, ensure_ascii=False)) for m in body["messages"])
        if sent + body["max_tokens"] > self.context:
            self.refused += 1
            message = {
                "openai": f"This model's maximum context length is {self.context} tokens. However, you requested {sent}.",
                "vague": "Prompt 超长，请缩短后重试",
            }[self.words]
            return httpx.Response(400, json={"error": {"message": message}})
        self.requests.append(body)
        reply = self.answer(body["messages"])
        if isinstance(reply, httpx.Response):
            return reply
        message, finish = reply if isinstance(reply, tuple) else (reply, self.finish)
        if isinstance(message, str):
            message = {"role": "assistant", "content": message}
        choice = {"message": message, "finish_reason": finish}
        return httpx.Response(200, json={"choices": [choice], "usage": {"prompt_tokens": sent}})

    def compile(self, messages) -> str:
        number = len(self.requests)
        operation = {"action": "create", "title": f"词条{number}", "content": f"正文{number}"}
        return json.dumps({"operations": [operation]}, ensure_ascii=False)

    def sources(self) -> list[str]:
        """The part of each request that holds the sources."""
        prompts = [r["messages"][-1]["content"] for r in self.requests]
        return [p.split("## 本次待编译的原始资料")[1] for p in prompts if "待编译的原始资料" in p]

    def facts(self) -> list[str]:
        return [fact for source in self.sources() for fact in _FACT.findall(source)]


async def _account(client, name="long", **model) -> dict:
    headers, _ = await register_and_headers(client, name, f"{name}@example.com")
    body = {"provider": "bailian", "api_key": "sk-test-key-12345678", "model": "m", **model}
    resp = await client.post("/api/v1/settings/llm/models", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return headers


async def _note(client, headers, title: str, content: str, **fields) -> str:
    resp = await client.post(
        "/api/v1/notes", json={"title": title, "content": content, **fields}, headers=headers
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _document(client, headers, title: str, text: str) -> str:
    base = await client.post("/api/v1/knowledge/bases", json={"name": "库"}, headers=headers)
    resp = await client.post(
        "/api/v1/knowledge/documents/text",
        json={"base_id": base.json()["id"], "title": title, "text": text},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    while await knowledge_worker.process_next():
        pass
    return resp.json()["id"]


async def _step(client, headers, documents=(), notes=()):
    body = {"document_ids": list(documents), "note_ids": list(notes)}
    return await client.post("/api/v1/wiki/compile", json=body, headers=headers)


async def _compile(client, headers, documents=(), notes=()) -> list[dict]:
    """All steps, as the page takes them."""
    steps = []
    while documents or notes:
        resp = await _step(client, headers, documents, notes)
        assert resp.status_code == 200, resp.text
        steps.append(resp.json())
        documents, notes = steps[-1]["pending_document_ids"], steps[-1]["pending_note_ids"]
        assert steps[-1]["complete"] is not bool(documents or notes)
        assert len(steps) < 200
    return steps


async def _job(item_id: str) -> WikiCompileJob | None:
    async with database.AsyncSessionLocal() as db:
        return await db.scalar(select(WikiCompileJob).where(WikiCompileJob.item_id == item_id))


async def _model_row() -> LlmModel:
    async with database.AsyncSessionLocal() as db:
        return await db.scalar(select(LlmModel))


def _all_facts(count: int, start: int = 0) -> list[str]:
    return [f"事实{i:04d}" for i in range(start, start + count)]


# --- Cutting ---


async def test_parts_make_up_the_whole_text():
    texts = [
        long_text(300),
        "没有任何标点和换行的长文" * 5000,
        "word " * 40_000,
        "x" * 100_000,
        "行\n" * 30_000,
        "😀" * 9000,
    ]
    for text in texts:
        for size in (400, 3000, 18_000):
            position, parts = 0, []
            while position < len(text):
                end = cut_part(text, position, size)
                assert end > position
                parts.append(text[position:end])
                position = end
            assert "".join(parts) == text
            sizes = [llm_limits.count_tokens(part) for part in parts]
            assert max(sizes) <= size + 1
            # No tiny rest that would cost a request of its own.
            assert len(sizes) == 1 or min(sizes) > max(sizes) * 0.3


async def test_a_cut_is_made_at_a_heading():
    text = long_text(40)
    end = cut_part(text, 0, 3000)
    assert text[end:].startswith("## 第 ")
    code = "# 书\n\n## 一章\n\n```sh\n# 注释\n```\n\n### 一节\n\n正文"
    assert heading_path(code, len(code)) == ["书", "一章", "一节"]


async def test_an_excerpt_holds_what_the_subject_is_about():
    text = long_text(200)
    shown = relevant_excerpt(text, "关于事实0150的补充", 2000)
    assert "事实0150" in shown and "事实0000" in shown and "未显示" in shown
    assert llm_limits.count_tokens(shown) <= 2200


# --- Compiling ---


@pytest.mark.parametrize("words", ["openai", "vague"])
@pytest.mark.parametrize("context", [8_000, 32_000, 200_000])
async def test_every_part_of_a_long_document_is_read_once(client, monkeypatch, context, words):
    headers = await _account(client)
    document = await _document(client, headers, "长书", long_text(300))
    provider = Provider(monkeypatch, context=context, words=words)
    steps = await _compile(client, headers, [document])

    assert provider.facts() == _all_facts(300)
    assert len(steps) == len(provider.sources()) > 3
    done = [step["progress"][0]["parts_done"] for step in steps]
    assert done == list(range(1, len(steps) + 1))
    assert steps[-1]["progress"][0]["parts_total"] == len(steps)
    assert "第 2/" in provider.sources()[1]
    assert (await _job(document)).state == "done"
    if words == "openai" and context == 8_000:
        # What the provider said is remembered, so only the first request was in vain.
        assert provider.refused == 1
        assert (await _model_row()).detected_context_length == 8_000


async def test_short_sources_share_a_request_and_none_is_left_out(client, monkeypatch):
    headers = await _account(client)
    notes = [
        await _note(client, headers, f"笔记{i}", long_text(20, start=i * 20)) for i in range(8)
    ]
    empty = await _note(client, headers, "空的", "")
    provider = Provider(monkeypatch)
    steps = await _compile(client, headers, notes=[*notes, empty])
    assert sorted(provider.facts()) == _all_facts(160)
    assert 1 < len(steps) < 8
    assert steps[-1]["skipped_titles"] == ["空的"]
    # Kept, so that a later build knows that the note is done.
    assert (await _job(notes[0])).state == "done"
    assert await _job(empty) is None


async def test_a_stopped_run_goes_on_where_it_was(client, monkeypatch):
    headers = await _account(client)
    document = await _document(client, headers, "长书", long_text(200))
    provider = Provider(monkeypatch)

    def cite(messages):
        content = f"正文{len(provider.requests)} [[kb:{document}|长书]]"
        operation = {"action": "create", "title": f"词条{len(provider.requests)}", "content": content}
        return json.dumps({"operations": [operation]}, ensure_ascii=False)

    async def counts():
        status = (await client.get("/api/v1/wiki/automation", headers=headers)).json()
        return status["wiki_compiled_docs"], status["wiki_uncompiled_docs"]

    provider.answer = cite
    first = (await _step(client, headers, [document])).json()
    assert not first["complete"]
    assert await counts() == (0, 1)
    seen = len(provider.facts())

    provider.answer = lambda messages: httpx.Response(500, json={"error": {"message": "坏了"}})
    assert (await _step(client, headers, [document])).status_code == 502
    provider.requests.clear()
    provider.answer = cite
    await _compile(client, headers, [document])
    assert provider.facts() == _all_facts(200 - seen, start=seen)
    assert await counts() == (1, 0)

    # Asked for once more, all of it is compiled again.
    provider.requests.clear()
    await _compile(client, headers, [document])
    assert provider.facts() == _all_facts(200)


async def test_an_answer_that_is_cut_off_is_asked_for_in_smaller_parts(client, monkeypatch):
    headers = await _account(client)
    document = await _document(client, headers, "长书", long_text(60))
    provider = Provider(monkeypatch)

    def answer(messages):
        text = messages[-1]["content"].split("原始资料")[-1]
        if llm_limits.count_tokens(text) > 5000:
            return '{"operations": [{"action": "cre', "length"
        return provider.compile(messages)

    provider.answer = answer
    steps = await _compile(client, headers, [document])
    assert set(provider.facts()) == set(_all_facts(60))
    assert len(steps) >= 4


async def test_a_refused_part_does_not_stop_the_rest(client, monkeypatch):
    headers = await _account(client)
    document = await _document(client, headers, "长书", long_text(200))
    provider = Provider(monkeypatch)

    def answer(messages):
        if "事实0100" in messages[-1]["content"]:
            return httpx.Response(
                400, json={"error": {"message": "Input data may contain inappropriate content."}}
            )
        return provider.compile(messages)

    provider.answer = answer
    steps = await _compile(client, headers, [document])
    assert steps[-1]["progress"][0]["refused_parts"] == 1
    assert "事实0199" in provider.facts()
    log = (await client.get(f"/api/v1/notes/{steps[-1]['log_note_id']}", headers=headers)).json()
    assert "拒绝处理" in log["content"]


async def test_a_part_without_anything_worth_an_entry(client, monkeypatch):
    headers = await _account(client)
    document = await _document(client, headers, "长书", long_text(150))
    provider = Provider(monkeypatch)
    provider.answer = lambda messages: '{"operations": []}'
    assert (await _compile(client, headers, [document]))[-1]["complete"]
    # A short source is expected to give something.
    note = await _note(client, headers, "短", "一句话")
    assert (await _step(client, headers, notes=[note])).status_code == 502


async def test_more_than_eight_entries_and_the_same_title_twice(client, monkeypatch):
    headers = await _account(client)
    provider = Provider(monkeypatch)
    note = await _note(client, headers, "素材", "内容")
    titles = [f"词条{i}" for i in range(12)]

    def answer(messages):
        if '"operations"' not in messages[0]["content"]:
            return '{"entries": []}'
        operations = [{"action": "create", "title": t, "content": f"{t}的正文"} for t in titles]
        operations.append({"action": "create", "title": "词条0", "content": "另一段正文"})
        return json.dumps({"operations": operations}, ensure_ascii=False)

    provider.answer = answer
    [step] = await _compile(client, headers, notes=[note])
    assert [n["title"] for n in step["notes"]] == titles
    # The next run does not add them a second time.
    [again] = await _compile(client, headers, notes=[note])
    assert {n["action"] for n in again["notes"]} == {"unchanged"}


async def test_long_entries_are_merged_without_losing_text(client, monkeypatch):
    headers = await _account(client)
    group = await client.post("/api/v1/note-groups", json={"name": "Wiki"}, headers=headers)
    contents = [long_text(150, start=i * 200) for i in range(3)]
    entries = [
        await _note(client, headers, f"长词条{i}", text, group_id=group.json()["id"])
        for i, text in enumerate(contents)
    ]
    note = await _note(client, headers, "素材", "补充")
    provider = Provider(monkeypatch)

    def answer(messages):
        if '"operations"' in messages[0]["content"]:
            assert messages[-1]["content"].count("已很长") == 3
            operations = [
                {"action": "update", "note_id": e, "title": f"长词条{i}", "content": f"事实{i * 200 + 140:04d}有更新"}
                for i, e in enumerate(entries)
            ]
            return json.dumps({"operations": operations}, ensure_ascii=False)
        prompt = messages[-1]["content"]
        found = re.findall(r"note_id=(\S+) \| title=长词条(\d)", prompt)
        reply = []
        for note_id, i in found:
            old = f"事实{int(i) * 200 + 140:04d}："
            assert old in prompt  # Far from the beginning, but this is what the news is about.
            reply.append({"note_id": note_id, "edits": [{"old_text": old, "new_text": f"{old}（已更新）"}], "append": ""})
        return json.dumps({"entries": reply}, ensure_ascii=False)

    provider.answer = answer
    await _compile(client, headers, notes=[note])
    for i, (entry, text) in enumerate(zip(entries, contents)):
        after = (await client.get(f"/api/v1/notes/{entry}", headers=headers)).json()["content"]
        old = f"事实{i * 200 + 140:04d}："
        assert after == text.replace(old, f"{old}（已更新）")


async def test_a_model_that_is_too_small_is_told(client, monkeypatch):
    headers = await _account(client, context_length=2000)
    note = await _note(client, headers, "素材", long_text(5))
    provider = Provider(monkeypatch)
    resp = await _step(client, headers, notes=[note])
    assert resp.status_code == 400 and "上下文太小" in resp.json()["detail"]
    assert not provider.requests


# --- In the background ---


@pytest.fixture
def queue_only(monkeypatch):
    monkeypatch.setattr(wiki_worker, "_WORKERS_ACTIVE", True)
    monkeypatch.setattr(wiki_worker, "_wake_wiki_worker", lambda tenant_id: None)


async def _switch_on(client, headers) -> str:
    resp = await client.put("/api/v1/wiki/config", json={"auto_wiki_compile": True}, headers=headers)
    assert resp.status_code == 200, resp.text
    async with database.AsyncSessionLocal() as db:
        return await db.scalar(select(User.id))


async def _work(tenant_id: str) -> int:
    steps = 0
    while await wiki_worker._process_next(tenant_id, wiki_worker._WikiWorkerState()) == 0:
        steps += 1
        assert steps < 100
    return steps


async def test_long_and_short_documents_take_turns(client, monkeypatch, queue_only):
    headers = await _account(client)
    tenant_id = await _switch_on(client, headers)
    long = await _document(client, headers, "长书", long_text(300))
    short = await _document(client, headers, "短文", "短文的正文")
    provider = Provider(monkeypatch)
    state = wiki_worker._WikiWorkerState()
    await wiki_worker._process_next(tenant_id, state)
    job = await _job(long)
    assert (job.state, len(job.progress["marks"])) == ("waiting", 1)
    await wiki_worker._process_next(tenant_id, state)
    assert (await _job(short)).state == "done"
    await _work(tenant_id)
    assert (await _job(long)).state == "done"
    assert provider.facts() == _all_facts(300)


async def test_only_the_changed_end_of_a_long_note_is_compiled_again(client, monkeypatch, queue_only):
    headers = await _account(client)
    tenant_id = await _switch_on(client, headers)
    text = long_text(200)
    note = await _note(client, headers, "长笔记", text)
    provider = Provider(monkeypatch)
    await _work(tenant_id)
    assert provider.facts() == _all_facts(200)

    provider.requests.clear()
    changed = {"content": f"{text}\n\n{long_text(1, start=900)}"}
    await client.patch(f"/api/v1/notes/{note}", json=changed, headers=headers)
    await _work(tenant_id)
    assert provider.facts() == ["事实0900"]

    provider.requests.clear()
    changed = {"content": changed["content"].replace("事实0120", "事实0777")}
    await client.patch(f"/api/v1/notes/{note}", json=changed, headers=headers)
    await _work(tenant_id)
    facts = provider.facts()
    assert {"事实0777", "事实0900"} <= set(facts) and "事实0010" not in facts


async def test_a_very_long_document_waits_for_the_user(client, monkeypatch, queue_only):
    headers = await _account(client)
    tenant_id = await _switch_on(client, headers)
    monkeypatch.setattr(wiki_compile, "MAX_AUTOMATIC_PARTS", 3)
    start = await _document(client, headers, "巨著", long_text(300))
    skip = await _document(client, headers, "另一部", long_text(300))
    provider = Provider(monkeypatch)
    await _work(tenant_id)
    assert not provider.requests
    status = (await client.get("/api/v1/wiki/automation", headers=headers)).json()
    assert [(i["id"], i["title"]) for i in status["wiki_held_items"]] == [(start, "巨著"), (skip, "另一部")]
    assert status["wiki_held_items"][0]["parts"] > 3 and status["wiki_queue_pending"] == 0

    # Neither a restart nor another switch takes the decision.
    await _switch_on(client, headers)
    await wiki_worker._catch_up_after_start()
    await _work(tenant_id)
    assert not provider.requests

    for action, item in (("start", start), ("skip", skip)):
        resp = await client.post(
            "/api/v1/wiki/compile/held", json={"action": action, "ids": [item]}, headers=headers
        )
        assert resp.status_code == 200, resp.text
    assert resp.json()["wiki_held_items"] == []
    await _work(tenant_id)
    assert provider.facts() == _all_facts(300)
    assert (await _job(start)).state == (await _job(skip)).state == "done"


async def test_what_took_too_long_is_tried_in_smaller_parts(client, monkeypatch, queue_only):
    headers = await _account(client)
    tenant_id = await _switch_on(client, headers)
    document = await _document(client, headers, "长书", long_text(60))
    provider = Provider(monkeypatch)

    def answer(messages):
        if llm_limits.count_tokens(messages[-1]["content"]) > 6000:
            raise httpx.ReadTimeout("slow")
        return provider.compile(messages)

    provider.answer = answer
    for _ in range(8):
        await _work(tenant_id)
        async with database.AsyncSessionLocal() as db:
            await db.execute(update(WikiCompileJob).values(run_after=wiki_jobs.utcnow()))
            await db.commit()
    assert (await _job(document)).state == "done"


# --- Questions ---


async def _ask(client, headers, question="事实", **fields) -> dict:
    body = {"question": question, **fields}
    resp = await client.post("/api/v1/wiki/query", json=body, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def test_an_answer_that_was_cut_off_is_continued(client, monkeypatch):
    headers = await _account(client)
    await _note(client, headers, "笔记", "事实的内容")
    provider = Provider(monkeypatch)
    replies = [
        ("标题：答\n\n第一段说到这里就", "length"),
        ("说到这里就断了，第二段也没有", "length"),
        ("写完了。", "stop"),
    ]
    provider.answer = lambda messages: replies.pop(0)
    result = await _ask(client, headers)
    assert result["answer"] == "第一段说到这里就断了，第二段也没有写完了。"
    assert result["incomplete"] is False

    provider.answer = lambda messages: (f"第{len(provider.requests)}段。", "length")
    assert (await _ask(client, headers))["incomplete"] is True

    # Asked to go on, the model sees where a long answer ended.
    provider.requests.clear()
    provider.answer = lambda messages: "接着写"
    history = [{"question": "问", "answer": "开头" + "很长的回答。" * 2000 + "断在这里"}]
    await _ask(client, headers, "继续", history=history)
    earlier = provider.requests[0]["messages"][2]["content"]
    assert earlier.startswith("开头") and earlier.endswith("断在这里")


@pytest.mark.parametrize("known", [True, False])
@pytest.mark.parametrize("context", [6_000, 12_000, 32_000])
async def test_a_question_with_much_to_read_fits_the_model(client, monkeypatch, context, known):
    headers = await _account(client, **({"context_length": context} if known else {}))
    for i in range(10):
        await _note(client, headers, f"笔记{i}", long_text(80, start=i * 100))
    provider = Provider(monkeypatch, context=context)

    def answer(messages):
        rounds = sum(m["role"] == "tool" for m in messages)
        if "tools" not in provider.requests[-1] or provider.requests[-1].get("tool_choice") == "none":
            return "标题：完\n\n好了"
        call = {"name": "read_note", "arguments": json.dumps({"note": f"笔记{rounds % 10}", "start": rounds})}
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"id": f"c{rounds}", "type": "function", "function": call}],
        }

    provider.answer = answer
    history = [{"question": f"问{i}", "answer": "很长的回答。" * 900} for i in range(8)]
    result = await _ask(client, headers, history=history)
    assert result["answer"] == "好了"
    if known:
        assert provider.refused == 0


async def test_a_local_server_that_drops_text_is_noticed(client, monkeypatch):
    headers = await _account(client, provider="custom", base_url="http://127.0.0.1:9/v1")
    note = await _note(client, headers, "素材", long_text(60))
    provider = Provider(monkeypatch)
    handle = provider.handle

    async def silent(request):
        response = json.loads((await handle(request)).content)
        response["usage"]["prompt_tokens"] = min(response["usage"]["prompt_tokens"], 8192)
        return httpx.Response(200, json=response)

    provider.handle = silent
    monkeypatch.setattr(
        llm_service.httpx,
        "AsyncClient",
        lambda **options: _CLIENT(transport=httpx.MockTransport(silent), **options),
    )
    steps = await _compile(client, headers, notes=[note])
    assert len(steps) > 1 and (await _model_row()).detected_context_length == 8192


# --- Other uses of the model ---


async def test_the_check_of_a_large_wiki_reads_all_entries(client, monkeypatch):
    headers = await _account(client)
    group = await client.post("/api/v1/note-groups", json={"name": "Wiki"}, headers=headers)
    await client.put("/api/v1/wiki/config", json={"wiki_group_id": group.json()["id"]}, headers=headers)
    for i in range(12):
        size = 150 if i == 5 else 20
        await _note(client, headers, f"词条{i:02d}", long_text(size, start=i * 200), group_id=group.json()["id"])
    provider = Provider(monkeypatch)
    issue = {"title": "问题", "detail": "说明", "kind": "duplicate"}
    provider.answer = lambda messages: json.dumps({"issues": [issue]}, ensure_ascii=False)
    cursor, issues, steps = None, 0, 0
    while True:
        resp = await client.post(
            "/api/v1/wiki/lint", json={"use_llm": True, "cursor": cursor}, headers=headers
        )
        assert resp.status_code == 200, resp.text
        report = resp.json()
        issues += len(report["semantic_issues"])
        steps += 1
        if (cursor := report["next_cursor"]) is None:
            break
    assert (report["checked_entries"], report["total_entries"]) == (12, 12)
    assert issues == steps > 2
    read = {f for r in provider.requests for f in _FACT.findall(r["messages"][-1]["content"])}
    assert len(read) == 150 + 11 * 20


async def test_the_context_is_looked_up_and_can_be_set(client, monkeypatch):
    async def listed(db, row):
        return 64_000 if row.model == "m" else None

    monkeypatch.setattr(llm_service, "_ask_context_length", listed)
    headers = await _account(client)
    async with database.AsyncSessionLocal() as db:
        tenant_id = await db.scalar(select(User.id))
        assert (await llm_service.get_limits(db, tenant_id, output=6000)).context == 64_000
    [saved] = (await client.get("/api/v1/settings/llm", headers=headers)).json()["models"]
    assert (saved["context_length"], saved["detected_context_length"]) == (None, 64_000)
    body = {"provider": "bailian", "model": "other", "context_length": 16_000}
    resp = await client.put(f"/api/v1/settings/llm/models/{saved['id']}", json=body, headers=headers)
    assert (resp.json()["context_length"], resp.json()["detected_context_length"]) == (16_000, None)
    async with database.AsyncSessionLocal() as db:
        limits = await llm_service.get_limits(db, tenant_id, output=6000)
        assert (limits.context, limits.output) == (16_000, 4_000)


async def test_a_smaller_output_is_accepted(client, monkeypatch):
    headers = await _account(client)
    note = await _note(client, headers, "素材", "内容")
    provider = Provider(monkeypatch)
    handle = provider.handle

    async def limited(request):
        if json.loads(request.content)["max_tokens"] > 2000:
            return httpx.Response(400, json={"error": {"message": "Range of max_tokens should be [1, 2000]"}})
        return await handle(request)

    monkeypatch.setattr(
        llm_service.httpx,
        "AsyncClient",
        lambda **options: _CLIENT(transport=httpx.MockTransport(limited), **options),
    )
    await _compile(client, headers, notes=[note])
    assert provider.requests[0]["max_tokens"] == 2000


@pytest.mark.parametrize("place", ["answer", "choice"])
async def test_a_problem_reported_with_status_200(client, monkeypatch, place):
    headers = await _account(client, provider="openrouter")
    document = await _document(client, headers, "长书", long_text(60))
    provider = Provider(monkeypatch)
    handle = provider.handle

    async def answer(request):
        response = await handle(request)
        body = json.loads(request.content)
        # Otherwise the middle of the text would be left out without a word.
        assert body["plugins"] == [{"id": "context-compression", "enabled": False}]
        if llm_limits.count_tokens(body["messages"][-1]["content"]) < 6000:
            return response
        error = {"code": 400, "message": "maximum context length is 14000 tokens"}
        choice = {"message": {"content": "半句"}, "finish_reason": "error", "error": error}
        return httpx.Response(200, json={"error": error} if place == "answer" else {"choices": [choice]})

    monkeypatch.setattr(
        llm_service.httpx,
        "AsyncClient",
        lambda **options: _CLIENT(transport=httpx.MockTransport(answer), **options),
    )
    steps = await _compile(client, headers, [document])
    assert steps[-1]["complete"] and len(steps) > 1
    assert (await _model_row()).detected_context_length == 14_000
