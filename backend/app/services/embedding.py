"""Embedding models of an account and the vectors of its notes and memories.

A memory has one vector for its whole text. A note has one per chunk, see `chunking`, and is found
through its best chunk. Knowledge documents keep their vectors with their passages. Vectors of different models cannot be compared, so `model_signature`
tells which ones are usable.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import re
import struct
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import httpx
from fastapi import HTTPException, status
from sqlalchemy import Row, and_, delete, desc, false, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.core.embedding_models import BAILIAN_BASE_URLS, OPENROUTER_BASE_URL
from app.core.outbound import PrivateAddressError, pin_public_address
from app.core.security import decrypt_secret, encrypt_secret
from app.core.wiki_pages import is_wiki_system_page
from app.models.models import (
    EmbeddingChunk,
    EmbeddingModel,
    KnowledgeBase,
    KnowledgeChunk,
    KnowledgeDocument,
    Memory,
    Note,
    User,
    WikiConfig,
)
from app.schemas.settings import (
    EmbeddingConnection,
    EmbeddingModelIn,
    EmbeddingModelOut,
    EmbeddingModelTest,
    EmbeddingOverviewOut,
    EmbeddingRemoteModel,
    EmbeddingRemoteModelsRequest,
    EmbeddingRemoteModelsResponse,
    EmbeddingTestResponse,
    ReindexResponse,
)
from app.services.audit import ActorContext, record_audit
from app.services.chunking import split_markdown
from app.services.model_catalog import MAX_ENTRIES, CatalogError, fetch_catalog

logger = logging.getLogger(__name__)

MAX_MODELS = 20
# Bailian accepts 10 texts per request for most of its models.
BATCH_SIZE = 10
# Requests sent at the same time for one group of items.
CONCURRENCY = 4
# Texts computed before an index run saves its progress.
GROUP_TEXTS = BATCH_SIZE * CONCURRENCY


@dataclass(frozen=True)
class EmbeddingTarget:
    """Everything needed to call a model."""

    base_url: str
    api_key: str | None
    model: str
    dimensions: int | None
    # Custom addresses of ordinary users must not reach the server's own network.
    public_only: bool

    @property
    def signature(self) -> str:
        return build_model_signature(self.base_url, self.model, self.dimensions)


def pack_vector(vec: list[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def unpack_vector(blob: bytes, dimensions: int) -> tuple[float, ...]:
    return struct.unpack(f"<{dimensions}f", blob)


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or len(a) != len(b):
        return 0.0
    norm = math.sqrt(math.sumprod(a, a) * math.sumprod(b, b))
    return math.sumprod(a, b) / norm if norm else 0.0


def compute_content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_model_signature(base_url: str, model: str, dimensions: int | None) -> str:
    return f"{base_url}|{model}|{dimensions or 'auto'}"


def mask_api_key(raw_key: str | None) -> str | None:
    if not raw_key:
        return None
    if len(raw_key) <= 8:
        return "****"
    return f"{raw_key[:4]}...{raw_key[-4:]}"


@dataclass(frozen=True)
class EmbeddingText:
    """A text to compute a vector for, and the part of the note's content it stands for."""

    text: str
    start: int = 0
    end: int = 0


_FRONTMATTER_RE = re.compile(
    r"\A\ufeff?---[ \t]*\r?\n(?:.*?\r?\n)?---[ \t]*(?:\r?\n|\Z)", re.DOTALL
)


_LONE_HEADING_RE = re.compile(r"#{1,6}(?:[ \t][^\r\n]*)?")


def note_has_embeddable_content(content: str | None) -> bool:
    """Whether there is a body worth vectorizing, besides frontmatter and a single heading.

    New notes start with their title as a heading, which says nothing until text follows.
    """
    if not content:
        return False
    body = _FRONTMATTER_RE.sub("", content, count=1).strip()
    return bool(body) and _LONE_HEADING_RE.fullmatch(body) is None


def note_is_embeddable(note: Note | Row) -> bool:
    """The Wiki's index and log change with every compile and match almost any question."""
    return not is_wiki_system_page(note.title, note.tags) and note_has_embeddable_content(
        note.content
    )


def build_note_texts(note: Note | Row) -> list[EmbeddingText]:
    if not note_is_embeddable(note):
        return []
    head = [note.title]
    if note.tags:
        head.append(f"Tags: {', '.join(note.tags)}")
    chunks = split_markdown(note.content or "")
    if len(chunks) < 2:
        whole = [*head, note.content] if note.content else head
        return [EmbeddingText("\n".join(whole), 0, len(note.content or ""))]
    texts = []
    for chunk in chunks:
        # A chunk has to be understandable on its own: say which note and section it is from.
        headings = [title for title in chunk.headings if title != note.title]
        parts = [*head, " > ".join(headings), chunk.lead, note.content[chunk.start : chunk.end].strip()]
        texts.append(EmbeddingText("\n".join(p for p in parts if p), chunk.start, chunk.end))
    return texts


def build_memory_texts(memory: Memory | Row) -> list[EmbeddingText]:
    """Memories are short and hold one fact, which would lose its context when cut."""
    tags_str = ", ".join(memory.tags or [])
    parts = [f"[{memory.tier}]"]
    if memory.summary:
        parts.append(memory.summary)
    parts.append(memory.content[:4000])
    if tags_str:
        parts.append(f"Tags: {tags_str}")
    return [EmbeddingText("\n".join(parts))]


def _provider_message(body: object) -> str:
    error = body.get("error") if isinstance(body, dict) else None
    message = error.get("message") if isinstance(error, dict) else error
    return str(message)[:200] if message else ""


