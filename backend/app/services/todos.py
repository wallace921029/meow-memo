from __future__ import annotations

from collections import defaultdict
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import asc, case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.models.models import Note, TodoItem, TodoList, TodoSubtask
from app.schemas.todos import (
    TodoCreate,
    TodoListCreate,
    TodoListOut,
    TodoListUpdate,
    TodoOut,
    TodoPageOut,
    TodoSubtaskCreate,
    TodoSubtaskOut,
    TodoSubtaskUpdate,
    TodoUpdate,
    TodoViewCounts,
)
from app.services.audit import ActorContext, record_audit
from app.services.notes import normalize_tags


def _today_date(today: date | None = None) -> date:
    return today or utcnow().date()


def to_subtask_out(sub: TodoSubtask) -> TodoSubtaskOut:
    return TodoSubtaskOut(
        id=sub.id,
        todo_id=sub.todo_id,
        title=sub.title,
        is_completed=sub.is_completed,
        sort_order=sub.sort_order,
        created_at=ensure_utc(sub.created_at) or sub.created_at,
        updated_at=ensure_utc(sub.updated_at) or sub.updated_at,
    )


def to_todo_out(
    item: TodoItem,
    subtasks: list[TodoSubtask] | None = None,
    today: date | None = None,
    list_name: str | None = None,
) -> TodoOut:
    ref_today = _today_date(today)
    is_overdue = bool(
        not item.is_completed and item.due_date is not None and item.due_date < ref_today
    )
    return TodoOut(
        id=item.id,
        list_id=item.list_id,
        list_name=list_name,
        title=item.title,
        description=item.description,
        is_completed=item.is_completed,
        completed_at=ensure_utc(item.completed_at),
        priority=item.priority,  # type: ignore[arg-type]
        due_date=item.due_date,
        is_overdue=is_overdue,
        tags=list(item.tags or []),
        linked_note_id=item.linked_note_id,
        source_type=item.source_type,
        source_label=item.source_label,
        sort_order=item.sort_order,
        subtasks=[to_subtask_out(s) for s in (subtasks or [])],
        created_at=ensure_utc(item.created_at) or item.created_at,
        updated_at=ensure_utc(item.updated_at) or item.updated_at,
    )


async def _ensure_list_exists(db: AsyncSession, tenant_id: str, list_id: str) -> TodoList:
    res = await db.execute(
        select(TodoList).where(
            TodoList.id == list_id,
            TodoList.tenant_id == tenant_id,
            TodoList.deleted_at.is_(None),
        )
    )
    lst = res.scalar_one_or_none()
    if lst is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="待办清单不存在")
    return lst


async def _validate_linked_note(db: AsyncSession, tenant_id: str, note_id: str | None) -> None:
    if not note_id:
        return
    res = await db.execute(
        select(Note.id).where(
            Note.id == note_id, Note.tenant_id == tenant_id, Note.deleted_at.is_(None)
        )
    )
    if res.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="关联笔记不存在")


async def _load_subtasks_map(
    db: AsyncSession, tenant_id: str, todo_ids: list[str]
) -> dict[str, list[TodoSubtask]]:
    if not todo_ids:
        return {}
    res = await db.execute(
        select(TodoSubtask)
        .where(TodoSubtask.tenant_id == tenant_id, TodoSubtask.todo_id.in_(todo_ids))
        .order_by(asc(TodoSubtask.sort_order), asc(TodoSubtask.created_at), TodoSubtask.id)
    )
    grouped: dict[str, list[TodoSubtask]] = defaultdict(list)
    for sub in res.scalars().all():
        grouped[sub.todo_id].append(sub)
    return grouped


async def _load_list_names_map(
    db: AsyncSession, tenant_id: str, list_ids: list[str]
) -> dict[str, str]:
    unique_ids = list({lid for lid in list_ids if lid})
    if not unique_ids:
        return {}
    res = await db.execute(
        select(TodoList.id, TodoList.name).where(
            TodoList.tenant_id == tenant_id,
            TodoList.id.in_(unique_ids),
            TodoList.deleted_at.is_(None),
        )
    )
    return {lid: name for lid, name in res.all()}


# ---------------------------------------------------------------------------
# Todo Lists
# ---------------------------------------------------------------------------


