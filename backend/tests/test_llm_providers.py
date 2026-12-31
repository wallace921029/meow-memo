"""The requests to each provider, against servers that answer as their documentation shows."""

from __future__ import annotations

import json
from typing import get_args

import httpx
import pytest

from app.schemas.wiki import LlmProvider
from app.services import llm as llm_service
from app.services import web_search
from tests.test_wiki_ask import _account, _ask, _note, calls, says

LLM = "/api/v1/settings/llm"
KEY = "sk-test-key-12345678"
SITE = "https://coffee.example.org/temperature"
_CLIENT = httpx.AsyncClient


class Server:
    def __init__(self, monkeypatch, *answers) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []
        monkeypatch.setattr(
            llm_service.httpx,
            "AsyncClient",
            lambda **options: _CLIENT(transport=httpx.MockTransport(self.handle), **options),
        )

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0)
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)

    def body(self, index: int = -1) -> dict:
        return json.loads(self.requests[index].content)


def chat(message: dict) -> dict:
    return {"choices": [{"message": message}]}


def responses(*items: dict, **fields) -> dict:
    return {"status": "completed", "output": list(items), **fields}


def output_text(text: str, *notes: dict) -> dict:
    part = {"type": "output_text", "text": text, "annotations": list(notes)}
    return {"type": "message", "role": "assistant", "content": [part]}


def claude(*blocks: dict, stop: str = "end_turn") -> dict:
    return {"role": "assistant", "content": list(blocks), "stop_reason": stop}


def text(value: str, **fields) -> dict:
    return {"type": "text", "text": value, **fields}


async def test_openai_uses_the_responses_api(client, monkeypatch):
    headers = await _account(client, "oai", provider="openai")
    await _note(client, headers, "水温", "九十度")
    thought = {"type": "reasoning", "id": "rs_1", "encrypted_content": "secret", "summary": []}
    call = {
        "type": "function_call", "id": "fc_1", "call_id": "call_1",
        "name": "read_note", "arguments": '{"note": "水温"}',
    }
    server = Server(
        monkeypatch, responses(thought, call), responses(output_text("标题：水\n\n见 [[水温]]。"))
    )
    result = await _ask(client, headers, "水温")
    assert result["answer"] == "见 [[水温]]。" and result["single_pass"] is False

    assert {str(r.url) for r in server.requests} == {"https://api.openai.com/v1/responses"}
    assert server.requests[0].headers["authorization"] == f"Bearer {KEY}"
    first, second = server.body(0), server.body(1)
    # Nothing is stored there, and the defaults of the model apply.
    assert first["store"] is False
    assert not {"temperature", "top_p", "max_output_tokens", "messages"} & first.keys()
    assert [m["role"] for m in first["input"]] == ["system", "user"]
    assert first["tools"][0]["name"] == "search" and first["tools"][0]["strict"] is False
    # The thoughts go back unchanged, together with the call.
    assert second["input"][2:4] == [thought, call]
    assert second["input"][4]["call_id"] == "call_1" and "九十度" in second["input"][4]["output"]


async def test_claude_uses_the_messages_api(client, monkeypatch):
    headers = await _account(client, "cla", provider="anthropic")
    await _note(client, headers, "水温", "九十度")
    thought = {"type": "thinking", "thinking": "", "signature": "signed"}
    uses = [
        {"type": "tool_use", "id": f"toolu_{i}", "name": "read_note", "input": {"note": note}}
        for i, note in enumerate(["水温", "没有"])
    ]
    server = Server(
        monkeypatch,
        claude(thought, *uses, stop="tool_use"),
        claude(text("标题：水\n\n"), text("见 [[水温]]。")),
    )
    assert (await _ask(client, headers, "水温"))["answer"] == "见 [[水温]]。"

    request = server.requests[0]
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == KEY and "authorization" not in request.headers
    assert request.headers["anthropic-version"] == "2026-10-21"
    first, second = server.body(0), server.body(1)
    assert not {"temperature", "top_p", "response_format"} & first.keys()
    assert first["max_tokens"] == 16000 and first["system"]
    assert [m["role"] for m in first["messages"]] == ["user"]
    assert first["tools"][0]["input_schema"]["type"] == "object"
    assert first["tool_choice"] == {"type": "auto"}
    assert [m["role"] for m in second["messages"]] == ["user", "assistant", "user"]
    assert second["messages"][1]["content"] == [thought, *uses]
    # The results of all calls have to come in one message.
    results = second["messages"][2]["content"]
    assert [r["tool_use_id"] for r in results] == ["toolu_0", "toolu_1"]


