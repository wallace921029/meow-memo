from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


McpScope = Literal[
    "notes:read",
    "notes:write",
    "wiki:read",
    "wiki:write",
    "todos:read",
    "todos:write",
    "tasks:read",
    "tasks:write",
    "knowledge:read",
    "knowledge:write",
    "memories:read",
    "memories:write",
    "friends:read",
    "friends:write",
    "account:read",
    "account:write",
]


EmbeddingProvider = Literal["openrouter", "bailian", "custom"]
WebSearchProvider = Literal["tavily", "exa", "querit", "firecrawl"]


class EmbeddingConnection(BaseModel):
    provider: EmbeddingProvider
    base_url: str | None = Field(
        default=None,
        max_length=512,
        description="Required for custom; bailian accepts one of its regions; fixed for openrouter.",
    )
    api_key: str | None = Field(
        default=None,
        max_length=512,
        description="None keeps the stored key; an empty string means no key (custom only).",
    )


class EmbeddingModelIn(EmbeddingConnection):
    model: str = Field(min_length=1, max_length=255)
    dimensions: int | None = Field(default=None, ge=1, le=8192)


class EmbeddingModelTest(EmbeddingModelIn):
    model_id: str | None = Field(default=None, description="Saved model whose key may be reused.")


class EmbeddingRemoteModelsRequest(EmbeddingConnection):
    model_id: str | None = Field(default=None, description="Saved model whose key may be reused.")


class EmbeddingRemoteModel(BaseModel):
    id: str
    name: str | None = None
    # The longest input in tokens, if the provider tells it.
    context_length: int | None = None


class EmbeddingRemoteModelsResponse(BaseModel):
    ok: bool
    models: list[EmbeddingRemoteModel] = Field(default_factory=list)
    error: str | None = None


class EmbeddingModelOut(BaseModel):
    id: str
    provider: EmbeddingProvider
    base_url: str
    has_api_key: bool
    api_key_masked: str | None
    model: str
    dimensions: int | None
    is_active: bool
    last_indexed_at: datetime | None


class EmbeddingOverviewOut(BaseModel):
    models: list[EmbeddingModelOut]
    # Vectors usable with the model in use, out of all notes, active memories and
    # knowledge documents.
    indexed_count: int
    indexable_count: int


class EmbeddingActiveUpdate(BaseModel):
    model_id: str | None = Field(description="None turns semantic search off.")


class EmbeddingTestResponse(BaseModel):
    ok: bool
    message: str
    dimensions: int | None = None
    latency_ms: int | None = None


class EmbeddingProgressIn(BaseModel):
    kind: Literal["note", "memory"]
    ids: list[str] = Field(max_length=500)


class EmbeddingProgressOut(BaseModel):
    queued_ids: list[str] = Field(description="Vectors are computed right now or soon.")
    indexed_ids: list[str] = Field(description="Vectors of the current text are there.")


class ReindexResponse(BaseModel):
    ok: bool
    indexed_notes: int = 0
    indexed_memories: int = 0
    indexed_documents: int = 0
    skipped: int = 0
    errors: int = 0
    stopped: bool = False
    message: str
    error: str | None = Field(default=None, description="Why items failed or the run stopped.")
    next_cursor: str | None = Field(
        default=None, description="Pass it back to continue; None when the run is over."
    )


class McpApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[McpScope] = Field(min_length=1)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class McpApiKeyOut(BaseModel):
    id: str
    name: str
    key_prefix: str
    raw_key: str | None = None
    scopes: list[str]
    last_used_at: datetime | None
    expires_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class McpApiKeyCreatedOut(McpApiKeyOut):
    raw_key: str


class AuditLogOut(BaseModel):
    id: str
    actor_type: str
    api_key_id: str | None
    api_key_name: str | None
    action: str
    resource_type: str
    resource_id: str | None
    summary: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AuditLogPageOut(BaseModel):
    items: list[AuditLogOut]
    total: int
    limit: int
    offset: int
    has_more: bool


class WebSearchIn(BaseModel):
    provider: WebSearchProvider
    api_key: str | None = Field(
        default=None, max_length=512, description="Keeps the saved key of the same provider if empty."
    )


class WebSearchOut(BaseModel):
    built_in: bool = Field(description="The provider of the model in use searches by itself.")
    provider: WebSearchProvider | None = None
    api_key_hint: str | None = None


class WebSearchTestOut(BaseModel):
    ok: bool
    latency_ms: int
    results: int = 0
    error: str | None = None