def describe_provider_error(exc: Exception) -> str:
    """Say what to do about a failed call instead of showing the raw exception."""
    if isinstance(exc, PrivateAddressError):
        return "该地址指向服务器内网，仅超级管理员可以使用"
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        hint = {
            401: "API Key 无效或已停用，请检查后重新填写",
            402: "账户余额或该 Key 的额度不足",
            403: "该 API Key 没有权限使用此模型",
            404: "模型不存在、不是 Embedding 模型，或接口地址有误",
            429: "请求过于频繁或额度已用完，请稍后再试",
        }.get(code)
        if hint:
            return hint
        try:
            message = _provider_message(exc.response.json())
        except ValueError:
            message = ""
        detail = f"（{message}）" if message else ""
        if code == 400:
            return f"请求被拒绝，请检查模型与向量维度{detail}"
        return f"服务商返回错误 {code}{detail}"
    if isinstance(exc, httpx.TimeoutException):
        return "连接服务商超时，请检查服务器网络"
    if isinstance(exc, httpx.TransportError):
        return "服务器无法连接该接口，请检查地址、网络或代理"
    return str(exc)


async def fetch_embeddings(
    target: EmbeddingTarget, texts: list[str], timeout: float = 12.0
) -> list[list[float]]:
    url = f"{target.base_url}/embeddings"
    request: dict = {"headers": {}}
    if target.public_only:
        url, request = await pin_public_address(url)
    if target.api_key:
        request["headers"]["Authorization"] = f"Bearer {target.api_key}"
    payload: dict = {"model": target.model, "input": [text[:8000] for text in texts]}
    if target.dimensions is not None:
        payload["dimensions"] = target.dimensions

    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, json=payload, **request)
        resp.raise_for_status()
        data = resp.json()

    if not isinstance(data, dict):
        raise ValueError("服务商返回的格式无法识别")
    # OpenRouter can report an upstream failure inside a 200 response.
    if data.get("error"):
        raise ValueError(_provider_message(data) or "服务商返回错误")
    items = data.get("data")
    if not isinstance(items, list) or len(items) != len(texts):
        raise ValueError("服务商返回的向量数量不对")
    try:
        items = sorted(items, key=lambda item: item.get("index", 0))
        vectors = [[float(v) for v in item["embedding"]] for item in items]
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError("服务商返回的格式无法识别") from exc
    if not all(vectors):
        raise ValueError("服务商返回了空向量")
    return vectors


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


def _resolve_base_url(data: EmbeddingConnection) -> str:
    base_url = (data.base_url or "").strip().rstrip("/")
    if data.provider == "openrouter":
        return OPENROUTER_BASE_URL
    if data.provider == "bailian":
        if base_url and base_url not in BAILIAN_BASE_URLS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="百炼仅支持北京与新加坡的公共地址；其他地址请使用自定义服务商",
            )
        return base_url or BAILIAN_BASE_URLS[0]

    base_url = base_url.removesuffix("/embeddings")
    try:
        url = httpx.URL(base_url)
    except httpx.InvalidURL:
        url = httpx.URL("")
    if url.scheme not in ("http", "https") or not url.host or url.userinfo or url.query or url.fragment:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="请填写完整的接口地址，例如 https://example.com/v1",
        )
    return base_url


def _check_key(data: EmbeddingModelIn, api_key: str | None) -> None:
    if data.provider == "custom":
        return
    if not api_key:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请填写 API Key")
    if data.provider == "openrouter" and not api_key.startswith("sk-or-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OpenRouter 的 API Key 以 sk-or- 开头，请检查是否填错",
        )


def _resolve_key(data: EmbeddingModelIn, base_url: str, saved: EmbeddingModel | None) -> str | None:
    """The key to use. A stored key is only ever sent to the address it was entered for."""
    if data.api_key is not None:
        api_key = data.api_key.strip() or None
    elif saved is not None and saved.api_key_encrypted:
        if saved.base_url != base_url:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="更换服务商或接口地址时，请重新填写 API Key",
            )
        api_key = decrypt_secret(saved.api_key_encrypted)
    else:
        api_key = None
    _check_key(data, api_key)
    return api_key


async def _public_only(db: AsyncSession, tenant_id: str, provider: str) -> bool:
    if provider != "custom":
        return False
    return not await db.scalar(select(User.is_superadmin).where(User.id == tenant_id))


async def _get_model(db: AsyncSession, tenant_id: str, model_id: str) -> EmbeddingModel:
    record = await db.get(EmbeddingModel, model_id)
    if record is None or record.tenant_id != tenant_id or record.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Embedding 模型不存在")
    return record


async def _get_active_model(db: AsyncSession, tenant_id: str) -> EmbeddingModel | None:
    return await db.scalar(
        select(EmbeddingModel).where(
            EmbeddingModel.tenant_id == tenant_id,
            EmbeddingModel.is_active.is_(True),
            EmbeddingModel.deleted_at.is_(None),
        )
    )


def _to_out(record: EmbeddingModel) -> EmbeddingModelOut:
    api_key = decrypt_secret(record.api_key_encrypted) if record.api_key_encrypted else None
    return EmbeddingModelOut(
        id=record.id,
        provider=record.provider,  # type: ignore[arg-type]
        base_url=record.base_url,
        has_api_key=bool(api_key),
        api_key_masked=mask_api_key(api_key),
        model=record.model,
        dimensions=record.dimensions,
        is_active=record.is_active,
        last_indexed_at=record.last_indexed_at,
    )


