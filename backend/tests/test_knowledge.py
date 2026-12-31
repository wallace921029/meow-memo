from __future__ import annotations

import asyncio
import io
from datetime import timedelta

import docx
import httpx
import pytest
from sqlalchemy import func, select, update

from app.core import database
from app.core.config import get_settings
from app.core.database import utcnow
from app.models.models import FileAsset, KnowledgeChunk, KnowledgeDocument
from app.services import embedding as embedding_service
from app.services import knowledge_worker
from app.services.document_text import DocumentError, cut_text, decode_text, unwrap_lines
from app.services.knowledge import search_terms
from tests.conftest import new_invite_code, register_and_headers, turn_on_vectors
from tests.test_mcp_alignment import _call, _err, _key, _ok

V1 = "/api/v1"
URL = f"{V1}/knowledge"


@pytest.fixture(autouse=True)
def _storage(tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _pdf(pages: list[list[str]], outline: list[tuple[str, int]] = ()) -> bytes:
    """A minimal PDF with lines of text and bookmarks (title, page index)."""
    count = len(pages)
    marks = 4 + 2 * count
    objects = [
        f"<< /Type /Catalog /Pages 2 0 R /Outlines {marks} 0 R >>",
        f"<< /Type /Pages /Count {count} /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(count))}] >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, lines in enumerate(pages):
        stream = "BT /F1 11 Tf 50 780 Td 16 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {5 + 2 * i} 0 R"
            " /Resources << /Font << /F1 3 0 R >> >> >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    links = f"/First {marks + 1} 0 R /Last {marks + len(outline)} 0 R " if outline else ""
    objects.append(f"<< /Type /Outlines {links}/Count {len(outline)} >>")
    for i, (title, page) in enumerate(outline):
        following = f"/Next {marks + 2 + i} 0 R " if i + 1 < len(outline) else ""
        objects.append(
            f"<< /Title ({title}) /Parent {marks} 0 R {following}/Dest [{4 + 2 * page} 0 R /Fit] >>"
        )
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    return out + f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF".encode()


async def _work() -> int:
    done = 0
    while await knowledge_worker.process_next():
        done += 1
    return done


async def _base(client, headers, name="资料") -> str:
    resp = await client.post(f"{URL}/bases", json={"name": name}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _upload(client, headers, base_id, name, content) -> httpx.Response:
    return await client.post(
        f"{URL}/documents/upload",
        data={"base_id": base_id},
        files={"file": (name, content)},
        headers=headers,
    )


async def _text(client, headers, base_id, title, text, **extra) -> dict:
    resp = await client.post(
        f"{URL}/documents/text",
        json={"base_id": base_id, "title": title, "text": text, **extra},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _search(client, headers, q, **params) -> dict:
    resp = await client.get(f"{URL}/search", params={"q": q, **params}, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _use_model(client, headers, monkeypatch, vector_of=None) -> list[list[str]]:
    calls: list[list[str]] = []

    async def fake(target, texts, timeout=12.0):
        calls.append(texts)
        return [vector_of(t) if vector_of else [1.0, 0.0] for t in texts]

    monkeypatch.setattr(embedding_service, "fetch_embeddings", fake)
    await turn_on_vectors(client, headers)
    resp = await client.post(
        f"{V1}/settings/embedding/models",
        json={"provider": "openrouter", "model": "m", "api_key": "sk-or-test"},
        headers=headers,
    )
    assert resp.status_code in (200, 201), resp.text
    return calls


# --- Reading documents -------------------------------------------------------


def test_wrapped_lines_become_paragraphs_again():
    lines = ["这是一行排满了整个页面宽度的文字，它在这里", "继续下去直到结束。", "新的一段", "1. 列表项"]
    assert unwrap_lines(lines, {}) == (
        "这是一行排满了整个页面宽度的文字，它在这里继续下去直到结束。\n\n新的一段\n\n1. 列表项"
    )
    lines = ["This is a full line of an English docu-", "ment that goes on to the following line", "and ends."]
    assert unwrap_lines(lines, {}) == (
        "This is a full line of an English document that goes on to the following line and ends."
    )


def test_text_files_are_decoded_and_cleaned():
    assert decode_text("你好".encode("gb18030")) == "你好"
    assert decode_text("你好".encode("utf-16")) == "你好"
    content = cut_text("a\x00b\r\nc\ud800d")
    assert content.passages[0].text == "ab\ncd"
    with pytest.raises(DocumentError):
        cut_text(" \n ")


def test_question_without_spaces_is_split_into_terms():
    assert "数据" in search_terms("如何备份数据库？")
    assert search_terms("PostgreSQL 16 索引") == ["postgresql", "16", "索引"]
    assert search_terms("的") == ["的"]


# --- Documents ---------------------------------------------------------------


async def test_pdf_is_read_in_the_background_with_pages_and_sections(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    base_id = await _base(client, headers)
    body = "Dry food should be stored in a cool place and used within six weeks of opening."
    pages = [
        ["Cat manual", f"{title}", *[f"{body} Rule {n}-{i}." for i in range(18)], f"Page {n}"]
        for n, title in enumerate(["Feeding", "Health", "Cleaning", "Travel"], 1)
    ]
    outline = [(title, i) for i, title in enumerate(["Feeding", "Health", "Cleaning", "Travel"])]
    resp = await _upload(client, headers, base_id, "Cat manual.pdf", _pdf(pages, outline))
    assert resp.status_code == 201, resp.text
    document = resp.json()
    assert (document["status"], document["title"]) == ("pending", "Cat manual")
    assert await _work() == 1

    document = (await client.get(f"{URL}/documents/{document['id']}", headers=headers)).json()
    assert (document["status"], document["error"], document["page_count"]) == ("ready", None, 4)
    assert document["file"]["filename"] == "Cat manual.pdf"
    assert (await client.get(document["file"]["signed_url"])).content.startswith(b"%PDF")

    [hit, *_] = (await _search(client, headers, "Rule 3-7"))["hits"]
    assert (hit["page"], hit["document_id"]) == (3, document["id"])
    passages = (await client.get(f"{URL}/documents/{document['id']}/passages", headers=headers)).json()
    text = "\n".join(p["text"] for p in passages["items"])
    assert "# Health" in text and passages["is_markdown"] is False
    # The running header and page numbers are gone.
    assert "Cat manual" not in text and "Page 3" not in text


async def test_word_documents_keep_headings_lists_and_tables(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    file = docx.Document()
    file.add_heading("养猫手册", 0)
    file.add_heading("喂养", 1)
    file.add_paragraph("每天两次。")
    file.add_paragraph("定时", style="List Bullet")
    file.add_paragraph("定量", style="List Bullet")
    table = file.add_table(rows=2, cols=2)
    for cell, value in zip([c for row in table.rows for c in row.cells], "名称 数量 猫粮 a|b".split()):
        cell.text = value
    out = io.BytesIO()
    file.save(out)
    resp = await _upload(client, headers, await _base(client, headers), "手册.docx", out.getvalue())
    await _work()
    url = f"{URL}/documents/{resp.json()['id']}/passages"
    [passage] = (await client.get(url, headers=headers)).json()["items"]
    assert passage["text"] == (
        "# 养猫手册\n\n# 喂养\n\n每天两次。\n\n- 定时\n- 定量\n\n"
        "| 名称 | 数量 |\n| --- | --- |\n| 猫粮 | a\\|b |"
    )


async def test_unreadable_files_explain_why_and_can_be_retried(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    base_id = await _base(client, headers)
    for name, reason in (("a.doc", ".docx"), ("a.exe", "不支持"), ("noextension", "扩展名")):
        resp = await _upload(client, headers, base_id, name, b"x")
        assert resp.status_code == 400 and reason in resp.json()["detail"]
    ids = [
        (await _upload(client, headers, base_id, name, content)).json()["id"]
        for name, content in (("broken.pdf", b"nope"), ("scan.pdf", _pdf([[]])), ("bad.docx", b"PK"))
    ]
    await _work()
    page = (await client.get(f"{URL}/documents", headers=headers)).json()
    errors = {d["id"]: d["error"] for d in page["items"] if d["status"] == "failed"}
    assert [("损坏" in errors[ids[0]]), ("扫描件" in errors[ids[1]]), ("Word" in errors[ids[2]])] == [True] * 3

    # A parser that hangs is stopped, and one that crashes does not take the server along.
    monkeypatch.setattr(knowledge_worker, "TIME_LIMIT_SECONDS", 0)
    retried = (await client.post(f"{URL}/documents/{ids[0]}/retry", headers=headers)).json()
    assert (retried["status"], retried["error"]) == ("pending", None)
    await _work()
    document = (await client.get(f"{URL}/documents/{ids[0]}", headers=headers)).json()
    assert "超时" in document["error"]


async def test_an_abandoned_document_is_picked_up_again(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    base_id = await _base(client, headers)
    document_id = (await _upload(client, headers, base_id, "a.txt", b"hello")).json()["id"]

    async def claim(age: timedelta) -> None:
        async with database.AsyncSessionLocal() as db:
            await db.execute(
                update(KnowledgeDocument).values(status="parsing", claimed_at=utcnow() - age)
            )
            await db.commit()

    await claim(timedelta(seconds=30))
    assert await _work() == 0
    await claim(timedelta(minutes=10))
    assert await _work() == 1
    document = (await client.get(f"{URL}/documents/{document_id}", headers=headers)).json()
    assert document["status"] == "ready"


async def test_failed_upload_leaves_nothing_behind(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    base_id = await _base(client, headers)
    assert (await _upload(client, headers, base_id, "a.txt", b"")).status_code == 400
    async with database.AsyncSessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(KnowledgeDocument)) == 0
        assert await db.scalar(select(func.count()).select_from(FileAsset)) == 0
    # Files are not attached to documents through the general endpoint.
    resp = await client.post(
        f"{V1}/files/upload",
        data={"resource_type": "knowledge", "resource_id": "x"},
        files={"file": ("a.txt", b"x")},
        headers=headers,
    )
    assert resp.status_code == 400


# --- Search ------------------------------------------------------------------


async def test_keyword_search_finds_passages_within_scope(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    first, second = await _base(client, headers, "甲"), await _base(client, headers, "乙")
    filler = "".join(f"第{i}条说明，讲一些无关的内容。" for i in range(60))
    manual = await _text(
        client, headers, first, "手册", f"# 总则\n\n{filler}\n\n# 维护\n\n数据库每天凌晨自动备份。", tags=["运维"]
    )
    await _text(client, headers, second, "百分比 100%_x", "备份电源的说明。")

    # A whole question works without an embedding model.
    result = await _search(client, headers, "数据库怎么备份？")
    assert result["search_mode"] == "keyword"
    [hit, *_] = result["hits"]
    assert hit["document_id"] == manual["id"] and hit["passage_index"] > 0
    assert hit["text"].endswith("# 维护\n\n数据库每天凌晨自动备份。")
    assert {h["base_name"] for h in (await _search(client, headers, "备份"))["hits"]} == {"甲", "乙"}
    assert {h["base_name"] for h in (await _search(client, headers, "备份", base_id=second))["hits"]} == {"乙"}
    assert {h["base_name"] for h in (await _search(client, headers, "备份", tag="运维"))["hits"]} == {"甲"}
    # Wildcards of LIKE are plain characters.
    assert [h["title"] for h in (await _search(client, headers, "100%_x"))["hits"]] == ["百分比 100%_x"]
    assert (await _search(client, headers, "%"))["hits"][0]["title"] == "百分比 100%_x"
    assert (await _search(client, headers, "火星"))["hits"] == []


async def test_semantic_search_uses_the_closest_passage(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")

    def topic(text: str) -> list[float]:
        return [1.0, 0.0] if "宠物" in text or text == "kitty" else [0.0, 1.0]

    calls = await _use_model(client, headers, monkeypatch, topic)
    base_id = await _base(client, headers)
    section = "".join(f"第{i}条规定，内容如下。" for i in range(45))
    text = f"# 预算\n\n{section}\n\n# 招聘\n\n{section}\n\n# 宠物\n\n{section}"
    document = await _text(client, headers, base_id, "制度", text)
    # Searchable right away, before there are vectors.
    assert document["status"] == "indexing" and document["indexed_count"] == 0
    assert (await _search(client, headers, "招聘"))["hits"]
    await _work()
    document = (await client.get(f"{URL}/documents/{document['id']}", headers=headers)).json()
    assert document["status"] == "ready"
    assert document["indexed_count"] == document["passage_count"] == 3
    assert all(text.startswith("制度\n") for batch in calls for text in batch if text != "招聘")

    result = await _search(client, headers, "kitty")
    assert result["search_mode"] == "hybrid"
    assert [h["text"][:4] for h in result["hits"]] == ["# 宠物"]

    # The global search shows a document once, by its best passage.
    [hit] = (await client.post(f"{V1}/search", json={"query": "kitty"}, headers=headers)).json()["hits"]
    assert (hit["resource_type"], hit["id"], hit["passage_index"]) == ("knowledge", document["id"], 2)
    assert (hit["base_name"], hit["score"]) == ("资料", 0.65)


async def test_collected_documents_do_not_flood_the_global_search(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    base_id = await _base(client, headers)
    for i in range(8):
        await _text(client, headers, base_id, f"猫 {i}", "猫 猫 猫 猫 猫")
    await client.post(f"{V1}/notes", json={"title": "日记", "content": "猫"}, headers=headers)

    async def types(scope):
        body = {"query": "猫", "scope": scope}
        hits = (await client.post(f"{V1}/search", json=body, headers=headers)).json()["hits"]
        return [h["resource_type"] for h in hits]

    assert sorted(await types("all")) == ["knowledge"] * 5 + ["note"]
    assert await types("knowledge") == ["knowledge"] * 8


async def test_vectors_follow_the_model_and_failures_are_shown(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    base_id = await _base(client, headers)
    long = "\n\n".join(f"# 第{i}节\n\n" + f"第{i}节的内容很多。" * 40 for i in range(50))
    document = await _text(client, headers, base_id, "长文", long)
    await _text(client, headers, base_id, "短文", "一句话")
    await _work()
    assert (await client.get(f"{V1}/settings/embedding", headers=headers)).json()["indexable_count"] == 2

    # Existing documents get their vectors with the next index run, in steps.
    calls = await _use_model(client, headers, monkeypatch)
    cursor, steps, indexed = None, 0, 0
    while steps == 0 or cursor:
        params = {"limit": 20} | ({"cursor": cursor} if cursor else {})
        step = (
            await client.post(f"{V1}/settings/embedding/reindex", params=params, headers=headers)
        ).json()
        assert step["ok"], step
        indexed += step["indexed_documents"]
        cursor, steps = step["next_cursor"], steps + 1
        assert steps < 9
    assert (steps, indexed, sum(len(c) for c in calls)) == (2, 2, document["passage_count"] + 1)
    overview = (await client.get(f"{V1}/settings/embedding", headers=headers)).json()
    assert (overview["indexed_count"], overview["indexable_count"]) == (2, 2)

    # The provider fails: the document stays usable and says what is missing.
    async def broken(*args, **kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(embedding_service, "fetch_embeddings", broken)
    failed = await _text(client, headers, base_id, "离线", "离线时添加的内容")
    await _work()
    url = f"{URL}/documents/{failed['id']}"
    failed = (await client.get(url, headers=headers)).json()
    assert (failed["status"], failed["indexed_count"]) == ("ready", 0) and failed["index_error"]
    assert (await _search(client, headers, "离线"))["hits"][0]["document_id"] == failed["id"]

    # One refused passage does not keep the others from being computed.
    async def picky(target, texts, timeout=12.0):
        if any("第7节" in t for t in texts):
            raise ValueError("refused")
        return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(embedding_service, "fetch_embeddings", picky)
    await client.post(f"{url}/retry", headers=headers)
    second = await _text(client, headers, base_id, "长文 2", long)
    await _work()
    assert (await client.get(url, headers=headers)).json()["index_error"] is None
    second = (await client.get(f"{URL}/documents/{second['id']}", headers=headers)).json()
    assert second["indexed_count"] == second["passage_count"] - 1 and "1 个片段" in second["index_error"]


# --- Reading, organising, trash ----------------------------------------------


async def test_passages_put_together_are_the_original_text(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    paragraph = "".join(f"第{i}句话在这里。" for i in range(150))
    text = f"# 甲\n\n{paragraph}\n\n# 乙\n\n{paragraph}"
    document = await _text(client, headers, await _base(client, headers), "全文", text)
    url = f"{URL}/documents/{document['id']}/passages"
    rebuilt, start = "", 0
    while True:
        page = (await client.get(url, params={"start": start, "limit": 2}, headers=headers)).json()
        if not page["items"]:
            break
        for item in page["items"]:
            assert item["index"] == start
            joint = "" if item["follows_directly"] or not rebuilt else "\n\n"
            rebuilt = (rebuilt if item["follows_directly"] else rebuilt.rstrip()) + joint + item["text"]
            start += 1
    assert rebuilt == text and start == page["total"] > 2


async def test_documents_are_private_and_organised(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    other, _ = await register_and_headers(
        client, "bob", "bob@example.com", invite_code=await new_invite_code(client, headers)
    )
    first, second = await _base(client, headers, " 甲 "), await _base(client, headers, "乙")
    document = await _text(client, headers, first, "文档", "内容", tags=["a", " a ", "", "b"])
    assert document["tags"] == ["a", "b"] and document["base_name"] == "甲"
    url = f"{URL}/documents/{document['id']}"
    foreign = await _base(client, other)
    for method, path, body in (
        ("GET", url, None),
        ("GET", f"{url}/passages", None),
        ("PATCH", url, {"title": "x"}),
        ("DELETE", url, None),
        ("POST", f"{url}/retry", None),
        ("PATCH", f"{URL}/bases/{first}", {"name": "x"}),
        ("DELETE", f"{URL}/bases/{first}", None),
        ("GET", f"{URL}/documents?base_id={first}", None),
        ("GET", f"{URL}/search?q=x&base_id={first}", None),
        ("POST", f"{URL}/documents/text", {"base_id": first, "title": "x", "text": "x"}),
    ):
        assert (await client.request(method, path, json=body, headers=other)).status_code == 404, path
    assert (await client.patch(url, json={"base_id": foreign}, headers=headers)).status_code == 404
    assert (await _search(client, other, "内容"))["hits"] == []

    moved = (await client.patch(url, json={"base_id": second, "title": "新名"}, headers=headers)).json()
    assert (moved["base_name"], moved["title"], moved["tags"]) == ("乙", "新名", ["a", "b"])
    counts = {b["name"]: b["document_count"] for b in (await client.get(f"{URL}/bases", headers=headers)).json()}
    assert counts == {"甲": 0, "乙": 1}
    for params, total in (({"tag": "A"}, 1), ({"tag": "c"}, 0), ({"q": "新"}, 1), ({"q": "旧"}, 0)):
        page = (await client.get(f"{URL}/documents", params=params, headers=headers)).json()
        assert page["total"] == total, params


async def test_trash_restores_and_purges_documents_with_their_files(client, tmp_path):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")

    def stored() -> int:
        return sum(p.is_file() for p in (tmp_path / "uploads").rglob("*"))

    async def rows(model) -> int:
        async with database.AsyncSessionLocal() as db:
            return await db.scalar(select(func.count()).select_from(model))

    async def trash() -> set[str]:
        return {i["resource_type"] for i in (await client.get(f"{V1}/trash", headers=headers)).json()}

    async def add(name="a.txt") -> tuple[str, str]:
        base = await _base(client, headers)
        document = (await _upload(client, headers, base, name, "猫粮".encode())).json()["id"]
        await _work()
        return base, document

    base, document = await add()
    await client.delete(f"{URL}/documents/{document}", headers=headers)
    assert (await _search(client, headers, "猫粮"))["hits"] == []
    await client.delete(f"{URL}/bases/{base}", headers=headers)
    assert await trash() == {"knowledge_base", "knowledge_document"}
    # Restoring a document brings back the base it is in.
    await client.post(f"{V1}/trash/knowledge_document/{document}/restore", headers=headers)
    assert await trash() == set()
    assert len((await _search(client, headers, "猫粮"))["hits"]) == 1

    # A deleted base hides its documents and brings them back.
    await client.delete(f"{URL}/bases/{base}", headers=headers)
    assert (await client.get(f"{URL}/documents/{document}", headers=headers)).status_code == 404
    assert (await _search(client, headers, "猫粮"))["hits"] == []
    await client.post(f"{V1}/trash/knowledge_base/{base}/restore", headers=headers)
    assert (await client.get(f"{URL}/documents/{document}", headers=headers)).status_code == 200

    await client.delete(f"{URL}/bases/{base}", headers=headers)
    assert stored() == 1
    await client.delete(f"{V1}/trash/knowledge_base/{base}", headers=headers)
    assert (stored(), await rows(KnowledgeDocument), await rows(KnowledgeChunk)) == (0, 0, 0)

    kept_base, _ = await add("kept.txt")
    deleted_base, _ = await add("gone.txt")
    single = (await _upload(client, headers, kept_base, "single.txt", b"x")).json()["id"]
    await client.delete(f"{URL}/documents/{single}", headers=headers)
    await client.delete(f"{URL}/bases/{deleted_base}", headers=headers)
    assert stored() == 3
    await client.delete(f"{V1}/trash/empty", headers=headers)
    assert (stored(), await rows(KnowledgeDocument), await rows(FileAsset)) == (1, 1, 1)


async def test_text_counts_towards_the_storage_used(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    await _text(client, headers, await _base(client, headers), "a", "猫" * 100)
    storage = (await client.get(f"{V1}/auth/storage", headers=headers)).json()
    assert storage["breakdown"]["knowledge_bytes"] == 300


# --- MCP ---------------------------------------------------------------------


async def test_mcp_adds_searches_and_reads_documents(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    key = await _key(client, headers)
    base = await _ok(client, key, "manage_knowledge", action="create_base", name="手册")
    ref = {"base_id": base["id"]}
    added = await _ok(
        client, key, "manage_knowledge", action="add_text", title="猫", text="# 喂养\n\n每天两次。", **ref
    )
    link = await _ok(client, key, "manage_knowledge", action="create_upload_url", **ref)
    resp = await client.post(link["upload_url"], files={"file": ("dog.md", b"# Dog\n\nTwice a day.")})
    assert resp.status_code == 201, resp.text
    uploaded = await _ok(
        client, key, "manage_knowledge", action="upload", filename="b.txt", text="bird", tags=["x"], **ref
    )
    assert uploaded["tags"] == ["x"] and uploaded["file"]["download_url"].startswith("http")
    await _work()

    found = await _ok(client, key, "query_knowledge", query="每天喂几次")
    assert found["hits"][0]["document_id"] == added["id"]
    read = await _ok(client, key, "query_knowledge", view="read", document_id=added["id"])
    assert read["items"][0]["text"].startswith("# 喂养") and read["next_start"] is None
    listed = await _ok(client, key, "query_knowledge", view="documents", **ref)
    assert listed["total"] == 3 and {d["status"] for d in listed["items"]} == {"ready"}
    assert (await _ok(client, key, "query_knowledge", view="bases"))["items"][0]["document_count"] == 3
    hits = (await _ok(client, key, "unified_search", query="Twice", scope="knowledge"))["hits"]
    assert [h["title"] for h in hits] == ["dog"]

    await _ok(client, key, "manage_knowledge", action="delete_document", document_id=added["id"])
    trash = await _ok(client, key, "list_trash", resource_type="knowledge_document")
    assert trash["items"][0]["id"] == added["id"]
    await _ok(client, key, "manage_knowledge", action="restore_document", document_id=added["id"])
    await _ok(client, key, "manage_knowledge", action="delete_base", **ref)
    await _ok(client, key, "manage_knowledge", action="restore_base", **ref)

    # A key for other modules sees nothing of it, and a reading key cannot write.
    notes_key = await _key(client, headers, ["notes:read", "todos:read", "tasks:read"])
    assert "knowledge:read" in await _err(client, notes_key, "query_knowledge", query="猫")
    assert (await _ok(client, notes_key, "unified_search", query="Twice"))["hits"] == []
    assert (await _ok(client, notes_key, "list_files"))["total"] == 0
    reader = await _key(client, headers, ["knowledge:read"])
    assert (await _ok(client, reader, "list_files"))["total"] == 2
    assert "knowledge:write" in await _err(
        client, reader, "manage_knowledge", action="create_base", name="x"
    )
    assert (await _call(client, reader, "list_notes")).get("isError") is True


async def test_workers_process_uploads_until_the_server_stops(tmp_path, monkeypatch):
    """With the real background tasks and a database that handles several connections."""
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from app.main import create_app

    engine = database.build_engine(f"sqlite+aiosqlite:///{tmp_path}/worker.db")
    monkeypatch.setattr(
        database,
        "AsyncSessionLocal",
        async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False),
    )
    await database.init_db(engine)
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with (
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as client,
        knowledge_worker.run_workers(),
    ):
        headers, _ = await register_and_headers(client, "admin", "admin@example.com")
        base_id = await _base(client, headers)
        responses = await asyncio.gather(
            *[_upload(client, headers, base_id, f"{i}.txt", f"text {i}".encode()) for i in range(6)]
        )
        assert {r.status_code for r in responses} == {201}
        async with asyncio.timeout(20):
            while True:
                page = (await client.get(f"{URL}/documents", headers=headers)).json()
                if all(d["status"] == "ready" for d in page["items"]):
                    break
                await asyncio.sleep(0.05)
        assert page["total"] == 6 and {d["passage_count"] for d in page["items"]} == {1}
    await engine.dispose()


async def test_text_documents_can_be_read_and_edited(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    base_id = await _base(client, headers, "笔记式资料")
    doc = await _text(
        client,
        headers,
        base_id,
        "初始标题",
        "# 概述\n\n第一版内容\n\n---\n\n旧关键词 alpha",
        tags=["v1"],
    )
    assert await _work() == 1

    # Read exact source text
    resp = await client.get(f"{URL}/documents/{doc['id']}/text", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["title"] == "初始标题"
    assert "---" in body["text"]
    assert "旧关键词 alpha" in body["text"]

    # Edit title, tags and body text
    updated = await client.patch(
        f"{URL}/documents/{doc['id']}",
        json={
            "title": "更新后的标题",
            "tags": ["v2", "已校对"],
            "text": "# 概述\n\n第二版内容\n\n新关键词 beta",
        },
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "indexing"
    assert updated.json()["title"] == "更新后的标题"
    assert updated.json()["tags"] == ["v2", "已校对"]
    assert await _work() == 1

    # Old keyword is gone, new keyword is searchable
    assert (await _search(client, headers, "alpha"))["hits"] == []
    hits = (await _search(client, headers, "beta"))["hits"]
    assert len(hits) == 1 and hits[0]["document_id"] == doc["id"]

    # Legacy fallback when stored content column is NULL
    async with database.AsyncSessionLocal() as db:
        await db.execute(
            update(KnowledgeDocument).where(KnowledgeDocument.id == doc["id"]).values(content=None)
        )
        await db.commit()
    fallback = await client.get(f"{URL}/documents/{doc['id']}/text", headers=headers)
    assert fallback.status_code == 200
    assert "新关键词 beta" in fallback.json()["text"]

    # Uploaded files cannot have their text body edited directly
    uploaded = await _upload(client, headers, base_id, "note.txt", b"readonly file content")
    assert uploaded.status_code == 201
    file_doc_id = uploaded.json()["id"]
    assert (await client.get(f"{URL}/documents/{file_doc_id}/text", headers=headers)).status_code == 400
    assert (
        await client.patch(
            f"{URL}/documents/{file_doc_id}", json={"text": "overwrite"}, headers=headers
        )
    ).status_code == 400


async def test_knowledge_status_filter_and_item_embedding_status(client, monkeypatch):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")
    base_id = await _base(client, headers, "状态筛选测试")

    # Before enabling an embedding model: notes and memories report embedding_status="disabled"
    note_resp = await client.post(
        f"{V1}/notes", json={"title": "未开向量笔记", "content": "内容正文"}, headers=headers
    )
    assert note_resp.status_code == 201 and note_resp.json()["embedding_status"] == "disabled"
    mem_resp = await client.post(
        f"{V1}/memories", json={"tier": "short", "content": "一条测试记忆"}, headers=headers
    )
    assert mem_resp.status_code == 201 and mem_resp.json()["embedding_status"] == "disabled"

    # Enable embedding model
    await _use_model(client, headers, monkeypatch)

    # Existing note/memory without vectors report "pending"; newly created ones report "indexed"
    assert (
        await client.get(f"{V1}/notes/{note_resp.json()['id']}", headers=headers)
    ).json()["embedding_status"] == "pending"
    assert (
        await client.get(f"{V1}/memories/{mem_resp.json()['id']}", headers=headers)
    ).json()["embedding_status"] == "pending"

    new_note = await client.post(
        f"{V1}/notes", json={"title": "已向量化笔记", "content": "新写的内容"}, headers=headers
    )
    assert new_note.status_code == 201 and new_note.json()["embedding_status"] == "indexed"
    new_mem = await client.post(
        f"{V1}/memories", json={"tier": "long", "content": "新的长期记忆"}, headers=headers
    )
    assert new_mem.status_code == 201 and new_mem.json()["embedding_status"] == "indexed"

    # Knowledge documents: one readable, one failed (blank PDF)
    await _text(client, headers, base_id, "正常文档", "这是一段正常文本")
    bad_upload = await _upload(client, headers, base_id, "empty.txt", b"   ")
    assert bad_upload.status_code == 201
    await _work()

    all_page = (await client.get(f"{URL}/documents", headers=headers)).json()
    assert all_page["total"] == 2
    assert all_page["failed_count"] == 1
    assert all_page["unindexed_count"] == 0

    failed_page = (
        await client.get(f"{URL}/documents", params={"status": "failed"}, headers=headers)
    ).json()
    assert failed_page["total"] == 1
    assert failed_page["failed_count"] == 1
    assert failed_page["items"][0]["status"] == "failed"


async def test_knowledge_base_color_rest_and_mcp(client):
    headers, _ = await register_and_headers(client, "admin", "admin@example.com")

    # REST create with preset color, update to custom hex, clear color, reject invalid color
    created = await client.post(
        f"{URL}/bases",
        json={"name": "研发手册", "description": "技术文档", "color": "cyan"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    base_id = created.json()["id"]
    assert created.json()["color"] == "cyan"

    updated = await client.patch(
        f"{URL}/bases/{base_id}", json={"color": "#14B8A6"}, headers=headers
    )
    assert updated.status_code == 200 and updated.json()["color"] == "#14b8a6"

    cleared = await client.patch(f"{URL}/bases/{base_id}", json={"color": ""}, headers=headers)
    assert cleared.status_code == 200 and cleared.json()["color"] is None

    invalid = await client.post(
        f"{URL}/bases", json={"name": "坏颜色", "color": "rainbow"}, headers=headers
    )
    assert invalid.status_code == 422

    # MCP create_base / update_base / query_knowledge(view="bases") with color
    key = await _key(client, headers, ["knowledge:read", "knowledge:write"])
    mcp_base = await _ok(
        client,
        key,
        "manage_knowledge",
        action="create_base",
        name="MCP 资料库",
        description="由 AI 创建",
        color="indigo",
    )
    assert mcp_base["color"] == "indigo"

    mcp_updated = await _ok(
        client,
        key,
        "manage_knowledge",
        action="update_base",
        base_id=mcp_base["id"],
        color="#3b82f6",
    )
    assert mcp_updated["color"] == "#3b82f6"

    listed = await _ok(client, key, "query_knowledge", view="bases")
    by_id = {b["id"]: b for b in listed["items"]}
    assert by_id[mcp_base["id"]]["color"] == "#3b82f6"



