"""LLM Wiki engine: Schema config, built-in LLM compilation (Ingest), Query, Save-Answer, and Lint."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import asc, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.core.wiki_pages import WIKI_LOG_TAG, is_wiki_system_title
from app.models.models import KnowledgeChunk, KnowledgeDocument, Note, NoteGroup, WikiConfig
from app.schemas.notes import NoteCreate, NoteGroupCreate, NoteOut, NoteUpdate
from app.schemas.search import SearchRequest
from app.schemas.wiki import (
    AutomationStatusOut,
    BacklinkOut,
    CitedSourceOut,
    NotePatchRequest,
    WikiCompiledNoteOut,
    WikiCompileRequest,
    WikiCompileResultOut,
    WikiConfigOut,
    WikiConfigUpdate,
    WikiLintOut,
    WikiLintRequest,
    WikiQueryOut,
    WikiQueryRequest,
    WikiSaveAnswerRequest,
    WikiSemanticIssueOut,
)
from app.services import embedding as embedding_service
from app.services import embedding_queue
from app.services import llm as llm_service
from app.services import notes as notes_service
from app.services import search as search_service
from app.services import wiki_jobs
from app.services import wiki_links as wiki_links_service
from app.services import wiki_topics
from app.services.audit import ActorContext, record_audit
from app.services.frontmatter import parse_frontmatter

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

_MAX_SOURCE_CHARS = 18_000
_MAX_TOTAL_SOURCE_CHARS = 48_000
# Existing entries shown to the model, which decides between updating one and adding a new one.
_MAX_CATALOG_NOTES = 40
# Added to the similarity (at most 1) of an entry whose title is in the sources.
_TITLE_MENTION_SCORE = 0.35
# How long a compile waits for the vectors of notes that were just saved.
_EMBEDDING_WAIT_SECONDS = 20.0
# Text of the entries shown while new content is merged into them. The rest of a longer entry
# cannot be edited, but is kept.
_MAX_MERGE_CHARS = 48_000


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
        auto_embedding=bool(cfg.auto_embedding) if cfg is not None else True,
        auto_wiki_compile=bool(cfg.auto_wiki_compile) if cfg is not None else False,
        auto_wiki_organize=bool(cfg.auto_wiki_organize) if cfg is not None else False,
        has_active_llm=(active_llm is not None),
        active_llm_model=active_llm.model if active_llm else None,
    )


async def get_automation_status(db: AsyncSession, tenant_id: str) -> AutomationStatusOut:
    from app.services.wiki_worker import get_automation_runtime

    cfg = await get_wiki_config(db, tenant_id)
    row = await _get_or_init_config_row(db, tenant_id)
    emb_overview = await embedding_service.get_embedding_overview(db, tenant_id)
    active_emb = next((m for m in emb_overview.models if m.is_active), None)
    lint = await wiki_links_service.lint_wiki_graph(db, tenant_id, group_id=cfg.wiki_group_id)
    runtime = get_automation_runtime(tenant_id)
    jobs = await wiki_jobs.get_status(db, tenant_id) if cfg.auto_wiki_compile else wiki_jobs.JobStatus()
    return AutomationStatusOut(
        auto_embedding=cfg.auto_embedding,
        auto_wiki_compile=cfg.auto_wiki_compile,
        has_active_embedding=(active_emb is not None),
        active_embedding_model=active_emb.model if active_emb else None,
        embedding_indexed_count=emb_overview.indexed_count,
        embedding_total_count=emb_overview.indexable_count,
        embedding_running=bool(runtime["embedding_running"]),
        has_active_llm=cfg.has_active_llm,
        active_llm_model=cfg.active_llm_model,
        wiki_compiled_docs=lint.stats.cited_document_count,
        wiki_uncompiled_docs=lint.stats.uncompiled_document_count,
        # The item in progress still counts as waiting in the database.
        wiki_queue_pending=max(0, jobs.waiting - int(runtime["wiki_current_item"] is not None)),
        wiki_running=bool(runtime["wiki_running"]),
        wiki_current_item=runtime["wiki_current_item"],  # type: ignore[arg-type]
        wiki_last_error=jobs.last_error,
        wiki_retry_at=jobs.retry_at,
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
        stop_tenant_embedding_worker,
        stop_tenant_wiki_worker,
        trigger_auto_embedding_catchup,
    )

    cfg = await _get_or_init_config_row(db, actor.tenant_id)
    if cfg is None:
        cfg = WikiConfig(
            tenant_id=actor.tenant_id,
            custom_schema="",
            auto_embedding=True,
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
            trigger_auto_embedding_catchup(actor.tenant_id)
        elif not payload.auto_embedding:
            stop_tenant_embedding_worker(actor.tenant_id)

    if "auto_wiki_compile" in fields and payload.auto_wiki_compile is not None:
        # Also when it was on before: that is how failed items are tried again.
        if payload.auto_wiki_compile:
            await resume_auto_wiki(db, actor.tenant_id)
        else:
            stop_tenant_wiki_worker(actor.tenant_id)

    return await get_wiki_config(db, actor.tenant_id)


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


async def _load_document_full_text(db: AsyncSession, doc: KnowledgeDocument) -> str:
    if doc.kind == "text" and doc.content:
        return doc.content[:_MAX_SOURCE_CHARS]
    chunks = list(
        (
            await db.execute(
                select(KnowledgeChunk.text)
                .where(KnowledgeChunk.document_id == doc.id)
                .order_by(asc(KnowledgeChunk.chunk_index))
            )
        )
        .scalars()
        .all()
    )
    joined = "\n\n".join(chunks)
    return joined[:_MAX_SOURCE_CHARS]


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
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"大模型返回的结构化结果格式异常，请重试：{problem}",
        ) from problem
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=502, detail="大模型返回结果不是有效的 JSON 对象")
    return parsed


async def _pick_catalog_notes(
    db: AsyncSession,
    tenant_id: str,
    group_ids: set[str],
    *,
    sources_text: str,
    document_ids: list[str],
    source_note_ids: list[str],
) -> list[Note]:
    """The Wiki entries that the sources most likely belong to, or all of a small Wiki.

    Without vectors, entries named in the sources come first, then the latest ones.
    """
    rows = await db.scalars(
        select(Note)
        .where(
            Note.tenant_id == tenant_id,
            Note.group_id.in_(group_ids),
            Note.deleted_at.is_(None),
        )
        .order_by(desc(Note.updated_at))
    )
    notes = [n for n in rows if not is_wiki_system_title(n.title)]
    if len(notes) <= _MAX_CATALOG_NOTES:
        return notes
    # The source, or an entry of the compile before, may have been saved a moment ago.
    await embedding_queue.wait_until_idle(tenant_id, _EMBEDDING_WAIT_SECONDS)
    similarity = await embedding_service.score_notes_by_sources(
        db,
        tenant_id,
        [n.id for n in notes],
        document_ids=document_ids,
        source_note_ids=source_note_ids,
        max_chars=_MAX_SOURCE_CHARS,
    )
    haystack = sources_text.lower()

    def score(note: Note) -> float:
        title = note.title.strip().lower()
        mentioned = len(title) > 1 and title in haystack
        return similarity.get(note.id, 0.0) + (_TITLE_MENTION_SCORE if mentioned else 0.0)

    # Sorting is stable, so entries with the same score stay in order of their last update.
    return sorted(notes, key=score, reverse=True)[:_MAX_CATALOG_NOTES]


async def _request_entry_edits(
    db: AsyncSession,
    tenant_id: str,
    schema: str,
    instruction: str,
    drafts: list[tuple[Note, str]],
) -> dict[str, dict[str, Any]]:
    """Ask how to work each draft into its entry, now that the model can read the whole entry.

    The answer holds only changes, so what the model leaves out or cuts short is not lost.
    """
    limit = _MAX_MERGE_CHARS // len(drafts)
    system_prompt = (
        f"{schema}\n\n"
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
    blocks = []
    for note, draft in drafts:
        content = note.content or ""
        cut = f"（原文较长，仅显示前 {limit} 字符）" if len(content) > limit else ""
        blocks.append(
            f"# 词条 note_id={note.id} | title={note.title}\n\n"
            f"## 原文{cut}\n{content[:limit]}\n\n"
            f"## 待合并的新内容\n{draft}"
        )
    user_prompt = "\n\n---\n\n".join(blocks)
    if instruction:
        user_prompt += f"\n\n---\n\n# 用户额外要求\n{instruction}"
    raw_reply = await llm_service.chat_completion(
        db,
        tenant_id,
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        json_mode=True,
        temperature=0.2,
        max_tokens=6000,
    )
    try:
        entries = extract_json_object(raw_reply).get("entries")
    except HTTPException as exc:
        logger.warning("Wiki merge reply was unusable, drafts are appended: %s", exc.detail)
        return {}
    return {
        str(entry.get("note_id") or "").strip(): entry
        for entry in (entries if isinstance(entries, list) else [])
        if isinstance(entry, dict)
    }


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
        additions.append(parse_frontmatter(draft)[1].strip())
    for text in additions:
        if text and text not in content:
            content = f"{content.rstrip()}\n\n{text}\n"
    return content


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


@dataclass
class _EntryUpdate:
    note: Note
    title: str
    draft: str
    tags: list[str]
    summary: str


async def compile_sources_to_wiki(
    db: AsyncSession, actor: ActorContext, payload: WikiCompileRequest
) -> WikiCompileResultOut:
    if not payload.document_ids and not payload.note_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="请至少选择 1 篇知识库文档或笔记作为编译原料",
        )

    started_at = utcnow()
    wiki_group = await ensure_wiki_group(db, actor, payload.wiki_group_id)
    cfg = await get_wiki_config(db, actor.tenant_id)

    # Collect source texts
    sources_blocks: list[str] = []
    source_labels: list[str] = []
    used_document_ids: list[str] = []
    used_note_ids: list[str] = []
    budget = _MAX_TOTAL_SOURCE_CHARS

    if payload.document_ids:
        docs = list(
            (
                await db.execute(
                    select(KnowledgeDocument).where(
                        KnowledgeDocument.tenant_id == actor.tenant_id,
                        KnowledgeDocument.id.in_(payload.document_ids),
                        KnowledgeDocument.deleted_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        for doc in docs:
            text = await _load_document_full_text(db, doc)
            if not text.strip():
                continue
            chunk = text[: max(1000, budget)]
            budget -= len(chunk)
            sources_blocks.append(
                f"### [知识库文档] 标题: {doc.title}\n"
                f"- 文档ID: {doc.id}\n"
                f"- 引用语法: [[kb:{doc.id}|{doc.title}]]\n"
                f"- 来源URL: {doc.source_url or '无'}\n"
                f"正文:\n{chunk}"
            )
            source_labels.append(f"[[kb:{doc.id}|{doc.title}]]")
            used_document_ids.append(doc.id)
            if budget <= 0:
                break

    if payload.note_ids and budget > 0:
        src_notes = list(
            (
                await db.execute(
                    select(Note).where(
                        Note.tenant_id == actor.tenant_id,
                        Note.id.in_(payload.note_ids),
                        Note.deleted_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        for sn in src_notes:
            chunk = (sn.content or "")[: max(1000, budget)]
            budget -= len(chunk)
            sources_blocks.append(
                f"### [原始笔记] 标题: {sn.title}\n"
                f"- 笔记ID: {sn.id}\n"
                f"- 引用语法: [[{sn.title}]]\n"
                f"正文:\n{chunk}"
            )
            source_labels.append(f"[[{sn.title}]]")
            used_note_ids.append(sn.id)
            if budget <= 0:
                break

    if not sources_blocks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="所选资料均无可用文本内容（请先确认知识库文档已解析成功）",
        )

    # Load existing Wiki notes in this group (for incremental update & avoiding duplicates)
    subtree_ids = await wiki_links_service._collect_subtree_group_ids(
        db, actor.tenant_id, wiki_group.id
    )
    existing_wiki_notes = await _pick_catalog_notes(
        db,
        actor.tenant_id,
        subtree_ids,
        sources_text="\n".join(sources_blocks),
        document_ids=used_document_ids,
        source_note_ids=used_note_ids,
    )
    existing_by_id = {n.id: n for n in existing_wiki_notes}
    existing_by_title = {n.title.strip().lower(): n for n in existing_wiki_notes}

    existing_catalog = "\n".join(
        f"- id={n.id} | title={n.title} | 摘要: {(n.content or '')[:160].replace(chr(10), ' ')}"
        for n in existing_wiki_notes
    ) or "（当前 Wiki 目录为空）"

    topics = await wiki_topics.load_topics(db, actor.tenant_id, wiki_group.id)
    has_topics = wiki_group.id == cfg.wiki_group_id

    system_prompt = (
        f"{cfg.effective_schema}\n\n"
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
        "5. topic 优先从「现有主题」中选最贴切的一个，名称逐字照抄；都不合适时才新建一个能容纳多篇词条的大类（2~8 个字），不要用词条标题当主题。"
    )

    user_prompt = (
        f"## 现有主题\n{await wiki_topics.describe_topics(db, topics)}\n\n"
        f"## 现有 Wiki 词条目录\n{existing_catalog}\n\n"
        f"## 本次待编译的原始资料\n\n" + "\n\n---\n\n".join(sources_blocks)
    )
    instruction = (payload.instruction or "").strip()
    if instruction:
        user_prompt += f"\n\n## 用户额外要求\n{instruction}"

    raw_reply = await llm_service.chat_completion(
        db,
        actor.tenant_id,
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        json_mode=True,
        temperature=0.2,
        max_tokens=6000,
    )
    data = extract_json_object(raw_reply)
    ops = data.get("operations")
    if not isinstance(ops, list) or not ops:
        raise HTTPException(status_code=502, detail="大模型未生成任何 Wiki 词条操作，请重试")

    creations: list[NoteCreate] = []
    creation_summaries: list[str] = []
    creation_topics: list[str | None] = []
    updates: dict[str, _EntryUpdate] = {}
    for op in ops[:8]:
        if not isinstance(op, dict):
            continue
        title = str(op.get("title") or "").strip()[:255]
        content = str(op.get("content") or "").strip()
        if not title or not content:
            continue
        if is_wiki_system_title(title):
            continue
        tags = [str(t).strip() for t in (op.get("tags") or []) if str(t).strip()][:10]
        op_summary = str(op.get("summary") or "").strip()[:200]
        action = str(op.get("action") or "create").lower()
        target_id = str(op.get("note_id") or "").strip()

        target_note = existing_by_id.get(target_id) or existing_by_title.get(title.lower())
        if action == "update" and target_note is not None:
            if (earlier := updates.get(target_note.id)) is not None:
                earlier.draft += f"\n\n{content}"
                earlier.tags += tags
            else:
                updates[target_note.id] = _EntryUpdate(target_note, title, content, tags, op_summary)
        else:
            creations.append(
                NoteCreate(title=title, content=content, group_id=wiki_group.id, tags=tags)
            )
            creation_summaries.append(op_summary)
            creation_topics.append(wiki_topics.clean_topic_name(op.get("topic")))

    # Asked for before anything is written, so a failed request leaves the Wiki as it was.
    changes: dict[str, dict[str, Any]] = {}
    if updates:
        changes = await _request_entry_edits(
            db,
            actor.tenant_id,
            cfg.effective_schema,
            instruction,
            [(update.note, update.draft) for update in updates.values()],
        )
        # Ends the read transaction, so that edits made in the meantime are seen below.
        await db.commit()

    compiled: list[WikiCompiledNoteOut] = []
    for update in updates.values():
        note = update.note
        await db.refresh(note)
        content = _merge_into_entry(note.content or "", changes.get(note.id), update.draft)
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
    for creation, op_summary, topic in zip(creations, creation_summaries, creation_topics):
        if has_topics:
            creation.group_id = await topics.group_id_for(
                db, actor, topic, limit=wiki_topics.MAX_AUTO_TOPICS
            )
        created = await notes_service.create_note(db, actor, creation)
        compiled.append(
            WikiCompiledNoteOut(
                note_id=created.id,
                title=created.title,
                action="created",
                summary=op_summary,
            )
        )

    if not compiled:
        raise HTTPException(status_code=502, detail="大模型返回的词条内容为空，未执行写入")

    overall_summary = str(data.get("summary") or "").strip() or f"已编译生成/更新 {len(compiled)} 篇 Wiki 词条"
    links_summary = "、".join(f"[[{c.title}]]" for c in compiled)
    log_line = f"**ingest** 来源：{'、'.join(source_labels)} → {links_summary}（{overall_summary}）"
    index_id, log_id = await _upsert_index_and_log(
        db,
        actor,
        wiki_group.id,
        compiled,
        data.get("index_entries") if isinstance(data.get("index_entries"), list) else [],
        log_line,
    )

    await record_audit(
        db,
        actor,
        "wiki_compile",
        "wiki",
        wiki_group.id,
        f"LLM Wiki 编译 {len(compiled)} 篇词条：{overall_summary[:120]}",
    )
    await wiki_jobs.mark_compiled(
        db,
        actor.tenant_id,
        document_ids=used_document_ids,
        note_ids=used_note_ids,
        started_at=started_at,
    )
    await db.commit()

    return WikiCompileResultOut(
        wiki_group_id=wiki_group.id,
        summary=overall_summary,
        notes=compiled,
        index_note_id=index_id,
        log_note_id=log_id,
    )


async def query_wiki(
    db: AsyncSession, actor: ActorContext, payload: WikiQueryRequest
) -> WikiQueryOut:
    cfg = await get_wiki_config(db, actor.tenant_id)
    target_group_id = payload.group_id or cfg.wiki_group_id

    # Retrieve relevant notes & knowledge docs via unified search
    note_hits = await search_service.unified_search(
        db,
        actor.tenant_id,
        SearchRequest(query=payload.question[:500], scope="notes", limit=8),
        exclude_wiki_system_pages=True,
    )
    kb_hits = await search_service.unified_search(
        db,
        actor.tenant_id,
        SearchRequest(query=payload.question[:500], scope="knowledge", limit=6),
    )

    note_ids: list[str] = [h.id for h in note_hits.hits if h.resource_type == "note"]
    kb_doc_ids: list[str] = [h.id for h in kb_hits.hits if h.resource_type == "knowledge"]

    # Also include recent Wiki group notes if search returned few note hits
    if target_group_id and len(note_ids) < 6:
        subtree = await wiki_links_service._collect_subtree_group_ids(
            db, actor.tenant_id, target_group_id
        )
        recent = await db.execute(
            select(Note.id, Note.title)
            .where(
                Note.tenant_id == actor.tenant_id,
                Note.group_id.in_(subtree),
                Note.deleted_at.is_(None),
            )
            .order_by(desc(Note.updated_at))
            # Two more, as the index and the log are usually the latest.
            .limit(10)
        )
        extra_ids = [nid for nid, title in recent if not is_wiki_system_title(title)][:8]
        note_ids += [nid for nid in extra_ids if nid not in note_ids]

    context_blocks: list[str] = []
    loaded_notes: dict[str, Note] = {}
    if note_ids:
        for n in (
            await db.execute(
                select(Note).where(
                    Note.tenant_id == actor.tenant_id,
                    Note.id.in_(note_ids[:10]),
                    Note.deleted_at.is_(None),
                )
            )
        ).scalars().all():
            loaded_notes[n.id] = n
            context_blocks.append(
                f"### [Wiki/笔记] [[{n.title}]]\n{(n.content or '')[:3500]}"
            )

    loaded_docs: dict[str, KnowledgeDocument] = {}
    if kb_doc_ids:
        for d in (
            await db.execute(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.tenant_id == actor.tenant_id,
                    KnowledgeDocument.id.in_(kb_doc_ids[:6]),
                    KnowledgeDocument.deleted_at.is_(None),
                )
            )
        ).scalars().all():
            loaded_docs[d.id] = d
            txt = await _load_document_full_text(db, d)
            context_blocks.append(
                f"### [知识库原文] [[kb:{d.id}|{d.title}]]\n{txt[:3000]}"
            )

    if not context_blocks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="当前笔记和知识库中暂无可供检索的内容，请先添加资料或编译 Wiki",
        )

    system_prompt = (
        "你是用户的个人 LLM Wiki 知识助手。请严格基于下面提供的笔记与知识库资料回答问题。\n"
        "要求：\n"
        "1. 使用清晰的 Markdown 排版（要点、表格、结论）。\n"
        "2. 引用笔记时必须使用双链语法 `[[笔记标题]]`；引用知识库原文时必须使用 `[[kb:文档ID|文档标题]]`。\n"
        "3. 如果资料中存在分歧或缺失，诚实指出，不要编造。\n"
        "4. 返回 JSON 对象：`{\"suggested_title\": \"适合沉淀为 Wiki 词条的简短标题\", \"answer\": \"完整 Markdown 回答\"}`"
    )
    user_prompt = (
        f"## 用户问题\n{payload.question}\n\n"
        f"## 检索到的上下文资料\n\n" + "\n\n---\n\n".join(context_blocks)
    )

    raw_reply = await llm_service.chat_completion(
        db,
        actor.tenant_id,
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        json_mode=True,
        temperature=0.2,
        max_tokens=4096,
    )
    data = extract_json_object(raw_reply)
    answer = str(data.get("answer") or "").strip() or raw_reply
    suggested_title = str(data.get("suggested_title") or payload.question[:40]).strip()[:120]

    # Parse which notes/docs were actually cited in the answer
    parsed_links = wiki_links_service.extract_wikilinks(answer)
    notes_by_key = {wiki_links_service._normalize_title_key(n.title): n for n in loaded_notes.values()}
    docs_by_key = {wiki_links_service._normalize_title_key(d.title): d for d in loaded_docs.values()}

    cited_notes: list[BacklinkOut] = []
    seen_n: set[str] = set()
    cited_docs: list[CitedSourceOut] = []
    seen_d: set[str] = set()

    for link in parsed_links:
        if link.target_type == "note":
            matched = loaded_notes.get(link.target_ref) or notes_by_key.get(
                wiki_links_service._normalize_title_key(link.target_ref)
            )
            if matched and matched.id not in seen_n:
                seen_n.add(matched.id)
                cited_notes.append(
                    BacklinkOut(
                        note_id=matched.id,
                        title=matched.title,
                        group_id=matched.group_id,
                        context_snippet=link.context_snippet,
                        updated_at=matched.updated_at,
                    )
                )
        else:
            matched_d = loaded_docs.get(link.target_ref) or docs_by_key.get(
                wiki_links_service._normalize_title_key(link.target_ref)
            )
            if matched_d and matched_d.id not in seen_d:
                seen_d.add(matched_d.id)
                cited_docs.append(
                    CitedSourceOut(
                        document_id=matched_d.id,
                        base_id=matched_d.base_id,
                        title=matched_d.title,
                        kind=matched_d.kind,  # type: ignore[arg-type]
                        source_url=matched_d.source_url,
                        display_text=link.display_text,
                        context_snippet=link.context_snippet,
                    )
                )

    return WikiQueryOut(
        answer=answer,
        suggested_title=suggested_title,
        cited_notes=cited_notes,
        cited_documents=cited_docs,
    )


async def save_answer_to_wiki(
    db: AsyncSession, actor: ActorContext, payload: WikiSaveAnswerRequest
) -> NoteOut:
    wiki_group = await ensure_wiki_group(db, actor, payload.wiki_group_id)
    content = payload.content.strip()
    if not content.startswith("---"):
        tag_lines = "\n".join(f"  - {t}" for t in (payload.tags or ["wiki-synthesis"]))
        content = f"---\ntags:\n{tag_lines}\nstatus: wiki\n---\n\n{content}"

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


async def run_wiki_lint(
    db: AsyncSession, actor: ActorContext, payload: WikiLintRequest
) -> WikiLintOut:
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
    notes = list(
        (await db.execute(note_stmt.order_by(desc(Note.updated_at)).limit(25))).scalars().all()
    )
    corpus = "\n\n---\n\n".join(
        f"## {n.title}\n{(n.content or '')[:1400]}"
        for n in notes
        if not is_wiki_system_title(n.title)
    )
    if not corpus.strip():
        return report

    raw = await llm_service.chat_completion(
        db,
        actor.tenant_id,
        [
            {
                "role": "system",
                "content": (
                    "你是 LLM Wiki 健康巡检助手。请审阅以下 Wiki 词条，找出真正有价值的 0~8 个问题："
                    "矛盾陈述(contradiction)、重复主题(duplicate)、明显缺失的交叉链接(missing_link)、"
                    "过时或需补充的内容(stale/suggestion)。\n"
                    '严格返回 JSON：`{"issues": [{"severity": "warning|info", "kind": "contradiction|stale|missing_link|duplicate|suggestion", "title": "简短标题", "detail": "具体说明与修复建议", "note_titles": ["相关词条标题"]}]}`'
                ),
            },
            {"role": "user", "content": corpus[:36000]},
        ],
        json_mode=True,
        temperature=0.1,
        max_tokens=2048,
    )
    try:
        parsed = extract_json_object(raw)
        raw_issues = parsed.get("issues") or []
        valid_kinds = {"contradiction", "stale", "missing_link", "duplicate", "suggestion"}
        for item in raw_issues[:10]:
            if not isinstance(item, dict):
                continue
            kind = str(item.get("kind") or "suggestion")
            if kind not in valid_kinds:
                kind = "suggestion"
            sev = "warning" if item.get("severity") == "warning" else "info"
            title = str(item.get("title") or "").strip()
            detail = str(item.get("detail") or "").strip()
            if not title or not detail:
                continue
            report.semantic_issues.append(
                WikiSemanticIssueOut(
                    severity=sev,  # type: ignore[arg-type]
                    kind=kind,  # type: ignore[arg-type]
                    title=title[:120],
                    detail=detail[:500],
                    note_titles=[str(x) for x in (item.get("note_titles") or []) if str(x).strip()][:5],
                )
            )
    except HTTPException:
        logger.warning("LLM lint response could not be parsed cleanly; returning deterministic lint.")

    return report
