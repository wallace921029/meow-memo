"""Compiles documents and notes into Wiki entries with the language model.

A source of any length is read as a whole. What does not fit into one request is divided, and every
call of `compile_sources_to_wiki` takes one step: it compiles as much as one request can hold and
keeps in the database how far it came, so that a stopped run goes on where it was.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field, replace
from typing import Any
from weakref import WeakValueDictionary

from fastapi import HTTPException, status
from sqlalchemy import asc, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.core.wiki_pages import is_wiki_system_title
from app.models.models import KnowledgeChunk, KnowledgeDocument, Note
from app.schemas.notes import NoteCreate, NoteUpdate
from app.schemas.wiki import (
    WikiCompiledNoteOut,
    WikiCompileRequest,
    WikiCompileResultOut,
    WikiSourceProgressOut,
)
from app.services import embedding as embedding_service
from app.services import embedding_queue, wiki_engine, wiki_jobs, wiki_topics
from app.services import llm as llm_service
from app.services import notes as notes_service
from app.services import wiki_links as wiki_links_service
from app.services.audit import ActorContext, record_audit
from app.services.frontmatter import parse_frontmatter
from app.services.llm_limits import Limits, count_tokens
from app.services.source_parts import count_parts, cut_part, heading_path, relevant_excerpt

logger = logging.getLogger(__name__)

# In tokens. A larger context is not used up, as the model gets superficial with too much at once.
_STEP_TOKENS = 18_000
_MERGE_TOKENS = 48_000
_OUTPUT_TOKENS = 6_000
_LEAST_STEP_TOKENS = 400
# Existing entries shown to the model, which decides between updating one and adding a new one.
_MAX_CATALOG_NOTES = 40
_CATALOG_SHARE = 0.3
# An entry of this size is not to grow any further.
_LONG_ENTRY_CHARS = 12_000
# Added to the similarity (at most 1) of an entry whose title is in the sources.
_TITLE_MENTION_SCORE = 0.35
# Of the entries that earlier parts of the same source went into, the latest are always shown.
_MAX_ENTRIES_OF_SOURCE = 15
# How long a compile waits for the vectors of notes that were just saved.
_EMBEDDING_WAIT_SECONDS = 20.0
# Automatic compilation asks first if a source takes more requests than this.
MAX_AUTOMATIC_PARTS = 20

# One step at a time per account, so that a step sees the entries and the progress of the last one.
_LOCKS: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
# Sources that the model could not handle in time, and which share of a step to try next.
_SHARES: dict[tuple[str, str], float] = {}
_LEAST_SHARE = 1 / 16


class TooLongForAutomatic(Exception):
    """The user has to agree first."""

    def __init__(self, progress: wiki_jobs.Progress) -> None:
        super().__init__("too long")
        self.progress = progress


@dataclass
class _Source:
    kind: wiki_jobs.Kind
    id: str
    title: str
    citation: str
    text: str
    url: str | None
    progress: wiki_jobs.Progress

    @property
    def key(self) -> tuple[wiki_jobs.Kind, str]:
        return self.kind, self.id


@dataclass
class _Part:
    source: _Source
    end: int
    total: int

    @property
    def start(self) -> int:
        return self.source.progress.offset

    @property
    def number(self) -> int:
        return len(self.source.progress.marks) + 1

    @property
    def is_last(self) -> bool:
        return self.end >= len(self.source.text)

    def describe(self) -> str:
        source = self.source
        lines = (
            [
                f"### [知识库文档] 标题: {source.title}",
                f"- 文档ID: {source.id}",
                f"- 引用语法: {source.citation}",
                f"- 来源URL: {source.url or '无'}",
            ]
            if source.kind == "document"
            else [
                f"### [原始笔记] 标题: {source.title}",
                f"- 笔记ID: {source.id}",
                f"- 引用语法: {source.citation}",
            ]
        )
        if self.total > 1:
            lines.append(f"- 篇幅: 长文的第 {self.number}/{self.total} 部分")
            if path := heading_path(source.text, self.start):
                lines.append(f"- 开头所在章节: {' > '.join(path)}")
        return "\n".join([*lines, f"正文:\n{source.text[self.start : self.end].strip()}"])


@dataclass
class _EntryUpdate:
    note: Note
    title: str
    draft: str
    tags: list[str]
    summary: str


@dataclass
class _Creation:
    title: str
    content: str
    tags: list[str]
    summary: str
    topic: str | None


@dataclass
class _Plan:
    """What the model wants to write. Nothing has been written yet."""

    summary: str = ""
    index_entries: list[dict[str, Any]] = field(default_factory=list)
    updates: dict[str, _EntryUpdate] = field(default_factory=dict)
    creations: dict[str, _Creation] = field(default_factory=dict)
    changes: dict[str, dict[str, Any]] = field(default_factory=dict)
    refused: bool = False


# --- Sources -------------------------------------------------------------------


async def _load_document_text(db: AsyncSession, doc: KnowledgeDocument) -> str:
    if doc.kind == "text" and doc.content:
        return doc.content
    chunks = await db.scalars(
        select(KnowledgeChunk.text)
        .where(KnowledgeChunk.document_id == doc.id)
        .order_by(asc(KnowledgeChunk.chunk_index))
    )
    return "\n\n".join(chunks)


class _Queue:
    """The sources of a request, loaded one after another as they are needed."""

    def __init__(
        self,
        db: AsyncSession,
        tenant_id: str,
        keys: list[tuple[wiki_jobs.Kind, str]],
        group_id: str,
        *,
        automatic: bool,
    ) -> None:
        self.db = db
        self.tenant_id = tenant_id
        self.keys = keys
        self.group_id = group_id
        self.automatic = automatic
        self.one_at_a_time = False
        self.skipped: list[str] = []
        # Compiled before, and not changed since.
        self.finished: list[_Source] = []
        self._loaded: dict[tuple[wiki_jobs.Kind, str], _Source | None] = {}

    async def _load(self, key: tuple[wiki_jobs.Kind, str]) -> _Source | None:
        kind, item_id = key
        model = KnowledgeDocument if kind == "document" else Note
        item = await self.db.scalar(
            select(model).where(
                model.id == item_id,
                model.tenant_id == self.tenant_id,
                model.deleted_at.is_(None),
            )
        )
        if item is None:
            return None
        if kind == "document":
            text, url = await _load_document_text(self.db, item), item.source_url
            citation = f"[[kb:{item.id}|{item.title}]]"
        else:
            text, url, citation = item.content or "", None, f"[[{item.title}]]"
        text = text.rstrip()
        if not text:
            self.skipped.append(item.title)
            return None
        job = await wiki_jobs.find(self.db, kind, item_id)
        progress = wiki_jobs.read_progress(job).still_valid(text)
        start_over = progress.group_id not in (None, self.group_id)
        if not self.automatic:
            # Who asks for it once more wants all of it to be compiled.
            settled = job is not None and job.state == "done"
            start_over = start_over or settled or progress.offset >= len(text)
        if start_over:
            progress = replace(progress, marks=(), entries=())
        source = _Source(
            kind, item_id, item.title, citation, text, url, replace(progress, group_id=self.group_id)
        )
        if progress.offset >= len(text):
            self.finished.append(source)
            return None
        return source

    async def take(self, budget: int) -> list[_Part]:
        """As much as one request can hold: several short sources, or a part of a long one."""
        parts: list[_Part] = []
        left = budget
        for key in self.keys:
            if key not in self._loaded:
                self._loaded[key] = await self._load(key)
            if (source := self._loaded[key]) is None:
                continue
            start = source.progress.offset
            rest = source.text[start:]
            tokens = count_tokens(rest)
            if tokens <= left:
                end = len(source.text)
            elif parts and (tokens <= budget or left < budget // 2):
                break  # Better in a request of its own.
            else:
                end = cut_part(source.text, start, left)
            done = len(source.progress.marks)
            after = count_parts(source.text[end:], budget)
            parts.append(_Part(source, end, done + 1 + after))
            left -= count_tokens(source.text[start:end])
            if after or self.one_at_a_time or left < budget // 20:
                break
        return parts

    async def look_ahead(self) -> None:
        """Skip what cannot be compiled, so that whatever is still pending has something to do."""
        for key in self.keys:
            if key not in self._loaded:
                self._loaded[key] = await self._load(key)
                if self._loaded[key] is not None:
                    break

    def pending(self, done: set[tuple[wiki_jobs.Kind, str]], kind: wiki_jobs.Kind) -> list[str]:
        return [
            key[1]
            for key in self.keys
            if key[0] == kind
            and key not in done
            and self._loaded.get(key, key) is not None
        ]


# --- What the model is asked ---------------------------------------------------

_COMPILE_FORMAT = (
    "请严格返回单个 JSON 对象（不要输出 JSON 以外的解释文字），格式如下：\n"
    "{\n"
    '  "summary": "本次编译的一句话总结",\n'
    '  "operations": [\n'
    "    {\n"
    '      "action": "create 或 update",\n'
    '      "note_id": "若更新已有词条则填其 id，否则 null",\n'
    '      "title": "词条标题（不要包含 .md，不要使用 index 或 log）",\n'
    '      "topic": "仅 create：词条所属主题的名称",\n'
    '      "tags": ["标签1", "标签2"],\n'
    '      "content": "create 时为完整 Markdown 正文（必须含 YAML frontmatter、[[词条双链]] 以及 [[kb:文档ID|文档标题]] 源文件引用）；update 时只写新资料带来的新增或更正内容（同样带引用，不含 frontmatter）",\n'
    '      "summary": "这篇词条的一句话摘要"\n'
    "    }\n"
    "  ],\n"
    '  "index_entries": [{"title": "词条标题", "one_liner": "一句话摘要"}]\n'
    "}\n"
    "约束：\n"
    "1. 每次编译生成或更新 1~5 篇高度提炼的主题词条，避免碎片化。\n"
    "2. 若新资料属于已有词条主题，务必使用 update。目录只显示原文开头，不要猜测或复述其余原文，系统随后会把你写的内容合并进去。\n"
    "3. 关键事实务必标注原始引用 `[[kb:文档ID|文档标题]]` 或 `[[笔记标题]]`。\n"
    "4. 不要在 operations 中修改 index 或 log，系统会自动维护它们。\n"
    "5. topic 优先从「现有主题」中选最贴切的一个，名称逐字照抄；都不合适时才新建一个能容纳多篇词条的大类（2~8 个字），不要用词条标题当主题。\n"
    "6. 目录中标有「已很长」的词条不要再扩充：把新内容写成更具体的新词条，并用双链指向它。"
)
_PART_RULE = (
    "\n7. 标有「长文的第 i/n 部分」的资料每次只给出一段，其余部分会分别处理。只整理这一段里的内容，"
    "不要猜测其他部分；与前面部分已建的词条同主题时用 update。这一段没有值得收录的内容"
    "（如目录、版权页、参考文献）时，operations 返回空数组。"
)


async def _pick_catalog_notes(
    db: AsyncSession, tenant_id: str, notes: list[Note], parts: list[_Part]
) -> list[Note]:
    """The Wiki entries that the parts most likely belong to, or all of a small Wiki.

    Without vectors, entries named in the sources come first, then the latest ones.
    """
    if len(notes) <= _MAX_CATALOG_NOTES:
        return notes
    # The source, or an entry of the compile before, may have been saved a moment ago.
    await embedding_queue.wait_until_idle(tenant_id, _EMBEDDING_WAIT_SECONDS)
    similarity = await embedding_service.score_notes_by_sources(
        db,
        tenant_id,
        [n.id for n in notes],
        documents={p.source.id: (p.start, p.end) for p in parts if p.source.kind == "document"},
        source_notes={p.source.id: (p.start, p.end) for p in parts if p.source.kind == "note"},
    )
    haystack = "\n".join(
        f"{p.source.title}\n{p.source.text[p.start : p.end]}" for p in parts
    ).lower()
    of_source = {e for p in parts for e in p.source.progress.entries[-_MAX_ENTRIES_OF_SOURCE:]}

    def score(note: Note) -> float:
        title = note.title.strip().lower()
        mentioned = len(title) > 1 and title in haystack
        return (
            similarity.get(note.id, 0.0)
            + (_TITLE_MENTION_SCORE if mentioned else 0.0)
            + (2.0 if note.id in of_source else 0.0)
        )

    # Sorting is stable, so entries with the same score stay in order of their last update.
    return sorted(notes, key=score, reverse=True)[:_MAX_CATALOG_NOTES]


def _describe_catalog(notes: list[Note], room: int) -> tuple[str, list[Note]]:
    """The list of entries, as far as there is room, and those that are in it."""
    lines: list[str] = []
    shown: list[Note] = []
    for note in notes:
        content = note.content or ""
        size = f" | 已很长（{len(content)} 字）" if len(content) > _LONG_ENTRY_CHARS else ""
        excerpt = content[:160].replace("\n", " ")
        line = f"- id={note.id} | title={note.title}{size} | 摘要: {excerpt}"
        if (room := room - count_tokens(line)) < 0:
            break
        lines.append(line)
        shown.append(note)
    if not notes:
        return "（当前 Wiki 目录为空）", []
    more = f"（共 {len(notes)} 篇，其余未列出）" if len(shown) < len(notes) else ""
    return "\n".join([*lines, more]).strip(), shown


class _Compiler:
    """One step: asks the model with as much as it can take, and with less if that was too much."""

    def __init__(
        self,
        db: AsyncSession,
        tenant_id: str,
        schema: str,
        instruction: str,
        queue: _Queue,
        entries: list[Note],
        topics_text: str,
    ) -> None:
        self.db = db
        self.tenant_id = tenant_id
        self.schema = schema
        self.instruction = instruction
        self.queue = queue
        self.entries = entries
        self.topics_text = topics_text
        # The most that the model has turned out to take.
        self.context: int | None = None
        # Of what a step may hold at most, what the model can handle.
        self.share = 1.0
        self.parts: list[_Part] = []

    async def _limits(self) -> Limits:
        return await llm_service.get_limits(
            self.db, self.tenant_id, output=_OUTPUT_TOKENS, context=self.context
        )

    async def plan(self) -> _Plan:
        """Both requests to the model. `parts` then tells what they were about."""
        while True:
            limits = await self._limits()
            system = f"{self.schema}\n\n{_COMPILE_FORMAT}{_PART_RULE}"
            frame = count_tokens(system + self.topics_text + self.instruction) + 100
            room = limits.input - frame
            for_sources = min(_STEP_TOKENS, int(room * (1 - _CATALOG_SHARE)))
            if for_sources < _LEAST_STEP_TOKENS:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"当前大模型的上下文太小（约 {limits.context} tokens），放不下编译说明和资料。"
                        "请换用上下文更大的模型，或在「设置 → AI 配置」中填写实际的上下文长度"
                    ),
                )
            key = self.parts[0].source.key if self.parts else self.queue.keys[0]
            self.share = min(self.share, _SHARES.get(key, 1.0))
            budget = max(_LEAST_STEP_TOKENS, int(for_sources * self.share))
            self.parts = await self.queue.take(budget)
            if not self.parts:
                return _Plan()
            if self.queue.automatic:
                self._check_length(for_sources)
            # Less to read is less to write, and faster.
            less = max(_LEAST_SHARE, min(self.share, self._size() / for_sources) / 2)
            try:
                return await self._ask(limits, system, room)
            except llm_service.LlmContextOverflow as exc:
                self.context = exc.next_context(limits)
            except llm_service.LlmOutputCut:
                if less >= self.share or self._size() <= _LEAST_STEP_TOKENS:
                    raise
                self.share = less
            except HTTPException as exc:
                if llm_service.is_about_content(exc):
                    if len(self.parts) > 1:
                        # Only the source that it is about is to fail.
                        self.queue.one_at_a_time = True
                        continue
                    if self.parts[0].total > 1:
                        # The rest of a long source is not to suffer from it.
                        logger.info("The model refused a part of %s: %s", key[1], exc.detail)
                        return _Plan(refused=True)
                elif exc.status_code == 504 or isinstance(exc, wiki_engine.UnusableJson):
                    # The next attempt is easier for the model.
                    _SHARES[self.parts[0].source.key] = less
                raise

    def _size(self) -> int:
        return sum(count_tokens(p.source.text[p.start : p.end]) for p in self.parts)

    def _check_length(self, budget: int) -> None:
        source = self.parts[0].source
        left = count_parts(source.text[source.progress.offset :], budget)
        if left > MAX_AUTOMATIC_PARTS and not source.progress.approved:
            parts = len(source.progress.marks) + left
            raise TooLongForAutomatic(replace(source.progress, parts=parts))

    async def _ask(self, limits: Limits, system: str, room: int) -> _Plan:
        candidates = await _pick_catalog_notes(self.db, self.tenant_id, self.entries, self.parts)
        described = "\n\n---\n\n".join(part.describe() for part in self.parts)
        catalog, _ = _describe_catalog(candidates, room - count_tokens(described))
        prompt = (
            f"## 现有主题\n{self.topics_text}\n\n"
            f"## 现有 Wiki 词条目录\n{catalog}\n\n"
            f"## 本次待编译的原始资料\n\n{described}"
        )
        if self.instruction:
            prompt += f"\n\n## 用户额外要求\n{self.instruction}"
        raw_reply = await llm_service.chat_completion(
            self.db,
            self.tenant_id,
            [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            json_mode=True,
            temperature=0.2,
            limits=limits,
        )
        plan = self._read_plan(raw_reply)
        if plan.updates:
            # Asked for before anything is written, so a failed request leaves the Wiki as it was.
            plan.changes = await self._request_entry_edits(list(plan.updates.values()))
        return plan

    def _read_plan(self, raw_reply: str) -> _Plan:
        data = wiki_engine.extract_json_object(raw_reply)
        operations = data.get("operations")
        # A part of a long text may hold nothing but, say, a list of references.
        may_be_empty = operations == [] and any(part.total > 1 for part in self.parts)
        if not may_be_empty and (not isinstance(operations, list) or not operations):
            raise wiki_engine.UnusableJson("大模型未生成任何 Wiki 词条操作，请重试")
        index_entries = data.get("index_entries")
        plan = _Plan(
            summary=str(data.get("summary") or "").strip(),
            index_entries=index_entries if isinstance(index_entries, list) else [],
        )
        by_id = {n.id: n for n in self.entries}
        by_title = {n.title.strip().lower(): n for n in reversed(self.entries)}
        for op in operations:
            if not isinstance(op, dict):
                continue
            title = str(op.get("title") or "").strip()[:255]
            content = str(op.get("content") or "").strip()
            if not title or not content or is_wiki_system_title(title):
                continue
            raw_tags = op.get("tags")
            tags = [str(t).strip() for t in raw_tags if str(t).strip()][:10] if isinstance(raw_tags, list) else []
            summary = str(op.get("summary") or "").strip()[:200]
            updating = str(op.get("action") or "create").lower() == "update"
            # An entry of the same name is never added a second time.
            note = by_title.get(title.lower())
            if updating:
                note = by_id.get(str(op.get("note_id") or "").strip()) or note
            if note is not None:
                draft = parse_frontmatter(content)[1].strip() or content
                if (earlier := plan.updates.get(note.id)) is not None:
                    earlier.draft += f"\n\n{draft}"
                    earlier.tags += tags
                else:
                    kept_title = title if updating else note.title
                    plan.updates[note.id] = _EntryUpdate(note, kept_title, draft, tags, summary)
            elif (same := plan.creations.get(title.lower())) is not None:
                same.content += f"\n\n{parse_frontmatter(content)[1].strip()}"
                same.tags += tags
            else:
                topic = wiki_topics.clean_topic_name(op.get("topic"))
                plan.creations[title.lower()] = _Creation(title, content, tags, summary, topic)
        if not plan.updates and not plan.creations and not may_be_empty:
            raise wiki_engine.UnusableJson("大模型返回的词条内容为空，未执行写入")
        return plan

    # --- Merging into existing entries ---

    async def _request_entry_edits(self, updates: list[_EntryUpdate]) -> dict[str, dict[str, Any]]:
        """Ask how to work each draft into its entry, now that the model can read the entry.

        The answer holds only changes, so what the model leaves out or cuts short is not lost.
        Entries that have no answer in the end get their draft added at the end.
        """
        system = f"{self.schema}\n\n{_MERGE_FORMAT}"
        frame = count_tokens(system + self.instruction) + 100
        changes: dict[str, dict[str, Any]] = {}
        waiting = [updates]
        while waiting:
            group = waiting.pop()
            limits = await self._limits()
            room = min(int(_MERGE_TOKENS * self.share), limits.input - frame)
            groups = _divide(group, room)
            if len(groups) > 1:
                waiting.extend(groups)
                continue
            blocks = [block for update in group if (block := _describe_entry(update, room))]
            if not blocks:
                continue
            prompt = "\n\n---\n\n".join(blocks)
            if self.instruction:
                prompt += f"\n\n---\n\n# 用户额外要求\n{self.instruction}"
            try:
                raw_reply = await llm_service.chat_completion(
                    self.db,
                    self.tenant_id,
                    [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                    json_mode=True,
                    temperature=0.2,
                    limits=limits,
                )
                entries = wiki_engine.extract_json_object(raw_reply).get("entries")
            except llm_service.LlmContextOverflow as exc:
                self.context = exc.next_context(limits)
                waiting.append(group)
                continue
            except llm_service.LlmOutputCut:
                if len(group) > 1:
                    waiting += [group[: len(group) // 2], group[len(group) // 2 :]]
                continue
            except wiki_engine.UnusableJson as exc:
                logger.warning("Wiki merge reply was unusable, drafts are appended: %s", exc.detail)
                continue
            except HTTPException as exc:
                if not llm_service.is_about_content(exc):
                    raise
                logger.info("The model refused to merge, drafts are appended: %s", exc.detail)
                continue
            for entry in entries if isinstance(entries, list) else []:
                if isinstance(entry, dict):
                    changes[str(entry.get("note_id") or "").strip()] = entry
        return changes


_MERGE_FORMAT = (
    "现在要把新内容合并进已有词条。词条原文由系统保留，你只需返回改动，不要复述全文。\n"
    "请严格返回单个 JSON 对象（不要输出 JSON 以外的解释文字），格式如下：\n"
    "{\n"
    '  "entries": [\n'
    "    {\n"
    '      "note_id": "词条 id",\n'
    '      "edits": [{"old_text": "原文片段", "new_text": "替换后的片段"}],\n'
    '      "append": "追加到文末的 Markdown，没有则为空字符串"\n'
    "    }\n"
    "  ]\n"
    "}\n"
    "约束：\n"
    "1. old_text 必须从原文逐字复制，并且在原文中只出现一次；在能唯一定位的前提下尽量短。\n"
    "2. new_text 会替换 old_text：保留其中仍成立的事实与引用，在此基础上补充或更正。\n"
    "3. 要在某处插入内容时，以该处的标题或句子作为 old_text，new_text 写成「原句 + 新内容」。\n"
    "4. 找不到合适位置的新内容放进 append；原文已有的信息不要重复添加。\n"
    "5. 新内容中的 `[[kb:...]]` 与 `[[...]]` 引用必须一并保留。\n"
    "6. 每篇词条都要返回一项；确实没有新信息时，edits 为空数组，append 为空字符串。"
)


def _divide(updates: list[_EntryUpdate], room: int) -> list[list[_EntryUpdate]]:
    """Groups of entries that can be read together in full."""
    groups: list[list[_EntryUpdate]] = []
    left = 0
    for update in updates:
        size = count_tokens(update.note.content or "") + count_tokens(update.draft) + 60
        if not groups or size > left:
            groups.append([])
            left = room
        groups[-1].append(update)
        left -= size
    return groups


def _describe_entry(update: _EntryUpdate, room: int) -> str | None:
    """None if not even a part of the entry fits next to the new content."""
    content = update.note.content or ""
    room -= count_tokens(update.draft) + 60
    if room < min(300, count_tokens(content)):
        return None
    shown = relevant_excerpt(content, update.draft, room)
    cut = "" if shown == content else "（原文较长，只显示开头和与新内容相关的部分）"
    return (
        f"# 词条 note_id={update.note.id} | title={update.note.title}\n\n"
        f"## 原文{cut}\n{shown}\n\n"
        f"## 待合并的新内容\n{update.draft}"
    )


def _merge_into_entry(content: str, changes: dict[str, Any] | None, draft: str) -> str:
    """Apply the model's changes without losing text of the entry.

    New text that cannot be put in its place goes to the end. So does the draft if there is no
    usable answer for the entry.
    """
    edits = changes.get("edits") if changes else None
    append = changes.get("append") if changes else None
    additions: list[str] = []
    if isinstance(edits, list) or isinstance(append, str):
        for edit in edits if isinstance(edits, list) else []:
            if not isinstance(edit, dict):
                continue
            old, new = str(edit.get("old_text") or ""), str(edit.get("new_text") or "")
            if not new.strip():
                continue
            # A much shorter text would drop facts rather than correct them.
            if old and content.count(old) == 1 and len(new) * 2 >= len(old):
                content = content.replace(old, new)
            else:
                additions.append(new.strip())
        if isinstance(append, str):
            additions.append(append.strip())
    else:
        additions.append(draft)
    for text in additions:
        if text and text not in content:
            content = f"{content.rstrip()}\n\n{text}\n"
    return content


# --- One step ------------------------------------------------------------------


async def compile_sources_to_wiki(
    db: AsyncSession, actor: ActorContext, payload: WikiCompileRequest, *, automatic: bool = False
) -> WikiCompileResultOut:
    """Compile as much of the sources as one request to the model can hold.

    `automatic` only compiles what is new, and raises TooLongForAutomatic if that is very much.
    """
    keys: list[tuple[wiki_jobs.Kind, str]] = [
        *(("document", item_id) for item_id in dict.fromkeys(payload.document_ids)),
        *(("note", item_id) for item_id in dict.fromkeys(payload.note_ids)),
    ]
    if not keys:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="请至少选择 1 篇知识库文档或笔记作为编译原料",
        )
    lock = _LOCKS.setdefault(actor.tenant_id, asyncio.Lock())
    # Ends the transaction, so that what was written meanwhile is seen.
    await db.commit()
    async with lock:
        return await _take_step(db, actor, payload, keys, automatic=automatic)


async def _take_step(
    db: AsyncSession,
    actor: ActorContext,
    payload: WikiCompileRequest,
    keys: list[tuple[wiki_jobs.Kind, str]],
    *,
    automatic: bool,
) -> WikiCompileResultOut:
    started_at = utcnow()
    wiki_group = await wiki_engine.ensure_wiki_group(db, actor, payload.wiki_group_id)
    config = await wiki_engine.get_wiki_config(db, actor.tenant_id)
    # Load existing entries of this Wiki (for incremental update & avoiding duplicates)
    subtree_ids = await wiki_links_service._collect_subtree_group_ids(
        db, actor.tenant_id, wiki_group.id
    )
    rows = await db.scalars(
        select(Note)
        .where(
            Note.tenant_id == actor.tenant_id,
            Note.group_id.in_(subtree_ids),
            Note.deleted_at.is_(None),
        )
        .order_by(desc(Note.updated_at))
    )
    topics = await wiki_topics.load_topics(db, actor.tenant_id, wiki_group.id)
    queue = _Queue(db, actor.tenant_id, keys, wiki_group.id, automatic=automatic)
    compiler = _Compiler(
        db,
        actor.tenant_id,
        config.effective_schema,
        (payload.instruction or "").strip(),
        queue,
        [n for n in rows if not is_wiki_system_title(n.title)],
        await wiki_topics.describe_topics(db, topics),
    )
    plan = await compiler.plan()
    parts = compiler.parts
    if not parts and not queue.finished:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="所选资料均无可用文本内容（请先确认知识库文档已解析成功）",
        )
    # Ends the read transaction, so that edits made in the meantime are seen below.
    await db.commit()
    if parts and not await _any_left(db, parts):
        # Deleted while the model was working, so no entry may be made from them any more.
        plan = _Plan(refused=plan.refused)

    compiled = await _write_entries(
        db, actor, plan, wiki_group.id, topics if wiki_group.id == config.wiki_group_id else None
    )
    summary = plan.summary or f"已编译生成/更新 {len(compiled)} 篇 Wiki 词条"
    index_id = log_id = None
    if parts:
        log_line = _log_line(parts, compiled, summary, refused=plan.refused)
        if compiled:
            index_id, log_id = await wiki_engine._upsert_index_and_log(
                db, actor, wiki_group.id, compiled, plan.index_entries, log_line
            )
        else:
            log_id = await wiki_engine._append_log(db, actor, wiki_group.id, log_line)
        await record_audit(
            db,
            actor,
            "wiki_compile",
            "wiki",
            wiki_group.id,
            f"LLM Wiki 编译 {len(compiled)} 篇词条：{summary[:120]}",
        )

    done = {source.key: source.progress for source in queue.finished}
    progress_out: list[WikiSourceProgressOut] = []
    entry_ids = [note.note_id for note in compiled]
    created_ids = [note.note_id for note in compiled if note.action == "created"]
    for part in parts:
        source = part.source
        progress = replace(
            source.progress.add(
                source.text, part.end, entry_ids, created=created_ids, refused=plan.refused
            ),
            parts=part.total,
        )
        if part.is_last:
            done[source.key] = progress
            _SHARES.pop(source.key, None)
        else:
            await wiki_jobs.save_progress(db, actor.tenant_id, *source.key, progress)
        progress_out.append(
            WikiSourceProgressOut(
                kind=source.kind,
                id=source.id,
                title=source.title,
                parts_done=len(progress.marks),
                parts_total=part.total,
                refused_parts=progress.refused,
            )
        )
    await wiki_jobs.mark_compiled(db, actor.tenant_id, compiled=done, started_at=started_at)
    await db.commit()

    await queue.look_ahead()
    pending_documents = queue.pending(set(done), "document")
    pending_notes = queue.pending(set(done), "note")
    return WikiCompileResultOut(
        wiki_group_id=wiki_group.id,
        summary=summary,
        notes=compiled,
        complete=not pending_documents and not pending_notes,
        pending_document_ids=pending_documents,
        pending_note_ids=pending_notes,
        progress=progress_out,
        skipped_titles=queue.skipped,
        index_note_id=index_id,
        log_note_id=log_id,
    )


async def _any_left(db: AsyncSession, parts: list[_Part]) -> bool:
    for source in {part.source.key: part.source for part in parts}.values():
        model = KnowledgeDocument if source.kind == "document" else Note
        if await db.scalar(
            select(model.id).where(model.id == source.id, model.deleted_at.is_(None))
        ):
            return True
    return False


def _log_line(
    parts: list[_Part], compiled: list[WikiCompiledNoteOut], summary: str, *, refused: bool
) -> str:
    sources = "、".join(
        f"{p.source.citation}（第 {p.number}/{p.total} 部分）" if p.total > 1 else p.source.citation
        for p in parts
    )
    if refused:
        return f"**ingest** 来源：{sources} → 大模型拒绝处理，这一部分没有编译"
    links = "、".join(f"[[{note.title}]]" for note in compiled) or "没有需要收录的内容"
    return f"**ingest** 来源：{sources} → {links}（{summary}）"


async def _write_entries(
    db: AsyncSession,
    actor: ActorContext,
    plan: _Plan,
    wiki_group_id: str,
    topics: wiki_topics.WikiTopics | None,
) -> list[WikiCompiledNoteOut]:
    compiled: list[WikiCompiledNoteOut] = []
    for update in plan.updates.values():
        note = await db.get(Note, update.note.id, populate_existing=True)
        if note is None or note.deleted_at is not None:
            # Deleted while the model was working. What is new is kept nevertheless.
            plan.creations.setdefault(
                update.title.lower(),
                _Creation(update.title, update.draft, update.tags, update.summary, None),
            )
            continue
        content = _merge_into_entry(note.content or "", plan.changes.get(note.id), update.draft)
        tags = notes_service.normalize_tags([*(note.tags or []), *update.tags])
        changed = (content, update.title, tags) != (note.content, note.title, list(note.tags or []))
        if changed:
            await notes_service.update_note(
                db,
                actor,
                note.id,
                NoteUpdate(title=update.title, content=content, tags=tags),
                change_source="llm_wiki",
                change_summary=update.summary or "LLM Wiki 增量编译更新",
            )
        compiled.append(
            WikiCompiledNoteOut(
                note_id=note.id,
                title=note.title,
                action="updated" if changed else "unchanged",
                summary=update.summary,
            )
        )
    for creation in plan.creations.values():
        group_id = wiki_group_id
        if topics is not None:
            group_id = await topics.group_id_for(
                db, actor, creation.topic, limit=wiki_topics.MAX_AUTO_TOPICS
            )
        created = await notes_service.create_note(
            db,
            actor,
            NoteCreate(
                title=creation.title, content=creation.content, group_id=group_id, tags=creation.tags
            ),
        )
        compiled.append(
            WikiCompiledNoteOut(
                note_id=created.id, title=created.title, action="created", summary=creation.summary
            )
        )
    return compiled
