"""Searching the web: which provider does it, and what the services expect and return."""

from __future__ import annotations

import json

import httpx
import pytest

from app.core.security import VALID_MCP_SCOPES
from app.services import web_search
from tests.test_mcp_alignment import _err, _key, _ok
from tests.test_wiki_ask import QUERY, Provider, _account, _ask, _use_model, calls, says

SETTINGS = "/api/v1/settings/web-search"
SITE = "https://coffee.example.org/temperature"
KEY = "service-key-12345678"

ITEM = {"url": SITE, "title": "冲煮指南"}
BAD = {"url": "javascript:alert(1)", "title": "坏"}
# What each service returns, reduced to what its documentation shows.
ANSWERS = {
    "tavily": {"query": "q", "results": [{**ITEM, "content": "九十三度", "score": 0.9}, BAD]},
    "exa": {"requestId": "r", "results": [{**ITEM, "highlights": ["九十三度", "慢冲"]}, BAD]},
    "querit": {"error_code": 200, "results": {"result": [{**ITEM, "snippet": "九十三度"}, BAD]}},
    "firecrawl": {"success": True, "data": {"web": [{**ITEM, "description": "九十三度"}, BAD]}},
    "zhipu": {"search_result": [{"link": SITE, "title": "冲煮指南", "content": "九十三度"}]},
    "kimi": {"search_results": [{**ITEM, "snippet": "九十三度", "text": ""}, BAD]},
    "deepseek": {"type": "text", "results": [{**ITEM, "snippet": "九十三度", "summary": ""}, BAD]},
}


class Web:
    """Stands for the search services."""

    def __init__(self, monkeypatch, answer=None, status: int = 200) -> None:
        self.requests: list[httpx.Request] = []
        self.status, self.answer = status, answer
        client_class = httpx.AsyncClient
        monkeypatch.setattr(
            web_search.httpx,
            "AsyncClient",
            lambda **options: client_class(transport=httpx.MockTransport(self.handle), **options),
        )

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        name = next(n for n, s in web_search._SERVICES.items() if s.url == str(request.url))
        return httpx.Response(self.status, json=self.answer or ANSWERS[name])


async def _available(client, headers) -> bool:
    return (await client.get("/api/v1/wiki/config", headers=headers)).json()["supports_web_search"]


@pytest.mark.parametrize("provider", ["tavily", "exa", "querit", "firecrawl"])
async def test_a_model_without_search_uses_the_configured_service(client, monkeypatch, provider):
    headers = await _account(client, f"svc_{provider}", provider="bailian")
    assert await _available(client, headers) is False
    refused = await client.post(QUERY, json={"question": "水温", "use_web": True}, headers=headers)
    assert refused.status_code == 400 and "搜索服务" in refused.json()["detail"]

    saved = await client.put(SETTINGS, json={"provider": provider, "api_key": KEY}, headers=headers)
    assert saved.status_code == 200, saved.text
    assert saved.json()["built_in"] is False and saved.json()["provider"] == provider
    assert KEY not in saved.text
    assert await _available(client, headers) is True

    web = Web(monkeypatch)
    model = Provider(
        monkeypatch, calls(("web_search", {"query": "手冲 水温"})), says(f"标题：水\n\n[指南]({SITE})")
    )
    result = await _ask(client, headers, "水温", use_web=True)
    assert result["web_sources"] == [{"url": SITE, "title": "冲煮指南"}]
    assert "九十三度" in model.results()[0] and "javascript:" not in model.results()[0]
    [request] = web.requests
    assert request.headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(request.content)
    assert body["query"] == "手冲 水温" and "水温记录" not in str(body)


@pytest.mark.parametrize(
    ("provider", "url", "field"),
    [
        ("deepseek", "https://api.deepseek.com/v1/tools/search", "query"),
        ("zhipu", "https://open.bigmodel.cn/api/paas/v4/web_search", "search_query"),
        ("kimi", "https://api.moonshot.cn/v1/tools/search", "text_query"),
    ],
)
async def test_the_provider_searches_with_the_key_of_the_model(
    client, monkeypatch, provider, url, field
):
    headers = await _account(client, "own", provider=provider)
    assert await _available(client, headers) is True
    # The provider of the model comes first, even if a service was configured before.
    await client.put(SETTINGS, json={"provider": "tavily", "api_key": KEY}, headers=headers)
    assert (await client.get(SETTINGS, headers=headers)).json()["built_in"] is True
    web = Web(monkeypatch)
    model = Provider(monkeypatch, calls(("web_search", {"query": "水" * 80})), says("标题：水\n\n答"))
    await _ask(client, headers, "水温", use_web=True)
    [request] = web.requests
    assert str(request.url) == url
    assert request.headers["authorization"] == "Bearer sk-test-key-12345678"
    # Zhipu takes no more than 70 characters.
    assert json.loads(request.content)[field] == "水" * (70 if provider == "zhipu" else 80)
    assert "九十三度" in model.results()[0]