async def list_todo_lists(db: AsyncSession, tenant_id: str) -> list[TodoListOut]:
    lists_res = await db.execute(
        select(TodoList)
        .where(TodoList.tenant_id == tenant_id, TodoList.deleted_at.is_(None))
        .order_by(asc(TodoList.sort_order), asc(TodoList.created_at), TodoList.id)
    )
    lists = list(lists_res.scalars().all())
    if not lists:
        return []

    counts_res = await db.execute(
        select(
            TodoItem.list_id,
            func.count(TodoItem.id),
            func.sum(case((TodoItem.is_completed.is_(False), 1), else_=0)),
        )
        .where(
            TodoItem.tenant_id == tenant_id,
            TodoItem.deleted_at.is_(None),
            TodoItem.list_id.is_not(None),
        )
        .group_by(TodoItem.list_id)
    )
    counts_map: dict[str, tuple[int, int]] = {}
    for lid, total_cnt, pending_cnt in counts_res.all():
        if lid:
            counts_map[lid] = (int(pending_cnt or 0), int(total_cnt or 0))

    result: list[TodoListOut] = []
    for lst in lists:
        pending_cnt, total_cnt = counts_map.get(lst.id, (0, 0))
        result.append(
            TodoListOut(
                id=lst.id,
                name=lst.name,
                color=lst.color,
                sort_order=lst.sort_order,
                pending_count=pending_cnt,
                total_count=total_cnt,
                created_at=ensure_utc(lst.created_at) or lst.created_at,
                updated_at=ensure_utc(lst.updated_at) or lst.updated_at,
            )
        )
    return result


async def create_todo_list(
    db: AsyncSession, actor: ActorContext, data: TodoListCreate
) -> TodoListOut:
    lst = TodoList(
        tenant_id=actor.tenant_id,
        name=data.name.strip(),
        color=data.color.strip() if data.color and data.color.strip() else None,
        sort_order=data.sort_order,
    )
    db.add(lst)
    await db.flush()
    await record_audit(
        db, actor, "create_todo_list", "todo_list", lst.id, f"创建待办清单「{lst.name}」"
    )
    await db.commit()
    await db.refresh(lst)
    return TodoListOut(
        id=lst.id,
        name=lst.name,
        color=lst.color,
        sort_order=lst.sort_order,
        pending_count=0,
        total_count=0,
        created_at=ensure_utc(lst.created_at) or lst.created_at,
        updated_at=ensure_utc(lst.updated_at) or lst.updated_at,
    )


async def update_todo_list(
    db: AsyncSession, actor: ActorContext, list_id: str, data: TodoListUpdate
) -> TodoListOut:
    lst = await _ensure_list_exists(db, actor.tenant_id, list_id)
    fields_set = data.model_fields_set
    if "name" in fields_set and data.name is not None:
        lst.name = data.name.strip()
    if "color" in fields_set:
        lst.color = data.color.strip() if data.color and data.color.strip() else None
    if "sort_order" in fields_set and data.sort_order is not None:
        lst.sort_order = data.sort_order

    lst.updated_at = utcnow()
    await record_audit(
        db, actor, "update_todo_list", "todo_list", lst.id, f"更新待办清单「{lst.name}」"
    )
    await db.commit()
    await db.refresh(lst)

    counts_res = await db.execute(
        select(
            func.count(TodoItem.id),
            func.sum(case((TodoItem.is_completed.is_(False), 1), else_=0)),
        ).where(
            TodoItem.tenant_id == actor.tenant_id,
            TodoItem.list_id == lst.id,
            TodoItem.deleted_at.is_(None),
        )
    )
    total_cnt, pending_cnt = counts_res.one()
    return TodoListOut(
        id=lst.id,
        name=lst.name,
        color=lst.color,
        sort_order=lst.sort_order,
        pending_count=int(pending_cnt or 0),
        total_count=int(total_cnt or 0),
        created_at=ensure_utc(lst.created_at) or lst.created_at,
        updated_at=ensure_utc(lst.updated_at) or lst.updated_at,
    )


async def delete_todo_list(
    db: AsyncSession, actor: ActorContext, list_id: str, delete_todos: bool = False
) -> None:
    lst = await _ensure_list_exists(db, actor.tenant_id, list_id)
    now = utcnow()
    lst.deleted_at = now

    todos_res = await db.execute(
        select(TodoItem).where(
            TodoItem.tenant_id == actor.tenant_id,
            TodoItem.list_id == list_id,
            TodoItem.deleted_at.is_(None),
        )
    )
    for item in todos_res.scalars().all():
        if delete_todos:
            item.deleted_at = now
        else:
            item.list_id = None

    await record_audit(
        db, actor, "delete_todo_list", "todo_list", lst.id, f"软删除待办清单「{lst.name}」"
    )
    await db.commit()


