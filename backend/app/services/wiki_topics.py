"""Topics of the Wiki. A topic is a group right below the Wiki folder.

The table of contents has one section per topic. Only the lines of entries are moved between
these sections, everything else on the page may have been written by the user and stays.

Topics are not fixed: the model may rename, merge and split them as the Wiki grows, and a topic
without entries is removed. Entries that the user has put somewhere only move with their topic.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import asc, delete, desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.core.wiki_pages import WIKI_INDEX_TAG, is_wiki_system_title
from app.models.models import Note, NoteGroup, ResourceCollaborator, WikiConfig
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
from app.services.llm_limits import count_tokens

UNSORTED = "未分类"
MAX_NAME_CHARS = 30
# The model does not add topics beyond that, as many small ones are no help.
MAX_AUTO_TOPICS = 40
# Entries shown to the model in one request, those without a topic first.
MAX_SHOWN_ENTRIES = 300
_LEAST_SHOWN = 5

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
    # The topic and the groups below it, by the id of the topic.
    members: dict[str, list[str]] = field(default_factory=dict)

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
            self.members[group.id] = [group.id]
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
            .execution_options(populate_existing=True)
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
                topics.members.setdefault(topic.id, []).append(group.id)
                stack.extend(children.get(group.id, []))
    return topics


async def load_entries(db: AsyncSession, topics: WikiTopics) -> list[Note]:
    rows = await db.scalars(
        select(Note)
        .where(
            Note.tenant_id == topics.tenant_id,
            Note.group_id.in_([topics.root_id, *topics.name_by_group]),
            Note.deleted_at.is_(None),
        )
        .order_by(desc(Note.updated_at), Note.id)
        # The user may have moved an entry while the model was answering.
        .execution_options(populate_existing=True)
    )
    return [note for note in rows if not is_wiki_system_title(note.title)]


async def describe_topics(db: AsyncSession, topics: WikiTopics) -> str:
    """The list of topics for a prompt."""
    counts = Counter(
        topics.name_by_group.get(note.group_id or "") for note in await load_entries(db, topics)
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
        # Above the first section.
        start = next((i for i, line in enumerate(lines) if line.startswith("## ")), len(lines))
        end = start
        while end > 0 and not lines[end - 1].strip():
            end -= 1
        follows_entry = end > 0 and bool(_ENTRY_LINE_RE.match(lines[end - 1]))
        lines[end:start] = [
            *([] if follows_entry or end == 0 else [""]),
            *entry,
            *([""] if start < len(lines) else []),
        ]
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


def _drop_entries(content: str, titles: Iterable[str]) -> str:
    lines = content.split("\n")
    keys = {title.strip().casefold() for title in titles}
    for line in list(lines):
        if (match := _ENTRY_LINE_RE.match(line)) and match.group(1).strip().casefold() in keys:
            _take_entry(lines, match.group(1).strip().casefold())
    return "\n".join(lines)


def arrange_index(
    content: str, entries: Iterable[IndexEntry], topics: list[str], removed: Iterable[str] = ()
) -> str:
    """Put each entry into the section of its topic. Sections made by the user are left alone.

    Those of topics that were `removed` just now are not among them.
    """
    lines, removed = content.rstrip("\n").split("\n"), list(removed)
    managed = {name.casefold() for name in (*topics, *removed, UNSORTED)}
    sections: dict[str, str | None] = {}
    section: str | None = None
    for line in lines:
        if _is_section_start(line):
            section = line[3:].strip() if line.startswith("## ") else None
        elif match := _ENTRY_LINE_RE.match(line):
            sections.setdefault(match.group(1).strip().casefold(), section)
    entries = list(entries)
    # Lines of deleted entries would keep the heading of a removed topic.
    gone = {name.casefold() for name in removed} - {name.casefold() for name in topics}
    known = {entry.title.strip().casefold() for entry in entries}
    entries += [
        IndexEntry(title, None)
        for title, section in sections.items()
        if section is not None and section.casefold() in gone and title not in known
    ]
    for entry in entries:
        key = entry.title.strip().casefold()
        wanted = entry.topic or (UNSORTED if topics else None)
        if key in sections:
            current = sections[key]
            if (current or "").casefold() == (wanted or "").casefold():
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
    removed: Iterable[str] = (),
    dropped: Iterable[str] = (),
) -> str | None:
    """Bring the table of contents in line with the topics, and add the entries with a summary.

    The lines of the entries that were `dropped` are removed, unless another one has that title.
    """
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
        for note in await load_entries(db, topics)
    ]
    # New entries are listed in the order in which they were written.
    order = {title: i for i, title in enumerate(summaries)}
    entries.sort(key=lambda entry: order.get(entry.title, -1))
    live = {entry.title.strip().casefold() for entry in entries}
    content = _drop_entries(content, [t for t in dropped if t.strip().casefold() not in live])
    arranged = arrange_index(content, entries, topics.names, removed)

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


async def _load_config(db: AsyncSession, tenant_id: str) -> WikiConfig:
    config = await db.scalar(
        select(WikiConfig)
        .where(WikiConfig.tenant_id == tenant_id)
        .execution_options(populate_existing=True)
    )
    assert config is not None
    return config


@dataclass
class _Proposal:
    entries: list[Note]
    current: dict[str, str | None]
    # The topics of all entries after the changes.
    wanted: dict[str, str | None]
    pinned: set[str]
    # Entries without a topic that did not fit into the request.
    remaining: int

    @property
    def changed(self) -> list[Note]:
        return [n for n in self.entries if self.wanted[n.id] != self.current[n.id]]


_ORGANIZE_PROMPT = (
    "你在维护一个个人 Wiki 的主题。下面按现有主题列出了带编号的词条，请检查并给出需要的调整。\n"
    "请严格返回单个 JSON 对象（不要输出 JSON 以外的解释文字），只写有变化的部分，格式如下：\n"
    "{\n"
    '  "topics": [{"from": "现有主题", "to": "新名称或要并入的主题"}],\n'
    '  "moves": [{"topic": "目标主题", "entries": [1, 2]}]\n'
    "}\n"
    "约束：\n"
    "1. 为「未分类」的词条选主题：优先用现有主题，名称逐字照抄；都不合适时才新建。\n"
    "2. 主题不是固定的：重复或过细的主题用 topics 合并，名不副实的用 topics 改名，"
    "太杂的用 moves 拆分；没有词条的主题会自动删除。\n"
    "3. 只在确实更合理时才调整已有主题；已经合适的不要为了换个说法而改动。\n"
    "4. 主题是能容纳多篇词条的大类，名称 2~8 个字，不要直接用词条标题；尽量避免只有一篇词条的主题。\n"
    "5. 标有「手动」的词条由用户放入，不要用 moves 移动它们。\n"
    "6. 每个编号最多出现一次，实在无法归类的不要返回；无需调整时返回两个空数组。"
)


def _list_entries(
    notes: list[Note], current: dict[str, str | None], names: list[str], pinned: set[str]
) -> str:
    numbers = {note.id: i for i, note in enumerate(notes, start=1)}
    blocks = []
    others = []
    for topic in [*dict.fromkeys(names), None]:
        lines = []
        for note in notes:
            if current[note.id] != topic:
                continue
            line = f"{numbers[note.id]}. {note.title} | 标签: {'、'.join(note.tags or []) or '无'}"
            if topic is None:
                line += f" | 摘要: {notes_service.make_excerpt(note.content or '', 120)}"
            lines.append(line + (" | 手动" if note.id in pinned else ""))
        if lines:
            blocks.append(f"## {topic or UNSORTED}\n" + "\n".join(lines))
        elif topic is not None:
            others.append(f"- {topic}")
    if others:
        blocks.append("## 其他现有主题（这次没有列出词条）\n" + "\n".join(others))
    return "\n\n".join(blocks)


async def _propose(db: AsyncSession, tenant_id: str) -> _Proposal:
    from app.services.wiki_engine import extract_json_object

    topics = await _need_topics(db, tenant_id)
    entries = await load_entries(db, topics)
    current = {n.id: topics.name_by_group.get(n.group_id or "") for n in entries}
    pinned = set((await _load_config(db, tenant_id)).topic_pins or [])
    # What the user keeps out of all topics is none of the model's business.
    unsorted = [n for n in entries if current[n.id] is None and n.id not in pinned]
    shown = [*unsorted, *(n for n in entries if current[n.id] is not None)][:MAX_SHOWN_ENTRIES]
    proposal = _Proposal(entries, current, dict(current), pinned, 0)
    if not shown:
        return proposal
    context: int | None = None
    while True:
        limits = await llm_service.get_limits(db, tenant_id, output=4000, context=context)
        room = limits.input - count_tokens(_ORGANIZE_PROMPT) - 100
        listing = _list_entries(shown, current, topics.names, pinned)
        while count_tokens(listing) > room and len(shown) > _LEAST_SHOWN:
            shown = shown[: max(_LEAST_SHOWN, len(shown) * 4 // 5)]
            listing = _list_entries(shown, current, topics.names, pinned)
        try:
            raw_reply = await llm_service.chat_completion(
                db,
                tenant_id,
                [
                    {"role": "system", "content": _ORGANIZE_PROMPT},
                    {"role": "user", "content": listing},
                ],
                json_mode=True,
                temperature=0.2,
                limits=limits,
            )
            break
        except llm_service.LlmContextOverflow as exc:
            context = exc.next_context(limits)
        except llm_service.LlmOutputCut:
            if len(shown) <= _LEAST_SHOWN:
                raise
            shown = shown[: max(_LEAST_SHOWN, len(shown) // 2)]
    proposal.remaining = max(0, len(unsorted) - len(shown))
    reply = extract_json_object(raw_reply)
    renames, moves = reply.get("topics"), reply.get("moves")
    if not isinstance(renames, list) and not isinstance(moves, list):
        raise HTTPException(status_code=502, detail="大模型没有给出可用的归类结果，请重试")

    # The same name in another spelling is the same topic.
    spelling = {name.casefold(): name for name in reversed(topics.names)}

    def read_name(value: object) -> str | None:
        name = clean_topic_name(value)
        return name and spelling.setdefault(name.casefold(), name)

    renamed: dict[str, str] = {}
    for item in renames if isinstance(renames, list) else []:
        if isinstance(item, dict):
            old, new = clean_topic_name(item.get("from")), read_name(item.get("to"))
            known = topics.find(old) if old else None
            if known is not None and new is not None:
                renamed.setdefault(known.name, new)
    for note in entries:
        if (topic := current[note.id]) is not None:
            proposal.wanted[note.id] = renamed.get(topic, topic)

    seen: set[int] = set()
    for item in moves if isinstance(moves, list) else []:
        name = read_name(item.get("topic")) if isinstance(item, dict) else None
        numbers = item.get("entries") if isinstance(item, dict) else None
        if name is None or not isinstance(numbers, list):
            continue
        for number in numbers:
            i = int(number) if str(number).isdecimal() else 0
            if 1 <= i <= len(shown) and i not in seen:
                seen.add(i)
                if shown[i - 1].id not in pinned:
                    proposal.wanted[shown[i - 1].id] = name
    return proposal


async def suggest_topics(db: AsyncSession, actor: ActorContext) -> WikiTopicSuggestOut:
    """What the model would change, and the entries that stay without a topic. Changes nothing."""
    proposal = await _propose(db, actor.tenant_id)
    return WikiTopicSuggestOut(
        suggestions=[
            WikiTopicSuggestionOut(
                note_id=note.id,
                title=note.title,
                current=proposal.current[note.id],
                topic=proposal.wanted[note.id],
            )
            for note in proposal.entries
            if proposal.wanted[note.id] != proposal.current[note.id]
            or (proposal.wanted[note.id] is None and note.id not in proposal.pinned)
        ],
        remaining=proposal.remaining,
    )


async def is_due(db: AsyncSession, tenant_id: str) -> bool:
    """Whether there is something new since the model went over the topics."""
    root_id = await get_root_id(db, tenant_id)
    if root_id is None:
        return False
    entries = await load_entries(db, await load_topics(db, tenant_id, root_id))
    organized_at = ensure_utc((await _load_config(db, tenant_id)).topics_organized_at)
    if organized_at is None:
        return bool(entries)
    return any((ensure_utc(n.created_at) or organized_at) > organized_at for n in entries)


async def is_unfinished(db: AsyncSession, tenant_id: str) -> bool:
    """Whether the last run moved entries, but could not look at all that have no topic."""
    return (await _load_config(db, tenant_id)).topics_organized_at is None and await is_due(
        db, tenant_id
    )


async def organize(db: AsyncSession, actor: ActorContext) -> list[tuple[str, str]]:
    """Apply what the model proposes. Returns the titles and topics of the moved entries."""
    started_at = utcnow()
    proposal = await _propose(db, actor.tenant_id)
    changed = proposal.changed
    titles = {note.id: note.title for note in changed}
    moved: list[tuple[str, str]] = []
    if changed:
        result = await _move_entries(
            db,
            actor,
            {note_id: proposal.wanted[note_id] for note_id in titles},
            expected=proposal.current,
            limit=MAX_AUTO_TOPICS,
        )
        moved = [(titles[note_id], topic or UNSORTED) for note_id, topic in result.items()]
    config = await _load_config(db, actor.tenant_id)
    # The rest of a large Wiki follows the next time.
    config.topics_organized_at = None if proposal.remaining and moved else started_at
    await db.commit()
    return moved


async def _remove_empty_topics(
    db: AsyncSession, topics: WikiTopics, topic_ids: Iterable[str]
) -> list[str]:
    """Remove those of the topics that have no entries. Returns their names."""
    names = []
    for topic_id in topic_ids:
        group_ids = topics.members[topic_id]
        entries = await db.scalar(
            select(func.count())
            .select_from(Note)
            .where(Note.group_id.in_(group_ids), Note.deleted_at.is_(None))
        )
        shares = await db.scalar(
            select(func.count())
            .select_from(ResourceCollaborator)
            .where(
                ResourceCollaborator.resource_type == "note_group",
                ResourceCollaborator.resource_id.in_(group_ids),
            )
        )
        if entries or shares:
            continue
        # Entries in the trash come back to the Wiki, not among the ordinary notes.
        await db.execute(
            update(Note)
            .where(Note.group_id.in_(group_ids))
            .values(group_id=topics.root_id, updated_at=Note.updated_at)
            .execution_options(synchronize_session=False)
        )
        names.append(topics.name_by_group[topic_id])
        await db.execute(
            delete(NoteGroup)
            .where(NoteGroup.id.in_(group_ids))
            .execution_options(synchronize_session=False)
        )
    await db.commit()
    db.expire_all()
    return names


async def _move_entries(
    db: AsyncSession,
    actor: ActorContext,
    wanted: dict[str, str | None],
    *,
    expected: dict[str, str | None] | None = None,
    limit: int | None = None,
) -> dict[str, str | None]:
    """Returns the new topics of the entries that were moved.

    Those that are not in the `expected` topic anymore were moved by the user and stay.
    """
    topics = await _need_topics(db, actor.tenant_id)
    topic_of = {gid: topic_id for topic_id, ids in topics.members.items() for gid in ids}
    group_of = {note.id: note.group_id or "" for note in await load_entries(db, topics)}
    moved: dict[str, str | None] = {}
    left: set[str] = set()
    for note_id, name in wanted.items():
        if note_id not in group_of:
            continue
        current = topics.name_by_group.get(group_of[note_id])
        if current == name or (expected is not None and expected[note_id] != current):
            continue
        group_id = await topics.group_id_for(db, actor, name, limit=limit)
        if group_id == topics.root_id and name is not None:
            continue
        # Sorting is no edit: the date and version of the entry stay as they are.
        await db.execute(
            update(Note)
            .where(Note.id == note_id)
            .values(group_id=group_id, updated_at=Note.updated_at)
            .execution_options(synchronize_session=False)
        )
        moved[note_id] = name
        if group_of[note_id] in topic_of:
            left.add(topic_of[group_of[note_id]])
    if moved:
        await record_audit(
            db,
            actor,
            "assign_wiki_topics",
            "wiki",
            topics.root_id,
            f"调整 {len(moved)} 篇词条的主题",
        )
        removed = await _remove_empty_topics(db, topics, left)
        await update_index(db, actor, topics.root_id, removed=removed)
    return moved


async def assign_topics(
    db: AsyncSession,
    actor: ActorContext,
    assignments: list[WikiTopicAssignment],
    *,
    reviewed: bool = False,
) -> WikiTopicsChangedOut:
    entries = {n.id for n in await load_entries(db, await _need_topics(db, actor.tenant_id))}
    wanted = {a.note_id: clean_topic_name(a.topic) for a in assignments if a.note_id in entries}
    if not wanted:
        raise HTTPException(status_code=404, detail="词条不存在或已被删除")
    moved = await _move_entries(db, actor, wanted)
    config = await _load_config(db, actor.tenant_id)
    pins = {*(config.topic_pins or []), *(a.note_id for a in assignments if a.pinned)}
    config.topic_pins = sorted(pins & entries)
    if reviewed:
        config.topics_organized_at = utcnow()
    await db.commit()
    return WikiTopicsChangedOut(changed=len(moved))


def _need_topic(topics: WikiTopics, group_id: str) -> NoteGroup:
    topic = next((group for group in topics.groups if group.id == group_id), None)
    if topic is None:
        raise HTTPException(status_code=404, detail="主题不存在")
    return topic


async def rename_topic(
    db: AsyncSession, actor: ActorContext, group_id: str, name: str
) -> WikiTopicsChangedOut:
    topics = await _need_topics(db, actor.tenant_id)
    old_name = _need_topic(topics, group_id).name
    new_name = clean_topic_name(name)
    if new_name is None:
        raise HTTPException(status_code=400, detail="请填写主题名称")
    same = topics.find(new_name)
    if same is not None and same.id != group_id:
        same_name = same.name
        # One without entries is not shown anywhere, so it must not be in the way.
        if not await _remove_empty_topics(db, topics, [same.id]):
            raise HTTPException(status_code=409, detail=f"已有主题「{same_name}」")
    if new_name == old_name:
        return WikiTopicsChangedOut(changed=0)
    await notes_service.update_group(db, actor, group_id, NoteGroupUpdate(name=new_name))
    await update_index(db, actor, topics.root_id, renamed=(old_name, new_name))
    return WikiTopicsChangedOut(changed=1)


async def delete_topic(
    db: AsyncSession, actor: ActorContext, group_id: str
) -> WikiTopicsChangedOut:
    """Move the topic to the trash, with its entries."""
    _need_topic(await _need_topics(db, actor.tenant_id), group_id)
    return WikiTopicsChangedOut(changed=len(await delete_folder(db, actor, group_id)))


async def delete_folder(
    db: AsyncSession, actor: ActorContext, group_id: str, *, delete_notes: bool = True
) -> list[Note]:
    """Delete any folder. If it is in the Wiki, the table of contents follows."""
    root_id = await get_root_id(db, actor.tenant_id)
    topics = await load_topics(db, actor.tenant_id, root_id) if root_id else None
    if root_id is None or topics is None or group_id not in topics.name_by_group:
        return await notes_service.delete_group(db, actor, group_id, delete_notes)
    removed = [group.name for group in topics.groups if group.id == group_id]
    # Entries that are kept stay in the Wiki.
    notes = await notes_service.delete_group(
        db, actor, group_id, delete_notes, keep_notes_in=root_id
    )
    dropped = [note.title for note in notes] if delete_notes else []
    await update_index(db, actor, root_id, removed=removed, dropped=dropped)
    return notes


async def list_restored(db: AsyncSession, actor: ActorContext, notes: list[Note]) -> None:
    """Put entries that are back from the trash into the table of contents, if they are missing."""
    root_id = await get_root_id(db, actor.tenant_id)
    if root_id is None:
        return
    topics = await load_topics(db, actor.tenant_id, root_id)
    summaries = {
        note.title: notes_service.make_excerpt(note.content or "", 80) or "Wiki 词条"
        for note in notes
        if note.group_id in {root_id, *topics.name_by_group}
        and not is_wiki_system_title(note.title)
    }
    if summaries:
        await update_index(db, actor, root_id, summaries)
