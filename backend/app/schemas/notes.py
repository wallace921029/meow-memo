from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.friends import AccessRole, UserBriefOut


class NoteGroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent_id: str | None = None
    sort_order: int = 0


class NoteGroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    parent_id: str | None = None
    sort_order: int | None = None


class NoteGroupOut(BaseModel):
    id: str
    parent_id: str | None
    name: str
    sort_order: int
    note_count: int = 0
    owner: UserBriefOut | None = None
    my_role: AccessRole = "owner"
    is_shared_with_me: bool = False
    collaborator_count: int = 0
    created_at: datetime
    updated_at: datetime
    children: list[NoteGroupOut] = Field(default_factory=list)


class NoteTreeItem(BaseModel):
    id: str
    group_id: str | None
    title: str


class NoteTreeOut(BaseModel):
    groups: list[NoteGroupOut]
    notes: list[NoteTreeItem]


class NoteCreate(BaseModel):
    title: str = Field(default="", max_length=255)
    note_type: Literal["md", "txt"] = "md"
    content: str = ""
    group_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    is_pinned: bool = False


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    note_type: Literal["md", "txt"] | None = None
    content: str | None = None
    group_id: str | None = None
    tags: list[str] | None = None
    is_pinned: bool | None = None
    expected_version: int | None = None


class NoteSummaryOut(BaseModel):
    id: str
    group_id: str | None
    title: str
    note_type: Literal["md", "txt"]
    excerpt: str
    tags: list[str]
    is_pinned: bool
    is_shared: bool = False
    version: int = 1
    owner: UserBriefOut | None = None
    my_role: AccessRole = "owner"
    is_shared_with_me: bool = False
    collaborator_count: int = 0
    last_edited_by: UserBriefOut | None = None
    embedding_status: Literal["indexed", "pending", "disabled"] = "disabled"
    source_type: str
    source_label: str | None
    created_at: datetime
    updated_at: datetime


class NoteOut(BaseModel):
    id: str
    group_id: str | None
    title: str
    note_type: Literal["md", "txt"]
    content: str
    tags: list[str]
    is_pinned: bool
    is_shared: bool = False
    version: int = 1
    owner: UserBriefOut | None = None
    my_role: AccessRole = "owner"
    is_shared_with_me: bool = False
    collaborator_count: int = 0
    last_edited_by: UserBriefOut | None = None
    embedding_status: Literal["indexed", "pending", "disabled"] = "disabled"
    source_type: str
    source_label: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class NotePageOut(BaseModel):
    items: list[NoteSummaryOut]
    total: int
    limit: int
    offset: int
    has_more: bool
