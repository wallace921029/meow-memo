from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.friends import AccessRole, UserBriefOut

TodoPriority = Literal["low", "medium", "high"]
TodoSmartView = Literal["inbox", "today", "upcoming", "all", "completed"]

TODO_LIST_COLOR_PRESETS: tuple[str, ...] = (
    "red",
    "rose",
    "pink",
    "fuchsia",
    "purple",
    "violet",
    "indigo",
    "blue",
    "sky",
    "cyan",
    "teal",
    "emerald",
    "green",
    "lime",
    "yellow",
    "amber",
    "orange",
    "slate",
)
_TODO_LIST_COLOR_SET = frozenset(TODO_LIST_COLOR_PRESETS)
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _clean_non_empty(value: str, field_label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_label}不能为空白字符")
    return cleaned


def _validate_list_color(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    lowered = cleaned.lower()
    if lowered in _TODO_LIST_COLOR_SET:
        return lowered
    if _HEX_COLOR_RE.match(cleaned):
        return lowered
    raise ValueError(
        f"无效的清单颜色「{value}」，请使用预设色名（{', '.join(TODO_LIST_COLOR_PRESETS)}）或 #RRGGBB 十六进制色值"
    )


class TodoListCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    color: str | None = Field(default=None, max_length=24)
    sort_order: int = 0
    collaborator_ids: list[str] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str) -> str:
        return _clean_non_empty(v, "清单名称")

    @field_validator("color")
    @classmethod
    def _v_color(cls, v: str | None) -> str | None:
        return _validate_list_color(v)


class TodoListUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    color: str | None = Field(default=None, max_length=24)
    sort_order: int | None = None

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str | None) -> str | None:
        return _clean_non_empty(v, "清单名称") if v is not None else None

    @field_validator("color")
    @classmethod
    def _v_color(cls, v: str | None) -> str | None:
        return _validate_list_color(v)


class TodoListOut(BaseModel):
    id: str
    name: str
    color: str | None
    sort_order: int
    pending_count: int = 0
    total_count: int = 0
    owner: UserBriefOut | None = None
    my_role: AccessRole = "owner"
    is_shared_with_me: bool = False
    collaborator_count: int = 0
    created_at: datetime
    updated_at: datetime


class TodoSubtaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    sort_order: int | None = None

    @field_validator("title")
    @classmethod
    def _v_title(cls, v: str) -> str:
        return _clean_non_empty(v, "子任务标题")


class TodoSubtaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    is_completed: bool | None = None
    sort_order: int | None = None

    @field_validator("title")
    @classmethod
    def _v_title(cls, v: str | None) -> str | None:
        return _clean_non_empty(v, "子任务标题") if v is not None else None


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
    assignee_user_id: str | None = None
    subtasks: list[str] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _v_title(cls, v: str) -> str:
        return _clean_non_empty(v, "待办标题")


class TodoUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    is_completed: bool | None = None
    priority: TodoPriority | None = None
    due_date: date | None = None
    list_id: str | None = None
    tags: list[str] | None = None
    linked_note_id: str | None = None
    assignee_user_id: str | None = None
    sort_order: int | None = None

    @field_validator("title")
    @classmethod
    def _v_title(cls, v: str | None) -> str | None:
        return _clean_non_empty(v, "待办标题") if v is not None else None


class TodoOut(BaseModel):
    id: str
    list_id: str | None
    list_name: str | None = None
    title: str
    description: str
    is_completed: bool
    completed_at: datetime | None
    priority: TodoPriority
    due_date: date | None
    is_overdue: bool = False
    tags: list[str]
    linked_note_id: str | None
    owner: UserBriefOut | None = None
    my_role: AccessRole = "owner"
    is_shared_with_me: bool = False
    assignee_user_id: str | None = None
    assignee: UserBriefOut | None = None
    last_edited_by: UserBriefOut | None = None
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
