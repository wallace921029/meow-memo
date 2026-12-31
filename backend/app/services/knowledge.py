"""Knowledge bases: collected documents that are searched and quoted, not edited.

A document's text is stored as passages. They serve reading, keyword search and, once they have
a vector, semantic search. Files are read in the background, see `knowledge_worker`.
"""

from __future__ import annotations

import asyncio
import heapq
import re
from bisect import bisect_left
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, UploadFile
from sqlalchemy import and_, case, delete, desc, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.models.models import (
    FileAsset,
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeChunk,
    new_uuid,
)
from app.schemas.knowledge import (
    KnowledgeBaseCreate,
    KnowledgeBaseOut,
    KnowledgeBaseUpdate,
    KnowledgeDocumentContentOut,
    KnowledgeDocumentOut,
    KnowledgeDocumentPage,
    KnowledgeDocumentUpdate,
    KnowledgeFileOut,
    KnowledgePageBreak,
    KnowledgePassageOut,
    KnowledgePassagePage,
    KnowledgeSearchHit,
    KnowledgeSearchResponse,
    KnowledgeTextCreate,
    KnowledgeUrlCreate,
)
from app.services import wiki_sources
from app.services.audit import ActorContext, record_audit
from app.services.document_text import (
    DOCUMENT_EXTENSIONS,
    DocumentError,
    DocumentText,
    clean_text,
    cut_text,
)
from app.services.embedding import (
    cosine_similarity,
    embed_query,
    get_active_target,
    unpack_vector,
)
from app.services.files import build_signed_file_urls, sanitize_filename, upload_file_asset
from app.services.knowledge_queue import wake_workers
from app.services.storage import check_storage_quota, text_bytes
from app.services.web_page import normalize_url

# Passages can be read as soon as they exist, vectors or not.
READABLE = ("indexing", "ready")
# A passage or a similar one is shown when it is at least this close in meaning.
MIN_SIMILARITY = 0.25
MAX_CANDIDATES = 200
# Share of the words of a query that a passage must contain.
MIN_COVERAGE = 0.34


def _live(tenant_id: str):
    return and_(
        KnowledgeDocument.tenant_id == tenant_id,
        KnowledgeDocument.deleted_at.is_(None),
        KnowledgeBase.deleted_at.is_(None),
    )


def _clean_tags(tags: list[str]) -> list[str]:
    return list(dict.fromkeys(t for tag in tags if (t := clean_text(tag).strip()[:50])))


# --- Bases -------------------------------------------------------------------


async def get_base(db: AsyncSession, tenant_id: str, base_id: str) -> KnowledgeBase:
    base = await db.get(KnowledgeBase, base_id)
    if base is None or base.tenant_id != tenant_id or base.deleted_at is not None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    return base


def _base_out(base: KnowledgeBase, document_count: int) -> KnowledgeBaseOut:
    return KnowledgeBaseOut(
        id=base.id,
        name=base.name,
        description=base.description,
        color=base.color,
        document_count=document_count,
        created_at=ensure_utc(base.created_at),
        updated_at=ensure_utc(base.updated_at),
    )


async def _count_documents(db: AsyncSession, base_id: str) -> int:
    return (
        await db.scalar(
            select(func.count()).where(
                KnowledgeDocument.base_id == base_id, KnowledgeDocument.deleted_at.is_(None)
            )
        )
        or 0
    )


async def list_bases(db: AsyncSession, tenant_id: str) -> list[KnowledgeBaseOut]:
    rows = await db.execute(
        select(KnowledgeBase, func.count(KnowledgeDocument.id))
        .outerjoin(
            KnowledgeDocument,
            and_(
                KnowledgeDocument.base_id == KnowledgeBase.id,
                KnowledgeDocument.deleted_at.is_(None),
            ),
        )
        .where(KnowledgeBase.tenant_id == tenant_id, KnowledgeBase.deleted_at.is_(None))
        .group_by(KnowledgeBase.id)
        .order_by(KnowledgeBase.created_at, KnowledgeBase.id)
    )
    return [_base_out(base, count) for base, count in rows.all()]