async def get_embedding_overview(db: AsyncSession, tenant_id: str) -> EmbeddingOverviewOut:
    records = await db.scalars(
        select(EmbeddingModel)
        .where(EmbeddingModel.tenant_id == tenant_id, EmbeddingModel.deleted_at.is_(None))
        .order_by(desc(EmbeddingModel.is_active), EmbeddingModel.created_at, EmbeddingModel.id)
    )
    models = list(records)
    active = next((m for m in models if m.is_active), None)
    note_live = and_(Note.tenant_id == tenant_id, Note.deleted_at.is_(None))
    memory_live = and_(
        Memory.tenant_id == tenant_id, Memory.deleted_at.is_(None), Memory.status == "active"
    )
    embeddable_note_ids = {
        row.id
        for row in (
            await db.execute(select(Note.id, Note.title, Note.tags, Note.content).where(note_live))
        ).all()
        if note_is_embeddable(row)
    }
    notes = len(embeddable_note_ids)
    memories = await db.scalar(select(func.count()).select_from(Memory).where(memory_live))
    indexed = 0
    if active is not None:
        # Vectors of trashed notes and inactive memories are kept, but do not count as progress.
        # An empty source hash marks vectors that are out of date, see sync_item_embedding.
        indexed_rows = (
            await db.execute(
                select(EmbeddingChunk.target_type, EmbeddingChunk.target_id)
                .distinct()
                .select_from(EmbeddingChunk)
                .outerjoin(
                    Note,
                    and_(EmbeddingChunk.target_type == "note", Note.id == EmbeddingChunk.target_id),
                )
                .outerjoin(
                    Memory,
                    and_(EmbeddingChunk.target_type == "memory", Memory.id == EmbeddingChunk.target_id),
                )
                .where(
                    EmbeddingChunk.tenant_id == tenant_id,
                    EmbeddingChunk.model_signature
                    == build_model_signature(active.base_url, active.model, active.dimensions),
                    EmbeddingChunk.source_hash != "",
                    or_(note_live, memory_live),
                )
            )
        ).all()
        indexed = sum(
            1
            for target_type, target_id in indexed_rows
            if target_type != "note" or target_id in embeddable_note_ids
        )
    documents = await db.scalar(
        select(func.count()).select_from(KnowledgeDocument).join(KnowledgeBase).where(
            _indexable_documents(tenant_id)
        )
    )
    unfinished = documents
    if active is not None:
        signature = build_model_signature(active.base_url, active.model, active.dimensions)
        unfinished = await db.scalar(
            select(func.count()).select_from(KnowledgeDocument).join(KnowledgeBase).where(
                _indexable_documents(tenant_id), _missing_vectors(signature).exists()
            )
        )
    return EmbeddingOverviewOut(
        models=[_to_out(m) for m in models],
        indexed_count=(indexed or 0) + (documents or 0) - (unfinished or 0),
        indexable_count=(notes or 0) + (memories or 0) + (documents or 0),
    )


async def create_embedding_model(
    db: AsyncSession, actor: ActorContext, data: EmbeddingModelIn
) -> EmbeddingModelOut:
    count = await db.scalar(
        select(func.count())
        .select_from(EmbeddingModel)
        .where(EmbeddingModel.tenant_id == actor.tenant_id, EmbeddingModel.deleted_at.is_(None))
    )
    if (count or 0) >= MAX_MODELS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"最多添加 {MAX_MODELS} 个模型"
        )
    base_url = _resolve_base_url(data)
    api_key = _resolve_key(data, base_url, None)
    record = EmbeddingModel(
        tenant_id=actor.tenant_id,
        provider=data.provider,
        base_url=base_url,
        api_key_encrypted=encrypt_secret(api_key) if api_key else None,
        model=data.model.strip(),
        dimensions=data.dimensions,
        # The first model is what the user wants to use; later ones wait for a decision,
        # because switching means computing every vector again.
        is_active=await _get_active_model(db, actor.tenant_id) is None and not count,
    )
    db.add(record)
    await db.flush()
    await record_audit(
        db, actor, "create_embedding_model", "embedding_model", record.id,
        f"添加 Embedding 模型「{record.model}」",
    )
    await db.commit()
    return _to_out(record)


async def update_embedding_model(
    db: AsyncSession, actor: ActorContext, model_id: str, data: EmbeddingModelIn
) -> EmbeddingModelOut:
    record = await _get_model(db, actor.tenant_id, model_id)
    base_url = _resolve_base_url(data)
    api_key = _resolve_key(data, base_url, record)
    model = data.model.strip()
    if (record.base_url, record.model, record.dimensions) != (base_url, model, data.dimensions):
        record.last_indexed_at = None
    record.provider = data.provider
    record.base_url = base_url
    record.api_key_encrypted = encrypt_secret(api_key) if api_key else None
    record.model = model
    record.dimensions = data.dimensions
    await record_audit(
        db, actor, "update_embedding_model", "embedding_model", record.id,
        f"修改 Embedding 模型「{record.model}」",
    )
    await db.commit()
    return _to_out(record)


async def delete_embedding_model(db: AsyncSession, actor: ActorContext, model_id: str) -> None:
    """Move to the trash. Deleting the model in use turns semantic search off."""
    record = await _get_model(db, actor.tenant_id, model_id)
    record.is_active = False
    record.deleted_at = utcnow()
    await record_audit(
        db, actor, "delete_embedding_model", "embedding_model", record.id,
        f"将 Embedding 模型「{record.model}」移入回收站",
    )
    await db.commit()