async def test_a_service_needs_a_model(client):
    from tests.conftest import register_and_headers

    headers, _ = await register_and_headers(client, "nomodel", "nomodel@example.com")
    await client.put(SETTINGS, json={"provider": "exa", "api_key": KEY}, headers=headers)
    assert await _available(client, headers) is False
    await _use_model(client, headers, "bailian")
    assert await _available(client, headers) is True


async def test_the_key_is_kept_only_for_the_same_service(client, monkeypatch):
    headers = await _account(client, "keep", provider="bailian")
    first = await client.put(SETTINGS, json={"provider": "exa"}, headers=headers)
    assert first.status_code == 400
    await client.put(SETTINGS, json={"provider": "exa", "api_key": KEY}, headers=headers)
    assert (await client.put(SETTINGS, json={"provider": "exa"}, headers=headers)).status_code == 200
    other = await client.put(SETTINGS, json={"provider": "tavily"}, headers=headers)
    assert other.status_code == 400
    tested = await client.post(f"{SETTINGS}/test", json={"provider": "tavily"}, headers=headers)
    assert tested.status_code == 400

    web = Web(monkeypatch)
    tested = await client.post(f"{SETTINGS}/test", json={"provider": "exa"}, headers=headers)
    assert tested.json()["ok"] is True and tested.json()["results"] == 1
    assert web.requests[0].headers["authorization"] == f"Bearer {KEY}"

    for _ in range(2):
        assert (await client.delete(SETTINGS, headers=headers)).status_code == 204
    assert (await client.get(SETTINGS, headers=headers)).json()["provider"] is None
    assert await _available(client, headers) is False


@pytest.mark.parametrize(
    ("provider", "status", "answer", "expected"),
    [
        ("tavily", 401, {"detail": {"error": "Unauthorized"}}, "API Key 无效"),
        ("tavily", 432, {"detail": {"error": "limit"}}, "额度不足"),
        ("exa", 402, {"error": "no credits"}, "额度不足"),
        ("exa", 400, {"error": "bad query"}, "（400）：bad query"),
        ("querit", 200, {"error_code": 401, "error_msg": "no"}, "API Key 无效"),
        ("firecrawl", 200, {"success": False, "error": "engine down"}, "engine down"),
        ("firecrawl", 429, {"success": False}, "过于频繁"),
        ("exa", 302, ["odd"], "（302）"),
        ("exa", 200, ["odd"], "无法识别"),
    ],
)
async def test_what_went_wrong_is_told(client, monkeypatch, provider, status, answer, expected):
    headers = await _account(client, "wrong", provider="bailian")
    Web(monkeypatch, answer, status)
    resp = await client.post(
        f"{SETTINGS}/test", json={"provider": provider, "api_key": KEY}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is False and expected in resp.json()["error"]
    assert KEY not in resp.text


async def test_a_key_that_cannot_be_sent(client):
    headers = await _account(client, "odd", provider="bailian")
    resp = await client.post(
        f"{SETTINGS}/test", json={"provider": "exa", "api_key": "密钥"}, headers=headers
    )
    assert resp.status_code == 200 and resp.json()["ok"] is False


async def test_the_service_over_mcp(client, monkeypatch):
    headers = await _account(client, "mcpweb", provider="bailian")
    key = await _key(client, headers, VALID_MCP_SCOPES)
    assert "tavily" in await _err(client, key, "manage_account", action="set_web_search")
    saved = await _ok(
        client, key, "manage_account",
        action="set_web_search", provider="querit", embedding_api_key=KEY,
    )
    assert saved["provider"] == "querit" and KEY not in str(saved)
    assert await _ok(client, key, "query_account", section="web_search") == saved
    Web(monkeypatch)
    tested = await _ok(client, key, "manage_account", action="test_web_search", provider="querit")
    assert tested["ok"] is True
    await _ok(client, key, "manage_account", action="delete_web_search")
    assert (await _ok(client, key, "query_account", section="web_search"))["provider"] is None


def test_the_migration_matches_the_model(tmp_path):
    import importlib.util
    from pathlib import Path

    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    from app.models.models import WebSearchConfig

    path = Path(__file__).parents[1] / "alembic/versions/0026_web_search.py"
    spec = importlib.util.spec_from_file_location("web_search_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            migration.upgrade()
        columns = {c["name"]: c["nullable"] for c in sa.inspect(conn).get_columns(migration.TABLE)}
    assert columns == {c.name: c.nullable for c in WebSearchConfig.__table__.columns}
