from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


McpScope = Literal[
    "notes:read",
    "notes:write",
    "todos:read",
    "todos:write",
    "tasks:read",
    "tasks:write",
    "memories:read",
    "memories:write",
    "friends:read",
    "friends:write",
    "account:read",
    "account:write",
]


class EmbeddingConfigUpdate(BaseModel):
    base_url: str = Field(min_length=1, max_length=512)
    api_key: str | None = Field(
        default=None,
        description="Leave None to preserve existing stored API key; pass empty string to clear.",
    )
    model: str = Field(min_length=1, max_length=255)
    dimensions: int | None = Field(default=None, ge=1, le=8192)
    is_enabled: bool = True


class EmbeddingConfigOut(BaseModel):
    base_url: str
    has_api_key: bool
    api_key_masked: str | None
    model: str
    dimensions: int | None
    is_enabled: bool
    last_indexed_at: datetime | None
    indexed_count: int = 0


class EmbeddingTestResponse(BaseModel):
    ok: bool
    message: str
    dimensions: int | None = None
    latency_ms: int | None = None


class ReindexResponse(BaseModel):
    ok: bool
    indexed_notes: int
    indexed_memories: int
    skipped: int
    errors: int
    message: str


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