async def use_embedding_model(db: AsyncSession, actor: ActorContext, model_id: str | None) -> None:
    record = await _get_model(db, actor.tenant_id, model_id) if model_id else None
    # A unique index allows one model in use, so the previous one has to be released first.
    await db.execute(
        update(EmbeddingModel)
        .where(EmbeddingModel.tenant_id == actor.tenant_id, EmbeddingModel.is_active.is_(True))
        .values(is_active=False)
        .execution_options(synchronize_session="fetch")
    )
    if record is not None:
        record.is_active = True
    await record_audit(
        db, actor, "use_embedding_model", "embedding_model", record.id if record else None,
        f"启用 Embedding 模型「{record.model}」" if record else "关闭语义检索",
    )
    await db.commit()


async def test_embedding_model(
    db: AsyncSession, tenant_id: str, data: EmbeddingModelTest
) -> EmbeddingTestResponse:
    saved = await _get_model(db, tenant_id, data.model_id) if data.model_id else None
    base_url = _resolve_base_url(data)
    target = EmbeddingTarget(
        base_url=base_url,
        api_key=_resolve_key(data, base_url, saved),
        model=data.model.strip(),
        dimensions=data.dimensions,
        public_only=await _public_only(db, tenant_id, data.provider),
    )
    start = time.monotonic()
    try:
        [vector] = await fetch_embeddings(
            target, ["Meow Memo embedding connectivity check."], timeout=15.0
        )
    except Exception as exc:
        return EmbeddingTestResponse(ok=False, message=f"连接失败：{describe_provider_error(exc)}")
    return EmbeddingTestResponse(
        ok=True,
        message=f"连接成功，返回 {len(vector)} 维向量",
        dimensions=len(vector),
        latency_ms=int((time.monotonic() - start) * 1000),
    )


# Lists of other providers do not tell which models compute vectors.
_EMBEDDING_MODEL_HINTS = ("embed", "bge-", "bge_", "gte-", "e5-", "minilm", "m3e", "voyage")


async def fetch_remote_embedding_models(
    db: AsyncSession, tenant_id: str, data: EmbeddingRemoteModelsRequest
) -> EmbeddingRemoteModelsResponse:
    base_url = _resolve_base_url(data)
    api_key = (data.api_key or "").strip() or None
    if api_key is None and data.model_id:
        saved = await _get_model(db, tenant_id, data.model_id)
        # A stored key is only ever sent to the address it was entered for.
        if saved.api_key_encrypted and saved.base_url == base_url:
            api_key = decrypt_secret(saved.api_key_encrypted)
    # The one of OpenRouter has nothing but embedding models, and needs no key.
    path = "/embeddings/models" if data.provider == "openrouter" else "/models"
    try:
        entries = await fetch_catalog(
            base_url + path,
            {"Authorization": f"Bearer {api_key}"} if api_key else {},
            public_only=await _public_only(db, tenant_id, data.provider),
        )
    except CatalogError as exc:
        return EmbeddingRemoteModelsResponse(ok=False, error=str(exc))
    if data.provider != "openrouter":
        fitting = [
            entry
            for entry in entries
            if any(hint in entry.id.lower() for hint in _EMBEDDING_MODEL_HINTS)
            and "rerank" not in entry.id.lower()
        ]
        # The names on a server of one's own may say nothing.
        entries = fitting if fitting or data.provider != "custom" else entries
    return EmbeddingRemoteModelsResponse(
        ok=True,
        models=[
            EmbeddingRemoteModel(
                id=entry.id, name=entry.name, context_length=entry.context_length
            )
            for entry in entries[:MAX_ENTRIES]
        ],
    )


async def get_active_target(db: AsyncSession, tenant_id: str) -> EmbeddingTarget | None:
    record = await _get_active_model(db, tenant_id)
    if record is None:
        return None
    api_key = decrypt_secret(record.api_key_encrypted) if record.api_key_encrypted else None
    if not api_key and record.provider != "custom":
        return None
    return EmbeddingTarget(
        base_url=record.base_url,
        api_key=api_key,
        model=record.model,
        dimensions=record.dimensions,
        public_only=await _public_only(db, tenant_id, record.provider),
    )


# ---------------------------------------------------------------------------
# Vectors
# ---------------------------------------------------------------------------


@dataclass
class _Item:
    """A note or memory with its stored chunks."""

    kind: str
    id: str
    texts: list[EmbeddingText]
    stored: list[EmbeddingChunk]

    def __post_init__(self) -> None:
        self.hashes = [compute_content_hash(t.text) for t in self.texts]
        # A single text keeps its own hash, as before notes were cut into chunks.
        self.source_hash = (
            ""
            if not self.hashes
            else (
                self.hashes[0]
                if len(self.hashes) == 1
                else compute_content_hash("".join(self.hashes))
            )
        )

    def is_current(self, signature: str) -> bool:
        return bool(self.stored) and all(
            row.model_signature == signature and row.source_hash == self.source_hash
            for row in self.stored
        )

    def known_vectors(self, signature: str) -> dict[str, bytes]:
        """Vectors of unchanged chunks by hash, wherever they are in the text now."""
        return {
            row.content_hash: row.vector_bytes
            for row in self.stored
            if row.model_signature == signature
        }


