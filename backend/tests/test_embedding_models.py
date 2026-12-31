from __future__ import annotations

import asyncio
import json
import socket

import httpx
import pytest
from sqlalchemy import create_engine, func, inspect, select, text

from app.core import database, outbound
from app.core.database import Base
from app.core.embedding_chunks import move_embeddings
from app.core.embedding_models import move_embedding_configs
from app.models.models import EmbeddingChunk, Note
from app.services import embedding as embedding_service
from tests.conftest import new_invite_code, register_and_headers, turn_on_vectors

URL = "/api/v1/settings/embedding"
OPENROUTER = {
    "provider": "openrouter", "api_key": "sk-or-v1-abc", "model": "openai/text-embedding-3-small"
}
BAILIAN = {"provider": "bailian", "api_key": "sk-bailian", "model": "text-embedding-v4"}
CUSTOM = {"provider": "custom", "base_url": "https://one.example/v1/", "model": "m"}


class Provider:
    """Stands in for the embeddings API and records what it was asked."""

    def __init__(self) -> None:
        self.calls: list[tuple[embedding_service.EmbeddingTarget, list[str]]] = []
        self.refuse: str | None = None
        self.fail_with: int | None = None

    async def __call__(self, target, texts, timeout=12.0):
        self.calls.append((target, texts))
        refused = self.refuse and any(self.refuse in text for text in texts)
        if code := self.fail_with or (400 if refused else None):
            request = httpx.Request("POST", "https://provider.example")
            raise httpx.HTTPStatusError(
                "raw", request=request, response=httpx.Response(code, request=request)
            )
        return [[1.0, 0.0] for _ in texts]


@pytest.fixture
def provider(monkeypatch) -> Provider:
    fake = Provider()
    monkeypatch.setattr(embedding_service, "fetch_embeddings", fake)
    return fake


async def _add(client, headers, body, status=201) -> dict:
    await turn_on_vectors(client, headers)
    resp = await client.post(f"{URL}/models", json=body, headers=headers)
    assert resp.status_code == status, resp.text
    return resp.json()


async def _overview(client, headers) -> dict:
    return (await client.get(URL, headers=headers)).json()


async def _notes(client, headers, *titles) -> list[dict]:
    return [
        (await client.post("/api/v1/notes", json={"title": t, "content": t}, headers=headers)).json()
        for t in titles
    ]


async def test_switching_models_needs_new_vectors(client, provider):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    await _notes(client, headers, *[f"note {i}" for i in range(23)])
    assert await _overview(client, headers) == {
        "models": [], "indexed_count": 0, "indexable_count": 23
    }

    first = await _add(client, headers, OPENROUTER)
    second = await _add(client, headers, BAILIAN)
    assert (first["is_active"], second["is_active"]) == (True, False)
    assert second["base_url"] == "https://dashscope.aliyuncs.com/compatible-mode/v1"

    # In steps, as the page does it to show progress: 20 + 3, ten texts per request at most.
    step = (await client.post(f"{URL}/reindex?limit=20", headers=headers)).json()
    assert (step["indexed_notes"], bool(step["next_cursor"])) == (20, True)
    rest = (
        await client.post(
            f"{URL}/reindex", params={"limit": 20, "cursor": step["next_cursor"]}, headers=headers
        )
    ).json()
    assert (rest["indexed_notes"], rest["next_cursor"], rest["ok"]) == (3, None, True)
    assert [len(texts) for _, texts in provider.calls] == [10, 10, 3]
    done = await _overview(client, headers)
    assert done["indexed_count"] == 23
    assert done["models"][0]["last_indexed_at"]

    switched = (
        await client.put(f"{URL}/active", json={"model_id": second["id"]}, headers=headers)
    ).json()
    assert [m["is_active"] for m in switched["models"]] == [True, False]
    assert (switched["models"][0]["id"], switched["indexed_count"]) == (second["id"], 0)
    provider.calls.clear()
    assert (await client.post(f"{URL}/reindex", headers=headers)).json()["indexed_notes"] == 23
    assert {target.api_key for target, _ in provider.calls} == {"sk-bailian"}
    assert (await client.post(f"{URL}/reindex", headers=headers)).json()["skipped"] == 23

    off = (await client.put(f"{URL}/active", json={"model_id": None}, headers=headers)).json()
    assert not any(m["is_active"] for m in off["models"])
    found = (await client.post("/api/v1/search", json={"query": "note"}, headers=headers)).json()
    assert found["search_mode"] == "keyword"


