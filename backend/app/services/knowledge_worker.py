"""Reads uploaded documents and computes their vectors in the background.

The queue is the `status` of the documents, so nothing is lost when the server stops:
pending -> parsing -> indexing -> ready, or failed. A worker claims a document by setting
`claimed_at` and renews it while it works. An old claim belongs to a crashed process.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import sys
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import httpx
from fastapi import HTTPException
from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import database
from app.core.database import utcnow
from app.models.models import FileAsset, KnowledgeBase, KnowledgeDocument, User
from app.services.storage import get_level_spec
from app.services.document_text import (
    TIME_LIMIT_SECONDS,
    DocumentError,
    DocumentText,
    Passage,
)
from app.services.embedding import (
    count_missing_vectors,
    describe_provider_error,
    embed_document_passages,
    get_active_target,
    is_auto_embedding_enabled,
)
from app.services.file_storage import StorageObjectNotFoundError, get_storage_backend
from app.services.knowledge import page_placeholder, store_passages
from app.services.knowledge_queue import listen
from app.services.web_page import download_page

logger = logging.getLogger(__name__)

WORKERS = 1  # One at a time, so a large upload does not strain a small server.
POLL_SECONDS = 60
CLAIM_EXPIRES = timedelta(minutes=5)
BACKEND_DIR = Path(__file__).resolve().parents[2]


@asynccontextmanager
async def run_workers() -> AsyncIterator[None]:
    tasks = [asyncio.create_task(_work_forever()) for _ in range(WORKERS)]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _work_forever() -> None:
    with listen() as news:
        while True:
            # Cleared before looking, so work added meanwhile is not missed.
            news.clear()
            try:
                if await process_next():
                    continue
            except Exception:
                logger.exception("Knowledge worker failed")
            # Look again from time to time for work left by another or a crashed process.
            try:
                async with asyncio.timeout(POLL_SECONDS):
                    await news.wait()
            except TimeoutError:
                pass


async def process_next() -> bool:
    """Handle one waiting document. False if there is none."""
    async with database.AsyncSessionLocal() as db:
        document = await _claim(db)
        if document is None:
            return False
        document_id = document.id
        try:
            tenant_id = document.tenant_id
            if document.status == "indexing" or await _parse(db, document):
                await _index(db, document_id, tenant_id)
        except asyncio.CancelledError:
            # The server is stopping: let the next start take over at once.
            await asyncio.shield(_release(document_id))
            raise
        except Exception:
            logger.exception("Processing knowledge document %s failed", document_id)
            await db.rollback()
            await _finish(db, document_id, status="failed", error="处理时出现意外错误，请重试")
        return True


async def _claim(db: AsyncSession) -> KnowledgeDocument | None:
    waiting = or_(
        KnowledgeDocument.status == "pending",
        and_(
            KnowledgeDocument.status.in_(("parsing", "indexing")),
            or_(
                KnowledgeDocument.claimed_at.is_(None),
                KnowledgeDocument.claimed_at < utcnow() - CLAIM_EXPIRES,
            ),
        ),
    )
    while True:
        document = await db.scalar(
            select(KnowledgeDocument)
            .join(KnowledgeBase, KnowledgeBase.id == KnowledgeDocument.base_id)
            .where(
                waiting,
                KnowledgeDocument.deleted_at.is_(None),
                KnowledgeBase.deleted_at.is_(None),
            )
            .order_by(KnowledgeDocument.created_at, KnowledgeDocument.id)
            .limit(1)
        )
        if document is None:
            await db.rollback()
            return None
        status = "indexing" if document.status == "indexing" else "parsing"
        claimed = await db.execute(
            update(KnowledgeDocument)
            .where(KnowledgeDocument.id == document.id, waiting)
            .values(status=status, claimed_at=utcnow(), updated_at=KnowledgeDocument.updated_at)
            # The object is read again below. SQLite times cannot be compared in Python.
            .execution_options(synchronize_session=False)
        )
        await db.commit()
        if claimed.rowcount:
            await db.refresh(document)
            return document
        # Another worker was faster.
        db.expire_all()


async def _finish(db: AsyncSession, document_id: str, **values) -> None:
    await db.execute(
        update(KnowledgeDocument)
        .where(KnowledgeDocument.id == document_id)
        .values(claimed_at=None, updated_at=KnowledgeDocument.updated_at, **values)
    )
    await db.commit()


async def _release(document_id: str) -> None:
    async with database.AsyncSessionLocal() as db:
        await _finish(db, document_id)


# --- Reading the file --------------------------------------------------------


async def _parse(db: AsyncSession, document: KnowledgeDocument) -> bool:
    document_id = document.id
    try:
        asset = None
        if document.kind == "file":
            asset = await db.scalar(
                select(FileAsset).where(
                    FileAsset.tenant_id == document.tenant_id,
                    FileAsset.resource_type == "knowledge",
                    FileAsset.resource_id == document_id,
                    FileAsset.deleted_at.is_(None),
                )
            )
        owner_level = await db.scalar(select(User.level).where(User.id == document.tenant_id))
        max_bytes = get_level_spec(owner_level).max_file_bytes
        # Reading takes a while. Do not keep a database transaction open meanwhile.
        await db.commit()
        if asset is None and document.source_url is None:
            raise DocumentError("原文件已被删除，请重新上传")
        content = await _read_source(asset or document.source_url, max_bytes=max_bytes)
        # Locks the row, and finds out whether the document was purged in the meantime.
        current = await db.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.id == document_id).with_for_update()
        )
        if current is None:
            return False
        # The address stands in for the title until the page is read, unless it was renamed.
        await db.refresh(document, ["title"])
        if content.title and document.title == page_placeholder(document.source_url or ""):
            document.title = content.title
        await store_passages(db, document, content)
        document.claimed_at = utcnow()
        await db.commit()
        return True
    except (DocumentError, HTTPException) as exc:
        await db.rollback()
        reason = exc.detail if isinstance(exc, HTTPException) else str(exc)
        await _finish(db, document_id, status="failed", error=str(reason)[:500])
        return False


async def _fetch(asset: FileAsset, target: Path) -> str:
    try:
        stream = await get_storage_backend(asset.storage_backend).open_stream(asset.storage_key)
        with target.open("wb") as out:
            async for part in stream:
                await asyncio.to_thread(out.write, part)
    except StorageObjectNotFoundError as exc:
        raise DocumentError("原文件已丢失，请重新上传") from exc
    except (ValueError, OSError, httpx.HTTPError) as exc:
        logger.exception("Reading %s from file storage failed", asset.id)
        raise DocumentError("文件存储不可用，请稍后重试") from exc
    return asset.extension


async def _read_source(origin: FileAsset | str, *, max_bytes: int | None = None) -> DocumentText:
    """Read an uploaded file, or the page at an address."""
    with tempfile.TemporaryDirectory(prefix="meow-document-") as folder:
        source, target = Path(folder, "source"), Path(folder, "result.json")
        if isinstance(origin, str):
            name = origin
            params = inspect.signature(download_page).parameters
            if "max_bytes" in params:
                extension = await download_page(origin, source, max_bytes=max_bytes)
            else:
                extension = await download_page(origin, source)
        else:
            name, extension = origin.id, await _fetch(origin, source)

        # The parser gets neither the server's environment nor its database.
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "app.services.document_text",
            str(source),
            extension,
            str(target),
            cwd=BACKEND_DIR,
            env={k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "TMPDIR")},
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            async with asyncio.timeout(TIME_LIMIT_SECONDS):
                _, errors = await process.communicate()
        except TimeoutError as exc:
            raise DocumentError("解析超时，文件过大或过于复杂，请拆分后再上传") from exc
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode != 0:
            logger.warning(
                "Parser exited with %s for %s: %s",
                process.returncode,
                name,
                errors.decode(errors="replace")[-500:],
            )
            raise DocumentError("无法解析这个文件，可能已损坏或过于复杂")
        result = await asyncio.to_thread(lambda: json.loads(target.read_text(encoding="utf-8")))
    if "error" in result:
        raise DocumentError(result["error"])
    return DocumentText(
        passages=[Passage(**passage) for passage in result["passages"]],
        char_count=result["char_count"],
        page_count=result["page_count"],
        page_starts=result["page_starts"],
        title=result["title"],
    )


async def read_web_page(url: str, *, max_bytes: int) -> DocumentText:
    """The text of a page that is only read, not kept."""
    return await _read_source(url, max_bytes=max_bytes)


# --- Vectors -----------------------------------------------------------------


async def _index(db: AsyncSession, document_id: str, tenant_id: str) -> None:
    """Failing here is not fatal: the document is still found by keywords."""
    problem: str | None = None
    refused = 0
    auto_embed = await is_auto_embedding_enabled(db, tenant_id)
    target = (await get_active_target(db, tenant_id)) if auto_embed else None
    while target is not None and await count_missing_vectors(db, document_id, target.signature):
        try:
            step = await embed_document_passages(db, target, document_id)
        except Exception as exc:
            await db.rollback()
            problem = describe_provider_error(exc)
            logger.warning("Indexing knowledge document %s stopped: %s", document_id, problem)
            break
        refused += step.refused
        if step.error is not None:
            problem = f"{refused} 个片段失败：{describe_provider_error(step.error)}"
        await db.execute(
            update(KnowledgeDocument)
            .where(KnowledgeDocument.id == document_id)
            .values(claimed_at=utcnow(), updated_at=KnowledgeDocument.updated_at)
        )
        await db.commit()
    await _finish(db, document_id, status="ready", index_error=problem and problem[:500])
    from app.services.wiki_worker import request_auto_wiki

    await request_auto_wiki(db, tenant_id, "document", document_id)