async def _load_stored(
    db: AsyncSession, tenant_id: str, keys: list[tuple[str, str]]
) -> dict[tuple[str, str], list[EmbeddingChunk]]:
    rows = await db.scalars(
        select(EmbeddingChunk)
        .where(
            EmbeddingChunk.tenant_id == tenant_id,
            EmbeddingChunk.target_id.in_([item_id for _, item_id in keys]),
        )
        .order_by(EmbeddingChunk.chunk_index)
    )
    stored: dict[tuple[str, str], list[EmbeddingChunk]] = {key: [] for key in keys}
    for row in rows:
        if (key := (row.target_type, row.target_id)) in stored:
            stored[key].append(row)
    return stored


async def _is_latest(db: AsyncSession, tenant_id: str, item: _Item) -> bool:
    """Whether the text was not edited while its vectors were computed."""
    if item.kind == "note":
        row = (
            await db.execute(
                select(Note.title, Note.tags, Note.content).where(
                    Note.id == item.id, Note.tenant_id == tenant_id
                )
            )
        ).first()
        texts = build_note_texts(row) if row else None
    else:
        row = (
            await db.execute(
                select(Memory.tier, Memory.summary, Memory.content, Memory.tags).where(
                    Memory.id == item.id, Memory.tenant_id == tenant_id
                )
            )
        ).first()
        texts = build_memory_texts(row) if row else None
    return texts == item.texts


async def _store_item(
    db: AsyncSession, tenant_id: str, item: _Item, signature: str, vectors: dict[str, bytes]
) -> None:
    """Replace all chunks of an item, so they always belong to the same version of its text.

    Saves of the same note may overlap. A newer text is left to the save that wrote it.
    """
    if not await _is_latest(db, tenant_id, item):
        return
    try:
        async with db.begin_nested():
            await delete_item_embedding(db, tenant_id, item.kind, item.id)
            db.add_all(
                EmbeddingChunk(
                    tenant_id=tenant_id,
                    target_type=item.kind,
                    target_id=item.id,
                    chunk_index=index,
                    start_offset=text.start,
                    end_offset=text.end,
                    model_signature=signature,
                    content_hash=content_hash,
                    source_hash=item.source_hash,
                    dimensions=len(vectors[content_hash]) // 4,
                    vector_bytes=vectors[content_hash],
                )
                for index, (text, content_hash) in enumerate(zip(item.texts, item.hashes))
            )
    except IntegrityError:
        # Another request stored the same text at the same moment.
        logger.info("Vectors of %s:%s were stored concurrently.", item.kind, item.id)


async def is_auto_embedding_enabled(db: AsyncSession, tenant_id: str) -> bool:
    """Off until the user turns it on, also with a model in use."""
    return bool(
        await db.scalar(
            select(WikiConfig.auto_embedding).where(WikiConfig.tenant_id == tenant_id)
        )
    )


async def _mark_outdated(db: AsyncSession, item: _Item) -> None:
    """The old vectors still help finding the item, but the next index run must replace them."""
    outdated = [row for row in item.stored if row.source_hash not in ("", item.source_hash)]
    for row in outdated:
        row.source_hash = ""
    if outdated:
        await db.commit()


async def prepare_item_embedding(
    db: AsyncSession,
    tenant_id: str,
    target_type: str,
    target_id: str,
    texts: list[EmbeddingText],
) -> bool:
    """The part of `sync_item_embedding` without requests. Returns whether vectors are missing."""
    if not texts:
        return await sync_item_embedding(db, tenant_id, target_type, target_id, texts)
    key = (target_type, target_id)
    item = _Item(*key, texts, (await _load_stored(db, tenant_id, [key]))[key])
    await _mark_outdated(db, item)
    if not await is_auto_embedding_enabled(db, tenant_id):
        return False
    target = await get_active_target(db, tenant_id)
    return target is not None and not item.is_current(target.signature)


async def sync_item_embedding(
    db: AsyncSession,
    tenant_id: str,
    target_type: str,
    target_id: str,
    texts: list[EmbeddingText],
) -> bool:
    key = (target_type, target_id)
    stored = (await _load_stored(db, tenant_id, [key]))[key]
    if not texts:
        if stored:
            await delete_item_embedding(db, tenant_id, target_type, target_id)
            await db.commit()
        return False
    item = _Item(*key, texts, stored)
    auto_enabled = await is_auto_embedding_enabled(db, tenant_id)
    target = (await get_active_target(db, tenant_id)) if auto_enabled else None
    if target is not None:
        if item.is_current(target.signature):
            return True
        # Do not keep a transaction open while the provider works.
        await db.commit()
        try:
            vectors, refusal = await _embed_items(target, [item])
            if refusal is None:
                await _store_item(db, tenant_id, item, target.signature, vectors)
                await db.commit()
                return True
        except Exception as exc:
            refusal = exc
        logger.warning(
            "Embedding sync failed for %s:%s (%s), skipping.",
            target_type,
            target_id,
            describe_provider_error(refusal),
        )
    await _mark_outdated(db, item)
    return False


async def delete_item_embedding(
    db: AsyncSession, tenant_id: str, target_type: str, target_id: str
) -> None:
    await db.execute(
        delete(EmbeddingChunk).where(
            EmbeddingChunk.tenant_id == tenant_id,
            EmbeddingChunk.target_type == target_type,
            EmbeddingChunk.target_id == target_id,
        )
    )