# ---------------------------------------------------------------------------
# Todo Items
# ---------------------------------------------------------------------------


async def compute_view_counts(
    db: AsyncSession, tenant_id: str, today: date | None = None
) -> TodoViewCounts:
    ref_today = _today_date(today)
    res = await db.execute(
        select(TodoItem.list_id, TodoItem.is_completed, TodoItem.due_date).where(
            TodoItem.tenant_id == tenant_id, TodoItem.deleted_at.is_(None)
        )
    )
    inbox = today_cnt = upcoming = all_open = completed = 0
    for lid, is_done, due in res.all():
        if is_done:
            completed += 1
            continue
        all_open += 1
        if lid is None:
            inbox += 1
        if due is not None:
            if due <= ref_today:
                today_cnt += 1
            else:
                upcoming += 1

    return TodoViewCounts(
        inbox=inbox,
        today=today_cnt,
        upcoming=upcoming,
        all=all_open,
        completed=completed,
    )


async def list_todos_page(
    db: AsyncSession,
    tenant_id: str,
    view: str = "all",
    list_id: str | None = None,
    priority: str | None = None,
    tag: str | None = None,
    q: str | None = None,
    include_completed: bool = False,
    overdue_only: bool = False,
    due_from: date | None = None,
    due_to: date | None = None,
    today: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> TodoPageOut:
    if due_from is not None and due_to is not None and due_from > due_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="due_from 不能晚于 due_to",
        )

    ref_today = _today_date(today)
    counts = await compute_view_counts(db, tenant_id, ref_today)

    conditions = [TodoItem.tenant_id == tenant_id, TodoItem.deleted_at.is_(None)]
    if list_id:
        conditions.append(TodoItem.list_id == list_id)

    if view == "inbox":
        conditions.append(TodoItem.is_completed.is_(False))
        conditions.append(TodoItem.list_id.is_(None))
    elif view == "today":
        conditions.append(TodoItem.is_completed.is_(False))
        conditions.append(TodoItem.due_date.is_not(None))
        conditions.append(TodoItem.due_date <= ref_today)
    elif view == "upcoming":
        conditions.append(TodoItem.is_completed.is_(False))
        conditions.append(TodoItem.due_date.is_not(None))
        conditions.append(TodoItem.due_date > ref_today)
    elif view == "completed":
        conditions.append(TodoItem.is_completed.is_(True))
    else:
        # "all" active open todos (combinable with list_id and include_completed)
        if not include_completed:
            conditions.append(TodoItem.is_completed.is_(False))

    if overdue_only:
        conditions.append(TodoItem.is_completed.is_(False))
        conditions.append(TodoItem.due_date.is_not(None))
        conditions.append(TodoItem.due_date < ref_today)
    if due_from is not None:
        conditions.append(TodoItem.due_date.is_not(None))
        conditions.append(TodoItem.due_date >= due_from)
    if due_to is not None:
        conditions.append(TodoItem.due_date.is_not(None))
        conditions.append(TodoItem.due_date <= due_to)

    if priority in ("low", "medium", "high"):
        conditions.append(TodoItem.priority == priority)

    priority_rank = case(
        (TodoItem.priority == "high", 0),
        (TodoItem.priority == "medium", 1),
        else_=2,
    )
    due_null_last = case((TodoItem.due_date.is_(None), 1), else_=0)

    if view == "completed":
        order_by = (desc(TodoItem.completed_at), desc(TodoItem.updated_at), TodoItem.id)
    else:
        order_by = (
            asc(TodoItem.is_completed),
            asc(due_null_last),
            asc(TodoItem.due_date),
            asc(priority_rank),
            desc(TodoItem.updated_at),
            TodoItem.id,
        )

    has_text_filter = bool((tag and tag.strip()) or (q and q.strip()))
    if not has_text_filter:
        total_res = await db.execute(select(func.count()).select_from(TodoItem).where(*conditions))
        total = int(total_res.scalar_one() or 0)

        rows_res = await db.execute(
            select(TodoItem).where(*conditions).order_by(*order_by).limit(limit).offset(offset)
        )
        sliced = list(rows_res.scalars().all())
        sub_map = await _load_subtasks_map(db, tenant_id, [t.id for t in sliced])
        list_name_map = await _load_list_names_map(
            db, tenant_id, [t.list_id for t in sliced if t.list_id]
        )
        items = [
            to_todo_out(
                t,
                sub_map.get(t.id, []),
                ref_today,
                list_name=list_name_map.get(t.list_id) if t.list_id else None,
            )
            for t in sliced
        ]
        return TodoPageOut(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            has_more=(offset + len(items)) < total,
            counts=counts,
        )

    all_rows = list((await db.execute(select(TodoItem).where(*conditions).order_by(*order_by))).scalars().all())
    sub_map = await _load_subtasks_map(db, tenant_id, [t.id for t in all_rows])

    tl = tag.strip().lower() if tag and tag.strip() else None
    ql = q.strip().lower() if q and q.strip() else None

    filtered: list[TodoItem] = []
    for item in all_rows:
        if tl and not any(t.lower() == tl for t in (item.tags or [])):
            continue
        if ql:
            subs = sub_map.get(item.id, [])
            hit = (
                ql in item.title.lower()
                or ql in (item.description or "").lower()
                or any(ql in t.lower() for t in (item.tags or []))
                or any(ql in s.title.lower() for s in subs)
            )
            if not hit:
                continue
        filtered.append(item)

    total = len(filtered)
    sliced = filtered[offset : offset + limit]
    list_name_map = await _load_list_names_map(
        db, tenant_id, [t.list_id for t in sliced if t.list_id]
    )
    items = [
        to_todo_out(
            t,
            sub_map.get(t.id, []),
            ref_today,
            list_name=list_name_map.get(t.list_id) if t.list_id else None,
        )
        for t in sliced
    ]
    return TodoPageOut(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
        counts=counts,
    )