async def test_edits_without_a_new_vector_count_as_not_indexed(client, provider):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    model = await _add(client, headers, OPENROUTER)
    (note,) = await _notes(client, headers, "one")
    assert (await _overview(client, headers))["indexed_count"] == 1

    provider.fail_with = 503
    url = f"/api/v1/notes/{note['id']}"
    assert (await client.patch(url, json={"content": "two"}, headers=headers)).status_code == 200
    assert (await _overview(client, headers))["indexed_count"] == 0
    provider.fail_with = None
    await client.post(f"{URL}/reindex", headers=headers)
    assert (await _overview(client, headers))["indexed_count"] == 1

    # The same while semantic search is off.
    await client.put(f"{URL}/active", json={"model_id": None}, headers=headers)
    await client.patch(url, json={"content": "three"}, headers=headers)
    back = await client.put(f"{URL}/active", json={"model_id": model["id"]}, headers=headers)
    assert back.json()["indexed_count"] == 0


def _section(name: str) -> str:
    return f"## {name}\n\n" + "".join(f"{name}的第{i}句话，讲了一些内容。" for i in range(22)) + "\n\n"


async def test_long_notes_are_found_by_their_parts(client, provider, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    await _add(client, headers, OPENROUTER)
    content = "".join(_section(name) for name in ("预算", "招聘", "宠物"))
    body = {"title": "周报", "content": content, "tags": ["work"]}
    note = (await client.post("/api/v1/notes", json=body, headers=headers)).json()
    texts = [text for _, batch in provider.calls for text in batch]
    assert [text.split("\n")[2] for text in texts] == ["## 预算", "## 招聘", "## 宠物"]
    assert all(text.startswith("周报\nTags: work\n") for text in texts)
    overview = await _overview(client, headers)
    assert (overview["indexed_count"], overview["indexable_count"]) == (1, 1)

    # Only the edited part is computed again, also when the other parts move.
    provider.calls.clear()
    url = f"/api/v1/notes/{note['id']}"
    edited = _section("新增") + content.replace("招聘的第3句话", "招聘改过的话")
    await client.patch(url, json={"content": edited}, headers=headers)
    texts = [text for _, batch in provider.calls for text in batch]
    assert [text.split("\n")[2] for text in texts] == ["## 新增", "## 招聘"]
    provider.calls.clear()
    await client.patch(url, json={"is_pinned": True}, headers=headers)
    assert (await client.post(f"{URL}/reindex", headers=headers)).json()["skipped"] == 1
    assert provider.calls == []

    # Found through its closest part, which is also what the result shows.
    async def by_topic(target, texts, timeout=12.0):
        return [[1.0, 0.0] if "宠物" in text or text == "kitty" else [0.0, 1.0] for text in texts]

    monkeypatch.setattr(embedding_service, "fetch_embeddings", by_topic)
    await client.patch(url, json={"title": "周报 2"}, headers=headers)
    (hit,) = (await client.post("/api/v1/search", json={"query": "kitty"}, headers=headers)).json()["hits"]
    assert hit["snippet"].startswith("## 宠物")
    assert hit["score"] == 0.65

    # A shorter text leaves no chunks behind.
    await client.patch(url, json={"content": "短"}, headers=headers)
    async with database.AsyncSessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(EmbeddingChunk)) == 1


async def test_overlapping_saves_keep_the_vectors_of_the_latest_text(
    file_database, client, provider, monkeypatch
):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    await _add(client, headers, OPENROUTER)
    (note,) = await _notes(client, headers, "one")
    waiting, release = asyncio.Event(), asyncio.Event()

    async def slow_for_old(target, texts, timeout=12.0):
        if "old" in texts[0]:
            waiting.set()
            await release.wait()
        return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(embedding_service, "fetch_embeddings", slow_for_old)
    url = f"/api/v1/notes/{note['id']}"
    first = asyncio.create_task(client.patch(url, json={"content": "old"}, headers=headers))
    await waiting.wait()
    assert (await client.patch(url, json={"content": "new"}, headers=headers)).status_code == 200
    release.set()
    assert (await first).status_code == 200
    async with database.AsyncSessionLocal() as db:
        (row,) = await db.scalars(select(EmbeddingChunk))
    assert row.source_hash == embedding_service.compute_content_hash("one\nnew")

    # Many saves at once neither fail nor leave duplicates.
    results = await asyncio.gather(
        *[client.patch(url, json={"content": f"text {i}"}, headers=headers) for i in range(8)]
    )
    assert {r.status_code for r in results} == {200}
    async with database.AsyncSessionLocal() as db:
        assert len((await db.scalars(select(EmbeddingChunk))).all()) == 1