async def get_vectorized_target_ids(
    db: AsyncSession,
    tenant_id: str,
    target_type: Literal["note", "memory"],
    target_ids: list[str],
) -> tuple[bool, set[str]]:
    """Return `(semantic_enabled, vectorized_ids)` for the currently active embedding model."""
    target = await get_active_target(db, tenant_id)
    if target is None:
        return False, set()
    if not target_ids:
        return True, set()
    if target_type == "note":
        note_rows = (
            await db.execute(
                select(EmbeddingChunk.target_id, Note.content)
                .distinct()
                .join(Note, Note.id == EmbeddingChunk.target_id)
                .where(
                    EmbeddingChunk.tenant_id == tenant_id,
                    EmbeddingChunk.target_type == "note",
                    EmbeddingChunk.target_id.in_(target_ids),
                    EmbeddingChunk.model_signature == target.signature,
                    EmbeddingChunk.source_hash != "",
                )
            )
        ).all()
        return True, {
            target_id for target_id, content in note_rows if note_has_embeddable_content(content)
        }
    rows = await db.scalars(
        select(func.distinct(EmbeddingChunk.target_id)).where(
            EmbeddingChunk.tenant_id == tenant_id,
            EmbeddingChunk.target_type == target_type,
            EmbeddingChunk.target_id.in_(target_ids),
            EmbeddingChunk.model_signature == target.signature,
            EmbeddingChunk.source_hash != "",
        )
    )
    return True, set(rows.all())


async def _next_items(
    db: AsyncSession, tenant_id: str, cursor: str | None, limit: int
) -> list[tuple[str, str, list[EmbeddingText]]]:
    """The next (type, id, texts) after `cursor`: notes first, then active memories, by id."""
    kind, _, last_id = (cursor or "note:").partition(":")
    items: list[tuple[str, str, list[EmbeddingText]]] = []
    if kind == "note":
        notes = await db.scalars(
            select(Note)
            .where(Note.tenant_id == tenant_id, Note.deleted_at.is_(None), Note.id > last_id)
            .order_by(Note.id)
            .limit(limit)
        )
        items = [("note", note.id, build_note_texts(note)) for note in notes]
        last_id = ""
    if len(items) < limit:
        memories = await db.scalars(
            select(Memory)
            .where(
                Memory.tenant_id == tenant_id,
                Memory.deleted_at.is_(None),
                Memory.status == "active",
                Memory.id > last_id,
            )
            .order_by(Memory.id)
            .limit(limit - len(items))
        )
        items += [("memory", memory.id, build_memory_texts(memory)) for memory in memories]
    return items


async def _embed_batch(
    target: EmbeddingTarget, texts: list[str]
) -> tuple[list[list[float] | None], Exception | None]:
    """Vectors for `texts`, None where the provider refused a text, plus the last refusal.

    Raises when the provider cannot be used at all, so the caller stops instead of repeating
    the same failure for every item.
    """

    def refused(exc: Exception) -> bool:
        if isinstance(exc, PrivateAddressError):
            return False
        if isinstance(exc, httpx.HTTPStatusError):
            return exc.response.status_code in (400, 413, 422)
        return isinstance(exc, ValueError)

    try:
        return list(await fetch_embeddings(target, texts, timeout=30.0)), None
    except Exception as exc:
        if not refused(exc):
            raise
        if len(texts) == 1:
            return [None], exc
    # One text may be too long, or the provider takes a single text per request.
    vectors: list[list[float] | None] = []
    last_error: Exception | None = None
    for text in texts:
        try:
            vectors += await fetch_embeddings(target, [text], timeout=30.0)
        except Exception as exc:
            if not refused(exc):
                raise
            vectors.append(None)
            last_error = exc
    if last_error is not None and not any(vectors):
        raise last_error
    return vectors, last_error


async def _embed_items(
    target: EmbeddingTarget, items: list[_Item]
) -> tuple[dict[str, bytes], Exception | None]:
    """Vectors of all texts of `items` by hash, without those the provider refused.

    Unchanged chunks keep their vectors, so editing a long note costs only the edited part.
    """
    vectors: dict[str, bytes] = {}
    missing: dict[str, str] = {}
    for item in items:
        known = item.known_vectors(target.signature)
        for text, content_hash in zip(item.texts, item.hashes):
            if content_hash in known:
                vectors[content_hash] = known[content_hash]
            else:
                missing[content_hash] = text.text
    computed, refusal = await _embed_texts(
        target, {h: text for h, text in missing.items() if h not in vectors}
    )
    return vectors | computed, refusal


async def _embed_texts(
    target: EmbeddingTarget, texts: dict[str, str]
) -> tuple[dict[str, bytes], Exception | None]:
    """Vectors of `texts` by key, without those the provider refused."""
    vectors: dict[str, bytes] = {}
    keys = list(texts)
    batches = [keys[i : i + BATCH_SIZE] for i in range(0, len(keys), BATCH_SIZE)]
    slots = asyncio.Semaphore(CONCURRENCY)

    async def embed(batch: list[str]) -> Exception | None:
        async with slots:
            results, refusal = await _embed_batch(target, [texts[key] for key in batch])
        for key, vector in zip(batch, results):
            if vector is not None:
                vectors[key] = pack_vector(vector)
        return refusal

    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(embed(batch)) for batch in batches]
    except ExceptionGroup as errors:
        raise errors.exceptions[0]
    return vectors, next((e for t in tasks if (e := t.result())), None)


# ---------------------------------------------------------------------------
# Knowledge documents
# ---------------------------------------------------------------------------


def _indexable_documents(tenant_id: str):
    """Needs a join with the base. Documents that are still processed get their vectors then."""
    return and_(
        KnowledgeDocument.tenant_id == tenant_id,
        KnowledgeDocument.deleted_at.is_(None),
        KnowledgeDocument.status == "ready",
        KnowledgeBase.deleted_at.is_(None),
    )


