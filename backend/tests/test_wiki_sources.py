"""Deleting the sources of Wiki entries, and building the Wiki from everything there is."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.core import database
from app.models.models import User, WikiCompileJob
from app.services import llm as llm_service
from app.services import knowledge_worker, wiki_worker
from tests.conftest import register_and_headers

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("file_database")]


class Space:
    def __init__(self, client, headers, monkeypatch) -> None:
        self.client, self.headers = client, headers
        self.reply: list[dict] = []
        self.prompts: list[str] = []
        self.during = None

        async def complete(db, tenant_id, messages, **kwargs) -> str:
            self.prompts.append(messages[-1]["content"])
            if self.during is not None:
                await self.during()
            return json.dumps({"summary": "s", "operations": self.reply}, ensure_ascii=False)

        monkeypatch.setattr(llm_service, "chat_completion", complete)

    async def call(self, method: str, path: str, **kwargs):
        resp = await self.client.request(method, f"/api/v1{path}", headers=self.headers, **kwargs)
        assert resp.status_code < 300, resp.text
        return resp.json() if resp.content else None

    async def note(self, title: str, content: str = "正文", **data) -> str:
        data = {"title": title, "content": content, **data}
        return (await self.call("POST", "/notes", json=data))["id"]

    async def document(self, title: str, base: str | None = None) -> str:
        if base is None:
            base = (await self.call("POST", "/knowledge/bases", json={"name": title}))["id"]
        data = {"base_id": base, "title": title, "text": f"{title}的原文"}
        return (await self.call("POST", "/knowledge/documents/text", json=data))["id"]

    async def compile(self, *operations: dict, **sources) -> None:
        self.reply = list(operations)
        await self.call("POST", "/wiki/compile", json=sources)

    async def entries(self) -> dict[str, str]:
        notes = await self.call("GET", "/notes", params={"wiki_only": True})
        return {n["title"]: n["id"] for n in notes if n["title"] not in ("index", "log")}

    async def index(self) -> str:
        notes = await self.call("GET", "/notes", params={"wiki_only": True})
        index = next(n["id"] for n in notes if n["title"] == "index")
        return (await self.call("GET", f"/notes/{index}"))["content"]

    async def restore(self, kind: str, item_id: str) -> None:
        await self.call("POST", f"/trash/{kind}/{item_id}/restore")


@pytest.fixture
async def space(client, monkeypatch):
    headers, _ = await register_and_headers(client, "src", "src@example.com")
    space = Space(client, headers, monkeypatch)
    llm = {"provider": "bailian", "api_key": "sk-test-key-12345678", "model": "m"}
    await space.call("POST", "/settings/llm/models", json=llm)
    return space


def _create(title: str, content: str = "词条正文") -> dict:
    return {"action": "create", "title": title, "content": content}


def _update(note_id: str, title: str, content: str) -> dict:
    return {"action": "update", "note_id": note_id, "title": title, "content": content}


async def test_an_entry_goes_and_comes_back_with_its_note(space):
    a, b = await space.note("甲"), await space.note("乙")
    # The model did not say where it is from, which is known nevertheless.
    await space.compile(_create("只有甲"), _create("甲和乙"), note_ids=[a])
    entries = await space.entries()
    await space.compile(_update(entries["甲和乙"], "甲和乙", "来自乙"), note_ids=[b])

    await space.call("DELETE", f"/notes/{a}")
    assert set(await space.entries()) == {"甲和乙"}
    assert "只有甲" not in await space.index()
    await space.restore("note", a)
    assert await space.entries() == entries
    assert "[[只有甲]]" in await space.index()

    # Once the last of its sources is deleted, the other one goes too.
    await space.call("DELETE", f"/notes/{a}")
    await space.call("DELETE", f"/notes/{b}")
    assert await space.entries() == {}
    await space.restore("note", b)
    assert set(await space.entries()) == {"甲和乙"}


async def test_what_the_user_wrote_stays(space):
    a = await space.note("甲")
    await space.compile(_create("生成的"), note_ids=[a])
    root = (await space.call("GET", "/wiki/config"))["wiki_group_id"]
    mine = await space.note("我写的", "参考 [[甲]]", group_id=root)
    await space.compile(_update(mine, "我写的", "补充 [[甲]]"), note_ids=[a])
    await space.call("DELETE", f"/notes/{a}")
    assert set(await space.entries()) == {"我写的"}


async def test_entries_follow_folders_and_knowledge(space):
    folder = (await space.call("POST", "/note-groups", json={"name": "夹"}))["id"]
    note = await space.note("夹内", group_id=folder)
    base = (await space.call("POST", "/knowledge/bases", json={"name": "库"}))["id"]
    first, second = await space.document("文一", base), await space.document("文二", base)
    await space.compile(_create("来自笔记"), note_ids=[note])
    await space.compile(_create("来自文一", f"[[kb:{first}|文一]]"), document_ids=[first])
    await space.compile(_create("来自文二", f"[[kb:{second}|文二]]"), document_ids=[second])
    everything = await space.entries()
    assert len(everything) == 3

    await space.call("DELETE", f"/note-groups/{folder}")
    assert set(await space.entries()) == {"来自文一", "来自文二"}
    await space.restore("note_group", folder)
    assert await space.entries() == everything

    await space.call("DELETE", f"/knowledge/documents/{first}")
    assert set(await space.entries()) == {"来自笔记", "来自文二"}
    await space.call("DELETE", f"/knowledge/bases/{base}")
    assert set(await space.entries()) == {"来自笔记"}
    # The base comes back without the document that was deleted before.
    await space.restore("knowledge_base", base)
    assert set(await space.entries()) == {"来自笔记", "来自文二"}
    await space.restore("knowledge_document", first)
    assert await space.entries() == everything


async def test_nothing_is_built_from_a_note_deleted_meanwhile(space):
    a = await space.note("甲")

    async def delete() -> None:
        await space.call("DELETE", f"/notes/{a}")

    space.during = delete
    await space.compile(_create("太迟"), note_ids=[a])
    assert await space.entries() == {}


async def test_a_build_handles_all_notes_and_documents_once(space, monkeypatch):
    monkeypatch.setattr(wiki_worker, "_WORKERS_ACTIVE", True)
    monkeypatch.setattr(wiki_worker, "_wake_wiki_worker", lambda tenant_id: None)
    old = await space.note("旧笔记")
    await space.note("空笔记", "# 只有标题")
    await space.document("旧文档")
    while await knowledge_worker.process_next():
        pass

    async def unbuilt() -> int:
        return (await space.call("GET", "/wiki/automation"))["wiki_unbuilt_count"]

    async def build() -> int:
        """Returns how often the model was asked."""
        before = len(space.prompts)
        await space.call("PUT", "/wiki/config", json={"auto_wiki_compile": True})
        async with database.AsyncSessionLocal() as db:
            tenant_id = await db.scalar(select(User.id))
        state = wiki_worker._get_wiki_state(tenant_id)
        while await wiki_worker._process_next(tenant_id, state) is not None:
            pass
        await space.call("PUT", "/wiki/config", json={"auto_wiki_compile": False})
        return len(space.prompts) - before

    async def answer() -> None:
        space.reply = [_create(f"词条{len(space.prompts)}")]

    space.during = answer
    assert await unbuilt() == 2
    assert await build() == 2
    assert await unbuilt() == 0
    async with database.AsyncSessionLocal() as db:
        states = list(await db.scalars(select(WikiCompileJob.state)))
    assert states == ["done", "done"]
    assert await build() == 0

    # Pinning changes nothing in the text. Editing does, and so does a new note while it is off.
    await space.call("PATCH", f"/notes/{old}", json={"is_pinned": True})
    assert await unbuilt() == 0
    await space.call("PATCH", f"/notes/{old}", json={"content": "改过的正文"})
    await space.note("新笔记")
    assert await unbuilt() == 2
    assert await build() == 2
    assert await unbuilt() == 0
    wiki_worker._WIKI_STATES.clear()


async def test_a_manual_build_runs_once(space, monkeypatch):
    monkeypatch.setattr(wiki_worker, "_WORKERS_ACTIVE", True)
    monkeypatch.setattr(wiki_worker, "_wake_wiki_worker", lambda tenant_id: None)
    async with database.AsyncSessionLocal() as db:
        tenant_id = await db.scalar(select(User.id))
    state = wiki_worker._get_wiki_state(tenant_id)

    async def answer() -> None:
        space.reply = [_create(f"词条{len(space.prompts)}")]

    async def work() -> dict:
        while await wiki_worker._process_next(tenant_id, state) is not None:
            pass
        return await space.call("GET", "/wiki/automation")

    space.during = answer
    await space.note("一")
    await space.note("二")
    # Nothing happens before the user asks for it.
    assert (await work())["wiki_unbuilt_count"] == 2 and space.prompts == []

    status = await space.call("POST", "/wiki/build")
    assert status["wiki_build_requested"] and not status["auto_wiki_compile"]
    status = await work()
    assert status["wiki_unbuilt_count"] == 0 and not status["wiki_build_requested"]
    assert len(space.prompts) == 2

    # What is written later waits for the next time.
    await space.note("三")
    assert (await work())["wiki_unbuilt_count"] == 1 and len(space.prompts) == 2

    # Stopped before it began, and asked for again.
    await space.call("POST", "/wiki/build")
    assert not (await space.call("DELETE", "/wiki/build"))["wiki_build_requested"]
    assert (await work())["wiki_unbuilt_count"] == 1 and len(space.prompts) == 2

    async def fail() -> None:
        raise RuntimeError("坏了")

    space.during = fail
    await space.call("POST", "/wiki/build")
    status = await work()
    # It ends with a failure instead of trying for hours. The next click tries again.
    assert not status["wiki_build_requested"] and status["wiki_unbuilt_count"] == 1
    assert status["wiki_last_error"] and status["wiki_retry_at"] is None
    space.during = answer
    await space.call("POST", "/wiki/build")
    status = await work()
    assert status["wiki_unbuilt_count"] == 0 and status["wiki_last_error"] is None
    wiki_worker._WIKI_STATES.clear()


async def test_a_build_needs_a_model(client):
    headers, _ = await register_and_headers(client, "bare", "bare@example.com")
    assert (await client.post("/api/v1/wiki/build", headers=headers)).status_code == 400
