"""Topics of the Wiki. A topic is a group right below the Wiki folder.

The table of contents has one section per topic. Only the lines of entries are moved between
these sections, everything else on the page may have been written by the user and stays.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import asc, desc, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.wiki_pages import WIKI_INDEX_TAG, is_wiki_system_title
from app.models.models import Note, NoteGroup, WikiConfig
from app.schemas.notes import NoteCreate, NoteGroupCreate, NoteGroupUpdate, NoteUpdate
from app.schemas.wiki import (
    WikiTopicAssignment,
    WikiTopicsChangedOut,
    WikiTopicSuggestionOut,
    WikiTopicSuggestOut,
)
from app.services import llm as llm_service
from app.services import notes as notes_service
from app.services.audit import ActorContext, record_audit

UNSORTED = "未分类"
MAX_NAME_CHARS = 30
# The model does not add topics beyond that, as many small ones are no help.
MAX_AUTO_TOPICS = 40
# Entries sorted by the model in one request.
MAX_SUGGESTED_ENTRIES = 150

_ENTRY_LINE_RE = re.compile(r"^[-*] \[\[([^\]|]+)(?:\|[^\]]*)?\]\]")
_NEW_INDEX = "---\ntags:\n  - wiki-index\nstatus: wiki\n---\n\n# Wiki 总目录\n"


def clean_topic_name(name: object) -> str | None:
    """None stands for entries without a topic."""
    cleaned = " ".join(str(name or "").replace("#", " ").split())[:MAX_NAME_CHARS].strip()
    return None if cleaned in ("", UNSORTED) else cleaned


@dataclass
class WikiTopics:
    tenant_id: str
    root_id: str
    groups: list[NoteGroup] = field(default_factory=list)
    # Also has the groups below a topic, whose entries belong to that topic.
    name_by_group: dict[str, str] = field(default_factory=dict)

    @property
    def names(self) -> list[str]:
        return [group.name for group in self.groups]

    def find(self, name: str) -> NoteGroup | None:
        key = name.casefold()
        return next((g for g in self.groups if g.name.strip().casefold() == key), None)

    async def group_id_for(
        self, db: AsyncSession, actor: ActorContext, name: str | None, *, limit: int | None = None
    ) -> str:
        """The group of the topic, which is created if there is none. The Wiki folder for None."""
        if name is None:
            return self.root_id
        if (group := self.find(name)) is None:
            if limit is not None and len(self.groups) >= limit:
                return self.root_id
            created = await notes_service.create_group(
                db, actor, NoteGroupCreate(name=name, parent_id=self.root_id)
            )
            group = await db.get(NoteGroup, created.id)
            assert group is not None
            self.groups.append(group)
            self.name_by_group[group.id] = group.name
        return group.id


async def get_root_id(db: AsyncSession, tenant_id: str) -> str | None:
    return await db.scalar(
        select(WikiConfig.wiki_group_id)
        .join(NoteGroup, NoteGroup.id == WikiConfig.wiki_group_id)
        .where(WikiConfig.tenant_id == tenant_id, NoteGroup.deleted_at.is_(None))
    )


async def load_topics(db: AsyncSession, tenant_id: str, root_id: str) -> WikiTopics:
    topics = WikiTopics(tenant_id, root_id)
    # Another folder that was chosen for one compilation is not divided into topics.
    if root_id != await get_root_id(db, tenant_id):
        return topics
    groups = list(
        await db.scalars(
            select(NoteGroup)
            .where(NoteGroup.tenant_id == tenant_id, NoteGroup.deleted_at.is_(None))
            .order_by(asc(NoteGroup.sort_order), asc(NoteGroup.created_at), NoteGroup.id)
        )
    )
    children: dict[str | None, list[NoteGroup]] = {}
    for group in groups:
        children.setdefault(group.parent_id, []).append(group)
    topics.groups = children.get(root_id, [])
    for topic in topics.groups:
        stack = [topic]
        while stack:
            group = stack.pop()
            if group.id not in topics.name_by_group:
                topics.name_by_group[group.id] = topic.name
                stack.extend(children.get(group.id, []))
    return topics


async def _load_entries(db: AsyncSession, topics: WikiTopics) -> list[Note]:
    rows = await db.scalars(
        select(Note)
        .where(
            Note.tenant_id == topics.tenant_id,
            Note.group_id.in_([topics.root_id, *topics.name_by_group]),
            Note.deleted_at.is_(None),
        )
        .order_by(desc(Note.updated_at), Note.id)
    )
    return [note for note in rows if not is_wiki_system_title(note.title)]


async def describe_topics(db: AsyncSession, topics: WikiTopics) -> str:
    """The list of topics for a prompt."""
    counts = Counter(
        topics.name_by_group.get(note.group_id or "") for note in await _load_entries(db, topics)
    )
    lines = [f"- {name}（{counts[name]} 篇）" for name in topics.names if counts[name]]
    return "\n".join(lines) or "（还没有主题）"


# --- Table of contents ---------------------------------------------------------


@dataclass(frozen=True)
class IndexEntry:
    title: str
    topic: str | None
    # Only entries with a summary are added if they are missing.
    summary: str | None = None


def _is_section_start(line: str) -> bool:
    return line.startswith(("# ", "## "))


def _section_of(lines: list[str], position: int) -> str | None:
    for line in reversed(lines[:position]):
        if line.startswith("## "):
            return line[3:].strip()
        if line.startswith("# "):
            return None
    return None


def _take_entry(lines: list[str], key: str) -> list[str]:
    """Cut out the entry with its indented lines, and its section if nothing else is in there."""
    start = next(
        i
        for i, line in enumerate(lines)
        if (match := _ENTRY_LINE_RE.match(line)) and match.group(1).strip().casefold() == key
    )
    end = start + 1
    while end < len(lines) and lines[end].strip() and lines[end][0] in " \t":
        end += 1
    taken = lines[start:end]
    del lines[start:end]
    head = start - 1
    while head >= 0 and not lines[head].strip():
        head -= 1
    tail = start
    while tail < len(lines) and not lines[tail].strip():
        tail += 1
    is_last = tail == len(lines) or _is_section_start(lines[tail])
    if head >= 0 and lines[head].startswith("## ") and is_last:
        del lines[head:tail]
    return taken


def _put_entry(lines: list[str], section: str | None, entry: list[str]) -> None:
    while lines and not lines[-1].strip():
        lines.pop()
    if section is None:
        follows_entry = bool(lines) and bool(_ENTRY_LINE_RE.match(lines[-1]))
        lines.extend(entry if follows_entry or not lines else ["", *entry])
        return
    key = section.casefold()
    for i, line in enumerate(lines):
        if line.startswith("## ") and line[3:].strip().casefold() == key:
            end = i + 1
            while end < len(lines) and not _is_section_start(lines[end]):
                end += 1
            while not lines[end - 1].strip():
                end -= 1
            lines[end:end] = ["", *entry] if end == i + 1 else entry
            return
    lines.extend(["", f"## {section}", "", *entry])


def arrange_index(content: str, entries: Iterable[IndexEntry], topics: list[str]) -> str:
    """Put each entry into the section of its topic. Sections made by the user are left alone."""
    lines = content.rstrip("\n").split("\n")
    managed = {name.casefold() for name in (*topics, UNSORTED)}
    sections: dict[str, str | None] = {}
    section: str | None = None
    for line in lines:
        if _is_section_start(line):
            section = line[3:].strip() if line.startswith("## ") else None
        elif match := _ENTRY_LINE_RE.match(line):
            sections.setdefault(match.group(1).strip().casefold(), section)
    for entry in entries:
        key = entry.title.strip().casefold()
        wanted = entry.topic or (UNSORTED if topics else None)
        if key in sections:
            current = sections[key]
            if wanted is None or (current or "").casefold() == wanted.casefold():
                continue
            if current is None and entry.topic is None:
                continue
            if current is not None and current.casefold() not in managed:
                continue
            _put_entry(lines, wanted, _take_entry(lines, key))
        elif entry.summary is not None and not re.search(
            rf"\[\[{re.escape(entry.title)}(?:\||\]\])", content
        ):
            _put_entry(lines, wanted, [f"- [[{entry.title}]] — {entry.summary}"])
        else:
            continue
        sections[key] = wanted
    return "\n".join(lines) + "\n"


async def update_index(
    db: AsyncSession,
    actor: ActorContext,
    root_id: str,
    summaries: dict[str, str] | None = None,
    *,
    renamed: tuple[str, str] | None = None,
) -> str | None:
    """Bring the table of contents in line with the topics, and add the entries with a summary."""
    summaries = summaries or {}
    pages = await db.scalars(
        select(Note)
        .where(
            Note.tenant_id == actor.tenant_id,
            Note.group_id == root_id,
            Note.deleted_at.is_(None),
        )
        .execution_options(populate_existing=True)
    )
    by_title = {page.title.strip().lower(): page for page in pages}
    index = by_title.get("index") or by_title.get("index.md")
    if index is None and not summaries:
        return None

    content = _NEW_INDEX if index is None else index.content or ""
    if renamed is not None:
        old, new = renamed
        content = re.sub(
            rf"(?m)^## {re.escape(old)}[ \t]*$", lambda _match: f"## {new}", content
        )
    topics = await load_topics(db, actor.tenant_id, root_id)
    entries = [
        IndexEntry(
            note.title,
            topics.name_by_group.get(note.group_id or ""),
            summaries.get(note.title),
        )
        for note in await _load_entries(db, topics)
    ]
    # New entries are listed in the order in which they were written.
    order = {title: i for i, title in enumerate(summaries)}
    entries.sort(key=lambda entry: order.get(entry.title, -1))
    arranged = arrange_index(content, entries, topics.names)

    if index is None:
        created = await notes_service.create_note(
            db,
            actor,
            NoteCreate(
                title="index",
                content=arranged,
                group_id=root_id,
                tags=[WIKI_INDEX_TAG],
                is_pinned=True,
            ),
        )
        return created.id
    if arranged.rstrip("\n") != (index.content or "").rstrip("\n"):
        # Pages from before the tag, or created by hand, have to be recognized as well.
        tags = notes_service.normalize_tags([*(index.tags or []), WIKI_INDEX_TAG])
        await notes_service.update_note(
            db,
            actor,
            index.id,
            NoteUpdate(content=arranged, tags=tags),
            change_source="llm_wiki",
            change_summary="LLM Wiki 更新总目录",
        )
    return index.id


# --- Sorting entries -----------------------------------------------------------


async def _need_topics(db: AsyncSession, tenant_id: str) -> WikiTopics:
    root_id = await get_root_id(db, tenant_id)
    if root_id is None:
        raise HTTPException(status_code=404, detail="还没有 Wiki 目录")
    return await load_topics(db, tenant_id, root_id)


async def suggest_topics(db: AsyncSession, actor: ActorContext) -> WikiTopicSuggestOut:
    """Ask the model for topics of the entries that have none. Nothing is changed."""
    from app.services.wiki_engine import extract_json_object

    topics = await _need_topics(db, actor.tenant_id)
    unsorted = [
        note
        for note in await _load_entries(db, topics)
        if (note.group_id or "") not in topics.name_by_group
    ]
    notes = unsorted[:MAX_SUGGESTED_ENTRIES]
    if not notes:
        return WikiTopicSuggestOut()
    system_prompt = (
        "你在整理一个个人 Wiki，请把下面编号列出的词条归入主题。\n"
        "请严格返回单个 JSON 对象（不要输出 JSON 以外的解释文字），格式如下：\n"
        '{"topics": [{"name": "主题名称", "entries": [1, 2]}]}\n'
        "约束：\n"
        "1. 优先使用现有主题，名称逐字照抄；都不合适时才新建。\n"
        "2. 新主题是能容纳多篇词条的大类，名称 2~8 个字，不要直接用词条标题。\n"
        "3. 主题数量宜少，尽量避免只有一篇词条的主题。\n"
        "4. 每个编号只能出现一次；实在无法归类的编号不要返回。"
    )
    listing = "\n".join(
        f"{i}. {note.title} | 标签: {'、'.join(note.tags or []) or '无'} | "
        f"摘要: {notes_service.make_excerpt(note.content or '', 120)}"
        for i, note in enumerate(notes, start=1)
    )
    existing = await describe_topics(db, topics)
    # Do not keep a database transaction open while the model answers.
    await db.commit()
    raw_reply = await llm_service.chat_completion(
        db,
        actor.tenant_id,
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"## 现有主题\n{existing}\n\n## 待归类词条\n{listing}"},
        ],
        json_mode=True,
        temperature=0.2,
        max_tokens=4000,
    )
    proposed = extract_json_object(raw_reply).get("topics")
    topic_by_number: dict[int, str] = {}
    for item in proposed if isinstance(proposed, list) else []:
        name = clean_topic_name(item.get("name")) if isinstance(item, dict) else None
        numbers = item.get("entries") if isinstance(item, dict) else None
        if name is None or not isinstance(numbers, list):
            continue
        known = topics.find(name)
        for number in numbers:
            if str(number).isdigit():
                topic_by_number.setdefault(int(number), known.name if known else name)
    if not topic_by_number:
        raise HTTPException(status_code=502, detail="大模型没有给出可用的归类结果，请重试")
    return WikiTopicSuggestOut(
        suggestions=[
            WikiTopicSuggestionOut(note_id=note.id, title=note.title, topic=topic_by_number.get(i))
            for i, note in enumerate(notes, start=1)
        ],
        remaining=len(unsorted) - len(notes),
    )


async def assign_topics(
    db: AsyncSession, actor: ActorContext, assignments: list[WikiTopicAssignment]
) -> WikiTopicsChangedOut:
    topics = await _need_topics(db, actor.tenant_id)
    entries = {note.id: note for note in await _load_entries(db, topics)}
    wanted = {a.note_id: clean_topic_name(a.topic) for a in assignments if a.note_id in entries}
    if not wanted:
        raise HTTPException(status_code=404, detail="词条不存在或已被删除")
    changed = 0
    for note_id, name in wanted.items():
        if topics.name_by_group.get(entries[note_id].group_id or "") == name:
            continue
        group_id = await topics.group_id_for(db, actor, name)
        # Sorting is no edit: the date and version of the entry stay as they are.
        await db.execute(
            update(Note)
            .where(Note.id == note_id)
            .values(group_id=group_id, updated_at=Note.updated_at)
            .execution_options(synchronize_session=False)
        )
        changed += 1
    if changed:
        await record_audit(
            db, actor, "assign_wiki_topics", "wiki", topics.root_id, f"调整 {changed} 篇词条的主题"
        )
        await db.commit()
        db.expire_all()
        await update_index(db, actor, topics.root_id)
    return WikiTopicsChangedOut(changed=changed)


async def rename_topic(
    db: AsyncSession, actor: ActorContext, group_id: str, name: str
) -> WikiTopicsChangedOut:
    topics = await _need_topics(db, actor.tenant_id)
    topic = next((group for group in topics.groups if group.id == group_id), None)
    if topic is None:
        raise HTTPException(status_code=404, detail="主题不存在")
    new_name = clean_topic_name(name)
    if new_name is None:
        raise HTTPException(status_code=400, detail="请填写主题名称")
    same = topics.find(new_name)
    if same is not None and same.id != group_id:
        raise HTTPException(status_code=409, detail=f"已有主题「{same.name}」")
    old_name = topic.name
    if new_name == old_name:
        return WikiTopicsChangedOut(changed=0)
    await notes_service.update_group(db, actor, group_id, NoteGroupUpdate(name=new_name))
    await update_index(db, actor, topics.root_id, renamed=(old_name, new_name))
    return WikiTopicsChangedOut(changed=1)