def _missing_vectors(signature: str):
    """Passages of the document in the outer query without a result of this model."""
    return select(KnowledgeChunk.id).where(
        KnowledgeChunk.document_id == KnowledgeDocument.id,
        KnowledgeChunk.model_signature.is_distinct_from(signature),
    )


async def count_missing_vectors(db: AsyncSession, document_id: str, signature: str) -> int:
    return (
        await db.scalar(
            select(func.count()).where(
                KnowledgeChunk.document_id == document_id,
                KnowledgeChunk.model_signature.is_distinct_from(signature),
            )
        )
        or 0
    )


@dataclass
class PassageStep:
    computed: int
    refused: int
    error: Exception | None


async def embed_document_passages(
    db: AsyncSession, target: EmbeddingTarget, document_id: str
) -> PassageStep:
    """Compute the next GROUP_TEXTS missing vectors of a document and save them.

    A passage the provider refuses is marked as done without a vector, so that it does not
    keep the others from being computed. It is still found by keywords.
    """
    title = await db.scalar(select(KnowledgeDocument.title).where(KnowledgeDocument.id == document_id))
    rows = (
        await db.execute(
            select(KnowledgeChunk.id, KnowledgeChunk.headings, KnowledgeChunk.lead, KnowledgeChunk.text)
            .where(
                KnowledgeChunk.document_id == document_id,
                KnowledgeChunk.model_signature.is_distinct_from(target.signature),
            )
            .order_by(KnowledgeChunk.chunk_index)
            .limit(GROUP_TEXTS)
        )
    ).all()
    # Do not keep a transaction open while the provider works.
    await db.commit()
    texts = {
        row.id: "\n".join(part for part in (title, row.headings, row.lead, row.text.strip()) if part)
        for row in rows
    }
    vectors, error = await _embed_texts(target, texts)
    for chunk_id in texts:
        blob = vectors.get(chunk_id)
        await db.execute(
            update(KnowledgeChunk)
            .where(KnowledgeChunk.id == chunk_id)
            .values(
                model_signature=target.signature,
                dimensions=len(blob) // 4 if blob else None,
                vector_bytes=blob,
            )
        )
    await db.commit()
    return PassageStep(computed=len(texts), refused=len(texts) - len(vectors), error=error)


async def embed_query(
    db: AsyncSession, tenant_id: str, query: str
) -> tuple[list[float] | None, str | None, str | None]:
    """(vector, model signature, None), or (None, None, reason) for a search by keywords."""
    target = await get_active_target(db, tenant_id)
    if target is None:
        return None, None, "embedding_not_configured"
    try:
        [vector] = await fetch_embeddings(target, [query], timeout=10.0)
        return vector, target.signature, None
    except Exception as exc:
        problem = describe_provider_error(exc)
        logger.warning(
            "Semantic search failed for tenant %s, falling back to keyword: %s", tenant_id, problem
        )
        return None, None, f"embedding_error: {problem}"


async def score_notes_by_sources(
    db: AsyncSession,
    tenant_id: str,
    note_ids: list[str],
    *,
    documents: dict[str, tuple[int, int]],
    source_notes: dict[str, tuple[int, int]],
) -> dict[str, float]:
    """How close each note is to the given parts of the sources, by its best pair of chunks.

    Only compares stored vectors, so it costs no request. Notes without vectors are left out, and
    nothing is returned without a model or when no source has been indexed.
    """
    target = await get_active_target(db, tenant_id)
    if target is None or not note_ids:
        return {}
    passages = await db.execute(
        select(KnowledgeChunk.vector_bytes, KnowledgeChunk.dimensions).where(
            KnowledgeChunk.tenant_id == tenant_id,
            or_(
                *(
                    (KnowledgeChunk.document_id == document_id)
                    & (KnowledgeChunk.start_offset < end)
                    & (KnowledgeChunk.end_offset > start)
                    for document_id, (start, end) in documents.items()
                ),
                false(),
            ),
            KnowledgeChunk.model_signature == target.signature,
            KnowledgeChunk.vector_bytes.is_not(None),
        )
    )
    source_blobs = [tuple(row) for row in passages]
    wanted = set(note_ids)
    note_blobs: list[tuple[str, bytes, int]] = []
    chunks = await db.execute(
        select(
            EmbeddingChunk.target_id,
            EmbeddingChunk.vector_bytes,
            EmbeddingChunk.dimensions,
            EmbeddingChunk.start_offset,
            EmbeddingChunk.end_offset,
        ).where(
            EmbeddingChunk.tenant_id == tenant_id,
            EmbeddingChunk.target_type == "note",
            EmbeddingChunk.model_signature == target.signature,
        )
    )
    for target_id, blob, dimensions, start, end in chunks:
        if target_id in wanted:
            note_blobs.append((target_id, blob, dimensions))
        first, last = source_notes.get(target_id, (0, 0))
        if start < last and end > first:
            source_blobs.append((blob, dimensions))

    def unit(blob: bytes, dimensions: int) -> tuple[float, ...]:
        vector = unpack_vector(blob, dimensions)
        norm = math.sqrt(math.sumprod(vector, vector))
        return tuple(v / norm for v in vector) if norm else vector

    def score() -> dict[str, float]:
        source_vectors = [unit(*blob) for blob in source_blobs]
        best: dict[str, float] = {}
        for note_id, blob, dimensions in note_blobs:
            vector = unit(blob, dimensions)
            for source in source_vectors:
                if len(source) == dimensions:
                    best[note_id] = max(best.get(note_id, 0.0), math.sumprod(source, vector))
        return best

    # A large Wiki takes a noticeable time, which must not hold up other requests.
    return await asyncio.to_thread(score) if source_blobs else {}