async def test_a_step_ends_early_for_long_notes(client, provider):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    for i in range(3):
        content = "".join(_section(f"第{i}篇{j}节") for j in range(30))
        await client.post("/api/v1/notes", json={"title": f"n{i}", "content": content}, headers=headers)
    await _add(client, headers, OPENROUTER)
    cursor, steps = None, 0
    while steps == 0 or cursor:
        params = {"limit": 20} | ({"cursor": cursor} if cursor else {})
        step = (await client.post(f"{URL}/reindex", params=params, headers=headers)).json()
        assert step["ok"] and step["indexed_notes"] < 3
        cursor, steps = step["next_cursor"], steps + 1
        assert steps < 10
    assert steps >= 2
    assert (await _overview(client, headers))["indexed_count"] == 3
    assert max(len(texts) for _, texts in provider.calls) == 10


async def test_reindex_skips_refused_texts_and_stops_when_the_key_fails(client, provider):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    await _notes(client, headers, "good", "too long", "fine")
    await _add(client, headers, OPENROUTER)
    provider.refuse = "too long"
    result = (await client.post(f"{URL}/reindex", headers=headers)).json()
    assert (result["indexed_notes"], result["errors"], result["ok"]) == (2, 1, False)

    provider.calls.clear()
    provider.fail_with = 401
    result = (await client.post(f"{URL}/reindex", headers=headers)).json()
    assert (result["ok"], result["next_cursor"], len(provider.calls)) == (False, None, 1)
    assert "API Key 无效" in result["message"]


async def test_stored_key_only_goes_to_its_own_address(client, provider):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    await _add(client, headers, {**OPENROUTER, "api_key": "sk-other"}, status=400)
    await _add(client, headers, {**BAILIAN, "api_key": None}, status=400)
    await _add(client, headers, {**BAILIAN, "base_url": "https://evil.example/v1"}, status=400)
    for address in (None, "one.example/v1", "ftp://one.example", "https://u:p@one.example/v1"):
        await _add(client, headers, {**CUSTOM, "base_url": address}, status=400)

    saved = await _add(client, headers, {**CUSTOM, "api_key": "sk-secret-value"})
    assert saved["base_url"] == "https://one.example/v1"
    assert "sk-secret-value" not in json.dumps(saved)
    url = f"{URL}/models/{saved['id']}"
    moved = {**CUSTOM, "base_url": "https://two.example/v1"}
    assert (await client.put(url, json=moved, headers=headers)).status_code == 400
    assert (await client.put(url, json=OPENROUTER | {"api_key": None}, headers=headers)).status_code == 400
    test = await client.post(f"{URL}/test", json={**moved, "model_id": saved["id"]}, headers=headers)
    assert test.status_code == 400
    assert provider.calls == []

    kept = (await client.put(url, json={**CUSTOM, "model": "m2"}, headers=headers)).json()
    assert (kept["model"], kept["has_api_key"]) == ("m2", True)
    test = await client.post(f"{URL}/test", json={**CUSTOM, "model_id": saved["id"]}, headers=headers)
    assert test.json()["ok"] is True
    assert provider.calls[0][0].api_key == "sk-secret-value"

    # Other accounts can neither see nor use it.
    other, _ = await register_and_headers(
        client, "bob", "bob@example.com", invite_code=await new_invite_code(client, headers)
    )
    assert (await _overview(client, other))["models"] == []
    assert (await client.put(url, json=CUSTOM, headers=other)).status_code == 404
    test = await client.post(f"{URL}/test", json={**CUSTOM, "model_id": saved["id"]}, headers=other)
    assert test.status_code == 404


async def test_deleted_model_goes_to_the_trash(client, provider):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    model = await _add(client, headers, BAILIAN)
    assert (await client.delete(f"{URL}/models/{model['id']}", headers=headers)).status_code == 204
    assert (await _overview(client, headers))["models"] == []
    (item,) = (await client.get("/api/v1/trash", headers=headers)).json()
    assert (item["resource_type"], item["title"]) == ("embedding_model", "text-embedding-v4")
    restore = f"/api/v1/trash/embedding_model/{model['id']}/restore"
    assert (await client.post(restore, headers=headers)).status_code < 300
    (restored,) = (await _overview(client, headers))["models"]
    assert (restored["has_api_key"], restored["is_active"]) == (True, False)


