"""The list of embedding models to choose from, as the provider gives it."""

from __future__ import annotations

import httpx
import pytest

from app.services import model_catalog
from tests.conftest import new_invite_code, register_and_headers

pytestmark = pytest.mark.asyncio

URL = "/api/v1/settings/embedding"
_CLIENT = httpx.AsyncClient


class Server:
    def __init__(self, monkeypatch, *answers) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []
        monkeypatch.setattr(
            model_catalog.httpx,
            "AsyncClient",
            lambda **options: _CLIENT(transport=httpx.MockTransport(self.handle), **options),
        )

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0)
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)


async def _list(client, headers, **body) -> dict:
    resp = await client.post(f"{URL}/remote-models", json=body, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _ids(result: dict) -> list[str]:
    assert result["ok"], result
    return [model["id"] for model in result["models"]]


async def test_openrouter_lists_its_embedding_models_without_a_key(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    server = Server(
        monkeypatch,
        {
            "data": [
                {"id": "a/old", "name": "Old", "created": 1, "context_length": 512},
                {"id": "b/new", "name": "New", "created": 2, "context_length": 8192},
            ]
        },
    )
    result = await _list(client, headers, provider="openrouter")
    assert result["models"] == [
        {"id": "b/new", "name": "New", "context_length": 8192},
        {"id": "a/old", "name": "Old", "context_length": 512},
    ]
    [request] = server.requests
    assert str(request.url) == "https://openrouter.ai/api/v1/embeddings/models"
    assert "authorization" not in request.headers


async def test_other_providers_only_show_models_that_compute_vectors(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    chat = {"data": [{"id": "qwen-max"}, {"id": "gte-rerank-v2"}]}
    vectors = {"data": [*chat["data"], {"id": "text-embedding-v4"}, {"id": "BGE-m3"}]}
    Server(monkeypatch, vectors, chat, chat)
    bailian = {"provider": "bailian", "api_key": "sk-one"}
    assert _ids(await _list(client, headers, **bailian)) == ["BGE-m3", "text-embedding-v4"]
    assert _ids(await _list(client, headers, **bailian)) == []
    # The names on a server of one's own may say nothing.
    custom = {"provider": "custom", "base_url": "https://one.example/v1"}
    assert _ids(await _list(client, headers, **custom)) == ["gte-rerank-v2", "qwen-max"]


async def test_a_stored_key_stays_with_its_address_and_account(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    model = {
        "provider": "custom", "base_url": "https://one.example/v1",
        "api_key": "sk-stored", "model": "m",
    }
    saved = (await client.post(f"{URL}/models", json=model, headers=headers)).json()["id"]
    server = Server(monkeypatch, {"data": []}, {"data": []})
    for host in ("one", "two"):
        await _list(
            client, headers, provider="custom", base_url=f"https://{host}.example/v1", model_id=saved
        )
    assert [r.headers.get("authorization") for r in server.requests] == ["Bearer sk-stored", None]

    other, _ = await register_and_headers(
        client, "other", "other@example.com", invite_code=await new_invite_code(client, headers)
    )
    resp = await client.post(
        f"{URL}/remote-models",
        json={"provider": "custom", "base_url": "https://one.example/v1", "model_id": saved},
        headers=other,
    )
    assert resp.status_code == 404


async def test_failures_are_told(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    refused = httpx.Response(401, json={"error": {"message": "bad key"}})
    server = Server(monkeypatch, refused, httpx.Response(200, text="<html>"), {"x": 1})
    body = {"provider": "bailian", "api_key": "sk-one"}
    results = [await _list(client, headers, **body) for _ in range(3)]
    assert [r["ok"] for r in results] == [False] * 3
    assert "401" in results[0]["error"] and "bad key" in results[0]["error"]

    # Ordinary users cannot look into the network of the server.
    other, _ = await register_and_headers(
        client, "other", "other@example.com", invite_code=await new_invite_code(client, headers)
    )
    asked = len(server.requests)
    inside = await _list(client, other, provider="custom", base_url="http://127.0.0.1:9/v1")
    assert inside["ok"] is False and len(server.requests) == asked