async def reindex_tenant_embeddings(
    db: AsyncSession, tenant_id: str, cursor: str | None = None, limit: int | None = None
) -> ReindexResponse:
    """Compute missing and outdated vectors, for all items or a step of at most `limit`.

    Progress is saved after every group of items, so an interrupted run continues where it
    stopped. A step also ends once it has computed GROUP_TEXTS vectors, however few items that were.
    """
    target = await get_active_target(db, tenant_id)
    if target is None:
        return ReindexResponse(ok=False, message="还没有启用 Embedding 模型，当前使用关键词检索")
    signature = target.signature

    counts = {"note": 0, "memory": 0, "knowledge": 0}
    skipped = errors = seen = computed = 0
    error: Exception | None = None
    stopped = False
    while (limit is None or seen < limit) and not (cursor or "").startswith("knowledge:"):
        size = BATCH_SIZE if limit is None else min(BATCH_SIZE, limit - seen)
        upcoming = await _next_items(db, tenant_id, cursor, size)
        if not upcoming:
            cursor = "knowledge:"
            skipped += await db.scalar(
                select(func.count()).select_from(KnowledgeDocument).join(KnowledgeBase).where(
                    _indexable_documents(tenant_id), ~_missing_vectors(signature).exists()
                )
            ) or 0
            break
        stored = await _load_stored(db, tenant_id, [(kind, item_id) for kind, item_id, _ in upcoming])
        pending: list[_Item] = []
        text_count = 0
        cleaned_empty = False
        for kind, item_id, texts in upcoming:
            if not texts:
                seen += 1
                cursor = f"{kind}:{item_id}"
                if stored[(kind, item_id)]:
                    await delete_item_embedding(db, tenant_id, kind, item_id)
                    cleaned_empty = True
                continue
            item = _Item(kind, item_id, texts, stored[(kind, item_id)])
            current = item.is_current(signature)
            if pending and not current and text_count + len(texts) > GROUP_TEXTS:
                break
            seen += 1
            cursor = f"{kind}:{item_id}"
            if current:
                skipped += 1
            else:
                pending.append(item)
                text_count += len(texts)
        if not pending:
            if cleaned_empty:
                await db.commit()
            continue
        try:
            vectors, refusal = await _embed_items(target, pending)
        except Exception as exc:
            logger.warning("Reindex stopped for tenant %s: %s", tenant_id, describe_provider_error(exc))
            error, stopped, cursor = exc, True, None
            break
        error = refusal or error
        for item in pending:
            if all(content_hash in vectors for content_hash in item.hashes):
                await _store_item(db, tenant_id, item, signature, vectors)
                counts[item.kind] += 1
            else:
                errors += 1
        await db.commit()
        computed += text_count
        if limit is not None and computed >= GROUP_TEXTS:
            break

    # Knowledge documents come last. The cursor stays before a long one until it is complete.
    while (cursor or "").startswith("knowledge:"):
        document_id = await db.scalar(
            select(KnowledgeDocument.id)
            .join(KnowledgeBase)
            .where(
                _indexable_documents(tenant_id),
                KnowledgeDocument.id > cursor.partition(":")[2],
                _missing_vectors(signature).exists(),
            )
            .order_by(KnowledgeDocument.id)
            .limit(1)
        )
        if document_id is None:
            cursor = None
            break
        if limit is not None and (seen >= limit or computed >= GROUP_TEXTS):
            break
        try:
            step = await embed_document_passages(db, target, document_id)
        except Exception as exc:
            logger.warning("Reindex stopped for tenant %s: %s", tenant_id, describe_provider_error(exc))
            error, stopped, cursor = exc, True, None
            break
        computed += step.computed
        error = step.error or error
        if await count_missing_vectors(db, document_id, signature):
            continue
        refused = await db.scalar(
            select(func.count()).where(
                KnowledgeChunk.document_id == document_id, KnowledgeChunk.vector_bytes.is_(None)
            )
        )
        if refused:
            errors += 1
        else:
            counts["knowledge"] += 1
        await db.execute(
            update(KnowledgeDocument)
            .where(KnowledgeDocument.id == document_id)
            .values(
                index_error=f"{refused} 个片段没有向量，被服务商拒绝" if refused else None,
                updated_at=KnowledgeDocument.updated_at,
            )
        )
        await db.commit()
        seen += 1
        cursor = f"knowledge:{document_id}"

    if cursor is None and not stopped:
        await db.execute(
            update(EmbeddingModel)
            .where(EmbeddingModel.tenant_id == tenant_id, EmbeddingModel.is_active.is_(True))
            .values(last_indexed_at=utcnow())
        )
        await db.commit()

    problem = describe_provider_error(error) if error else None
    reason = f"：{problem}" if problem else ""
    summary = f"新增或更新 {counts['note']} 篇笔记、{counts['memory']} 条记忆、{counts['knowledge']} 篇知识库文档，{skipped} 条无需更新"
    if stopped:
        message = f"索引中断{reason}。已完成的部分会保留（{summary}）"
    elif errors:
        message = f"索引完成，{errors} 条失败{reason}（{summary}）"
    else:
        message = f"索引完成：{summary}"
    return ReindexResponse(
        ok=error is None,
        indexed_notes=counts["note"],
        indexed_memories=counts["memory"],
        indexed_documents=counts["knowledge"],
        skipped=skipped,
        errors=errors,
        stopped=stopped,
        message=message,
        error=problem,
        next_cursor=cursor,
    )
