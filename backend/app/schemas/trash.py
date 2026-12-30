from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


TrashResourceType = Literal[
    "note",
    "note_group",
    "memory",
    "todo",
    "todo_list",
    "todo_subtask",
    "task",
    "task_project",
    "task_column",
    "task_subtask",
    "knowledge_base",
    "knowledge_document",
    "file",
    "invite_code",
    "embedding_model",
]


class TrashItemOut(BaseModel):
    resource_type: TrashResourceType
    id: str
    title: str
    preview: str
    deleted_at: datetime
    extra: dict[str, str | int | None] = {}
