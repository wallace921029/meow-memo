from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core.database import get_db
from app.schemas.todos import (
    TodoCreate,
    TodoListCreate,
    TodoListOut,
    TodoListUpdate,
    TodoOut,
    TodoPageOut,
    TodoPriority,
    TodoSmartView,
    TodoSubtaskCreate,
    TodoSubtaskOut,
    TodoSubtaskUpdate,
    TodoUpdate,
)
from app.services import todos as todos_service
from app.services.audit import ActorContext

router = APIRouter(tags=["todos"])


@router.get("/todo-lists", response_model=list[TodoListOut])
async def list_todo_lists(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[TodoListOut]:
    return await todos_service.list_todo_lists(db, actor.tenant_id)


@router.post("/todo-lists", response_model=TodoListOut, status_code=status.HTTP_201_CREATED)
async def create_todo_list(
    payload: TodoListCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> TodoListOut:
    return await todos_service.create_todo_list(db, actor, payload)


@router.patch("/todo-lists/{list_id}", response_model=TodoListOut)
async def update_todo_list(
    list_id: str,
    payload: TodoListUpdate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> TodoListOut:
    return await todos_service.update_todo_list(db, actor, list_id, payload)


@router.delete("/todo-lists/{list_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_todo_list(
    list_id: str,
    delete_todos: bool = Query(default=False),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await todos_service.delete_todo_list(db, actor, list_id, delete_todos=delete_todos)


@router.get("/todos", response_model=TodoPageOut)
async def list_todos(
    view: TodoSmartView = Query(default="all"),
    list_id: str | None = Query(default=None),
    priority: TodoPriority | None = Query(default=None),
    assignee_user_id: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    q: str | None = Query(default=None),
    include_completed: bool = Query(default=False),
    linked_note_id: str | None = Query(default=None),
    overdue_only: bool = Query(default=False),
    due_from: date | None = Query(default=None),
    due_to: date | None = Query(default=None),
    today: date | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> TodoPageOut:
    return await todos_service.list_todos_page(
        db,
        tenant_id=actor.tenant_id,
        view=view,
        list_id=list_id,
        priority=priority,
        assignee_user_id=assignee_user_id,
        tag=tag,
        q=q,
        include_completed=include_completed,
        linked_note_id=linked_note_id,
        overdue_only=overdue_only,
        due_from=due_from,
        due_to=due_to,
        today=today,
        limit=limit,
        offset=offset,
    )


@router.post("/todos", response_model=TodoOut, status_code=status.HTTP_201_CREATED)
async def create_todo(
    payload: TodoCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> TodoOut:
    return await todos_service.create_todo(db, actor, payload)


@router.get("/todos/{todo_id}", response_model=TodoOut)
async def get_todo(
    todo_id: str,
    today: date | None = Query(default=None),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> TodoOut:
    return await todos_service.get_todo(db, actor.tenant_id, todo_id, today=today)


@router.patch("/todos/{todo_id}", response_model=TodoOut)
async def update_todo(
    todo_id: str,
    payload: TodoUpdate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> TodoOut:
    return await todos_service.update_todo(db, actor, todo_id, payload)


@router.delete("/todos/{todo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_todo(
    todo_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await todos_service.soft_delete_todo(db, actor, todo_id)


@router.post(
    "/todos/{todo_id}/subtasks",
    response_model=TodoSubtaskOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_subtask(
    todo_id: str,
    payload: TodoSubtaskCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> TodoSubtaskOut:
    return await todos_service.create_subtask(db, actor, todo_id, payload)


@router.patch("/todos/{todo_id}/subtasks/{subtask_id}", response_model=TodoSubtaskOut)
async def update_subtask(
    todo_id: str,
    subtask_id: str,
    payload: TodoSubtaskUpdate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> TodoSubtaskOut:
    return await todos_service.update_subtask(db, actor, todo_id, subtask_id, payload)


@router.delete("/todos/{todo_id}/subtasks/{subtask_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_subtask(
    todo_id: str,
    subtask_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await todos_service.delete_subtask(db, actor, todo_id, subtask_id)