async def test_a_refusal_of_claude_is_told(client, monkeypatch):
    headers = await _account(client, "refuse", provider="anthropic")
    await _note(client, headers, "水温", "九十度")
    Server(monkeypatch, claude(stop="refusal"))
    resp = await client.post("/api/v1/wiki/query", json={"question": "问"}, headers=headers)
    assert resp.status_code == 502 and "拒绝回答" in resp.json()["detail"]


async def test_settings_of_the_user_reach_the_provider(client, monkeypatch):
    sent = {}
    headers = await _account(client, "settings")
    await _note(client, headers, "水温", "九十度")
    [saved] = (await client.get(LLM, headers=headers)).json()["models"]
    for provider in ("openai", "anthropic", "zhipu", "kimi", "volcengine", "bailian"):
        model = {
            "provider": provider, "api_key": KEY, "model": "m",
            "temperature": 0.5, "top_p": 0.9, "max_tokens": 999,
        }
        resp = await client.put(f"{LLM}/models/{saved['id']}", json=model, headers=headers)
        assert resp.status_code == 200, resp.text
        answer = {
            "openai": responses(output_text("标题：水\n\n答")),
            "anthropic": claude(text("标题：水\n\n答")),
        }.get(provider, chat(says("标题：水\n\n答")))
        server = Server(monkeypatch, answer)
        await _ask(client, headers, "水温")
        sent[provider] = server.body()
    for provider in ("openai", "zhipu", "volcengine", "bailian"):
        assert sent[provider]["temperature"] == 0.5 and sent[provider]["top_p"] == 0.9
    for provider in ("anthropic", "kimi"):
        assert not {"temperature", "top_p"} & sent[provider].keys()
    assert sent["openai"]["max_output_tokens"] == 999
    assert sent["kimi"]["max_completion_tokens"] == 999 and "max_tokens" not in sent["kimi"]
    assert all(sent[p]["max_tokens"] == 999 for p in ("anthropic", "zhipu", "volcengine", "bailian"))
    # Zhipu knows no other choice than its default.
    assert "tool_choice" not in sent["zhipu"] and sent["kimi"]["tool_choice"] == "auto"


@pytest.mark.parametrize("provider", ["zhipu", "kimi", "volcengine"])
async def test_thinking_models_keep_their_own_defaults(client, monkeypatch, provider):
    headers = await _account(client, "think", provider=provider)
    await _note(client, headers, "水温", "九十度")
    thinking = calls(("read_note", {"note": "水温"}), reasoning_content="想一想")
    server = Server(monkeypatch, chat(thinking), chat(says("标题：水\n\n答")))
    await _ask(client, headers, "水温")
    base_url = llm_service.PROVIDER_BASE_URLS[provider]
    assert str(server.requests[0].url) == f"{base_url}/chat/completions"
    body = server.body(0)
    assert not {"temperature", "top_p", "max_tokens", "max_completion_tokens"} & body.keys()
    assert server.body(1)["messages"][2]["reasoning_content"] == "想一想"


async def test_openai_searches_the_web(client, monkeypatch):
    headers = await _account(client, "oaiweb", provider="openai")
    call = {"type": "function_call", "call_id": "c", "name": "web_search", "arguments": '{"query":"q"}'}
    note = {"type": "url_citation", "url": SITE, "title": "冲煮指南", "start_index": 0, "end_index": 4}
    server = Server(
        monkeypatch,
        responses(call),
        responses({"type": "web_search_call", "status": "completed"}, output_text("九十三度", note)),
        responses(output_text(f"标题：水\n\n[指南]({SITE})")),
    )
    result = await _ask(client, headers, "我的私人问题", use_web=True)
    assert result["web_sources"] == [{"url": SITE, "title": "冲煮指南"}]
    search = server.body(1)
    assert search["tools"] == [{"type": "web_search"}] and search["tool_choice"] == "required"
    assert search["store"] is False and "私人" not in str(search)
    assert "九十三度" in server.body(2)["input"][-1]["output"]