async def test_only_superadmins_reach_the_internal_network(client, monkeypatch):
    admin, _ = await register_and_headers(client, "admin", "admin@example.com")
    user, _ = await register_and_headers(
        client, "bob", "bob@example.com", invite_code=await new_invite_code(client, admin)
    )
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        size = len(json.loads(request.content)["input"])
        data = [{"index": i, "embedding": [float(i), 1.0]} for i in reversed(range(size))]
        return httpx.Response(200, json={"data": data})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        embedding_service.httpx,
        "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(handle), **kw),
    )
    dns = {"localhost": "127.0.0.1", "rebind.example": "10.0.0.5", "ok.example": "93.184.216.34"}

    async def lookup(self, host, port, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (dns.get(host, host), port))]

    monkeypatch.setattr("asyncio.base_events.BaseEventLoop.getaddrinfo", lookup)

    async def test(headers, address):
        body = {**CUSTOM, "base_url": address}
        return (await client.post(f"{URL}/test", json=body, headers=headers)).json()

    for address in (
        "http://localhost:11434/v1", "https://rebind.example/v1", "http://169.254.169.254/v1",
        "http://[::ffff:127.0.0.1]/v1",
    ):
        blocked = await test(user, address)
        assert blocked["ok"] is False and "内网" in blocked["message"], address
    assert seen == []
    assert (await test(admin, "http://localhost:11434/v1"))["ok"] is True

    # The checked IP is what gets connected to, under the original name.
    assert (await test(user, "https://ok.example/v1"))["ok"] is True
    assert str(seen[-1].url) == "https://93.184.216.34/v1/embeddings"
    assert seen[-1].headers["host"] == "ok.example"
    assert seen[-1].extensions["sni_hostname"] == "ok.example"
    assert "authorization" not in seen[-1].headers

    target = embedding_service.EmbeddingTarget("https://x.example/v1", "k", "m", None, False)
    assert await embedding_service.fetch_embeddings(target, ["a", "b"]) == [[0.0, 1.0], [1.0, 1.0]]


@pytest.mark.parametrize(
    ("address", "public"),
    [("8.8.8.8", True), ("192.168.1.1", False), ("100.64.0.1", False), ("::1", False),
     ("0.0.0.0", False), ("fd00::1", False), ("2606:4700::1111", True), ("224.0.0.1", False)],
)
def test_public_addresses(address, public):
    assert outbound._is_public(address) is public


@pytest.mark.parametrize(
    ("code", "expected"),
    [(401, "API Key 无效"), (402, "额度不足"), (404, "模型不存在"), (400, "bad dims"), (502, "502")],
)
def test_provider_errors_are_readable(code, expected):
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/embeddings")
    response = httpx.Response(code, json={"error": {"message": "bad dims", "code": code}}, request=request)
    error = httpx.HTTPStatusError("raw", request=request, response=response)
    assert expected in embedding_service.describe_provider_error(error)


def test_former_configs_become_models():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        Base.metadata.create_all(conn)
        conn.execute(
            text(
                "CREATE TABLE tenant_embedding_configs (tenant_id TEXT PRIMARY KEY, base_url TEXT,"
                " api_key_encrypted TEXT, model TEXT, dimensions INTEGER, is_enabled BOOLEAN,"
                " last_indexed_at DATETIME, updated_at DATETIME)"
            )
        )
        for row in (
            ("a", "https://openrouter.ai/api/v1/", "k1", 1),
            ("b", "https://api.openai.com/v1", "k2", 0),
            ("c", "https://openrouter.ai/api/v1", None, 0),
        ):
            conn.execute(
                text(
                    "INSERT INTO tenant_embedding_configs VALUES"
                    " (:t, :u, :k, 'm', NULL, :e, NULL, '2026-01-02 03:04:05')"
                ),
                dict(zip("tuke", row)),
            )
        move_embedding_configs(conn)
        move_embedding_configs(conn)
        assert "tenant_embedding_configs" not in inspect(conn).get_table_names()
        rows = conn.execute(
            text(
                "SELECT tenant_id, provider, base_url, api_key_encrypted, is_active"
                " FROM embedding_models ORDER BY tenant_id"
            )
        ).all()
        assert [tuple(r) for r in rows] == [
            ("a", "openrouter", "https://openrouter.ai/api/v1", "k1", 1),
            ("b", "custom", "https://api.openai.com/v1", "k2", 0),
        ]


