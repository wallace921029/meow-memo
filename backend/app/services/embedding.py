from __future__ import annotations

import hashlib
import logging
import math
import struct
import time

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.core.security import decrypt_secret, encrypt_secret
from app.models.models import EmbeddingRecord, Memory, Note, TenantEmbeddingConfig
from app.schemas.settings import (
    EmbeddingConfigOut,
    EmbeddingConfigUpdate,
    EmbeddingTestResponse,
    ReindexResponse,
)
from app.services.audit import ActorContext, record_audit

logger = logging.getLogger(__name__)

DEFAULT_EMBEDDING_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_EMBEDDING_MODEL = "openai/text-embedding-3-small"


def pack_vector(vec: list[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def unpack_vector(blob: bytes, dimensions: int) -> list[float]:
    return list(struct.unpack(f"<{dimensions}f", blob))


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for x, y in zip(a, b):
        dot += x * y
        norm_a += x * x
        norm_b += y * y
    denom = math.sqrt(norm_a) * math.sqrt(norm_b)
    if denom == 0.0:
        return 0.0
    return dot / denom


def compute_content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_model_signature(config: TenantEmbeddingConfig) -> str:
    dim = config.dimensions or "auto"
    return f"{config.base_url.rstrip('/')}|{config.model}|{dim}"


def mask_api_key(raw_key: str | None) -> str | None:
    if not raw_key:
        return None
    if len(raw_key) <= 8:
        return "****"
    return f"{raw_key[:4]}...{raw_key[-4:]}"


def build_note_embed_text(note: Note) -> str:
    tags_str = ", ".join(note.tags or [])
    parts = [note.title]
    if tags_str:
        parts.append(f"Tags: {tags_str}")
    if note.content:
        parts.append(note.content[:6000])
    return "\n".join(parts)


def build_memory_embed_text(memory: Memory) -> str:
    tags_str = ", ".join(memory.tags or [])
    parts = [f"[{memory.tier}]"]
    if memory.summary:
        parts.append(memory.summary)
    parts.append(memory.content[:4000])
    if tags_str:
        parts.append(f"Tags: {tags_str}")
    return "\n".join(parts)


async def fetch_embedding(
    base_url: str,
    api_key: str,
    model: str,
    text: str,
    dimensions: int | None = None,
    timeout: float = 12.0,
) -> list[float]:
    endpoint = f"{base_url.rstrip('/')}/embeddings"
    payload: dict = {
        "model": model,
        "input": text[:8000],
    }
    if dimensions is not None:
        payload["dimensions"] = dimensions

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(endpoint, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    items = data.get("data")
    if not items or not isinstance(items, list) or "embedding" not in items[0]:
        raise ValueError("Invalid embedding response format from provider")
    vec = items[0]["embedding"]
    if not isinstance(vec, list) or not vec:
        raise ValueError("Empty embedding vector returned")
    return [float(v) for v in vec]


async def get_embedding_config_record(
    db: AsyncSession, tenant_id: str
) -> TenantEmbeddingConfig | None:
    result = await db.execute(
        select(TenantEmbeddingConfig).where(TenantEmbeddingConfig.tenant_id == tenant_id)
    )
    return result.scalar_one_or_none()


async def get_embedding_config_out(db: AsyncSession, tenant_id: str) -> EmbeddingConfigOut:
    cfg = await get_embedding_config_record(db, tenant_id)
    count_res = await db.execute(
        select(func.count()).select_from(EmbeddingRecord).where(EmbeddingRecord.tenant_id == tenant_id)
    )
    indexed_count = int(count_res.scalar_one() or 0)

    if cfg is None:
        return EmbeddingConfigOut(
            base_url=DEFAULT_EMBEDDING_BASE_URL,
            has_api_key=False,
            api_key_masked=None,
            model=DEFAULT_EMBEDDING_MODEL,
            dimensions=None,
            is_enabled=False,
            last_indexed_at=None,
            indexed_count=indexed_count,
        )

    decrypted = decrypt_secret(cfg.api_key_encrypted) if cfg.api_key_encrypted else None
    return EmbeddingConfigOut(
        base_url=cfg.base_url,
        has_api_key=bool(decrypted),
        api_key_masked=mask_api_key(decrypted),
        model=cfg.model,
        dimensions=cfg.dimensions,
        is_enabled=cfg.is_enabled,
        last_indexed_at=cfg.last_indexed_at,
        indexed_count=indexed_count,
    )


async def upsert_embedding_config(
    db: AsyncSession, tenant_id: str, data: EmbeddingConfigUpdate
) -> EmbeddingConfigOut:
    cfg = await get_embedding_config_record(db, tenant_id)
    if cfg is None:
        cfg = TenantEmbeddingConfig(
            tenant_id=tenant_id,
            base_url=data.base_url.strip(),
            model=data.model.strip(),
            dimensions=data.dimensions,
            is_enabled=data.is_enabled,
        )
        if data.api_key:
            cfg.api_key_encrypted = encrypt_secret(data.api_key.strip())
        db.add(cfg)
    else:
        cfg.base_url = data.base_url.strip()
        cfg.model = data.model.strip()
        cfg.dimensions = data.dimensions
        cfg.is_enabled = data.is_enabled
        if data.api_key is not None:
            cleaned = data.api_key.strip()
            cfg.api_key_encrypted = encrypt_secret(cleaned) if cleaned else None

    await db.commit()
    return await get_embedding_config_out(db, tenant_id)


async def save_embedding_config(
    db: AsyncSession, actor: ActorContext, data: EmbeddingConfigUpdate
) -> EmbeddingConfigOut:
    result = await upsert_embedding_config(db, actor.tenant_id, data)
    await record_audit(
        db,
        actor,
        "update_embedding_config",
        "embedding_config",
        actor.tenant_id,
        f"更新 Embedding 配置 ({data.model}, enabled={data.is_enabled})",
    )
    await db.commit()
    return result


async def get_active_embedding_credentials(
    db: AsyncSession, tenant_id: str
) -> tuple[TenantEmbeddingConfig, str] | None:
    cfg = await get_embedding_config_record(db, tenant_id)
    if cfg is None or not cfg.is_enabled or not cfg.api_key_encrypted:
        return None
    raw_key = decrypt_secret(cfg.api_key_encrypted)
    if not raw_key:
        return None
    return cfg, raw_key


async def test_embedding_config(
    db: AsyncSession, tenant_id: str, override: EmbeddingConfigUpdate | None = None
) -> EmbeddingTestResponse:
    if override is not None:
        base_url = override.base_url.strip()
        model = override.model.strip()
        dimensions = override.dimensions
        api_key = override.api_key.strip() if override.api_key else None
        if not api_key:
            existing = await get_embedding_config_record(db, tenant_id)
            if existing and existing.api_key_encrypted:
                api_key = decrypt_secret(existing.api_key_encrypted)
    else:
        cfg = await get_embedding_config_record(db, tenant_id)
        if not cfg:
            return EmbeddingTestResponse(ok=False, message="未找到 Embedding 配置")
        base_url = cfg.base_url
        model = cfg.model
        dimensions = cfg.dimensions
        api_key = decrypt_secret(cfg.api_key_encrypted) if cfg.api_key_encrypted else None

    if not api_key:
        return EmbeddingTestResponse(ok=False, message="未配置 API Key，将自动降级为纯文本检索")

    start = time.monotonic()
    try:
        vec = await fetch_embedding(
            base_url=base_url,
            api_key=api_key,
            model=model,
            text="Meow Memo embedding connectivity check.",
            dimensions=dimensions,
            timeout=15.0,
        )
        elapsed_ms = int((time.monotonic() - start) * 1000)
        return EmbeddingTestResponse(
            ok=True,
            message=f"连接成功，返回 {len(vec)} 维向量",
            dimensions=len(vec),
            latency_ms=elapsed_ms,
        )
    except Exception as exc:
        return EmbeddingTestResponse(ok=False, message=f"连接失败: {exc}")


async def sync_item_embedding(
    db: AsyncSession,
    tenant_id: str,
    target_type: str,
    target_id: str,
    text: str,
) -> bool:
    creds = await get_active_embedding_credentials(db, tenant_id)
    if creds is None:
        return False
    cfg, api_key = creds
    model_sig = build_model_signature(cfg)
    content_hash = compute_content_hash(text)

    existing_res = await db.execute(
        select(EmbeddingRecord).where(
            EmbeddingRecord.tenant_id == tenant_id,
            EmbeddingRecord.target_type == target_type,
            EmbeddingRecord.target_id == target_id,
        )
    )
    existing = existing_res.scalar_one_or_none()
    if existing and existing.model_signature == model_sig and existing.content_hash == content_hash:
        return True

    try:
        vec = await fetch_embedding(
            base_url=cfg.base_url,
            api_key=api_key,
            model=cfg.model,
            text=text,
            dimensions=cfg.dimensions,
        )
    except Exception as exc:
        logger.warning("Embedding sync failed for %s:%s (%s), skipping.", target_type, target_id, exc)
        return False

    blob = pack_vector(vec)
    if existing:
        existing.model_signature = model_sig
        existing.content_hash = content_hash
        existing.dimensions = len(vec)
        existing.vector_bytes = blob
        existing.updated_at = utcnow()
    else:
        db.add(
            EmbeddingRecord(
                tenant_id=tenant_id,
                target_type=target_type,
                target_id=target_id,
                model_signature=model_sig,
                content_hash=content_hash,
                dimensions=len(vec),
                vector_bytes=blob,
            )
        )
    await db.commit()
    return True


async def delete_item_embedding(
    db: AsyncSession, tenant_id: str, target_type: str, target_id: str
) -> None:
    await db.execute(
        delete(EmbeddingRecord).where(
            EmbeddingRecord.tenant_id == tenant_id,
            EmbeddingRecord.target_type == target_type,
            EmbeddingRecord.target_id == target_id,
        )
    )


async def reindex_tenant_embeddings(db: AsyncSession, tenant_id: str) -> ReindexResponse:
    creds = await get_active_embedding_credentials(db, tenant_id)
    if creds is None:
        return ReindexResponse(
            ok=False,
            indexed_notes=0,
            indexed_memories=0,
            skipped=0,
            errors=0,
            message="Embedding 未启用或未配置 API Key，当前使用纯文本检索",
        )
    cfg, api_key = creds
    model_sig = build_model_signature(cfg)

    notes_res = await db.execute(
        select(Note).where(Note.tenant_id == tenant_id, Note.deleted_at.is_(None))
    )
    notes = list(notes_res.scalars().all())

    mems_res = await db.execute(
        select(Memory).where(
            Memory.tenant_id == tenant_id,
            Memory.deleted_at.is_(None),
            Memory.status == "active",
        )
    )
    memories = list(mems_res.scalars().all())

    existing_res = await db.execute(
        select(EmbeddingRecord).where(EmbeddingRecord.tenant_id == tenant_id)
    )
    existing_map = {
        (rec.target_type, rec.target_id): rec for rec in existing_res.scalars().all()
    }

    indexed_notes = 0
    indexed_memories = 0
    skipped = 0
    errors = 0

    for note in notes:
        text = build_note_embed_text(note)
        content_hash = compute_content_hash(text)
        rec = existing_map.get(("note", note.id))
        if rec and rec.model_signature == model_sig and rec.content_hash == content_hash:
            skipped += 1
            continue
        try:
            vec = await fetch_embedding(
                base_url=cfg.base_url,
                api_key=api_key,
                model=cfg.model,
                text=text,
                dimensions=cfg.dimensions,
            )
            blob = pack_vector(vec)
            if rec:
                rec.model_signature = model_sig
                rec.content_hash = content_hash
                rec.dimensions = len(vec)
                rec.vector_bytes = blob
                rec.updated_at = utcnow()
            else:
                db.add(
                    EmbeddingRecord(
                        tenant_id=tenant_id,
                        target_type="note",
                        target_id=note.id,
                        model_signature=model_sig,
                        content_hash=content_hash,
                        dimensions=len(vec),
                        vector_bytes=blob,
                    )
                )
            indexed_notes += 1
        except Exception as exc:
            logger.warning("Reindex note %s failed: %s", note.id, exc)
            errors += 1

    for mem in memories:
        text = build_memory_embed_text(mem)
        content_hash = compute_content_hash(text)
        rec = existing_map.get(("memory", mem.id))
        if rec and rec.model_signature == model_sig and rec.content_hash == content_hash:
            skipped += 1
            continue
        try:
            vec = await fetch_embedding(
                base_url=cfg.base_url,
                api_key=api_key,
                model=cfg.model,
                text=text,
                dimensions=cfg.dimensions,
            )
            blob = pack_vector(vec)
            if rec:
                rec.model_signature = model_sig
                rec.content_hash = content_hash
                rec.dimensions = len(vec)
                rec.vector_bytes = blob
                rec.updated_at = utcnow()
            else:
                db.add(
                    EmbeddingRecord(
                        tenant_id=tenant_id,
                        target_type="memory",
                        target_id=mem.id,
                        model_signature=model_sig,
                        content_hash=content_hash,
                        dimensions=len(vec),
                        vector_bytes=blob,
                    )
                )
            indexed_memories += 1
        except Exception as exc:
            logger.warning("Reindex memory %s failed: %s", mem.id, exc)
            errors += 1

    cfg.last_indexed_at = utcnow()
    await db.commit()

    return ReindexResponse(
        ok=errors == 0,
        indexed_notes=indexed_notes,
        indexed_memories=indexed_memories,
        skipped=skipped,
        errors=errors,
        message=f"索引完成：新增/更新 {indexed_notes} 篇笔记、{indexed_memories} 条记忆，跳过未变更 {skipped} 条，失败 {errors} 条",
    )
