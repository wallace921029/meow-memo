from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import httpx
import pytest

from app.core import outbound
from app.core.config import get_settings
from app.services import knowledge_worker, web_page
from app.services.document_text import DocumentError, read_web_page
from app.services.web_page import download_page, normalize_url
from tests.conftest import register_and_headers
from tests.test_knowledge import URL, _base, _pdf, _search, _storage, _text, _upload, _work  # noqa: F401
from tests.test_mcp_alignment import _err, _key, _ok

ARTICLE = "".join(f"<p>第{i}段讲猫咪换粮要循序渐进，每次只换一小部分，持续七天左右。</p>" for i in range(8))
PAGE = f"""<!doctype html><html><head><title>换粮指南</title></head><body><nav>首页 登录</nav>
<article><h1>换粮指南</h1>{ARTICLE}<h2>价格</h2><table><tr><th>类型</th><th>价格</th></tr>
<tr><td>鸡肉</td><td>30</td></tr></table></article></body></html>"""


async def _import(client, headers, base_id, url, **extra) -> httpx.Response:
    return await client.post(
        f"{URL}/documents/url", json={"base_id": base_id, "url": url, **extra}, headers=headers
    )


def _serve_page(monkeypatch, body: str | bytes = PAGE, extension: str = ".html") -> list[str]:
    asked = []

    async def fake(url, target):
        asked.append(url)
        target.write_bytes(body if isinstance(body, bytes) else body.encode())
        return extension

    monkeypatch.setattr(knowledge_worker, "download_page", fake)
    return asked


@pytest.mark.parametrize(
    ("typed", "url"),
    [
        (" example.com/a ", "https://example.com/a"),
        ("http://example.com/a?b=1#part", "http://example.com/a?b=1"),
        ("https://例子.中国/路", "https://xn--fsqu00a.xn--fiqs8s/%E8%B7%AF"),
    ],
)
def test_addresses_are_completed(typed, url):
    assert httpx.URL(normalize_url(typed)) == httpx.URL(url)


@pytest.mark.parametrize(
    "typed", ["", "localhost", "ftp://example.com", "file:///etc/passwd", "https://u:p@example.com", "a b"]
)
def test_other_addresses_are_refused(typed):
    with pytest.raises(ValueError):
        normalize_url(typed)


def test_broken_pages_are_read_like_a_browser_does(tmp_path):
    file = tmp_path / "page"
    # A stray </html> and a table around the whole article, in an old encoding.
    file.write_bytes(
        (
            '<html><head><meta charset="gb2312"><title>通知</title></head><body><div>菜单</div></html>'
            f"<table><tr><td>{ARTICLE}</td></tr></table></body></html>"
        ).encode("gb18030")
    )
    content = read_web_page(file)
    text = "".join(p.text for p in content.passages)
    assert content.title == "通知"
    assert "第0段" in text and "第7段" in text and "|" not in text and "\n\n第3段" in text


def test_pages_without_text_are_explained(tmp_path):
    file = tmp_path / "page"
    for page in ("", "<html><body><div id=root></div><script>x()</script></body></html>"):
        file.write_text(page)
        with pytest.raises(DocumentError, match="没有可提取的正文"):
            read_web_page(file)


