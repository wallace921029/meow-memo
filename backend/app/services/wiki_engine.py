"""LLM Wiki engine: Schema config, Save-Answer, and Lint.

Sources are compiled in `wiki_compile`, and questions are answered in `wiki_ask`.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import asc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.core.wiki_pages import WIKI_LOG_TAG, is_wiki_system_title
from app.models.models import KnowledgeDocument, Note, NoteGroup, NoteLink, WikiConfig
from app.schemas.notes import NoteCreate, NoteGroupCreate, NoteOut, NoteUpdate
from app.schemas.wiki import (
    AutomationStatusOut,
    WikiCompiledNoteOut,
    WikiConfigOut,
    WikiConfigUpdate,
    WikiEntryCreate,
    WikiHeldItemOut,
    WikiLintOut,
    WikiLintRequest,
    WikiSaveAnswerRequest,
    WikiSemanticIssueOut,
)
from app.services import embedding as embedding_service
from app.services import llm as llm_service
from app.services import notes as notes_service
from app.services import web_search, wiki_jobs
from app.services import wiki_links as wiki_links_service
from app.services import wiki_topics
from app.services.audit import ActorContext, record_audit
from app.services.llm_limits import count_tokens
from app.services.source_parts import cut_part

logger = logging.getLogger(__name__)

_MAX_LOGGED_MOVES = 20

DEFAULT_WIKI_SCHEMA = """# Meow Memo LLM Wiki 编纂规范（Schema）

你正在维护用户的个人 LLM Wiki（结构化 Markdown 知识百科）。请遵守以下约定：

1. **三层分离原则**：
   - 知识库文档与原始随手记是只读事实源（Layer 1），绝不篡改原文。
   - Wiki 目录下的 Markdown 笔记是持续演化、高度提炼的知识词条（Layer 2）。

2. **双链与源文件引用语法（必须使用）**：
   - 引用另一篇 Wiki 笔记：`[[目标笔记标题]]` 或 `[[目标笔记标题|显示名]]`
   - 引用知识库原始文档（只读溯源）：`[[kb:文档ID|文档标题]]`（例如 `[[kb:abc-123|手冲水温指南]]`）
   - 每篇 Wiki 词条的关键事实都应尽量挂上对应的 `[[kb:...]]` 原文出处或 `[[笔记标题]]` 关联。

3. **词条结构建议**：
   - 开头使用 YAML Frontmatter 记录 `tags` 与 `status: wiki`。
   - 先用 1~2 句话概括核心定义，再用小标题、要点列表或对比表格组织知识。
   - 已有同名或同主题词条时，**优先增量更新 / 局部 Patch 融合新信息**，不要制造重复词条。

4. **索引与日志**：
   - `index`（总目录）按主题维护词条导航与一句话摘要，每个主题一个二级标题。
   - `log`（变更日志）按时间记录每次编译（ingest）、沉淀（query-save）与巡检（lint）。

5. **主题**：
   - 每个主题是 Wiki 目录下的一个子分组，新词条放进最贴切的主题；`index` 与 `log` 留在 Wiki 目录本身。
   - 优先使用已有主题；新主题应是能容纳多篇词条的大类，名称 2~8 个字。
