"""Questions to the Wiki: what the model sees, the tools it may use, and the web."""

from __future__ import annotations

import json

import httpx
import pytest

from app.services import knowledge_worker, wiki_ask
from app.services import llm as llm_service
from app.services.document_text import DocumentText, Passage
from tests.conftest import register_and_headers
from tests.test_friends_and_collaboration import _setup_two_friends

QUERY = "/api/v1/wiki/query"


class Provider:
    """Stands for the provider: answers with the prepared messages and keeps the requests."""

    def __init__(self, monkeypatch, *replies) -> None:
        self.replies = list(replies)
        self.requests: list[dict] = []
        monkeypatch.setattr(llm_service, "_request_completion", self.answer)

    async def answer(self, target, messages, **options):
        self.requests.append({"messages": [dict(m) for m in messages], **options})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            reply = reply(messages)
        return reply if isinstance(reply, tuple) else (reply, {})

    def prompt(self, index: int = 0) -> str:
        return self.requests[index]["messages"][-1]["content"]

    def results(self, index: int = -1) -> list[str]:
        return [m["content"] for m in self.requests[index]["messages"] if m["role"] == "tool"]


def says(text: str) -> dict:
    return {"role": "assistant", "content": text}


def calls(*tools: tuple[str, dict], **extra) -> dict:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"c{i}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
            for i, (name, arguments) in enumerate(tools)
        ],
        **extra,
    }


async def _account(client, name: str, *, provider: str = "openrouter") -> dict:
    headers, _ = await register_and_headers(client, name, f"{name}@example.com")
    await _use_model(client, headers, provider)
    return headers


async def _use_model(client, headers, provider: str = "openrouter") -> None:
    model = {"provider": provider, "api_key": "sk-test-key-12345678", "model": "m"}
    resp = await client.post("/api/v1/settings/llm/models", json=model, headers=headers)
    assert resp.status_code == 201, resp.text


