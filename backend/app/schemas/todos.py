from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

TodoPriority = Literal["low", "medium", "high"]
TodoSmartView = Literal["inbox", "today", "upcoming", "all", "completed"]


class TodoListCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    color: str | None = Field(default=None, max_length=24)
    sort_order: int = 0


class TodoListUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    color: str | None = Field(default=None, max_length=24)
    sort_order: int | None = None


class TodoListOut(BaseModel):
    id: str
    name: str
    color: str | None
    sort_order: int
    pending_count: int = 0
    total_count: int = 0
    created_at: datetime
    updated_at: datetime


class TodoSubtaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    sort_order: int | None = None


class TodoSubtaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    is_completed: bool | None = None
    sort_order: int | None = None


class TodoSubtaskOut(BaseModel):
    id: str
    todo_id: str
    title: str
    is_completed: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


class TodoCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str = ""
    priority: TodoPriority = "medium"
    due_date: date | None = None
    list_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    linked_note_id: str | None = None
    subtasks: list[str] = Field(default_factory=list)


class TodoUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    is_completed: bool | None = None
    priority: TodoPriority | None = None
    due_date: date | None = None
    list_id: str | None = None
    tags: list[str] | None = None
    linked_note_id: str | None = None
    sort_order: int | None = None


class TodoOut(BaseModel):
    id: str
    list_id: str | None
    title: str
    description: str
    is_completed: bool
    completed_at: datetime | None
    priority: TodoPriority
    due_date: date | None
    is_overdue: bool = False
    tags: list[str]
    linked_note_id: str | None
    source_type: str
    source_label: str | None
    sort_order: int
    subtasks: list[TodoSubtaskOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class TodoViewCounts(BaseModel):
    inbox: int = 0
    today: int = 0
    upcoming: int = 0
    all: int = 0
    completed: int = 0


class TodoPageOut(BaseModel):
    items: list[TodoOut]
    total: int
    limit: int
    offset: int
    has_more: bool
    counts: TodoViewCounts