async def test_claude_searches_the_web(client, monkeypatch):
    headers = await _account(client, "claweb", provider="anthropic")
    use = {"type": "tool_use", "id": "toolu_1", "name": "web_search", "input": {"query": "q"}}
    paused = [{"type": "server_tool_use", "id": "srv_1", "name": "web_search", "input": {}}]
    page = {"type": "web_search_result", "url": SITE, "title": "冲煮指南", "encrypted_content": "x"}
    found = {"type": "web_search_tool_result", "tool_use_id": "srv_1", "content": [page]}
    cited = {
        "type": "web_search_result_location", "url": SITE, "title": "冲煮指南", "cited_text": "摘录",
    }
    server = Server(
        monkeypatch,
        claude(use, stop="tool_use"),
        claude(*paused, stop="pause_turn"),
        claude(found, text("九十三度", citations=[cited])),
        claude(text(f"标题：水\n\n[指南]({SITE})")),
    )
    result = await _ask(client, headers, "我的私人问题", use_web=True)
    assert result["web_sources"] == [{"url": SITE, "title": "冲煮指南"}]
    search = server.body(1)
    assert [t["type"] for t in search["tools"]] == ["web_search_20250305"]
    assert "私人" not in str(search)
    # A paused search goes on with its own message.
    assert server.body(2)["messages"][-1] == {"role": "assistant", "content": paused}
    answer = server.body(3)["messages"][-1]["content"][0]["content"]
    assert "九十三度" in answer and "摘录" in answer


async def test_ark_searches_the_web(client, monkeypatch):
    headers = await _account(client, "arkweb", provider="volcengine")
    note = {"type": "url_citation", "url_citation": {"title": "冲煮指南", "url": SITE}}
    server = Server(
        monkeypatch,
        chat(calls(("web_search", {"query": "q"}))),
        chat({**says("九十三度"), "annotations": [note]}),
        chat(says(f"标题：水\n\n[指南]({SITE})")),
    )
    result = await _ask(client, headers, "我的私人问题", use_web=True)
    assert result["web_sources"] == [{"url": SITE, "title": "冲煮指南"}]
    # Ark does not search if the request has tools as well.
    assert server.body(1)["web_search_options"] == {} and "tools" not in server.body(1)
    assert "私人" not in str(server.body(1))


async def test_a_search_that_fails_does_not_end_the_answer(client, monkeypatch):
    headers = await _account(client, "arkoff", provider="volcengine")
    refused = httpx.Response(400, json={"error": {"code": "ToolNotOpen", "message": "not activated"}})
    server = Server(
        monkeypatch,
        chat(calls(("web_search", {"query": "q"}))),
        refused,
        chat(says("标题：水\n\n答")),
    )
    result = await _ask(client, headers, "水温", use_web=True)
    assert result["answer"] == "答" and result["single_pass"] is False
    assert "not activated" in server.body(2)["messages"][-1]["content"]


async def test_the_models_of_claude_are_listed(client, monkeypatch):
    headers = await _account(client, "list", provider="anthropic")
    server = Server(
        monkeypatch,
        {"data": [{"id": "claude-x", "display_name": "Claude X", "max_input_tokens": 200_000}]},
        claude(text("OK")),
    )
    resp = await client.post(
        f"{LLM}/remote-models", json={"provider": "anthropic", "api_key": KEY}, headers=headers
    )
    assert resp.json()["models"] == [
        {"id": "claude-x", "name": "Claude X", "owned_by": None, "context_length": 200_000}
    ]
    assert server.requests[0].headers["x-api-key"] == KEY
    tested = await client.post(
        f"{LLM}/test",
        json={"provider": "anthropic", "api_key": KEY, "model": "claude-x"},
        headers=headers,
    )
    assert tested.json()["ok"] is True and tested.json()["reply_preview"] == "OK"


async def test_a_thought_of_another_provider_is_left_out(client):
    from app.services.llm_protocols import request_body

    options = dict.fromkeys(("temperature", "top_p", "max_tokens", "tools", "tool_choice"))
    messages = [
        {"role": "user", "content": "问"},
        {**calls(("search", {"query": "q"})), "native": {"provider": "openai", "items": [{"x": 1}]}},
        {"role": "tool", "tool_call_id": "c0", "content": "果"},
    ]
    moved = request_body("anthropic", "m", messages, json_mode=True, **options)
    assert moved["messages"][1]["content"] == [
        {"type": "tool_use", "id": "c0", "name": "search", "input": {"query": "q"}}
    ]
    plain = request_body("deepseek", "m", messages, json_mode=True, **options)
    assert "native" not in plain["messages"][1]
    messages[1]["native"]["provider"] = "anthropic"
    moved = request_body("openai", "m", messages, json_mode=True, **options)
    assert moved["input"][1]["type"] == "function_call" and moved["input"][1]["call_id"] == "c0"


async def test_every_provider_with_search_can_search(client):
    headers = await _account(client, "marks", provider="bailian")
    listed = (await client.get(LLM, headers=headers)).json()["web_search_providers"]
    assert set(listed) == set(get_args(LlmProvider)) - {"bailian", "custom"}
    for provider in listed:
        assert provider in llm_service.MODEL_SEARCH_PROVIDERS or provider in web_search._SERVICES
