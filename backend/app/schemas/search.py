from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.friends import AccessRole


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    scope: Literal["all", "notes", "todos", "tasks", "knowledge", "memories"] = "all"
    limit: int = Field(default=20, ge=1, le=100)
    note_group_id: str | None = None
    memory_tier: Literal["short", "mid", "long"] | None = None
    tag: str | None = None


class SearchHit(BaseModel):
    resource_type: Literal["note", "todo", "task", "knowledge", "memory"]
    id: str
    title: str
    snippet: str
    score: float
    tags: list[str]
    tier: str | None = None
    note_type: str | None = None
    group_id: str | None = None
    priority: str | None = None
    is_completed: bool | None = None
    due_date: str | None = None
    issue_key: str | None = None
    project_id: str | None = None
    column_name: str | None = None
    issue_type: str | None = None
    # Knowledge documents: where the best passage is.
    base_name: str | None = None
    passage_index: int | None = None
    page: int | None = None
    headings: str | None = None
    # Notes: where in the content the match begins. Only used on the server.
    match_start: int | None = Field(default=None, exclude=True)
    is_shared_with_me: bool = False
    my_role: AccessRole = "owner"
    owner_name: str | None = None
    updated_at: datetime


class SearchResponse(BaseModel):
    query: str
    search_mode: Literal["hybrid", "keyword"]
    fallback_reason: str | None = None
    total: int
    hits: list[SearchHit]
