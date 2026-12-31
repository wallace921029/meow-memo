from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core.database import get_db
from app.schemas.settings import (
    AuditLogOut,
    AuditLogPageOut,
    EmbeddingActiveUpdate,
    EmbeddingModelIn,
    EmbeddingModelOut,
    EmbeddingModelTest,
    EmbeddingOverviewOut,
    EmbeddingRemoteModelsRequest,
    EmbeddingRemoteModelsResponse,
    EmbeddingProgressIn,
    EmbeddingProgressOut,
    EmbeddingTestResponse,
    McpApiKeyCreate,
    McpApiKeyCreatedOut,
    McpApiKeyOut,
    ReindexResponse,
    WebSearchIn,
    WebSearchOut,
    WebSearchTestOut,
)
from app.schemas.wiki import (
    LlmActiveUpdate,
    LlmModelIn,
    LlmModelOut,
    LlmModelTest,
    LlmOverviewOut,
    LlmRemoteModelsRequest,
    LlmRemoteModelsResponse,
    LlmTestResponse,
)
from app.services import audit as audit_service
from app.services import embedding as embedding_service
from app.services import embedding_queue
from app.services import llm as llm_service
from app.services import mcp_keys as mcp_keys_service
from app.services import web_search as web_search_service
from app.services.audit import ActorContext
from app.services.wiki_worker import start_embedding_catchup, stop_tenant_embedding_worker

router = APIRouter(tags=["settings"])


@router.get("/settings/embedding", response_model=EmbeddingOverviewOut)
async def get_embedding_settings(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> EmbeddingOverviewOut:
    return await embedding_service.get_embedding_overview(db, actor.tenant_id)


@router.post(
    "/settings/embedding/models",
    response_model=EmbeddingModelOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_embedding_model(
    payload: EmbeddingModelIn,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> EmbeddingModelOut:
    model = await embedding_service.create_embedding_model(db, actor, payload)
    if model.is_active:
        start_embedding_catchup(actor.tenant_id)
    return model


@router.put("/settings/embedding/models/{model_id}", response_model=EmbeddingModelOut)
async def update_embedding_model(
    model_id: str,
    payload: EmbeddingModelIn,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> EmbeddingModelOut:
    model = await embedding_service.update_embedding_model(db, actor, model_id, payload)
    if model.is_active:
        start_embedding_catchup(actor.tenant_id)
    return model


@router.delete("/settings/embedding/models/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_embedding_model(
    model_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await embedding_service.delete_embedding_model(db, actor, model_id)


@router.put("/settings/embedding/active", response_model=EmbeddingOverviewOut)
async def use_embedding_model(
    payload: EmbeddingActiveUpdate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> EmbeddingOverviewOut:
    await embedding_service.use_embedding_model(db, actor, payload.model_id)
    if payload.model_id:
        # Only if automatic vectors are on. Choosing a model alone does not start anything.
        start_embedding_catchup(actor.tenant_id)
    else:
        stop_tenant_embedding_worker(actor.tenant_id)
    return await embedding_service.get_embedding_overview(db, actor.tenant_id)


@router.post("/settings/embedding/test", response_model=EmbeddingTestResponse)
async def test_embedding_model(
    payload: EmbeddingModelTest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> EmbeddingTestResponse:
    return await embedding_service.test_embedding_model(db, actor.tenant_id, payload)


@router.post("/settings/embedding/remote-models", response_model=EmbeddingRemoteModelsResponse)
async def fetch_remote_embedding_models(
    payload: EmbeddingRemoteModelsRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> EmbeddingRemoteModelsResponse:
    return await embedding_service.fetch_remote_embedding_models(db, actor.tenant_id, payload)


@router.post("/settings/embedding/progress", response_model=EmbeddingProgressOut)
async def get_embedding_progress(
    payload: EmbeddingProgressIn,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> EmbeddingProgressOut:
    # Read first: an item that leaves the queue in between is then asked for once more.
    queued = embedding_queue.queued_ids(actor.tenant_id, payload.kind)
    _, indexed = await embedding_service.get_vectorized_target_ids(
        db, actor.tenant_id, payload.kind, payload.ids
    )
    return EmbeddingProgressOut(
        queued_ids=[i for i in payload.ids if i in queued],
        indexed_ids=[i for i in payload.ids if i in indexed and i not in queued],
    )


@router.post("/settings/embedding/catch-up", status_code=status.HTTP_204_NO_CONTENT)
async def compute_missing_embeddings(actor: ActorContext = Depends(get_current_actor)) -> None:
    """Goes on in the background. The progress is part of the automation status."""
    start_embedding_catchup(actor.tenant_id, manual=True)


@router.post("/settings/embedding/reindex", response_model=ReindexResponse)
async def reindex_embeddings(
    cursor: str | None = Query(default=None, max_length=64),
    limit: int | None = Query(default=None, ge=1, le=200),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> ReindexResponse:
    return await embedding_service.reindex_tenant_embeddings(
        db, actor.tenant_id, cursor=cursor, limit=limit
    )


@router.get("/settings/llm", response_model=LlmOverviewOut)
async def get_llm_settings(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> LlmOverviewOut:
    return await llm_service.get_llm_overview(db, actor.tenant_id)


@router.post(
    "/settings/llm/models",
    response_model=LlmModelOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_llm_model(
    payload: LlmModelIn,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> LlmModelOut:
    return await llm_service.create_llm_model(db, actor, payload)


@router.put("/settings/llm/models/{model_id}", response_model=LlmModelOut)
async def update_llm_model(
    model_id: str,
    payload: LlmModelIn,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> LlmModelOut:
    return await llm_service.update_llm_model(db, actor, model_id, payload)


@router.delete("/settings/llm/models/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_llm_model(
    model_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await llm_service.delete_llm_model(db, actor, model_id)


@router.put("/settings/llm/active", response_model=LlmOverviewOut)
async def use_llm_model(
    payload: LlmActiveUpdate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> LlmOverviewOut:
    await llm_service.use_llm_model(db, actor, payload.model_id)
    return await llm_service.get_llm_overview(db, actor.tenant_id)


@router.post("/settings/llm/test", response_model=LlmTestResponse)
async def test_llm_model(
    payload: LlmModelTest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> LlmTestResponse:
    return await llm_service.test_llm_model(db, actor.tenant_id, payload)


@router.post("/settings/llm/remote-models", response_model=LlmRemoteModelsResponse)
async def fetch_remote_llm_models(
    payload: LlmRemoteModelsRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> LlmRemoteModelsResponse:
    return await llm_service.fetch_remote_llm_models(db, actor.tenant_id, payload)


@router.get("/settings/web-search", response_model=WebSearchOut)
async def get_web_search(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WebSearchOut:
    return await web_search_service.get_overview(db, actor.tenant_id)


@router.put("/settings/web-search", response_model=WebSearchOut)
async def save_web_search(
    payload: WebSearchIn,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WebSearchOut:
    return await web_search_service.save_config(db, actor, payload)


@router.delete("/settings/web-search", status_code=status.HTTP_204_NO_CONTENT)
async def delete_web_search(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await web_search_service.delete_config(db, actor)


@router.post("/settings/web-search/test", response_model=WebSearchTestOut)
async def test_web_search(
    payload: WebSearchIn,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WebSearchTestOut:
    return await web_search_service.test_config(db, actor.tenant_id, payload)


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