def test_former_vectors_are_kept_and_long_notes_marked():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        Base.metadata.create_all(conn)
        conn.execute(
            text(
                "CREATE TABLE embeddings (id TEXT PRIMARY KEY, tenant_id TEXT, target_type TEXT,"
                " target_id TEXT, model_signature TEXT, content_hash TEXT, dimensions INTEGER,"
                " vector_bytes BLOB, updated_at DATETIME)"
            )
        )
        now = "2026-01-02 03:04:05"
        for note_id, size in (("short", 100), ("long", 1000)):
            conn.execute(
                Note.__table__.insert().values(id=note_id, tenant_id="u", title="t", content="x" * size)
            )
        for target_type, target_id in (("note", "short"), ("note", "long"), ("memory", "m")):
            conn.execute(
                text("INSERT INTO embeddings VALUES (:i, 'u', :t, :i, 's', 'h', 1, x'00000000', :n)"),
                {"i": target_id, "t": target_type, "n": now},
            )
        move_embeddings(conn)
        move_embeddings(conn)
        assert "embeddings" not in inspect(conn).get_table_names()
        rows = conn.execute(text("SELECT target_id, source_hash, content_hash FROM embedding_chunks"))
        assert {tuple(r) for r in rows} == {("short", "h", "h"), ("long", "", "h"), ("m", "h", "h")}


async def test_empty_and_frontmatter_only_notes_are_not_embedded(client, provider):
    headers, _ = await register_and_headers(client, "empty_vec", "empty_vec@example.com")
    await _add(client, headers, OPENROUTER)

    empty_cases = [
        {"title": "空白笔记", "content": ""},
        {"title": "仅空白字符", "content": "   \n\t\n  "},
        {"title": "空 Wiki 词条", "content": "---\nstatus: wiki\ntags:\n  - draft\n---\n\n   "},
        {"title": "未命名词条", "content": "---\nstatus: wiki\n---\n\n# 未命名词条\n\n"},
        {"title": "已改名", "content": "# 未命名词条\n\n"},
    ]
    created_empty = []
    for body in empty_cases:
        res = await client.post("/api/v1/notes", json=body, headers=headers)
        assert res.status_code == 201
        created_empty.append(res.json())

    # None of the empty notes should have triggered an embedding call or count as indexable.
    assert provider.calls == []
    overview = await _overview(client, headers)
    assert (overview["indexed_count"], overview["indexable_count"]) == (0, 0)

    listed = (await client.get("/api/v1/notes", headers=headers)).json()
    assert all(item["embedding_status"] == "disabled" for item in listed)

    # Reindexing must also skip empty notes without calling the provider.
    reindex = (await client.post(f"{URL}/reindex", headers=headers)).json()
    assert (reindex["ok"], reindex["indexed_notes"], reindex["errors"]) == (True, 0, 0)
    assert provider.calls == []

    # A note with real body IS embedded; clearing its body removes its stale vectors.
    filled = (
        await client.post(
            "/api/v1/notes",
            json={"title": "有效词条", "content": "---\nstatus: wiki\n---\n\n这里是正文内容"},
            headers=headers,
        )
    ).json()
    assert filled["embedding_status"] == "indexed"
    assert len(provider.calls) == 1
    overview = await _overview(client, headers)
    assert (overview["indexed_count"], overview["indexable_count"]) == (1, 1)

    provider.calls.clear()
    cleared = (
        await client.patch(
            f"/api/v1/notes/{filled['id']}",
            json={"content": "---\nstatus: wiki\n---\n\n"},
            headers=headers,
        )
    ).json()
    assert cleared["embedding_status"] == "disabled"
    assert provider.calls == []
    overview = await _overview(client, headers)
    assert (overview["indexed_count"], overview["indexable_count"]) == (0, 0)
    async with database.AsyncSessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(EmbeddingChunk)) == 0


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("# 标题", False),
        ("---\nstatus: wiki\n---\n\n## 标题\n\n", False),
        ("#", False),
        ("# 标题\n\n正文", True),
        ("# 标题\n## 小节", True),
        ("#标签", True),
        ("正文", True),
    ],
)
def test_a_heading_alone_is_not_worth_a_vector(content, expected):
    assert embedding_service.note_has_embeddable_content(content) is expected
