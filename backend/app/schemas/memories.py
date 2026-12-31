from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

MemoryTier = Literal["short", "mid", "long"]
MemoryStatus = Literal["active", "promoted", "archived"]


class MemoryCreate(BaseModel):
    tier: MemoryTier = "short"
    summary: str | None = Field(default=None, max_length=255)
    content: str = Field(min_length=1)
    importance: int = Field(default=3, ge=1, le=5)
    tags: list[str] = Field(default_factory=list)
    ttl_days: int | None = Field(
        default=None,
        ge=0,
        le=3650,
        description="Short defaults to 7 days, mid to no expiry. 0 disables expiry. Long never expires.",
    )
    expires_at: datetime | None = None
    linked_note_id: str | None = None


class MemoryUpdate(BaseModel):
    tier: MemoryTier | None = None
    summary: str | None = Field(default=None, max_length=255)
    content: str | None = Field(default=None, min_length=1)
    importance: int | None = Field(default=None, ge=1, le=5)
    tags: list[str] | None = None
    status: MemoryStatus | None = None
    ttl_days: int | None = Field(default=None, ge=0, le=3650)
    expires_at: datetime | None = None
    linked_note_id: str | None = None


class MemoryPromoteRequest(BaseModel):
    source_memory_ids: list[str] = Field(min_length=1)
    target_tier: Literal["mid", "long"]
    content: str | None = Field(
        default=None,
        description="Distilled content. Required when merging multiple memories; defaults to source content for single promotion.",
    )
    summary: str | None = Field(default=None, max_length=255)
    importance: int | None = Field(default=None, ge=1, le=5)
    tags: list[str] | None = None
    linked_note_id: str | None = None
    ttl_days: int | None = Field(default=None, ge=0, le=3650)


class MemoryOut(BaseModel):
    id: str
    tier: MemoryTier
    summary: str | None
    content: str
    importance: int
    tags: list[str]
    status: MemoryStatus
    is_expired: bool = False
    expires_at: datetime | None
    linked_note_id: str | None
    promoted_from_ids: list[str]
    embedding_status: Literal["indexed", "pending", "disabled"] = "disabled"
    source_type: str
    source_label: str | None
    access_count: int
    last_accessed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MemoryPromoteResponse(BaseModel):
    promoted_memory: MemoryOut
    source_memories: list[MemoryOut]


class MemoryPageOut(BaseModel):
    items: list[MemoryOut]
    total: int
    limit: int
    offset: int
    has_more: bool