async def test_page_becomes_a_document_with_its_title(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    base_id = await _base(client, headers)
    asked = _serve_page(monkeypatch)
    created = await _import(client, headers, base_id, "example.com/feeding#top", tags=["喂养"])
    assert created.status_code == 201, created.text
    document = created.json()
    assert (document["kind"], document["status"], document["title"]) == (
        "web",
        "pending",
        "example.com/feeding",
    )
    assert await _work() == 1
    assert asked == ["https://example.com/feeding"]
    document = (await client.get(f"{URL}/documents/{document['id']}", headers=headers)).json()
    assert (document["title"], document["status"], document["tags"]) == ("换粮指南", "ready", ["喂养"])
    assert document["source_url"] == "https://example.com/feeding" and document["file"] is None
    read = (await client.get(f"{URL}/documents/{document['id']}/passages", headers=headers)).json()
    text = "".join(p["text"] for p in read["items"])
    assert read["is_markdown"] and "| 鸡肉 | 30 |" in text and "登录" not in text
    assert (await _search(client, headers, "换粮"))["hits"][0]["title"] == "换粮指南"

    again = await _import(client, headers, base_id, "https://example.com/feeding")
    assert again.status_code == 409 and "换粮指南" in again.json()["detail"]
    other = await _base(client, headers, "另一个")
    assert (await _import(client, headers, other, "https://example.com/feeding")).status_code == 201
    assert (await _import(client, headers, base_id, "ftp://example.com")).status_code == 400


async def test_failed_page_can_be_retried_and_keeps_a_new_name(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    base_id = await _base(client, headers)

    async def refused(url, target):
        raise DocumentError("网站拒绝访问（403）")

    monkeypatch.setattr(knowledge_worker, "download_page", refused)
    document = (await _import(client, headers, base_id, "https://example.com/a")).json()
    await _work()
    link = f"{URL}/documents/{document['id']}"
    failed = (await client.get(link, headers=headers)).json()
    assert (failed["status"], failed["error"]) == ("failed", "网站拒绝访问（403）")
    await client.patch(link, json={"title": "我的标题"}, headers=headers)
    _serve_page(monkeypatch)
    assert (await client.post(f"{link}/retry", headers=headers)).json()["status"] == "pending"
    await _work()
    ready = (await client.get(link, headers=headers)).json()
    assert (ready["status"], ready["title"], ready["error"]) == ("ready", "我的标题", None)


async def test_reading_can_start_at_a_page(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    base_id = await _base(client, headers)
    # Page 3 has no text.
    pages = [
        [] if topic is None else [f"{topic} {chr(97 + i) * 6} eats well every day." for i in range(24)]
        for topic in ("Cat", "Dog", None, "Bird")
    ]
    _serve_page(monkeypatch, _pdf(pages), ".pdf")
    document = (await _import(client, headers, base_id, "https://example.com/a.pdf")).json()
    await _work()
    link = f"{URL}/documents/{document['id']}/passages"

    async def at(page: int) -> dict:
        response = await client.get(link, params={"page": page, "limit": 2}, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    # The page begins in the first passage of the answer, at its mark.
    for page, topic in ((1, "Cat"), (2, "Dog"), (4, "Bird")):
        item = (await at(page))["items"][0]
        place = next(b["offset"] for b in item["page_breaks"] if b["page"] == page)
        assert item["text"][place:].lstrip().startswith(f"{topic} aaaaaa")
    # Nothing is between the mark of a page without text and the next one.
    everything = (await client.get(link, params={"limit": 50}, headers=headers)).json()
    marks = [(b["page"], p["index"], b["offset"]) for p in everything["items"] for b in p["page_breaks"]]
    assert [m[0] for m in marks] == [1, 2, 3, 4]
    (_, passage, start), (_, following, end) = marks[2:]
    assert passage == following and not everything["items"][passage]["text"][start:end].strip()
    assert not everything["is_markdown"]
    assert (await at(99))["items"] == (await at(4))["items"]
    text = await _text(client, headers, base_id, "无页码", "正文内容")
    read = await client.get(f"{URL}/documents/{text['id']}/passages", params={"page": 5}, headers=headers)
    assert read.json()["items"][0]["index"] == 0


async def test_mcp_imports_pages_and_reads_by_page(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    base_id = await _base(client, headers)
    _serve_page(monkeypatch, _pdf([["First page text."], ["Second page text."]]), ".pdf")
    key = await _key(client, headers, ["knowledge:read", "knowledge:write"])
    ref = {"action": "add_url", "base_id": base_id}
    document = await _ok(client, key, "manage_knowledge", url="example.com/x", **ref)
    assert document["kind"] == "web" and document["source_url"] == "https://example.com/x"
    await _work()
    read = await _ok(client, key, "query_knowledge", view="read", document_id=document["id"], page=1)
    assert read["items"][0]["page"] == 1 and read["next_start"] is None
    assert "url" in await _err(client, key, "manage_knowledge", **ref)


# --- Downloading -------------------------------------------------------------


@asynccontextmanager
async def _site(routes: dict[str, bytes]):
    async def answer(reader, writer):
        path = (await reader.readuntil(b"\r\n\r\n")).split()[1].decode()
        writer.write(routes.get(path, b"HTTP/1.1 404 Not Found\r\ncontent-length: 0\r\n\r\n"))
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(answer, "127.0.0.1", 0)
    async with server:
        yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"


def _answer(body: bytes, kind: str, status: str = "200 OK", extra: str = "") -> bytes:
    head = f"HTTP/1.1 {status}\r\ncontent-type: {kind}\r\ncontent-length: {len(body)}\r\n{extra}\r\n"
    return head.encode() + body


async def test_download_follows_redirects_and_detects_the_type(tmp_path, monkeypatch):
    monkeypatch.setattr(outbound, "_is_public", lambda address: address == "127.0.0.1")
    monkeypatch.setattr(web_page, "MAX_BYTES", 1000)
    routes = {
        "/old": _answer(b"", "text/html", "302 Found", "location: /page\r\n"),
        "/page": _answer("猫咪".encode("gbk"), "text/html; charset=gbk"),
        "/paper": _answer(b"%PDF", "application/pdf"),
        "/notes.md": _answer(b"# a", "text/plain"),
        "/photo": _answer(b"x", "image/png"),
        "/big": _answer(b"x" * 1001, "text/html"),
        "/private": _answer(b"", "text/html", "403 Forbidden"),
        "/inside": _answer(b"", "text/html", "302 Found", "location: http://169.254.169.254/meta\r\n"),
        "/file": _answer(b"", "text/html", "302 Found", "location: file:///etc/passwd\r\n"),
        "/loop": _answer(b"", "text/html", "302 Found", "location: /loop\r\n"),
    }
    target = tmp_path / "source"
    async with _site(routes) as site:
        assert await download_page(f"{site}/old", target) == ".html"
        assert target.read_text(encoding="utf-8-sig") == "猫咪"
        assert await download_page(f"{site}/paper", target) == ".pdf"
        assert await download_page(f"{site}/notes.md", target) == ".md"
        for path, reason in {
            "/photo": "不是网页或文档",
            "/big": "内容过大",
            "/private": "拒绝访问",
            "/missing": "不存在",
            "/inside": "内网",
            "/file": "无法打开",
            "/loop": "跳转次数过多",
        }.items():
            with pytest.raises(DocumentError, match=reason):
                await download_page(f"{site}{path}", target)


async def test_internal_addresses_are_never_opened(tmp_path, monkeypatch):
    async with _site({"/": _answer(b"secret", "text/html")}) as site:
        with pytest.raises(DocumentError, match="内网"):
            await download_page(site, tmp_path / "source")
    assert not (tmp_path / "source").exists()

    # Addresses made up by proxy software are only trusted when the owner says so.
    with pytest.raises(outbound.FakeAddressError):
        await outbound.pin_public_address("http://198.18.0.5/")
    with pytest.raises(DocumentError, match="TRUST_FAKE_IP_DNS"):
        await download_page("http://198.18.0.5/", tmp_path / "source")
    monkeypatch.setenv("TRUST_FAKE_IP_DNS", "true")
    get_settings.cache_clear()
    assert (await outbound.pin_public_address("http://198.18.0.5/"))[0] == "http://198.18.0.5/"
    with pytest.raises(outbound.PrivateAddressError):
        await outbound.pin_public_address("http://10.0.0.5/")