async def create_base(
    db: AsyncSession, actor: ActorContext, data: KnowledgeBaseCreate
) -> KnowledgeBaseOut:
    base = KnowledgeBase(
        id=new_uuid(),
        tenant_id=actor.tenant_id,
        name=data.name,
        description=data.description,
        color=data.color,
    )
    db.add(base)
    await record_audit(
        db, actor, "create_knowledge_base", "knowledge_base", base.id, f"创建知识库「{base.name}」"
    )
    await db.commit()
    return _base_out(base, 0)


async def update_base(
    db: AsyncSession, actor: ActorContext, base_id: str, data: KnowledgeBaseUpdate
) -> KnowledgeBaseOut:
    base = await get_base(db, actor.tenant_id, base_id)
    if data.name is not None:
        base.name = data.name
    if data.description is not None:
        base.description = data.description
    if "color" in data.model_fields_set:
        base.color = data.color
    await record_audit(
        db, actor, "update_knowledge_base", "knowledge_base", base.id, f"更新知识库「{base.name}」"
    )
    await db.commit()
    return _base_out(base, await _count_documents(db, base.id))


async def delete_base(db: AsyncSession, actor: ActorContext, base_id: str) -> None:
    """Its documents stay as they are: hidden with the base and back when it is restored."""
    base = await get_base(db, actor.tenant_id, base_id)
    documents = await db.scalars(
        select(KnowledgeDocument.id).where(
            KnowledgeDocument.base_id == base.id, KnowledgeDocument.deleted_at.is_(None)
        )
    )
    deleted = {("document", id_) for id_ in documents}
    now = utcnow()
    dropped = await wiki_sources.trash_entries(db, actor, actor.tenant_id, deleted, now)
    base.deleted_at = now
    await record_audit(
        db, actor, "delete_knowledge_base", "knowledge_base", base.id, f"软删除知识库「{base.name}」"
    )
    await db.commit()
    await wiki_sources.update_index(db, actor.tenant_id, dropped)


# --- Documents ---------------------------------------------------------------