"""


def _build_effective_schema(custom_schema: str) -> str:
    extra = (custom_schema or "").strip()
    if not extra:
        return DEFAULT_WIKI_SCHEMA.strip()
    return f"{DEFAULT_WIKI_SCHEMA.strip()}\n\n## 用户自定义规则\n{extra}"


async def _get_or_init_config_row(db: AsyncSession, tenant_id: str) -> WikiConfig | None:
    return (
        await db.execute(select(WikiConfig).where(WikiConfig.tenant_id == tenant_id))
    ).scalar_one_or_none()


async def get_wiki_config(db: AsyncSession, tenant_id: str) -> WikiConfigOut:
    cfg = await _get_or_init_config_row(db, tenant_id)
    group_id = cfg.wiki_group_id if cfg else None
    group_name: str | None = None
    if group_id:
        grp = (
            await db.execute(
                select(NoteGroup).where(
                    NoteGroup.id == group_id,
                    NoteGroup.tenant_id == tenant_id,
                    NoteGroup.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if grp is not None:
            group_name = grp.name
        else:
            group_id = None

    active_llm = await llm_service.get_active_llm_model(db, tenant_id)
    custom_schema = cfg.custom_schema if cfg else ""
    return WikiConfigOut(
        wiki_group_id=group_id,
        wiki_group_name=group_name,
        custom_schema=custom_schema,
        effective_schema=_build_effective_schema(custom_schema),
        auto_embedding=bool(cfg.auto_embedding) if cfg is not None else False,
        auto_wiki_compile=bool(cfg.auto_wiki_compile) if cfg is not None else False,
        auto_wiki_organize=bool(cfg.auto_wiki_organize) if cfg is not None else False,
        has_active_llm=(active_llm is not None),
        active_llm_model=active_llm.model if active_llm else None,
        supports_web_search=await web_search.is_available(db, tenant_id, active_llm),
    )


async def get_automation_status(db: AsyncSession, tenant_id: str) -> AutomationStatusOut:
    from app.services.wiki_worker import get_automation_runtime, wiki_group_ids

    # Read first: the counts of a run that has ended have to be the final ones.
    runtime = get_automation_runtime(tenant_id)
    cfg = await get_wiki_config(db, tenant_id)
    row = await _get_or_init_config_row(db, tenant_id)
    emb_overview = await embedding_service.get_embedding_overview(db, tenant_id)
    active_emb = next((m for m in emb_overview.models if m.is_active), None)
    lint = await wiki_links_service.lint_wiki_graph(db, tenant_id, group_id=cfg.wiki_group_id)
    embedding_missing = active_emb is not None and emb_overview.indexed_count < emb_overview.indexable_count
    jobs = await wiki_jobs.get_status(db, tenant_id)
    wiki_groups = await wiki_group_ids(db, tenant_id)
    part: tuple[int, int] | None = runtime["wiki_current_part"]  # type: ignore[assignment]
    return AutomationStatusOut(
        auto_embedding=cfg.auto_embedding,
        auto_wiki_compile=cfg.auto_wiki_compile,
        has_active_embedding=(active_emb is not None),
        active_embedding_model=active_emb.model if active_emb else None,
        embedding_indexed_count=emb_overview.indexed_count,
        embedding_total_count=emb_overview.indexable_count,
        embedding_running=bool(runtime["embedding_running"]),
        embedding_last_error=runtime["embedding_last_error"] if embedding_missing else None,  # type: ignore[arg-type]
        embedding_retry_at=(
            runtime["embedding_retry_at"] if embedding_missing and cfg.auto_embedding else None  # type: ignore[arg-type]
        ),
        has_active_llm=cfg.has_active_llm,
        active_llm_model=cfg.active_llm_model,
        wiki_compiled_docs=lint.stats.cited_document_count,
        wiki_uncompiled_docs=lint.stats.uncompiled_document_count,
        wiki_source_count=await wiki_jobs.count_sources(db, tenant_id, wiki_groups),
        wiki_unbuilt_count=await wiki_jobs.count_unbuilt(db, tenant_id, wiki_groups),
        # The item in progress still counts as waiting in the database.
        wiki_queue_pending=max(0, jobs.waiting - int(runtime["wiki_current_item"] is not None)),
        wiki_running=bool(runtime["wiki_running"]),
        wiki_build_requested=bool(row.wiki_build_requested) if row else False,
        wiki_current_item=runtime["wiki_current_item"],  # type: ignore[arg-type]
        wiki_current_part=part[0] if part else None,
        wiki_current_parts=part[1] if part else None,
        wiki_held_items=[
            WikiHeldItemOut(kind=item.kind, id=item.id, title=item.title, parts=item.parts)
            for item in jobs.held
        ],
        wiki_last_error=jobs.last_error,
        # Only automatic building tries again by itself.
        wiki_retry_at=jobs.retry_at if cfg.auto_wiki_compile else None,
        wiki_failed_count=jobs.failed,
        auto_wiki_organize=cfg.auto_wiki_organize,
        wiki_organized_at=ensure_utc(row.topics_organized_at) if row else None,
    )


async def update_wiki_config(
    db: AsyncSession, actor: ActorContext, payload: WikiConfigUpdate
) -> WikiConfigOut:
    from app.services.wiki_worker import (
        check_topics_soon,
        resume_auto_wiki,
        start_embedding_catchup,
        stop_tenant_embedding_worker,
        stop_tenant_wiki_worker,
    )

    cfg = await _get_or_init_config_row(db, actor.tenant_id)
    if cfg is None:
        cfg = WikiConfig(
            tenant_id=actor.tenant_id,
            custom_schema="",
            auto_embedding=False,
            auto_wiki_compile=False,
        )
        db.add(cfg)

    prev_auto_embed = bool(cfg.auto_embedding)

    fields = payload.model_fields_set
    if "wiki_group_id" in fields:
        if payload.wiki_group_id:
            grp = (
                await db.execute(
                    select(NoteGroup).where(
                        NoteGroup.id == payload.wiki_group_id,
                        NoteGroup.tenant_id == actor.tenant_id,
                        NoteGroup.deleted_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if grp is None:
                raise HTTPException(status_code=404, detail="指定的 Wiki 笔记分组不存在")
            cfg.wiki_group_id = grp.id
        else:
            cfg.wiki_group_id = None
    if "custom_schema" in fields and payload.custom_schema is not None:
        cfg.custom_schema = payload.custom_schema
    if "auto_embedding" in fields and payload.auto_embedding is not None:
        cfg.auto_embedding = payload.auto_embedding
    if "auto_wiki_compile" in fields and payload.auto_wiki_compile is not None:
        cfg.auto_wiki_compile = payload.auto_wiki_compile
    organize_now = bool(payload.auto_wiki_organize) and not cfg.auto_wiki_organize
    if "auto_wiki_organize" in fields and payload.auto_wiki_organize is not None:
        cfg.auto_wiki_organize = payload.auto_wiki_organize
        if organize_now:
            cfg.topics_next_at = utcnow()

    cfg.updated_at = utcnow()
    await record_audit(db, actor, "update_wiki_config", "wiki", cfg.id, "更新 LLM Wiki 与自动化配置")
    await db.commit()

    if organize_now:
        check_topics_soon()

    if "auto_embedding" in fields and payload.auto_embedding is not None:
        if payload.auto_embedding and not prev_auto_embed:
            start_embedding_catchup(actor.tenant_id)
        elif not payload.auto_embedding:
            stop_tenant_embedding_worker(actor.tenant_id)

    if "auto_wiki_compile" in fields and payload.auto_wiki_compile is not None:
        # Also when it was on before: that is how failed items are tried again.
        if payload.auto_wiki_compile:
            await resume_auto_wiki(db, actor.tenant_id)
        elif not cfg.wiki_build_requested:
            stop_tenant_wiki_worker(actor.tenant_id)

    return await get_wiki_config(db, actor.tenant_id)


async def build_wiki_once(db: AsyncSession, actor: ActorContext) -> None:
    """Build everything that is not in the Wiki yet. What is saved later is left for the next time."""
    from app.services.wiki_worker import resume_auto_wiki

    if await llm_service.get_active_llm_model(db, actor.tenant_id) is None:
        raise HTTPException(status_code=400, detail="请先在「设置 → AI 配置」启用一个大模型")
    cfg = await _get_or_init_config_row(db, actor.tenant_id)
    if cfg is None:
        cfg = WikiConfig(tenant_id=actor.tenant_id, custom_schema="")
        db.add(cfg)
    cfg.wiki_build_requested = True
    await db.flush()
    await record_audit(db, actor, "build_wiki", "wiki", cfg.id, "手动构建 Wiki")
    await db.commit()
    await resume_auto_wiki(db, actor.tenant_id)


async def stop_building_wiki(db: AsyncSession, actor: ActorContext) -> None:
    """What is not done yet stays in the queue for the next time."""
    from app.services.wiki_worker import stop_tenant_wiki_worker

    cfg = await _get_or_init_config_row(db, actor.tenant_id)
    if cfg is None or not cfg.wiki_build_requested:
        return
    cfg.wiki_build_requested = False
    await db.commit()
    if not cfg.auto_wiki_compile:
        stop_tenant_wiki_worker(actor.tenant_id)


async def ensure_wiki_group(
    db: AsyncSession, actor: ActorContext, requested_group_id: str | None = None
) -> NoteGroup:
    """Resolve target Wiki group: explicit request -> configured group -> existing 'Wiki' -> auto-create."""
    if requested_group_id:
        grp = (
            await db.execute(
                select(NoteGroup).where(
                    NoteGroup.id == requested_group_id,
                    NoteGroup.tenant_id == actor.tenant_id,
                    NoteGroup.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if grp is None:
            raise HTTPException(status_code=404, detail="指定的 Wiki 分组不存在")
        return grp

    cfg = await _get_or_init_config_row(db, actor.tenant_id)
    if cfg and cfg.wiki_group_id:
        grp = (
            await db.execute(
                select(NoteGroup).where(
                    NoteGroup.id == cfg.wiki_group_id,
                    NoteGroup.tenant_id == actor.tenant_id,
                    NoteGroup.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if grp is not None:
            return grp

    existing_wiki = (
        await db.execute(
            select(NoteGroup)
            .where(
                NoteGroup.tenant_id == actor.tenant_id,
                NoteGroup.deleted_at.is_(None),
                NoteGroup.name.in_(["Wiki", "wiki", "LLM Wiki"]),
            )
            .order_by(asc(NoteGroup.created_at))
        )
    ).scalar_one_or_none()
    if existing_wiki is not None:
        if cfg is None:
            cfg = WikiConfig(tenant_id=actor.tenant_id, wiki_group_id=existing_wiki.id)
            db.add(cfg)
        else:
            cfg.wiki_group_id = existing_wiki.id
        await db.commit()
        return existing_wiki

    created = await notes_service.create_group(db, actor, NoteGroupCreate(name="Wiki"))
    grp = await db.get(NoteGroup, created.id)
    assert grp is not None
    if cfg is None:
        cfg = WikiConfig(tenant_id=actor.tenant_id, wiki_group_id=grp.id)
        db.add(cfg)
    else:
        cfg.wiki_group_id = grp.id
    await db.commit()
    return grp


class UnusableJson(HTTPException):
    """The model answered, but not in the way it was asked to."""

    def __init__(self, detail: str) -> None:
        super().__init__(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)


def extract_json_object(raw: str) -> dict[str, Any]:
    # The fence comes second, as it may also be a code block within a string of the object.
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw)
    parsed: Any = None
    problem: json.JSONDecodeError | None = None
    for text in (raw, fence.group(1) if fence else None):
        if text is None:
            continue
        start, end = text.find("{"), text.rfind("}")
        try:
            parsed = json.loads(text[start : end + 1] if 0 <= start < end else text)
            break
        except json.JSONDecodeError as exc:
            problem = problem or exc
    else:
        raise UnusableJson(f"大模型返回的结构化结果格式异常，请重试：{problem}") from problem
    if not isinstance(parsed, dict):
        raise UnusableJson("大模型返回结果不是有效的 JSON 对象")
    return parsed


def _tag_update(note: Note, tag: str) -> NoteUpdate:
    """Pages from before the tag, or created by hand, have to be recognized as system pages too."""
    tags = list(note.tags or [])
    return NoteUpdate() if tag in tags else NoteUpdate(tags=[*tags, tag])


async def _upsert_index_and_log(
    db: AsyncSession,
    actor: ActorContext,
    wiki_group_id: str,
    compiled_notes: list[WikiCompiledNoteOut],
    index_entries: list[dict[str, Any]],
    log_line: str,
) -> tuple[str | None, str | None]:
    """Maintain `index` and `log` notes inside the Wiki folder."""
    entry_map = {
        str(e.get("title", "")).strip(): str(e.get("one_liner", "")).strip()
        for e in index_entries
        if isinstance(e, dict) and e.get("title")
    }
    summaries = {
        cn.title: entry_map.get(cn.title) or cn.summary or "Wiki 词条" for cn in compiled_notes
    }
    index_id = await wiki_topics.update_index(db, actor, wiki_group_id, summaries)
    return index_id, await _append_log(db, actor, wiki_group_id, log_line)


async def _append_log(
    db: AsyncSession, actor: ActorContext, wiki_group_id: str, log_line: str
) -> str:
    pages = await db.scalars(
        select(Note).where(
            Note.tenant_id == actor.tenant_id,
            Note.group_id == wiki_group_id,
            Note.deleted_at.is_(None),
        )
    )
    by_lower = {n.title.strip().lower(): n for n in pages}

    # Update or create log
    log_note = by_lower.get("log") or by_lower.get("log.md")
    stamp = utcnow().strftime("%Y-%m-%d %H:%M UTC")
    formatted_log = f"- `[{stamp}]` {log_line}"
    if log_note is None:
        log_content = (
            "---\ntags:\n  - wiki-log\nstatus: wiki\n---\n\n"
            "# Wiki 变更日志\n\n"
            f"{formatted_log}\n"
        )
        created_log = await notes_service.create_note(
            db,
            actor,
            NoteCreate(
                title="log",
                content=log_content,
                group_id=wiki_group_id,
                tags=[WIKI_LOG_TAG],
            ),
        )
        return created_log.id
    await notes_service.update_note(
        db,
        actor,
        log_note.id,
        _tag_update(log_note, WIKI_LOG_TAG),
        append_content=formatted_log,
        change_source="llm_wiki",
        change_summary="LLM Wiki 追加变更日志",
    )
    return log_note.id


async def organize_topics(db: AsyncSession, actor: ActorContext) -> int:
    """Let the model go over the topics and apply what it changes. The log tells the user."""
    moved = await wiki_topics.organize(db, actor)
    if moved:
        root_id = await wiki_topics.get_root_id(db, actor.tenant_id)
        shown = "；".join(f"[[{title}]] → {topic}" for title, topic in moved[:_MAX_LOGGED_MOVES])
        more = f" 等 {len(moved)} 篇" if len(moved) > _MAX_LOGGED_MOVES else ""
        if root_id is not None:
            await _append_log(db, actor, root_id, f"**organize** 自动归类：{shown}{more}")
    return len(moved)


def _with_frontmatter(content: str, tags: list[str]) -> str:
    content = content.strip()
    if content.startswith("---"):
        return content
    tag_lines = "\n".join(f"  - {tag}" for tag in tags)
    head = f"tags:\n{tag_lines}\n" if tags else ""
    return f"---\n{head}status: wiki\n---\n\n{content}"


async def create_entry(db: AsyncSession, actor: ActorContext, payload: WikiEntryCreate) -> NoteOut:
    """An entry that an agent wrote by itself. It is listed in the index and in the log."""
    title = payload.title.strip()
    if not title or not payload.content.strip():
        raise HTTPException(status_code=422, detail="词条的标题和正文不能为空")
    if is_wiki_system_title(title):
        raise HTTPException(status_code=422, detail=f"「{title}」是 Wiki 的系统页面，请换一个标题")
    root = await ensure_wiki_group(db, actor)
    subtree = await wiki_links_service._collect_subtree_group_ids(db, actor.tenant_id, root.id)
    group_id = payload.topic_id or root.id
    if group_id not in subtree:
        raise HTTPException(status_code=404, detail="Wiki 目录中没有这个主题")

    # Links go by title, so a second entry with the same one could not be told apart.
    entries = await db.execute(
        select(Note.id, Note.title).where(
            Note.tenant_id == actor.tenant_id,
            Note.group_id.in_(subtree),
            Note.deleted_at.is_(None),
        )
    )
    same = next((id_ for id_, name in entries if name.strip().lower() == title.lower()), None)
    if same is not None:
        raise HTTPException(
            status_code=409, detail=f"已有同名词条（note_id: {same}），请更新该词条或换一个标题"
        )

    created = await notes_service.create_note(
        db,
        actor,
        NoteCreate(
            title=title,
            content=_with_frontmatter(payload.content, payload.tags),
            group_id=group_id,
            tags=payload.tags,
        ),
    )
    summary = " ".join((payload.summary or "").split())
    await wiki_topics.update_index(db, actor, root.id, {created.title: summary or "Wiki 词条"})
    await _append_log(db, actor, root.id, f"**create** 新建词条 [[{created.title}]]")
    return created


async def mark_documents_compiled(
    db: AsyncSession, actor: ActorContext, document_ids: list[str]
) -> None:
    """An agent has worked through these documents, so automatic compilation leaves them out.

    An entry has to cite them: without a source, nobody could tell what became of a document.
    """
    wanted = list(dict.fromkeys(document_ids))
    titles = dict(
        (
            await db.execute(
                select(KnowledgeDocument.id, KnowledgeDocument.title).where(
                    KnowledgeDocument.tenant_id == actor.tenant_id,
                    KnowledgeDocument.id.in_(wanted),
                    KnowledgeDocument.deleted_at.is_(None),
                )
            )
        ).all()
    )
    if missing := [id_ for id_ in wanted if id_ not in titles]:
        raise HTTPException(status_code=404, detail=f"文档不存在：{'、'.join(missing)}")
    cited = set(
        await db.scalars(
            select(NoteLink.target_knowledge_doc_id)
            .join(Note, Note.id == NoteLink.source_note_id)
            .where(
                NoteLink.tenant_id == actor.tenant_id,
                NoteLink.target_knowledge_doc_id.in_(wanted),
                Note.deleted_at.is_(None),
            )
        )
    )
    if uncited := [id_ for id_ in wanted if id_ not in cited]:
        raise HTTPException(
            status_code=400,
            detail="还没有词条引用这些文档，请先用 [[kb:文档id|标题]] 注明出处："
            + "、".join(f"《{titles[id_]}》" for id_ in uncited),
        )
    await wiki_jobs.mark_compiled(
        db,
        actor.tenant_id,
        compiled={("document", id_): wiki_jobs.Progress() for id_ in wanted},
        started_at=utcnow(),
    )
    await db.commit()


async def save_answer_to_wiki(
    db: AsyncSession, actor: ActorContext, payload: WikiSaveAnswerRequest
) -> NoteOut:
    wiki_group = await ensure_wiki_group(db, actor, payload.wiki_group_id)
    content = _with_frontmatter(payload.content, payload.tags or ["wiki-synthesis"])

    created = await notes_service.create_note(
        db,
        actor,
        NoteCreate(
            title=payload.title.strip(),
            content=content,
            group_id=wiki_group.id,
            tags=payload.tags or ["wiki-synthesis"],
        ),
    )
    compiled_item = WikiCompiledNoteOut(
        note_id=created.id,
        title=created.title,
        action="created",
        summary="问答沉淀词条",
    )
    await _upsert_index_and_log(
        db,
        actor,
        wiki_group.id,
        [compiled_item],
        [{"title": created.title, "one_liner": "由 Wiki 问答沉淀的专题词条"}],
        f"**query-save** 沉淀专题词条 [[{created.title}]]",
    )
    return created


_LINT_PROMPT = (
    "你是 LLM Wiki 健康巡检助手。请审阅以下 Wiki 词条，找出真正有价值的 0~8 个问题："
    "矛盾陈述(contradiction)、重复主题(duplicate)、明显缺失的交叉链接(missing_link)、"
    "过时或需补充的内容(stale/suggestion)。标有「节选」的是长词条的一段，不要因此认为它不完整。\n"
    '严格返回 JSON：`{"issues": [{"severity": "warning|info", "kind": "contradiction|stale|missing_link|duplicate|suggestion", "title": "简短标题", "detail": "具体说明与修复建议", "note_titles": ["相关词条标题"]}]}`'
)
# In tokens. Enough to compare many entries, and still read with care.
_LINT_STEP_TOKENS = 30_000


def _read_cursor(cursor: str | None) -> tuple[int, int]:
    index, _, offset = (cursor or "0:0").partition(":")
    if not index.isdecimal() or not offset.isdecimal():
        raise HTTPException(status_code=422, detail="cursor 无效")
    return int(index), int(offset)


def _take_entries(
    notes: list[Note], index: int, offset: int, budget: int
) -> tuple[list[str], list[str], tuple[int, int]]:
    """As many entries as fit, whole if possible, their titles, and where the next step begins."""
    blocks: list[str] = []
    titles: list[str] = []
    while index < len(notes):
        note = notes[index]
        content = (note.content or "").rstrip()
        tokens = count_tokens(content[offset:]) + 20
        if tokens > budget and blocks:
            break
        end = len(content) if tokens <= budget else cut_part(content, offset, budget)
        part = f"（节选，第 {offset + 1}~{end} 字，共 {len(content)} 字）" if end - offset < len(content) else ""
        blocks.append(f"## {note.title}{part}\n{content[offset:end]}")
        titles.append(note.title)
        budget -= tokens
        if end < len(content):
            return blocks, titles, (index, end)
        index, offset = index + 1, 0
    return blocks, titles, (index, offset)


async def run_wiki_lint(
    db: AsyncSession, actor: ActorContext, payload: WikiLintRequest
) -> WikiLintOut:
    """The state of the links. With `use_llm`, the model also reads as many entries as one request
    can hold, beginning at the cursor."""
    cfg = await get_wiki_config(db, actor.tenant_id)
    target_group = payload.group_id if payload.group_id is not None else cfg.wiki_group_id
    report = await wiki_links_service.lint_wiki_graph(db, actor.tenant_id, group_id=target_group)

    if not payload.use_llm or report.stats.total_notes == 0:
        return report

    # Optional LLM semantic contradiction / gap / duplicate audit
    note_stmt = select(Note).where(Note.tenant_id == actor.tenant_id, Note.deleted_at.is_(None))
    if target_group:
        subtree = await wiki_links_service._collect_subtree_group_ids(
            db, actor.tenant_id, target_group
        )
        note_stmt = note_stmt.where(Note.group_id.in_(subtree))
    # Entries of a topic come together, as those are the ones that may contradict each other.
    rows = await db.scalars(note_stmt.order_by(Note.group_id, Note.title, Note.id))
    notes = [n for n in rows if not is_wiki_system_title(n.title) and (n.content or "").strip()]
    index, offset = _read_cursor(payload.cursor)
    report.total_entries = len(notes)
    report.checked_entries = min(index, len(notes))
    if index >= len(notes):
        return report

    context: int | None = None
    share = 1.0
    while True:
        limits = await llm_service.get_limits(db, actor.tenant_id, output=3000, context=context)
        budget = min(_LINT_STEP_TOKENS, limits.input - count_tokens(_LINT_PROMPT) - 100)
        blocks, titles, following = _take_entries(
            notes, index, offset, max(300, int(budget * share))
        )
        try:
            raw = await llm_service.chat_completion(
                db,
                actor.tenant_id,
                [
                    {"role": "system", "content": _LINT_PROMPT},
                    {"role": "user", "content": "\n\n---\n\n".join(blocks)},
                ],
                json_mode=True,
                temperature=0.1,
                limits=limits,
            )
            raw_issues = extract_json_object(raw).get("issues")
            break
        except llm_service.LlmContextOverflow as exc:
            context = exc.next_context(limits)
        except llm_service.LlmOutputCut:
            if share < 0.1:
                raise
            share /= 2
        except HTTPException as exc:
            if not llm_service.is_about_content(exc):
                raise
            # The other entries are still to be checked.
            raw_issues = [
                {
                    "severity": "info",
                    "title": "大模型拒绝检查部分词条",
                    "detail": f"以下词条没有检查：{'、'.join(titles)}。原因：{exc.detail}",
                    "note_titles": titles,
                }
            ]
            break

    valid_kinds = {"contradiction", "stale", "missing_link", "duplicate", "suggestion"}
    for item in raw_issues if isinstance(raw_issues, list) else []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "suggestion")
        title = str(item.get("title") or "").strip()
        detail = str(item.get("detail") or "").strip()
        if not title or not detail:
            continue
        note_titles = item.get("note_titles")
        report.semantic_issues.append(
            WikiSemanticIssueOut(
                severity="warning" if item.get("severity") == "warning" else "info",
                kind=kind if kind in valid_kinds else "suggestion",  # type: ignore[arg-type]
                title=title[:120],
                detail=detail,
                note_titles=[str(x) for x in note_titles if str(x).strip()]
                if isinstance(note_titles, list)
                else [],
            )
        )
    report.checked_entries = following[0]
    if following[0] < len(notes):
        report.next_cursor = f"{following[0]}:{following[1]}"
    return report
