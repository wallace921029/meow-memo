from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.friends import AccessRole, UserBriefOut
from app.schemas.todos import TODO_LIST_COLOR_PRESETS, _clean_non_empty, _validate_list_color

TaskIssueType = Literal["task", "story", "bug", "epic"]
TaskPriority = Literal["low", "medium", "high", "urgent"]
TaskColumnCategory = Literal["todo", "in_progress", "done"]
TaskSubtaskStatus = Literal["todo", "in_progress", "done"]
TaskSubtaskPriority = Literal["low", "medium", "high"]

_PROJECT_KEY_RE = re.compile(r"^[A-Z][A-Z0-9]{1,9}$")

DEFAULT_TASK_COLUMNS: tuple[dict[str, str | int | None], ...] = (
    {"name": "待规划", "category": "todo", "color": "slate", "sort_order": 0},
    {"name": "进行中", "category": "in_progress", "color": "sky", "sort_order": 1},
    {"name": "评审中", "category": "in_progress", "color": "violet", "sort_order": 2},
    {"name": "已完成", "category": "done", "color": "emerald", "sort_order": 3},
)


def _clean_project_key(value: str) -> str:
    cleaned = value.strip().upper()
    if not _PROJECT_KEY_RE.match(cleaned):
        raise ValueError("项目标识 Key 须为 2~10 位大写字母或数字，且以字母开头（例如 MEOW、OPS）")
    return cleaned


class TaskColumnInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    category: TaskColumnCategory = "todo"
    color: str | None = Field(default=None, max_length=24)
    wip_limit: int | None = Field(default=None, ge=1, le=999)
    sort_order: int | None = None

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str) -> str:
        return _clean_non_empty(v, "泳道名称")

    @field_validator("color")
    @classmethod
    def _v_color(cls, v: str | None) -> str | None:
        return _validate_list_color(v)


class TaskColumnUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    category: TaskColumnCategory | None = None
    color: str | None = Field(default=None, max_length=24)
    wip_limit: int | None = Field(default=None, ge=1, le=999)
    sort_order: int | None = None

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str | None) -> str | None:
        return _clean_non_empty(v, "泳道名称") if v is not None else None

    @field_validator("color")
    @classmethod
    def _v_color(cls, v: str | None) -> str | None:
        return _validate_list_color(v)


class TaskColumnReorder(BaseModel):
    column_ids: list[str] = Field(min_length=1)


class TaskColumnOut(BaseModel):
    id: str
    project_id: str
    name: str
    category: TaskColumnCategory
    color: str | None
    wip_limit: int | None
    sort_order: int
    task_count: int = 0
    created_at: datetime
    updated_at: datetime


class TaskProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    key: str | None = Field(default=None, min_length=2, max_length=10)
    description: str = ""
    color: str | None = Field(default="violet", max_length=24)
    sort_order: int = 0
    columns: list[TaskColumnInput] | None = None
    collaborator_ids: list[str] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str) -> str:
        return _clean_non_empty(v, "项目名称")

    @field_validator("key")
    @classmethod
    def _v_key(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        return _clean_project_key(v)

    @field_validator("color")
    @classmethod
    def _v_color(cls, v: str | None) -> str | None:
        return _validate_list_color(v)


class TaskProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    key: str | None = Field(default=None, min_length=2, max_length=10)
    description: str | None = None
    color: str | None = Field(default=None, max_length=24)
    sort_order: int | None = None

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str | None) -> str | None:
        return _clean_non_empty(v, "项目名称") if v is not None else None

    @field_validator("key")
    @classmethod
    def _v_key(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _clean_project_key(v)

    @field_validator("color")
    @classmethod
    def _v_color(cls, v: str | None) -> str | None:
        return _validate_list_color(v)


class TaskProjectOut(BaseModel):
    id: str
    key: str
    name: str
    description: str
    color: str | None
    sort_order: int
    open_count: int = 0
    total_count: int = 0
    owner: UserBriefOut | None = None
    my_role: AccessRole = "owner"
    is_shared_with_me: bool = False
    collaborator_count: int = 0
    columns: list[TaskColumnOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class TaskSubtaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    status: TaskSubtaskStatus = "todo"
    priority: TaskSubtaskPriority = "medium"
    sort_order: int | None = None

    @field_validator("title")
    @classmethod
    def _v_title(cls, v: str) -> str:
        return _clean_non_empty(v, "子任务标题")


class TaskSubtaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    status: TaskSubtaskStatus | None = None
    is_completed: bool | None = None
    priority: TaskSubtaskPriority | None = None
    sort_order: int | None = None

    @field_validator("title")
    @classmethod
    def _v_title(cls, v: str | None) -> str | None:
        return _clean_non_empty(v, "子任务标题") if v is not None else None


class TaskSubtaskOut(BaseModel):
    id: str
    task_id: str
    title: str
    status: TaskSubtaskStatus
    is_completed: bool
    priority: TaskSubtaskPriority
    sort_order: int
    created_at: datetime
    updated_at: datetime


class TaskCreate(BaseModel):
    project_id: str
    column_id: str | None = None
    issue_type: TaskIssueType = "task"
    title: str = Field(min_length=1, max_length=255)
    description: str = ""
    priority: TaskPriority = "medium"
    due_date: date | None = None
    tags: list[str] = Field(default_factory=list)
    linked_note_id: str | None = None
    assignee_user_id: str | None = None
    subtasks: list[str] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _v_title(cls, v: str) -> str:
        return _clean_non_empty(v, "任务标题")


class TaskUpdate(BaseModel):
    column_id: str | None = None
    issue_type: TaskIssueType | None = None
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    priority: TaskPriority | None = None
    due_date: date | None = None
    tags: list[str] | None = None
    linked_note_id: str | None = None
    assignee_user_id: str | None = None
    sort_order: int | None = None

    @field_validator("title")
    @classmethod
    def _v_title(cls, v: str | None) -> str | None:
        return _clean_non_empty(v, "任务标题") if v is not None else None


class TaskMoveRequest(BaseModel):
    target_column_id: str
    target_index: int | None = Field(default=None, ge=0)


class TaskOut(BaseModel):
    id: str
    project_id: str
    project_key: str
    project_name: str
    column_id: str
    column_name: str
    column_category: TaskColumnCategory
    issue_number: int
    issue_key: str
    issue_type: TaskIssueType
    title: str
    description: str
    priority: TaskPriority
    due_date: date | None
    is_overdue: bool = False
    is_completed: bool = False
    completed_at: datetime | None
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
    subtasks: list[TaskSubtaskOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class TaskBoardLaneOut(BaseModel):
    column: TaskColumnOut
    tasks: list[TaskOut] = Field(default_factory=list)


class TaskBoardOut(BaseModel):
    project: TaskProjectOut
    lanes: list[TaskBoardLaneOut] = Field(default_factory=list)
    total_tasks: int = 0


class TaskPageOut(BaseModel):
    items: list[TaskOut]
    total: int
    limit: int
    offset: int
    has_more: bool


__all__ = [
    "DEFAULT_TASK_COLUMNS",
    "TODO_LIST_COLOR_PRESETS",
    "TaskBoardLaneOut",
    "TaskBoardOut",
    "TaskColumnCategory",
    "TaskColumnInput",
    "TaskColumnOut",
    "TaskColumnReorder",
    "TaskColumnUpdate",
    "TaskCreate",
    "TaskIssueType",
    "TaskMoveRequest",
    "TaskOut",
    "TaskPageOut",
    "TaskPriority",
    "TaskProjectCreate",
    "TaskProjectOut",
    "TaskProjectUpdate",
    "TaskSubtaskCreate",
    "TaskSubtaskOut",
    "TaskSubtaskPriority",
    "TaskSubtaskStatus",
    "TaskSubtaskUpdate",
    "TaskUpdate",
]