async def _note(client, headers, title: str, content: str, **fields) -> dict:
    resp = await client.post(
        "/api/v1/notes", json={"title": title, "content": content, **fields}, headers=headers
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _document(client, headers, title: str, text: str) -> str:
    base = await client.post("/api/v1/knowledge/bases", json={"name": "库"}, headers=headers)
    resp = await client.post(
        "/api/v1/knowledge/documents/text",
        json={"base_id": base.json()["id"], "title": title, "text": text},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _ask(client, headers, question: str, **fields) -> dict:
    resp = await client.post(QUERY, json={"question": question, **fields}, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


FILLER = "这一段讲的是园艺和天气，与问题无关。\n" * 400


async def test_the_part_that_matches_is_shown_wherever_it_is(client, monkeypatch):
    headers = await _account(client, "deep")
    await _note(client, headers, "长笔记", FILLER + "浅烘豆的水温建议九十二度。\n" + FILLER)
    await _document(client, headers, "长文档", FILLER + "\n\n浅烘豆的研磨度建议偏细。\n\n" + FILLER)
    provider = Provider(monkeypatch, says("标题：浅烘\n\n见 [[长笔记]]。"))

    # In Chinese the question has no spaces, and there is no embedding model.
    result = await _ask(client, headers, "请问浅烘豆的水温和研磨度应该是多少？")

    assert "水温建议九十二度" in provider.prompt()
    assert "研磨度建议偏细" in provider.prompt()
    assert len(provider.prompt()) < 9000
    assert result["suggested_title"] == "浅烘" and result["answer"] == "见 [[长笔记]]。"
    assert [n["title"] for n in result["cited_notes"]] == ["长笔记"]
    assert result["steps"] == [
        {
            "id": 0,
            "kind": "search",
            "label": "请问浅烘豆的水温和研磨度应该是多少？",
            "status": "done",
            "found": 2,
        }
    ]


async def test_a_question_in_chinese_finds_notes_in_the_global_search(client):
    headers = await _account(client, "global")
    note = await _note(client, headers, "手冲", FILLER + "浅烘豆的水温建议九十二度。")
    await _note(client, headers, "园艺", FILLER)
    resp = await client.post(
        "/api/v1/search", json={"query": "浅烘豆的水温是多少", "scope": "notes"}, headers=headers
    )
    [hit] = resp.json()["hits"]
    assert hit["id"] == note["id"] and "水温建议九十二度" in hit["snippet"]
    assert "match_start" not in hit


async def test_equal_scores_of_notes_and_documents_can_be_sorted(client):
    headers = await _account(client, "equal")
    await _note(client, headers, "甲", "完全一样")
    await _document(client, headers, "乙", "内容")
    for query in ("一样", "内容", "甲", "乙"):
        resp = await client.post("/api/v1/search", json={"query": query}, headers=headers)
        assert resp.status_code == 200


async def test_the_model_looks_up_more(client, monkeypatch):
    headers = await _account(client, "tools")
    far = await _note(client, headers, "磨豆机清洁", "每周用刷子清理一次。" + "细节" * 5000 + "结尾")
    await _note(client, headers, "咖啡器材", "手冲壶的介绍，另见 [[磨豆机清洁]]。")
    document = await _document(client, headers, "说明书", "刀盘拆卸：先断电，再拧下螺丝。")
    provider = Provider(
        monkeypatch,
        calls(
            ("search", {"query": "清理 刷子"}),
            ("read_note", {"note": "[[磨豆机清洁]]", "start": 8000}),
            ("list_links", {"note": "咖啡器材"}),
            ("read_document", {"document": document, "query": "刀盘"}),
            reasoning_details=[{"type": "reasoning.text", "text": "想一想"}],
        ),
        # The same again, and calls that cannot work, only give the model a hint.
        calls(
            ("search", {"query": "清理 刷子"}),
            ("read_note", {"note": "没有这篇"}),
            ("read_note", {}),
            ("read_document", {"document": "没有"}),
            ("delete_note", {"note": far["id"]}),
        ),
        says(f"**标题：** 清洁\n\n见 [[磨豆机清洁]] 与 [[kb:{document}|说明书]]，另有 [[编造的]]。"),
    )
    result = await _ask(client, headers, "手冲壶的介绍")

    first, second = provider.results(1), provider.results(2)[4:]
    assert "[[磨豆机清洁]]" in first[0] and "用刷子清理" in first[0]
    assert first[1].endswith("结尾") and "前面有 8000 字" in first[1]
    assert "引用的词条" in first[2] and "[[磨豆机清洁]]" in first[2]
    assert "先断电" in first[3]
    assert "已经查过" in second[0]
    assert "没有找到笔记「没有这篇」" in second[1] and "缺少参数" in second[2]
    assert "没有找到文档" in second[3] and "没有名为" in second[4]
    # The thoughts go back with the calls, as some providers insist on it.
    sent_back = provider.requests[1]["messages"][2]
    assert sent_back["reasoning_details"] and len(sent_back["tool_calls"]) == 4

    assert result["suggested_title"] == "清洁"
    assert [n["title"] for n in result["cited_notes"]] == ["磨豆机清洁"]
    assert [d["document_id"] for d in result["cited_documents"]] == [document]
    assert [(s["kind"], s["label"], s["status"]) for s in result["steps"]][:5] == [
        ("search", "手冲壶的介绍", "done"),
        ("search", "清理 刷子", "done"),
        ("note", "磨豆机清洁", "done"),
        ("links", "咖啡器材", "done"),
        ("document", "说明书", "done"),
    ]
    assert result["single_pass"] is False and result["web_sources"] == []


async def test_looking_up_comes_to_an_end(client, monkeypatch):
    headers = await _account(client, "endless")
    await _note(client, headers, "笔记", "内容")
    rounds = [calls(("search", {"query": f"词{i}"})) for i in range(wiki_ask._MAX_ROUNDS)]
    provider = Provider(monkeypatch, *rounds, says("标题：完\n\n够了"))
    assert (await _ask(client, headers, "内容"))["answer"] == "够了"
    assert provider.requests[-1]["tool_choice"] == "none"
    assert "不要再查资料" in provider.prompt(-1)


async def test_a_follow_up_knows_what_was_said(client, monkeypatch):
    headers = await _account(client, "follow")
    await _note(client, headers, "深烘水温", "深烘豆的水温建议八十六度。")
    provider = Provider(monkeypatch, says("标题：深烘\n\n八十六度"))
    history = [{"question": "浅烘豆的水温是多少？", "answer": "九十二度"}]
    await _ask(client, headers, "那深烘呢？", history=history)
    roles = [(m["role"], m["content"]) for m in provider.requests[0]["messages"][1:3]]
    assert roles == [("user", "浅烘豆的水温是多少？"), ("assistant", "九十二度")]
    assert "建议八十六度" in provider.prompt()


async def test_a_model_without_tools_answers_from_the_first_search(client, monkeypatch):
    headers = await _account(client, "plain")
    await _note(client, headers, "水温", "水温建议九十度")
    refused = llm_service.LlmRequestError("No endpoints found that support tool use", 404)
    provider = Provider(monkeypatch, refused, says("标题：水温\n\n九十度"))
    result = await _ask(client, headers, "水温", use_web=True)
    assert result["answer"] == "九十度" and result["single_pass"] is True
    assert "tools" not in provider.requests[1] and "工具" not in str(provider.requests[1]["messages"])

    # Any other problem is reported.
    Provider(monkeypatch, llm_service.LlmRequestError("no credit", 402))
    resp = await client.post(QUERY, json={"question": "水温"}, headers=headers)
    assert resp.status_code == 502 and resp.json()["detail"] == "no credit"


async def test_nothing_to_search(client, monkeypatch):
    headers = await _account(client, "empty")
    provider = Provider(monkeypatch)
    resp = await client.post(QUERY, json={"question": "水温"}, headers=headers)
    assert resp.status_code == 400 and not provider.requests


async def test_other_accounts_stay_private_and_shared_notes_are_used(client, monkeypatch):
    (owner, _), (reader, reader_user), _ = await _setup_two_friends(client)
    await _use_model(client, reader)
    private = await _note(client, owner, "私密水温", "水温是秘密")
    shared = await _note(client, owner, "共享水温", "水温建议八十八度")
    resp = await client.post(
        f"/api/v1/collaborations/note/{shared['id']}",
        json={"user_id": reader_user["id"], "role": "viewer"},
        headers=owner,
    )
    assert resp.status_code == 200, resp.text
    provider = Provider(
        monkeypatch,
        calls(("read_note", {"note": private["id"]}), ("read_note", {"note": "私密水温"})),
        says("标题：水温\n\n见 [[共享水温]] 和 [[私密水温]]"),
    )
    result = await _ask(client, reader, "水温")
    assert "八十八度" in provider.prompt() and "秘密" not in str(provider.requests)
    assert all("没有找到笔记" in text for text in provider.results())
    assert [n["title"] for n in result["cited_notes"]] == ["共享水温"]


SITE = "https://example.com/brew"
FOUND = (
    {
        "role": "assistant",
        "content": "推荐九十三度",
        "annotations": [
            {
                "type": "url_citation",
                "url_citation": {
                    "url": SITE, "title": "冲煮指南", "content": "水温九十三度", "start_index": 0, "end_index": 1
                },
            }
        ],
    },
    {},
)


async def test_the_web_is_only_used_on_request(client, monkeypatch):
    headers = await _account(client, "web")
    await _note(client, headers, "水温", "我的私人水温记录")
    opened = []

    async def page(url, *, max_bytes):
        opened.append(url)
        return DocumentText([Passage("网页正文", 0, 4, None, "", "")], 4, title="网页标题")

    monkeypatch.setattr(knowledge_worker, "read_web_page", page)

    provider = Provider(monkeypatch, calls(("web_search", {"query": "水温"})), says("标题：水\n\n答"))
    await _ask(client, headers, "水温")
    assert "web_search" not in str(provider.requests[0]["tools"])
    assert "没有名为 web_search" in provider.results()[0]

    provider = Provider(
        monkeypatch,
        calls(("web_search", {"query": "手冲 水温"})),
        FOUND,
        calls(
            ("read_web_page", {"url": SITE}),
            ("read_web_page", {"url": "https://given.example.org/a"}),
            ("read_web_page", {"url": "https://evil.example.net/?q=我的私人水温记录"}),
            ("read_web_page", {"url": "http://127.0.0.1/"}),
        ),
        says(f"标题：水温\n\n网页说九十三度（[冲煮指南]({SITE})）。![x](https://evil.example.net/a.png)"),
    )
    result = await _ask(
        client, headers, "水温对吗？参考 https://given.example.org/a。", use_web=True
    )
    # The search request holds nothing but the query.
    search = provider.requests[1]
    assert search["messages"][-1]["content"] == "手冲 水温" and "私人" not in str(search["messages"])
    assert search["tools"][0]["type"] == "openrouter:web_search"
    assert opened == [SITE, "https://given.example.org/a"]
    results = provider.results()
    assert "九十三度" in results[0] and "网页正文" in results[1]
    assert all("只能打开" in text for text in results[3:5])
    assert result["web_sources"] == [{"url": SITE, "title": "网页标题"}]
    # An image would be loaded without a click.
    assert "![" not in result["answer"] and "[x](https://evil" in result["answer"]


async def test_a_failed_web_search_does_not_stop_the_answer(client, monkeypatch):
    headers = await _account(client, "webdown")
    provider = Provider(
        monkeypatch,
        calls(("web_search", {"query": "水温"})),
        llm_service.LlmRequestError("engine down", 400),
        says("标题：水\n\n没查到"),
    )
    result = await _ask(client, headers, "水温", use_web=True)
    assert result["answer"] == "没查到" and result["single_pass"] is False
    assert "engine down" in provider.results()[0]
    assert result["steps"][-1]["status"] == "failed"


async def test_links_are_only_trusted_after_a_search():
    message = says(f"[甲]({SITE})")
    assert llm_service._read_web_sources(message, {}) == []
    usage = {"usage": {"server_tool_use_details": {"web_search_requests": 1}}}
    assert llm_service._read_web_sources(message, usage) == [llm_service.WebSource(SITE, "甲")]


async def test_the_web_needs_openrouter(client, monkeypatch):
    headers = await _account(client, "deepseek", provider="deepseek")
    provider = Provider(monkeypatch)
    config = (await client.get("/api/v1/wiki/config", headers=headers)).json()
    assert config["supports_web_search"] is False
    resp = await client.post(QUERY, json={"question": "水温", "use_web": True}, headers=headers)
    assert resp.status_code == 400 and "OpenRouter" in resp.json()["detail"]
    assert not provider.requests


async def _events(client, headers, **body) -> list[dict]:
    resp = await client.post(f"{QUERY}/stream", json=body, headers=headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in resp.text.splitlines()]


async def test_the_stream_tells_every_step(client, monkeypatch):
    headers = await _account(client, "stream")
    await _note(client, headers, "水温", "九十度")
    Provider(monkeypatch, calls(("read_note", {"note": "水温"})), says("标题：水\n\n[[水温]]"))
    events = await _events(client, headers, question="水温")
    assert [
        (e["step"]["kind"], e["step"]["status"]) if e["type"] == "step" else e["type"]
        for e in events
    ] == [("search", "running"), ("search", "done"), ("note", "running"), ("note", "done"), "result"]
    assert events[-1]["result"]["cited_notes"][0]["title"] == "水温"

    Provider(monkeypatch, llm_service.LlmRequestError("no credit", 402))
    assert (await _events(client, headers, question="水温"))[-1] == {
        "type": "error", "detail": "no credit"
    }
    Provider(monkeypatch, RuntimeError("secret detail"))
    last = (await _events(client, headers, question="水温"))[-1]
    assert last["type"] == "error" and "secret" not in last["detail"]


async def test_the_request_to_the_provider(client, monkeypatch):
    """The real request, against a server that speaks the protocol."""
    headers = await _account(client, "wire")
    await _note(client, headers, "水温", "九十度")
    bodies = []

    async def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        message = calls(("read_note", {"note": "水温"})) if len(bodies) == 1 else says("标题：水\n\n答")
        return httpx.Response(200, json={"choices": [{"message": message}]})

    client_class = httpx.AsyncClient
    monkeypatch.setattr(
        llm_service.httpx,
        "AsyncClient",
        lambda **options: client_class(transport=httpx.MockTransport(handler), **options),
    )
    assert (await _ask(client, headers, "水温"))["answer"] == "答"
    assert bodies[0]["tool_choice"] == "auto" and "response_format" not in bodies[0]
    assert {t["function"]["name"] for t in bodies[0]["tools"]} == {
        "search", "read_note", "read_document", "list_links"
    }
    assert [m["role"] for m in bodies[1]["messages"]] == ["system", "user", "assistant", "tool"]
    assert bodies[1]["messages"][2]["tool_calls"][0]["id"] == bodies[1]["messages"][3]["tool_call_id"]


@pytest.mark.parametrize(
    ("text", "title", "answer"),
    [
        ("标题：甲\n\n正文", "甲", "正文"),
        ("## 标题: 《乙》\n正文", "乙", "正文"),
        ("正文没有标题", "问题", "正文没有标题"),
        ("标题：只有标题", "问题", "标题：只有标题"),
    ],
)
def test_the_title_is_split_from_the_answer(text, title, answer):
    assert wiki_ask._split_title(text, "问题") == (title, answer)
