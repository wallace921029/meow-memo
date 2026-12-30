from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.core.security import (
    VALID_MCP_SCOPES,
    decrypt_secret,
    encrypt_secret,
    generate_mcp_api_key,
    hash_mcp_api_key,
)
from app.models.models import McpApiKey
from app.schemas.settings import McpApiKeyCreate, McpApiKeyCreatedOut, McpApiKeyOut
from app.services.audit import ActorContext, record_audit


def to_key_out(key: McpApiKey, raw_key_override: str | None = None) -> McpApiKeyOut:
    raw_key = raw_key_override
    if raw_key is None and key.key_encrypted:
        raw_key = decrypt_secret(key.key_encrypted)
    return McpApiKeyOut(
        id=key.id,
        name=key.name,
        key_prefix=key.key_prefix,
        raw_key=raw_key,
        scopes=list(key.scopes or []),
        last_used_at=ensure_utc(key.last_used_at),
        expires_at=ensure_utc(key.expires_at),
        revoked_at=ensure_utc(key.revoked_at),
        created_at=ensure_utc(key.created_at) or key.created_at,
    )


async def list_mcp_keys(db: AsyncSession, tenant_id: str) -> list[McpApiKeyOut]:
    res = await db.execute(
        select(McpApiKey)
        .where(McpApiKey.tenant_id == tenant_id)
        .order_by(desc(McpApiKey.created_at))
    )
    return [to_key_out(k) for k in res.scalars().all()]


async def _check_delegation(
    db: AsyncSession, actor: ActorContext, scopes: list[str], expires_at: datetime | None
) -> None:
    """A key may only issue keys that are no broader and live no longer than itself."""
    missing = [scope for scope in scopes if not actor.has_scope(scope)]
    if missing:
        raise HTTPException(
            status_code=403, detail=f"不能签发超出当前 API Key 自身权限的 Scope: {', '.join(missing)}"
        )
    issuer = await db.get(McpApiKey, actor.api_key_id)
    issuer_expiry = ensure_utc(issuer.expires_at) if issuer else None
    if issuer_expiry is not None and (expires_at is None or expires_at > issuer_expiry):
        raise HTTPException(status_code=403, detail="新 API Key 的有效期不能晚于当前 API Key")


async def create_mcp_key(
    db: AsyncSession, actor: ActorContext, data: McpApiKeyCreate
) -> McpApiKeyCreatedOut:
    scopes = list(dict.fromkeys(s for s in data.scopes if s in VALID_MCP_SCOPES))
    if not scopes:
        raise HTTPException(status_code=400, detail="至少需要选择一个有效的权限 Scope")

    raw_key, key_prefix, key_hash = generate_mcp_api_key()
    expires_at = (
        utcnow() + timedelta(days=data.expires_in_days) if data.expires_in_days else None
    )
    if actor.actor_type == "mcp":
        await _check_delegation(db, actor, scopes, expires_at)

    record = McpApiKey(
        tenant_id=actor.tenant_id,
        name=data.name.strip(),
        key_prefix=key_prefix,
        key_hash=key_hash,
        key_encrypted=encrypt_secret(raw_key),
        scopes=scopes,
        expires_at=expires_at,
    )
    db.add(record)
    await db.flush()
    await record_audit(
        db,
        actor,
        "create_mcp_key",
        "mcp_api_key",
        record.id,
        f"创建 MCP API Key「{record.name}」({', '.join(scopes)})",
    )
    await db.commit()
    await db.refresh(record)

    return McpApiKeyCreatedOut(
        **to_key_out(record, raw_key_override=raw_key).model_dump(),
    )


async def revoke_mcp_key(db: AsyncSession, actor: ActorContext, key_id: str) -> None:
    res = await db.execute(
        select(McpApiKey).where(McpApiKey.id == key_id, McpApiKey.tenant_id == actor.tenant_id)
    )
    record = res.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="API Key 不存在")
    key_name = record.name
    await db.delete(record)
    await record_audit(
        db, actor, "delete_mcp_key", "mcp_api_key", key_id, f"删除 MCP API Key「{key_name}」"
    )
    await db.commit()


def _is_active(record: McpApiKey) -> bool:
    expires_at = ensure_utc(record.expires_at)
    return record.revoked_at is None and (expires_at is None or expires_at > utcnow())


def _to_actor(record: McpApiKey) -> ActorContext:
    return ActorContext(
        tenant_id=record.tenant_id,
        actor_type="mcp",
        api_key_id=record.id,
        api_key_name=record.name,
        scopes=list(record.scopes or []),
    )


async def authenticate_mcp_key(db: AsyncSession, raw_key: str) -> ActorContext | None:
    if not raw_key or not raw_key.strip():
        return None
    key_hash = hash_mcp_api_key(raw_key.strip())
    res = await db.execute(select(McpApiKey).where(McpApiKey.key_hash == key_hash))
    record = res.scalar_one_or_none()
    if record is None or not _is_active(record):
        return None

    now = utcnow()
    last_used = ensure_utc(record.last_used_at)
    if last_used is None or (now - last_used) >= timedelta(seconds=60):
        record.last_used_at = now
        await db.commit()
    return _to_actor(record)


async def get_key_actor(db: AsyncSession, key_id: str) -> ActorContext | None:
    """Actor for a key referenced by id, or None once it is deleted, revoked or expired."""
    record = await db.get(McpApiKey, key_id)
    return _to_actor(record) if record is not None and _is_active(record) else None