async def get_todo(
    db: AsyncSession, tenant_id: str, todo_id: str, today: date | None = None
) -> TodoOut:
    res = await db.execute(
        select(TodoItem).where(
            TodoItem.id == todo_id,
            TodoItem.tenant_id == tenant_id,
            TodoItem.deleted_at.is_(None),
        )
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="待办不存在")
    sub_map = await _load_subtasks_map(db, tenant_id, [item.id])
    list_name_map = (
        await _load_list_names_map(db, tenant_id, [item.list_id]) if item.list_id else {}
    )
    return to_todo_out(
        item,
        sub_map.get(item.id, []),
        today,
        list_name=list_name_map.get(item.list_id) if item.list_id else None,
    )


async def create_todo(db: AsyncSession, actor: ActorContext, data: TodoCreate) -> TodoOut:
    list_name: str | None = None
    if data.list_id:
        lst = await _ensure_list_exists(db, actor.tenant_id, data.list_id)
        list_name = lst.name
    await _validate_linked_note(db, actor.tenant_id, data.linked_note_id)

    item = TodoItem(
        tenant_id=actor.tenant_id,
        list_id=data.list_id,
        title=data.title.strip(),
        description=data.description.strip() if data.description else "",
        is_completed=False,
        completed_at=None,
        priority=data.priority,
        due_date=data.due_date,
        tags=normalize_tags(data.tags),
        linked_note_id=data.linked_note_id,
        source_type=actor.source_type,
        source_label=actor.source_label,
        source_key_id=actor.api_key_id,
    )
    db.add(item)
    await db.flush()

    created_subs: list[TodoSubtask] = []
    for idx, raw_sub in enumerate(data.subtasks or []):
        sub_title = raw_sub.strip()
        if not sub_title:
            continue
        sub = TodoSubtask(
            tenant_id=actor.tenant_id,
            todo_id=item.id,
            title=sub_title,
            is_completed=False,
            sort_order=idx,
        )
        db.add(sub)
        created_subs.append(sub)

    await record_audit(
        db, actor, "create_todo", "todo", item.id, f"新建待办「{item.title}」"
    )
    await db.commit()
    await db.refresh(item)
    for sub in created_subs:
        await db.refresh(sub)
    return to_todo_out(item, created_subs, list_name=list_name)


