from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class TrashItemOut(BaseModel):
    resource_type: Literal["note", "memory", "note_group", "todo", "todo_list", "task", "task_project"]
    id: str
    title: str
    preview: str
    deleted_at: datetime
    extra: dict[str, str | int | None] = {}