async def get_document_row(
    db: AsyncSession, tenant_id: str, document_id: str
) -> tuple[KnowledgeDocument, KnowledgeBase]:
    row = (
        await db.execute(
            select(KnowledgeDocument, KnowledgeBase)
            .join(KnowledgeBase, KnowledgeBase.id == KnowledgeDocument.base_id)
            .where(KnowledgeDocument.id == document_id, _live(tenant_id))
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    return row[0], row[1]


async def _documents_out(
    db: AsyncSession, tenant_id: str, rows: list[tuple[KnowledgeDocument, str]]
) -> tuple[list[KnowledgeDocumentOut], bool]:
    ids = [document.id for document, _ in rows]
    target = await get_active_target(db, tenant_id)
    files: dict[str, FileAsset] = {}
    indexed: dict[str, int] = {}
    if ids:
        assets = await db.scalars(
            select(FileAsset).where(
                FileAsset.tenant_id == tenant_id,
                FileAsset.resource_type == "knowledge",
                FileAsset.resource_id.in_(ids),
                FileAsset.deleted_at.is_(None),
            )
        )
        files = {asset.resource_id: asset for asset in assets if asset.resource_id}
        if target is not None:
            counts = await db.execute(
                select(KnowledgeChunk.document_id, func.count())
                .where(
                    KnowledgeChunk.document_id.in_(ids),
                    KnowledgeChunk.model_signature == target.signature,
                    KnowledgeChunk.vector_bytes.is_not(None),
                )
                .group_by(KnowledgeChunk.document_id)
            )
            indexed = {document_id: count for document_id, count in counts.all()}
    items = []
    for document, base_name in rows:
        file = None
        if asset := files.get(document.id):
            _, signed_url, download_url = build_signed_file_urls(asset.id)
            file = KnowledgeFileOut(
                id=asset.id,
                filename=asset.original_filename,
                size_bytes=asset.size_bytes,
                mime_type=asset.mime_type,
                signed_url=signed_url,
                download_url=download_url,
            )
        items.append(
            KnowledgeDocumentOut(
                id=document.id,
                base_id=document.base_id,
                base_name=base_name,
                title=document.title,
                kind=document.kind,
                source_url=document.source_url,
                tags=list(document.tags or []),
                status=document.status,
                error=document.error,
                index_error=document.index_error,
                char_count=document.char_count,
                page_count=document.page_count,
                passage_count=document.passage_count,
                indexed_count=indexed.get(document.id, 0),
                file=file,
                created_at=ensure_utc(document.created_at),
                updated_at=ensure_utc(document.updated_at),
            )
        )
    return items, target is not None


async def get_document(
    db: AsyncSession, tenant_id: str, document_id: str
) -> KnowledgeDocumentOut:
    document, base = await get_document_row(db, tenant_id, document_id)
    items, _ = await _documents_out(db, tenant_id, [(document, base.name)])
    return items[0]


async def list_documents(
    db: AsyncSession,
    tenant_id: str,
    *,
    base_id: str | None = None,
    q: str | None = None,
    tag: str | None = None,
    status_filter: Literal["failed", "unindexed"] | None = None,
    limit: int = 20,
    offset: int = 0,
) -> KnowledgeDocumentPage:
    if base_id:
        await get_base(db, tenant_id, base_id)
    base_stmt = (
        select(KnowledgeDocument, KnowledgeBase.name)
        .join(KnowledgeBase, KnowledgeBase.id == KnowledgeDocument.base_id)
        .where(_live(tenant_id))
        .order_by(desc(KnowledgeDocument.created_at), KnowledgeDocument.id)
    )
    if base_id:
        base_stmt = base_stmt.where(KnowledgeDocument.base_id == base_id)
    if q and q.strip():
        base_stmt = base_stmt.where(
            func.lower(KnowledgeDocument.title).contains(q.strip().lower(), autoescape=True)
        )
    if tag and tag.strip():
        # Tags are JSON, which SQLite and PostgreSQL query differently.
        wanted = tag.strip().lower()
        matching = [
            document_id
            for document_id, tags in (
                await db.execute(
                    select(KnowledgeDocument.id, KnowledgeDocument.tags).where(
                        KnowledgeDocument.tenant_id == tenant_id,
                        KnowledgeDocument.deleted_at.is_(None),
                    )
                )
            ).all()
            if any(t.lower() == wanted for t in tags or [])
        ]
        base_stmt = base_stmt.where(KnowledgeDocument.id.in_(matching))

    failed_count = (
        await db.scalar(
            select(func.count()).select_from(
                base_stmt.where(KnowledgeDocument.status == "failed").order_by(None).subquery()
            )
        )
        or 0
    )

    target = await get_active_target(db, tenant_id)
    unindexed_ids: list[str] = []
    if target is not None:
        ready_rows = (
            await db.execute(
                select(KnowledgeDocument.id, KnowledgeDocument.passage_count).where(
                    KnowledgeDocument.id.in_(
                        select(base_stmt.order_by(None).subquery().c.id)
                    ),
                    KnowledgeDocument.status == "ready",
                    KnowledgeDocument.passage_count > 0,
                )
            )
        ).all()
        if ready_rows:
            ready_ids = [row[0] for row in ready_rows]
            indexed_rows = (
                await db.execute(
                    select(KnowledgeChunk.document_id, func.count())
                    .where(
                        KnowledgeChunk.document_id.in_(ready_ids),
                        KnowledgeChunk.model_signature == target.signature,
                        KnowledgeChunk.vector_bytes.is_not(None),
                    )
                    .group_by(KnowledgeChunk.document_id)
                )
            ).all()
            indexed_map = {doc_id: count for doc_id, count in indexed_rows}
            unindexed_ids = [
                doc_id for doc_id, passage_count in ready_rows if indexed_map.get(doc_id, 0) < passage_count
            ]

    stmt = base_stmt
    if status_filter == "failed":
        stmt = stmt.where(KnowledgeDocument.status == "failed")
    elif status_filter == "unindexed":
        stmt = stmt.where(KnowledgeDocument.id.in_(unindexed_ids)) if unindexed_ids else stmt.where(KnowledgeDocument.id == "")

    total = await db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = (await db.execute(stmt.limit(limit).offset(offset))).all()
    items, semantic = await _documents_out(db, tenant_id, [(d, name) for d, name in rows])
    return KnowledgeDocumentPage(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=offset + len(items) < total,
        semantic=semantic,
        failed_count=failed_count,
        unindexed_count=len(unindexed_ids),
    )


async def store_passages(
    db: AsyncSession,
    document: KnowledgeDocument,
    content: DocumentText,
    *,
    previous_bytes: int = 0,
) -> None:
    """Save the text of a new or updated document. The caller commits."""
    new_bytes = sum(text_bytes(p.text) for p in content.passages)
    await check_storage_quota(db, document.tenant_id, new_bytes - previous_bytes)
    rows = [
        {
            "id": new_uuid(),
            "tenant_id": document.tenant_id,
            "document_id": document.id,
            "chunk_index": index,
            "start_offset": passage.start,
            "end_offset": passage.end,
            "page": passage.page,
            "headings": passage.headings,
            "lead": passage.lead,
            "text": passage.text,
        }
        for index, passage in enumerate(content.passages)
    ]
    for start in range(0, len(rows), 500):
        await db.execute(insert(KnowledgeChunk), rows[start : start + 500])
    document.char_count = content.char_count
    document.page_count = content.page_count
    document.page_starts = content.page_starts
    document.passage_count = len(rows)
    document.status = "indexing"
    document.error = None
    document.index_error = None
    document.claimed_at = None


async def create_text_document(
    db: AsyncSession, actor: ActorContext, data: KnowledgeTextCreate
) -> KnowledgeDocumentOut:
    base = await get_base(db, actor.tenant_id, data.base_id)
    cleaned = clean_text(data.text)
    try:
        content = await asyncio.to_thread(cut_text, cleaned)
    except DocumentError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    document = KnowledgeDocument(
        id=new_uuid(),
        tenant_id=actor.tenant_id,
        base_id=base.id,
        title=data.title,
        kind="text",
        content=cleaned,
        tags=_clean_tags(data.tags),
    )
    db.add(document)
    await db.flush()
    await store_passages(db, document, content)
    await record_audit(
        db,
        actor,
        "create_knowledge_document",
        "knowledge_document",
        document.id,
        f"向知识库「{base.name}」创建文档「{document.title}」",
    )
    await db.commit()
    wake_workers()
    return await get_document(db, actor.tenant_id, document.id)


async def get_text_content(
    db: AsyncSession, tenant_id: str, document_id: str
) -> KnowledgeDocumentContentOut:
    document, base = await get_document_row(db, tenant_id, document_id)
    if document.kind != "text":
        raise HTTPException(status_code=400, detail="仅支持编辑文本文档")
    text = document.content
    if text is None:
        # Backwards compatibility for text documents created before raw content was stored.
        rows = list(
            await db.scalars(
                select(KnowledgeChunk)
                .where(KnowledgeChunk.document_id == document.id)
                .order_by(KnowledgeChunk.chunk_index)
            )
        )
        parts: list[str] = []
        previous: KnowledgeChunk | None = None
        for row in rows:
            if previous is not None:
                parts.append("" if previous.end_offset == row.start_offset else "\n\n")
            parts.append(row.text)
            previous = row
        text = "".join(parts)
    return KnowledgeDocumentContentOut(
        document_id=document.id,
        base_id=document.base_id,
        base_name=base.name,
        title=document.title,
        tags=list(document.tags or []),
        text=text,
        updated_at=ensure_utc(document.updated_at),
    )


def page_placeholder(url: str) -> str:
    """What a web page is called until it has been read."""
    return url.partition("://")[2].rstrip("/")[:255]


async def import_web_page(
    db: AsyncSession, actor: ActorContext, data: KnowledgeUrlCreate
) -> KnowledgeDocumentOut:
    base = await get_base(db, actor.tenant_id, data.base_id)
    try:
        url = normalize_url(data.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    existing = await db.scalar(
        select(KnowledgeDocument.title)
        .where(
            KnowledgeDocument.base_id == base.id,
            KnowledgeDocument.source_url == url,
            KnowledgeDocument.deleted_at.is_(None),
        )
        .limit(1)
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"这个网页已在知识库中：{existing}")
    document = KnowledgeDocument(
        id=new_uuid(),
        tenant_id=actor.tenant_id,
        base_id=base.id,
        title=page_placeholder(url),
        kind="web",
        source_url=url,
        status="pending",
        tags=_clean_tags(data.tags),
    )
    db.add(document)
    await record_audit(
        db,
        actor,
        "create_knowledge_document",
        "knowledge_document",
        document.id,
        f"向知识库「{base.name}」导入网页「{document.title}」",
    )
    await db.commit()
    wake_workers()
    return await get_document(db, actor.tenant_id, document.id)


async def upload_document(
    db: AsyncSession, actor: ActorContext, base_id: str, upload: UploadFile
) -> KnowledgeDocumentOut:
    base = await get_base(db, actor.tenant_id, base_id)
    filename, extension = sanitize_filename(upload.filename)
    if extension not in DOCUMENT_EXTENSIONS:
        hint = "，请另存为 .docx" if extension == ".doc" else ""
        raise HTTPException(
            status_code=400,
            detail=f"不支持 {extension or '没有扩展名的'} 文件{hint}。可上传 PDF、Word（.docx）、Markdown 和 TXT",
        )
    document = KnowledgeDocument(
        id=new_uuid(),
        tenant_id=actor.tenant_id,
        base_id=base.id,
        title=Path(filename).stem or filename,
        kind="file",
        status="pending",
        tags=[],
    )
    await upload_file_asset(db, actor, upload, document=document)
    wake_workers()
    return await get_document(db, actor.tenant_id, document.id)


async def update_document(
    db: AsyncSession, actor: ActorContext, document_id: str, data: KnowledgeDocumentUpdate
) -> KnowledgeDocumentOut:
    """Update metadata, and for text documents optionally replace body text and re-index."""
    document, _ = await get_document_row(db, actor.tenant_id, document_id)
    if data.base_id is not None:
        document.base_id = (await get_base(db, actor.tenant_id, data.base_id)).id
    if data.title is not None:
        document.title = data.title
    if data.tags is not None:
        document.tags = _clean_tags(data.tags)
    reindexed = False
    if data.text is not None:
        if document.kind != "text":
            raise HTTPException(status_code=400, detail="仅支持编辑文本文档的正文")
        cleaned = clean_text(data.text)
        try:
            content = await asyncio.to_thread(cut_text, cleaned)
        except DocumentError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        existing_texts = list(
            await db.scalars(
                select(KnowledgeChunk.text).where(KnowledgeChunk.document_id == document.id)
            )
        )
        previous_bytes = sum(text_bytes(chunk_text) for chunk_text in existing_texts)
        await db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id == document.id))
        document.content = cleaned
        await store_passages(db, document, content, previous_bytes=previous_bytes)
        reindexed = True
    document.updated_at = utcnow()
    await record_audit(
        db,
        actor,
        "update_knowledge_document",
        "knowledge_document",
        document.id,
        f"更新知识库文档「{document.title}」",
    )
    await db.commit()
    if reindexed:
        wake_workers()
    return await get_document(db, actor.tenant_id, document.id)


async def delete_document(db: AsyncSession, actor: ActorContext, document_id: str) -> None:
    document, base = await get_document_row(db, actor.tenant_id, document_id)
    now = utcnow()
    dropped = await wiki_sources.trash_entries(
        db, actor, actor.tenant_id, {("document", document.id)}, now
    )
    document.deleted_at = now
    await record_audit(
        db,
        actor,
        "delete_knowledge_document",
        "knowledge_document",
        document.id,
        f"软删除知识库「{base.name}」的文档「{document.title}」",
    )
    await db.commit()
    await wiki_sources.update_index(db, actor.tenant_id, dropped)


async def retry_document(
    db: AsyncSession, actor: ActorContext, document_id: str
) -> KnowledgeDocumentOut:
    """Read a failed document again, or compute vectors that are missing."""
    document, _ = await get_document_row(db, actor.tenant_id, document_id)
    next_status = {"failed": "pending", "ready": "indexing"}.get(document.status)
    if next_status is not None:
        # The state may have changed since it was read, for example by a second click.
        await db.execute(
            update(KnowledgeDocument)
            .where(
                KnowledgeDocument.id == document.id, KnowledgeDocument.status == document.status
            )
            .values(status=next_status, error=None, index_error=None, claimed_at=None)
        )
        await record_audit(
            db,
            actor,
            "retry_knowledge_document",
            "knowledge_document",
            document.id,
            f"重新处理知识库文档「{document.title}」",
        )
        await db.commit()
        await db.refresh(document)
        wake_workers()
    return await get_document(db, actor.tenant_id, document.id)


async def _passage_of_page(db: AsyncSession, document: KnowledgeDocument, page: int) -> int:
    """The passage in which the page begins."""
    starts = document.page_starts
    if starts:
        position = starts[min(page, len(starts)) - 1]
        reached = KnowledgeChunk.end_offset > position
    else:
        # Read before the positions of pages were kept.
        reached = KnowledgeChunk.page >= page
    found = await db.scalar(
        select(func.min(KnowledgeChunk.chunk_index)).where(
            KnowledgeChunk.document_id == document.id, reached
        )
    )
    return found if found is not None else max(0, document.passage_count - 1)


def _page_breaks(
    document: KnowledgeDocument, previous: KnowledgeChunk | None, passage: KnowledgeChunk
) -> list[KnowledgePageBreak]:
    if not document.page_starts:
        if passage.page is None or (previous is not None and previous.page == passage.page):
            return []
        return [KnowledgePageBreak(page=passage.page, offset=0)]
    after = previous.end_offset if previous is not None else 0
    # Empty pages at the end begin where the text ends.
    is_last = passage.chunk_index == document.passage_count - 1
    first = bisect_left(document.page_starts, after)
    last = (
        len(document.page_starts)
        if is_last
        else bisect_left(document.page_starts, passage.end_offset)
    )
    length = len(passage.text)
    return [
        KnowledgePageBreak(
            page=index + 1,
            offset=min(max(document.page_starts[index] - passage.start_offset, 0), length),
        )
        for index in range(first, last)
    ]


async def read_passages(
    db: AsyncSession,
    tenant_id: str,
    document_id: str,
    *,
    start: int = 0,
    page: int | None = None,
    limit: int = 20,
) -> KnowledgePassagePage:
    document, _ = await get_document_row(db, tenant_id, document_id)
    if page is not None:
        start = await _passage_of_page(db, document, page)
    # One more before the first tells whether that continues a paragraph.
    rows = list(
        await db.scalars(
            select(KnowledgeChunk)
            .where(
                KnowledgeChunk.document_id == document.id,
                KnowledgeChunk.chunk_index >= start - 1,
                KnowledgeChunk.chunk_index < start + limit,
            )
            .order_by(KnowledgeChunk.chunk_index)
        )
    )
    items = []
    previous: KnowledgeChunk | None = None
    for row in rows:
        if row.chunk_index >= start:
            items.append(
                KnowledgePassageOut(
                    index=row.chunk_index,
                    page=row.page,
                    headings=row.headings,
                    lead=row.lead,
                    text=row.text,
                    follows_directly=previous is not None
                    and previous.end_offset == row.start_offset,
                    page_breaks=_page_breaks(document, previous, row),
                )
            )
        previous = row
    filename = None
    if document.kind == "file":
        filename = await db.scalar(
            select(FileAsset.extension).where(
                FileAsset.resource_type == "knowledge", FileAsset.resource_id == document.id
            )
        )
    return KnowledgePassagePage(
        document_id=document.id,
        title=document.title,
        # A web address can also lead to a PDF.
        is_markdown=filename not in (".pdf", ".txt") and document.page_count is None,
        items=items,
        total=document.passage_count,
    )


# --- Search ------------------------------------------------------------------

_WORD = re.compile(r"[a-z0-9][a-z0-9_.+#-]*[a-z0-9+#]|[a-z0-9]")
_WIDE_RUN = re.compile(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]+")
# Characters that say nothing about the topic of a question.
_FILLER = frozenset("的了吗呢吧啊是在和与及或就都也很么什怎几哪谁这那有没个我你他她它们")
_FILLER_WORDS = re.compile("请问|告诉|帮我|关于|应该|应当|可以|能否|如何|为何|多少|一下")


def search_terms(query: str) -> list[str]:
    """Words of a query. Chinese has no spaces, so its words are approximated by pairs of
    characters. That lets a whole question find passages without an embedding model."""
    text = query.lower()
    terms = _WORD.findall(text)
    for run in _WIDE_RUN.findall(_FILLER_WORDS.sub(" ", text)):
        pairs = [run[i : i + 2] for i in range(len(run) - 1)] or [run]
        terms += [pair for pair in pairs if not _FILLER.intersection(pair)]
    return list(dict.fromkeys(terms or [text.strip()]))[:16]


def coverage(terms: list[str], text: str) -> float:
    return sum(term in text for term in terms) / len(terms)


def _keyword_score(query: str, terms: list[str], title: str, body: str) -> float:
    phrase = query.strip().lower()
    title, body = title.lower(), body.lower()
    score = 0.0
    if phrase in body:
        score = 0.7 + 0.06 * min(body.count(phrase), 5)
    elif (share := coverage(terms, body)) >= MIN_COVERAGE:
        score = 0.6 * share
    if phrase in title:
        score += 0.4
    elif (share := coverage(terms, title)) >= MIN_COVERAGE:
        score += 0.25 * share
    return min(score, 1.0)


@dataclass
class _Document:
    title: str
    tags: list[str]
    base_id: str
    base_name: str
    updated_at: object


async def find_passages(
    db: AsyncSession,
    tenant_id: str,
    query: str,
    query_vector: list[float] | None,
    signature: str | None,
    *,
    base_id: str | None = None,
    document_id: str | None = None,
    tag: str | None = None,
) -> list[KnowledgeSearchHit]:
    """The passages that match best, best first."""
    conditions = [_live(tenant_id), KnowledgeDocument.status.in_(READABLE)]
    if base_id:
        conditions.append(KnowledgeDocument.base_id == base_id)
    if document_id:
        conditions.append(KnowledgeDocument.id == document_id)
    rows = await db.execute(
        select(
            KnowledgeDocument.id,
            KnowledgeDocument.title,
            KnowledgeDocument.tags,
            KnowledgeBase.id,
            KnowledgeBase.name,
            KnowledgeDocument.updated_at,
        )
        .join(KnowledgeBase, KnowledgeBase.id == KnowledgeDocument.base_id)
        .where(*conditions)
    )
    wanted = (tag or "").strip().lower()
    documents = {
        row[0]: _Document(row[1], list(row[2] or []), row[3], row[4], ensure_utc(row[5]))
        for row in rows.all()
        if not wanted or any(t.lower() == wanted for t in row[2] or [])
    }
    if not documents:
        return []

    in_scope = [KnowledgeChunk.tenant_id == tenant_id]
    if document_id or base_id or wanted:
        in_scope.append(KnowledgeChunk.document_id.in_(list(documents)))

    # Passages that share the most words with the query.
    terms = search_terms(query)
    text = func.lower(KnowledgeChunk.headings + "\n" + KnowledgeChunk.text)
    matches = [text.contains(term, autoescape=True) for term in terms]
    found = await db.execute(
        select(KnowledgeChunk.id, KnowledgeChunk.document_id)
        .where(*in_scope, or_(*matches))
        .order_by(desc(sum(case((match, 1), else_=0) for match in matches)), KnowledgeChunk.id)
        .limit(MAX_CANDIDATES)
    )
    candidates = {chunk_id for chunk_id, owner in found.all() if owner in documents}
    # A document whose title matches is shown by its beginning if nothing else matches.
    titled = [
        key for key, d in documents.items() if _keyword_score(query, terms, d.title, "") > 0
    ][:MAX_CANDIDATES]
    if titled:
        candidates.update(
            await db.scalars(
                select(KnowledgeChunk.id).where(
                    KnowledgeChunk.document_id.in_(titled), KnowledgeChunk.chunk_index == 0
                )
            )
        )

    similarity: dict[str, float] = {}
    if query_vector is not None:
        similarity = await _closest_passages(
            db, query_vector, [*in_scope, KnowledgeChunk.model_signature == signature], documents
        )
        candidates.update(similarity)

    hits: list[KnowledgeSearchHit] = []
    ids = list(candidates)
    for start in range(0, len(ids), 500):
        chunks = await db.execute(
            select(
                KnowledgeChunk.id,
                KnowledgeChunk.document_id,
                KnowledgeChunk.chunk_index,
                KnowledgeChunk.page,
                KnowledgeChunk.headings,
                KnowledgeChunk.text,
            ).where(KnowledgeChunk.id.in_(ids[start : start + 500]))
        )
        for chunk in chunks.all():
            document = documents[chunk.document_id]
            keyword = _keyword_score(query, terms, document.title, f"{chunk.headings}\n{chunk.text}")
            close = similarity.get(chunk.id, 0.0)
            if keyword == 0 and close < MIN_SIMILARITY:
                continue
            hits.append(
                KnowledgeSearchHit(
                    document_id=chunk.document_id,
                    title=document.title,
                    base_id=document.base_id,
                    base_name=document.base_name,
                    tags=document.tags,
                    passage_index=chunk.chunk_index,
                    page=chunk.page,
                    headings=chunk.headings,
                    text=chunk.text.strip(),
                    score=round(
                        keyword if query_vector is None else 0.65 * close + 0.35 * keyword, 4
                    ),
                    updated_at=document.updated_at,
                )
            )
    hits.sort(key=lambda hit: (-hit.score, hit.title, hit.passage_index))
    return hits


async def _closest_passages(
    db: AsyncSession, query_vector: list[float], conditions: list, documents: dict[str, _Document]
) -> dict[str, float]:
    """Similarity of the closest passages by id, reading vectors in parts to save memory."""

    def compare(rows) -> list[tuple[float, str]]:
        return [
            (cosine_similarity(query_vector, unpack_vector(blob, dimensions)), chunk_id)
            for chunk_id, owner, dimensions, blob in rows
            if owner in documents and dimensions == len(query_vector)
        ]

    best: list[tuple[float, str]] = []
    result = await db.stream(
        select(
            KnowledgeChunk.id,
            KnowledgeChunk.document_id,
            KnowledgeChunk.dimensions,
            KnowledgeChunk.vector_bytes,
        ).where(*conditions, KnowledgeChunk.vector_bytes.is_not(None))
    )
    async for rows in result.partitions(1000):
        # Thousands of vectors take a while, which must not hold up other requests.
        best = heapq.nlargest(MAX_CANDIDATES, best + await asyncio.to_thread(compare, rows))
    return {chunk_id: score for score, chunk_id in best if score > 0}


async def search_knowledge(
    db: AsyncSession,
    tenant_id: str,
    query: str,
    *,
    base_id: str | None = None,
    document_id: str | None = None,
    tag: str | None = None,
    limit: int = 10,
) -> KnowledgeSearchResponse:
    if base_id:
        await get_base(db, tenant_id, base_id)
    if document_id:
        await get_document_row(db, tenant_id, document_id)
    vector, signature, problem = await embed_query(db, tenant_id, query)
    hits = await find_passages(
        db,
        tenant_id,
        query,
        vector,
        signature,
        base_id=base_id,
        document_id=document_id,
        tag=tag,
    )
    return KnowledgeSearchResponse(
        query=query,
        search_mode="keyword" if vector is None else "hybrid",
        fallback_reason=problem,
        hits=hits[:limit],
    )