async def update_todo(
    db: AsyncSession, actor: ActorContext, todo_id: str, data: TodoUpdate
) -> TodoOut:
    res = await db.execute(
        select(TodoItem).where(
            TodoItem.id == todo_id,
            TodoItem.tenant_id == actor.tenant_id,
            TodoItem.deleted_at.is_(None),
        )
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="待办不存在")

    fields_set = data.model_fields_set
    if "list_id" in fields_set:
        if data.list_id is not None:
            await _ensure_list_exists(db, actor.tenant_id, data.list_id)
        item.list_id = data.list_id
    if "linked_note_id" in fields_set:
        await _validate_linked_note(db, actor.tenant_id, data.linked_note_id)
        item.linked_note_id = data.linked_note_id
    if "title" in fields_set and data.title is not None:
        item.title = data.title.strip()
    if "description" in fields_set and data.description is not None:
        item.description = data.description.strip()
    if "priority" in fields_set and data.priority is not None:
        item.priority = data.priority
    if "due_date" in fields_set:
        item.due_date = data.due_date
    if "tags" in fields_set and data.tags is not None:
        item.tags = normalize_tags(data.tags)
    if "sort_order" in fields_set and data.sort_order is not None:
        item.sort_order = data.sort_order
    if "is_completed" in fields_set and data.is_completed is not None:
        if data.is_completed and not item.is_completed:
            item.is_completed = True
            item.completed_at = utcnow()
        elif not data.is_completed and item.is_completed:
            item.is_completed = False
            item.completed_at = None

    item.updated_at = utcnow()
    action = "complete_todo" if ("is_completed" in fields_set and item.is_completed) else "update_todo"
    summary = (
        f"完成待办「{item.title}」"
        if action == "complete_todo"
        else f"更新待办「{item.title}」"
    )
    await record_audit(db, actor, action, "todo", item.id, summary)
    await db.commit()
    await db.refresh(item)
    sub_map = await _load_subtasks_map(db, actor.tenant_id, [item.id])
    list_name_map = (
        await _load_list_names_map(db, actor.tenant_id, [item.list_id]) if item.list_id else {}
    )
    return to_todo_out(
        item,
        sub_map.get(item.id, []),
        list_name=list_name_map.get(item.list_id) if item.list_id else None,
    )


async def soft_delete_todo(db: AsyncSession, actor: ActorContext, todo_id: str) -> None:
    res = await db.execute(
        select(TodoItem).where(
            TodoItem.id == todo_id,
            TodoItem.tenant_id == actor.tenant_id,
            TodoItem.deleted_at.is_(None),
        )
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="待办不存在")
    item.deleted_at = utcnow()
    await record_audit(db, actor, "delete_todo", "todo", item.id, f"软删除待办「{item.title}」")
    await db.commit()


# ---------------------------------------------------------------------------
# Subtasks
# ---------------------------------------------------------------------------


async def _ensure_todo_exists(db: AsyncSession, tenant_id: str, todo_id: str) -> TodoItem:
    res = await db.execute(
        select(TodoItem).where(
            TodoItem.id == todo_id,
            TodoItem.tenant_id == tenant_id,
            TodoItem.deleted_at.is_(None),
        )
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="待办不存在")
    return item


async def create_subtask(
    db: AsyncSession, actor: ActorContext, todo_id: str, data: TodoSubtaskCreate
) -> TodoSubtaskOut:
    todo = await _ensure_todo_exists(db, actor.tenant_id, todo_id)
    if data.sort_order is None:
        cnt_res = await db.execute(
            select(func.count(TodoSubtask.id)).where(
                TodoSubtask.tenant_id == actor.tenant_id, TodoSubtask.todo_id == todo_id
            )
        )
        next_order = int(cnt_res.scalar_one() or 0)
    else:
        next_order = data.sort_order

    sub = TodoSubtask(
        tenant_id=actor.tenant_id,
        todo_id=todo.id,
        title=data.title.strip(),
        is_completed=False,
        sort_order=next_order,
    )
    db.add(sub)
    todo.updated_at = utcnow()
    await record_audit(
        db, actor, "update_todo", "todo", todo.id, f"为待办「{todo.title}」添加子任务「{sub.title}」"
    )
    await db.commit()
    await db.refresh(sub)
    return to_subtask_out(sub)


