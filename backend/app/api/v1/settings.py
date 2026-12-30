from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core.database import get_db
from app.schemas.settings import (
    AuditLogOut,
    AuditLogPageOut,
    EmbeddingConfigOut,
    EmbeddingConfigUpdate,
    EmbeddingTestResponse,
    McpApiKeyCreate,
    McpApiKeyCreatedOut,
    McpApiKeyOut,
    ReindexResponse,
)
from app.services import audit as audit_service
from app.services import embedding as embedding_service
from app.services import mcp_keys as mcp_keys_service
from app.services.audit import ActorContext

router = APIRouter(tags=["settings"])


@router.get("/settings/embedding", response_model=EmbeddingConfigOut)
async def get_embedding_settings(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> EmbeddingConfigOut:
    return await embedding_service.get_embedding_config_out(db, actor.tenant_id)


@router.put("/settings/embedding", response_model=EmbeddingConfigOut)
async def update_embedding_settings(
    payload: EmbeddingConfigUpdate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> EmbeddingConfigOut:
    result = await embedding_service.upsert_embedding_config(db, actor.tenant_id, payload)
    await audit_service.record_audit(
        db,
        actor,
        "update_embedding_config",
        "embedding_config",
        actor.tenant_id,
        f"更新 Embedding 配置 ({payload.model}, enabled={payload.is_enabled})",
    )
    await db.commit()
    return result


@router.post("/settings/embedding/test", response_model=EmbeddingTestResponse)
async def test_embedding_settings(
    payload: EmbeddingConfigUpdate | None = None,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> EmbeddingTestResponse:
    return await embedding_service.test_embedding_config(db, actor.tenant_id, override=payload)


@router.post("/settings/embedding/reindex", response_model=ReindexResponse)
async def reindex_embeddings(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> ReindexResponse:
    return await embedding_service.reindex_tenant_embeddings(db, actor.tenant_id)


@router.get("/mcp-keys", response_model=list[McpApiKeyOut])
async def list_mcp_keys(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[McpApiKeyOut]:
    return await mcp_keys_service.list_mcp_keys(db, actor.tenant_id)


@router.post("/mcp-keys", response_model=McpApiKeyCreatedOut, status_code=status.HTTP_201_CREATED)
async def create_mcp_key(
    payload: McpApiKeyCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> McpApiKeyCreatedOut:
    return await mcp_keys_service.create_mcp_key(db, actor, payload)


@router.delete("/mcp-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_mcp_key(
    key_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await mcp_keys_service.revoke_mcp_key(db, actor, key_id)


@router.get("/audit-logs", response_model=list[AuditLogOut])
async def get_audit_logs(
    actor_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[AuditLogOut]:
    logs = await audit_service.list_audit_logs(
        db, actor.tenant_id, actor_type=actor_type, limit=limit, offset=offset
    )
    return [AuditLogOut.model_validate(item) for item in logs]


@router.get("/audit-logs/page", response_model=AuditLogPageOut)
async def get_audit_logs_page(
    actor_type: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> AuditLogPageOut:
    return await audit_service.list_audit_logs_page(
        db, actor.tenant_id, actor_type=actor_type, limit=limit, offset=offset
    )