async def create_subtasks_batch(
    db: AsyncSession, actor: ActorContext, todo_id: str, titles: list[str]
) -> list[TodoSubtaskOut]:
    cleaned_titles = [t.strip() for t in titles if isinstance(t, str) and t.strip()]
    if not cleaned_titles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="至少提供一个非空子任务标题",
        )
    for t in cleaned_titles:
        if len(t) > 255:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="子任务标题长度不能超过 255 个字符",
            )

    todo = await _ensure_todo_exists(db, actor.tenant_id, todo_id)
    max_res = await db.execute(
        select(func.max(TodoSubtask.sort_order)).where(
            TodoSubtask.tenant_id == actor.tenant_id, TodoSubtask.todo_id == todo_id
        )
    )
    max_order = max_res.scalar_one()
    start_order = 0 if max_order is None else int(max_order) + 1

    created: list[TodoSubtask] = []
    for offset, sub_title in enumerate(cleaned_titles):
        sub = TodoSubtask(
            tenant_id=actor.tenant_id,
            todo_id=todo.id,
            title=sub_title,
            is_completed=False,
            sort_order=start_order + offset,
        )
        db.add(sub)
        created.append(sub)

    todo.updated_at = utcnow()
    await record_audit(
        db,
        actor,
        "update_todo",
        "todo",
        todo.id,
        f"为待办「{todo.title}」批量添加 {len(created)} 条子任务",
    )
    await db.commit()
    for sub in created:
        await db.refresh(sub)
    return [to_subtask_out(sub) for sub in created]


async def update_subtask(
    db: AsyncSession,
    actor: ActorContext,
    todo_id: str,
    subtask_id: str,
    data: TodoSubtaskUpdate,
) -> TodoSubtaskOut:
    todo = await _ensure_todo_exists(db, actor.tenant_id, todo_id)
    res = await db.execute(
        select(TodoSubtask).where(
            TodoSubtask.id == subtask_id,
            TodoSubtask.todo_id == todo.id,
            TodoSubtask.tenant_id == actor.tenant_id,
        )
    )
    sub = res.scalar_one_or_none()
    if sub is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="子任务不存在")

    fields_set = data.model_fields_set
    if "title" in fields_set and data.title is not None:
        sub.title = data.title.strip()
    if "is_completed" in fields_set and data.is_completed is not None:
        sub.is_completed = data.is_completed
    if "sort_order" in fields_set and data.sort_order is not None:
        sub.sort_order = data.sort_order

    now = utcnow()
    sub.updated_at = now
    todo.updated_at = now
    await record_audit(
        db, actor, "update_todo", "todo", todo.id, f"更新待办「{todo.title}」的子任务「{sub.title}」"
    )
    await db.commit()
    await db.refresh(sub)
    return to_subtask_out(sub)


async def create_subtasks_batch(
    db: AsyncSession, actor: ActorContext, todo_id: str, titles: list[str]
) -> list[TodoSubtaskOut]:
    cleaned_titles = [t.strip() for t in titles if isinstance(t, str) and t.strip()]
    if not cleaned_titles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="至少提供一个非空子任务标题",
        )
    for t in cleaned_titles:
        if len(t) > 255:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="子任务标题长度不能超过 255 个字符",
            )

    todo = await _ensure_todo_exists(db, actor.tenant_id, todo_id)
    max_res = await db.execute(
        select(func.max(TodoSubtask.sort_order)).where(
            TodoSubtask.tenant_id == actor.tenant_id, TodoSubtask.todo_id == todo_id
        )
    )
    max_order = max_res.scalar_one()
    start_order = 0 if max_order is None else int(max_order) + 1

    created: list[TodoSubtask] = []
    for offset, sub_title in enumerate(cleaned_titles):
        sub = TodoSubtask(
            tenant_id=actor.tenant_id,
            todo_id=todo.id,
            title=sub_title,
            is_completed=False,
            sort_order=start_order + offset,
        )
        db.add(sub)
        created.append(sub)

    todo.updated_at = utcnow()
    await record_audit(
        db,
        actor,
        "update_todo",
        "todo",
        todo.id,
        f"为待办「{todo.title}」批量添加 {len(created)} 条子任务",
    )
    await db.commit()
    for sub in created:
        await db.refresh(sub)
    return [to_subtask_out(sub) for sub in created]


async def delete_subtask(
    db: AsyncSession, actor: ActorContext, todo_id: str, subtask_id: str
) -> None:
    todo = await _ensure_todo_exists(db, actor.tenant_id, todo_id)
    res = await db.execute(
        select(TodoSubtask).where(
            TodoSubtask.id == subtask_id,
            TodoSubtask.todo_id == todo.id,
            TodoSubtask.tenant_id == actor.tenant_id,
        )
    )
    sub = res.scalar_one_or_none()
    if sub is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="子任务不存在")
    sub_title = sub.title
    await db.delete(sub)
    todo.updated_at = utcnow()
    await record_audit(
        db, actor, "update_todo", "todo", todo.id, f"删除待办「{todo.title}」的子任务「{sub_title}」"
    )
    await db.commit()
