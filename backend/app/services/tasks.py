from __future__ import annotations

import re
from collections import defaultdict
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.models.models import Note, TaskColumn, TaskItem, TaskProject, TaskSubtask
from app.schemas.tasks import (
    DEFAULT_TASK_COLUMNS,
    TaskBoardLaneOut,
    TaskBoardOut,
    TaskColumnInput,
    TaskColumnOut,
    TaskColumnUpdate,
    TaskCreate,
    TaskMoveRequest,
    TaskOut,
    TaskPageOut,
    TaskProjectCreate,
    TaskProjectOut,
    TaskProjectUpdate,
    TaskSubtaskCreate,
    TaskSubtaskOut,
    TaskSubtaskUpdate,
    TaskUpdate,
)
from app.services.audit import ActorContext, record_audit
from app.services.notes import normalize_tags


def _today_date(today: date | None = None) -> date:
    return today or utcnow().date()


_ISSUE_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9]{1,9})-(\d+)$")


def _derive_project_key(name: str, existing_keys: set[str]) -> str:
    ascii_letters = re.findall(r"[A-Za-z0-9]+", name.upper())
    base = ""
    if ascii_letters:
        if len(ascii_letters) >= 2:
            base = "".join(part[0] for part in ascii_letters[:4])
        else:
            base = ascii_letters[0][:4]
    base = re.sub(r"[^A-Z0-9]", "", base)
    if not base or not base[0].isalpha():
        base = "PRJ"
    if len(base) < 2:
        base = (base + "PJ")[:3]
    base = base[:8]

    candidate = base
    suffix = 2
    while candidate in existing_keys:
        candidate = f"{base[:7]}{suffix}"
        suffix += 1
    return candidate


def to_column_out(col: TaskColumn, task_count: int = 0) -> TaskColumnOut:
    return TaskColumnOut(
        id=col.id,
        project_id=col.project_id,
        name=col.name,
        category=col.category,  # type: ignore[arg-type]
        color=col.color,
        wip_limit=col.wip_limit,
        sort_order=col.sort_order,
        task_count=task_count,
        created_at=ensure_utc(col.created_at) or col.created_at,
        updated_at=ensure_utc(col.updated_at) or col.updated_at,
    )


def to_subtask_out(sub: TaskSubtask) -> TaskSubtaskOut:
    return TaskSubtaskOut(
        id=sub.id,
        task_id=sub.task_id,
        title=sub.title,
        status=sub.status,  # type: ignore[arg-type]
        is_completed=sub.is_completed,
        priority=sub.priority,  # type: ignore[arg-type]
        sort_order=sub.sort_order,
        created_at=ensure_utc(sub.created_at) or sub.created_at,
        updated_at=ensure_utc(sub.updated_at) or sub.updated_at,
    )


def to_task_out(
    item: TaskItem,
    project: TaskProject,
    column: TaskColumn,
    subtasks: list[TaskSubtask] | None = None,
    today: date | None = None,
) -> TaskOut:
    ref_today = _today_date(today)
    is_done = column.category == "done"
    is_overdue = bool(not is_done and item.due_date is not None and item.due_date < ref_today)
    return TaskOut(
        id=item.id,
        project_id=item.project_id,
        project_key=project.key,
        project_name=project.name,
        column_id=item.column_id,
        column_name=column.name,
        column_category=column.category,  # type: ignore[arg-type]
        issue_number=item.issue_number,
        issue_key=f"{project.key}-{item.issue_number}",
        issue_type=item.issue_type,  # type: ignore[arg-type]
        title=item.title,
        description=item.description,
        priority=item.priority,  # type: ignore[arg-type]
        due_date=item.due_date,
        is_overdue=is_overdue,
        is_completed=is_done,
        completed_at=ensure_utc(item.completed_at),
        tags=list(item.tags or []),
        linked_note_id=item.linked_note_id,
        source_type=item.source_type,
        source_label=item.source_label,
        sort_order=item.sort_order,
        subtasks=[to_subtask_out(s) for s in (subtasks or [])],
        created_at=ensure_utc(item.created_at) or item.created_at,
        updated_at=ensure_utc(item.updated_at) or item.updated_at,
    )


async def _ensure_project_exists(
    db: AsyncSession, tenant_id: str, project_id_or_key: str
) -> TaskProject:
    cleaned = project_id_or_key.strip()
    res = await db.execute(
        select(TaskProject).where(
            TaskProject.id == cleaned,
            TaskProject.tenant_id == tenant_id,
            TaskProject.deleted_at.is_(None),
        )
    )
    project = res.scalar_one_or_none()
    if project is None and cleaned:
        res_by_key = await db.execute(
            select(TaskProject).where(
                func.upper(TaskProject.key) == cleaned.upper(),
                TaskProject.tenant_id == tenant_id,
                TaskProject.deleted_at.is_(None),
            )
        )
        project = res_by_key.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务项目不存在")
    return project


async def _load_project_columns(
    db: AsyncSession, tenant_id: str, project_id: str
) -> list[TaskColumn]:
    res = await db.execute(
        select(TaskColumn)
        .where(TaskColumn.tenant_id == tenant_id, TaskColumn.project_id == project_id)
        .order_by(asc(TaskColumn.sort_order), asc(TaskColumn.created_at), TaskColumn.id)
    )
    return list(res.scalars().all())


async def _ensure_column_exists(
    db: AsyncSession, tenant_id: str, project_id: str, column_id_or_name: str
) -> TaskColumn:
    cleaned = column_id_or_name.strip()
    res = await db.execute(
        select(TaskColumn).where(
            TaskColumn.id == cleaned,
            TaskColumn.tenant_id == tenant_id,
            TaskColumn.project_id == project_id,
        )
    )
    col = res.scalar_one_or_none()
    if col is None and cleaned:
        res_by_name = await db.execute(
            select(TaskColumn)
            .where(
                func.lower(TaskColumn.name) == cleaned.lower(),
                TaskColumn.tenant_id == tenant_id,
                TaskColumn.project_id == project_id,
            )
            .order_by(asc(TaskColumn.sort_order), TaskColumn.id)
        )
        col = res_by_name.scalars().first()
    if col is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="状态泳道不存在")
    return col


def _match_column_in_list(cols: list[TaskColumn], column_id_or_name: str) -> TaskColumn | None:
    cleaned = column_id_or_name.strip()
    for c in cols:
        if c.id == cleaned:
            return c
    lowered = cleaned.lower()
    for c in cols:
        if c.name.strip().lower() == lowered:
            return c
    return None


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
    db: AsyncSession, tenant_id: str, task_ids: list[str]
) -> dict[str, list[TaskSubtask]]:
    if not task_ids:
        return {}
    res = await db.execute(
        select(TaskSubtask)
        .where(TaskSubtask.tenant_id == tenant_id, TaskSubtask.task_id.in_(task_ids))
        .order_by(asc(TaskSubtask.sort_order), asc(TaskSubtask.created_at), TaskSubtask.id)
    )
    grouped: dict[str, list[TaskSubtask]] = defaultdict(list)
    for sub in res.scalars().all():
        grouped[sub.task_id].append(sub)
    return grouped


# ---------------------------------------------------------------------------
# Projects & Swimlane Columns
# ---------------------------------------------------------------------------


async def list_projects(db: AsyncSession, tenant_id: str) -> list[TaskProjectOut]:
    proj_res = await db.execute(
        select(TaskProject)
        .where(TaskProject.tenant_id == tenant_id, TaskProject.deleted_at.is_(None))
        .order_by(asc(TaskProject.sort_order), asc(TaskProject.created_at), TaskProject.id)
    )
    projects = list(proj_res.scalars().all())
    if not projects:
        return []

    project_ids = [p.id for p in projects]
    cols_res = await db.execute(
        select(TaskColumn)
        .where(TaskColumn.tenant_id == tenant_id, TaskColumn.project_id.in_(project_ids))
        .order_by(asc(TaskColumn.sort_order), asc(TaskColumn.created_at), TaskColumn.id)
    )
    cols_by_project: dict[str, list[TaskColumn]] = defaultdict(list)
    col_category_map: dict[str, str] = {}
    for col in cols_res.scalars().all():
        cols_by_project[col.project_id].append(col)
        col_category_map[col.id] = col.category

    counts_res = await db.execute(
        select(TaskItem.project_id, TaskItem.column_id, func.count(TaskItem.id))
        .where(
            TaskItem.tenant_id == tenant_id,
            TaskItem.project_id.in_(project_ids),
            TaskItem.deleted_at.is_(None),
        )
        .group_by(TaskItem.project_id, TaskItem.column_id)
    )
    col_counts: dict[str, int] = defaultdict(int)
    proj_total: dict[str, int] = defaultdict(int)
    proj_open: dict[str, int] = defaultdict(int)
    for pid, cid, cnt in counts_res.all():
        c = int(cnt or 0)
        col_counts[cid] += c
        proj_total[pid] += c
        if col_category_map.get(cid) != "done":
            proj_open[pid] += c

    result: list[TaskProjectOut] = []
    for p in projects:
        p_cols = [to_column_out(col, col_counts.get(col.id, 0)) for col in cols_by_project[p.id]]
        result.append(
            TaskProjectOut(
                id=p.id,
                key=p.key,
                name=p.name,
                description=p.description,
                color=p.color,
                sort_order=p.sort_order,
                open_count=proj_open.get(p.id, 0),
                total_count=proj_total.get(p.id, 0),
                columns=p_cols,
                created_at=ensure_utc(p.created_at) or p.created_at,
                updated_at=ensure_utc(p.updated_at) or p.updated_at,
            )
        )
    return result


async def create_project(
    db: AsyncSession, actor: ActorContext, data: TaskProjectCreate
) -> TaskProjectOut:
    existing_keys_res = await db.execute(
        select(TaskProject.key).where(
            TaskProject.tenant_id == actor.tenant_id, TaskProject.deleted_at.is_(None)
        )
    )
    existing_keys = {k.upper() for k in existing_keys_res.scalars().all()}

    if data.key:
        if data.key in existing_keys:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"项目标识 Key「{data.key}」已存在，请换一个",
            )
        proj_key = data.key
    else:
        proj_key = _derive_project_key(data.name, existing_keys)

    project = TaskProject(
        tenant_id=actor.tenant_id,
        key=proj_key,
        name=data.name.strip(),
        description=data.description.strip() if data.description else "",
        color=data.color,
        next_issue_number=1,
        sort_order=data.sort_order,
    )
    db.add(project)
    await db.flush()

    col_specs = data.columns if data.columns else None
    created_cols: list[TaskColumn] = []
    if col_specs:
        for idx, spec in enumerate(col_specs):
            col = TaskColumn(
                tenant_id=actor.tenant_id,
                project_id=project.id,
                name=spec.name.strip(),
                category=spec.category,
                color=spec.color,
                wip_limit=spec.wip_limit,
                sort_order=spec.sort_order if spec.sort_order is not None else idx,
            )
            db.add(col)
            created_cols.append(col)
    else:
        for idx, default_col in enumerate(DEFAULT_TASK_COLUMNS):
            col = TaskColumn(
                tenant_id=actor.tenant_id,
                project_id=project.id,
                name=str(default_col["name"]),
                category=str(default_col["category"]),
                color=str(default_col["color"]),
                wip_limit=None,
                sort_order=idx,
            )
            db.add(col)
            created_cols.append(col)

    await record_audit(
        db,
        actor,
        "create_task_project",
        "task_project",
        project.id,
        f"创建任务项目「{project.name}」({project.key})",
    )
    await db.commit()
    await db.refresh(project)
    for col in created_cols:
        await db.refresh(col)

    return TaskProjectOut(
        id=project.id,
        key=project.key,
        name=project.name,
        description=project.description,
        color=project.color,
        sort_order=project.sort_order,
        open_count=0,
        total_count=0,
        columns=[to_column_out(col, 0) for col in created_cols],
        created_at=ensure_utc(project.created_at) or project.created_at,
        updated_at=ensure_utc(project.updated_at) or project.updated_at,
    )


async def update_project(
    db: AsyncSession, actor: ActorContext, project_id: str, data: TaskProjectUpdate
) -> TaskProjectOut:
    project = await _ensure_project_exists(db, actor.tenant_id, project_id)
    fields_set = data.model_fields_set

    if "key" in fields_set and data.key is not None and data.key != project.key:
        dup_res = await db.execute(
            select(TaskProject.id).where(
                TaskProject.tenant_id == actor.tenant_id,
                TaskProject.key == data.key,
                TaskProject.id != project.id,
                TaskProject.deleted_at.is_(None),
            )
        )
        if dup_res.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"项目标识 Key「{data.key}」已存在",
            )
        project.key = data.key
    if "name" in fields_set and data.name is not None:
        project.name = data.name.strip()
    if "description" in fields_set and data.description is not None:
        project.description = data.description.strip()
    if "color" in fields_set:
        project.color = data.color
    if "sort_order" in fields_set and data.sort_order is not None:
        project.sort_order = data.sort_order

    project.updated_at = utcnow()
    await record_audit(
        db,
        actor,
        "update_task_project",
        "task_project",
        project.id,
        f"更新任务项目「{project.name}」({project.key})",
    )
    await db.commit()

    all_projects = await list_projects(db, actor.tenant_id)
    for p in all_projects:
        if p.id == project.id:
            return p
    raise HTTPException(status_code=404, detail="任务项目不存在")


async def delete_project(db: AsyncSession, actor: ActorContext, project_id: str) -> None:
    project = await _ensure_project_exists(db, actor.tenant_id, project_id)
    now = utcnow()
    project.deleted_at = now

    tasks_res = await db.execute(
        select(TaskItem).where(
            TaskItem.tenant_id == actor.tenant_id,
            TaskItem.project_id == project.id,
            TaskItem.deleted_at.is_(None),
        )
    )
    for t in tasks_res.scalars().all():
        t.deleted_at = now

    await record_audit(
        db,
        actor,
        "delete_task_project",
        "task_project",
        project.id,
        f"软删除任务项目「{project.name}」({project.key})",
    )
    await db.commit()


async def create_column(
    db: AsyncSession, actor: ActorContext, project_id: str, data: TaskColumnInput
) -> TaskColumnOut:
    project = await _ensure_project_exists(db, actor.tenant_id, project_id)
    if data.sort_order is None:
        max_res = await db.execute(
            select(func.max(TaskColumn.sort_order)).where(
                TaskColumn.tenant_id == actor.tenant_id, TaskColumn.project_id == project.id
            )
        )
        max_order = max_res.scalar_one()
        next_order = 0 if max_order is None else int(max_order) + 1
    else:
        next_order = data.sort_order

    col = TaskColumn(
        tenant_id=actor.tenant_id,
        project_id=project.id,
        name=data.name.strip(),
        category=data.category,
        color=data.color or "slate",
        wip_limit=data.wip_limit,
        sort_order=next_order,
    )
    db.add(col)
    await record_audit(
        db,
        actor,
        "update_task_project",
        "task_project",
        project.id,
        f"为项目「{project.name}」新增状态泳道「{col.name}」",
    )
    await db.commit()
    await db.refresh(col)
    return to_column_out(col, 0)


async def update_column(
    db: AsyncSession,
    actor: ActorContext,
    project_id: str,
    column_id: str,
    data: TaskColumnUpdate,
) -> TaskColumnOut:
    project = await _ensure_project_exists(db, actor.tenant_id, project_id)
    col = await _ensure_column_exists(db, actor.tenant_id, project.id, column_id)
    fields_set = data.model_fields_set
    prev_category = col.category

    if "name" in fields_set and data.name is not None:
        col.name = data.name.strip()
    if "category" in fields_set and data.category is not None:
        col.category = data.category
    if "color" in fields_set:
        col.color = data.color
    if "wip_limit" in fields_set:
        col.wip_limit = data.wip_limit
    if "sort_order" in fields_set and data.sort_order is not None:
        col.sort_order = data.sort_order

    now = utcnow()
    col.updated_at = now

    # Keep completed_at consistent when toggling a lane into/out of "done" category
    if prev_category != col.category:
        tasks_res = await db.execute(
            select(TaskItem).where(
                TaskItem.tenant_id == actor.tenant_id,
                TaskItem.column_id == col.id,
                TaskItem.deleted_at.is_(None),
            )
        )
        for item in tasks_res.scalars().all():
            if col.category == "done" and item.completed_at is None:
                item.completed_at = now
            elif col.category != "done" and item.completed_at is not None:
                item.completed_at = None

    await record_audit(
        db,
        actor,
        "update_task_project",
        "task_project",
        project.id,
        f"更新项目「{project.name}」的泳道「{col.name}」",
    )
    await db.commit()
    await db.refresh(col)

    cnt_res = await db.execute(
        select(func.count(TaskItem.id)).where(
            TaskItem.tenant_id == actor.tenant_id,
            TaskItem.column_id == col.id,
            TaskItem.deleted_at.is_(None),
        )
    )
    return to_column_out(col, int(cnt_res.scalar_one() or 0))


async def reorder_columns(
    db: AsyncSession, actor: ActorContext, project_id: str, column_ids: list[str]
) -> list[TaskColumnOut]:
    project = await _ensure_project_exists(db, actor.tenant_id, project_id)
    cols = await _load_project_columns(db, actor.tenant_id, project.id)
    col_map = {c.id: c for c in cols}
    seen: list[str] = []
    for raw_cid in column_ids:
        matched = _match_column_in_list(cols, raw_cid)
        if matched and matched.id not in seen:
            seen.append(matched.id)
    for col in cols:
        if col.id not in seen:
            seen.append(col.id)

    now = utcnow()
    for idx, cid in enumerate(seen):
        col_map[cid].sort_order = idx
        col_map[cid].updated_at = now

    await record_audit(
        db,
        actor,
        "update_task_project",
        "task_project",
        project.id,
        f"调整项目「{project.name}」泳道顺序",
    )
    await db.commit()

    all_projects = await list_projects(db, actor.tenant_id)
    for p in all_projects:
        if p.id == project.id:
            return p.columns
    return []


async def delete_column(
    db: AsyncSession,
    actor: ActorContext,
    project_id: str,
    column_id: str,
    target_column_id: str | None = None,
) -> None:
    project = await _ensure_project_exists(db, actor.tenant_id, project_id)
    cols = await _load_project_columns(db, actor.tenant_id, project.id)
    col = _match_column_in_list(cols, column_id)
    if col is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="状态泳道不存在")

    remaining = [c for c in cols if c.id != col.id]
    if not remaining:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="项目至少需要保留一个状态泳道，无法删除最后一个泳道",
        )

    if target_column_id:
        target = _match_column_in_list(remaining, target_column_id)
        if target is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="目标迁移泳道不存在")
    else:
        target = remaining[0]

    now = utcnow()
    tasks_res = await db.execute(
        select(TaskItem).where(
            TaskItem.tenant_id == actor.tenant_id,
            TaskItem.column_id == col.id,
        )
    )
    for item in tasks_res.scalars().all():
        item.column_id = target.id
        if target.category == "done" and item.completed_at is None:
            item.completed_at = now
        elif target.category != "done" and item.completed_at is not None:
            item.completed_at = None

    col_name = col.name
    await db.delete(col)
    await record_audit(
        db,
        actor,
        "update_task_project",
        "task_project",
        project.id,
        f"删除项目「{project.name}」的泳道「{col_name}」（任务移至「{target.name}」）",
    )
    await db.commit()


# ---------------------------------------------------------------------------
# Board & Task Items
# ---------------------------------------------------------------------------


async def get_project_board(
    db: AsyncSession,
    tenant_id: str,
    project_id: str,
    issue_type: str | None = None,
    priority: str | None = None,
    tag: str | None = None,
    q: str | None = None,
    today: date | None = None,
) -> TaskBoardOut:
    ref_today = _today_date(today)
    project = await _ensure_project_exists(db, tenant_id, project_id)
    cols = await _load_project_columns(db, tenant_id, project.id)
    col_map = {c.id: c for c in cols}

    conditions = [
        TaskItem.tenant_id == tenant_id,
        TaskItem.project_id == project.id,
        TaskItem.deleted_at.is_(None),
    ]
    if issue_type in ("task", "story", "bug", "epic"):
        conditions.append(TaskItem.issue_type == issue_type)
    if priority in ("low", "medium", "high", "urgent"):
        conditions.append(TaskItem.priority == priority)

    rows_res = await db.execute(
        select(TaskItem)
        .where(*conditions)
        .order_by(asc(TaskItem.sort_order), desc(TaskItem.updated_at), TaskItem.id)
    )
    all_rows = list(rows_res.scalars().all())
    sub_map = await _load_subtasks_map(db, tenant_id, [t.id for t in all_rows])

    tl = tag.strip().lower() if tag and tag.strip() else None
    ql = q.strip().lower() if q and q.strip() else None

    tasks_by_col: dict[str, list[TaskOut]] = defaultdict(list)
    total_filtered = 0
    for item in all_rows:
        col = col_map.get(item.column_id)
        if col is None:
            continue
        if tl and not any(tg.lower() == tl for tg in (item.tags or [])):
            continue
        subs = sub_map.get(item.id, [])
        if ql:
            issue_key = f"{project.key}-{item.issue_number}".lower()
            hit = (
                ql in issue_key
                or ql in item.title.lower()
                or ql in (item.description or "").lower()
                or any(ql in tg.lower() for tg in (item.tags or []))
                or any(ql in s.title.lower() for s in subs)
            )
            if not hit:
                continue
        tasks_by_col[col.id].append(to_task_out(item, project, col, subs, ref_today))
        total_filtered += 1

    # Full counts for project metadata
    all_proj_counts_res = await db.execute(
        select(TaskItem.column_id, func.count(TaskItem.id))
        .where(
            TaskItem.tenant_id == tenant_id,
            TaskItem.project_id == project.id,
            TaskItem.deleted_at.is_(None),
        )
        .group_by(TaskItem.column_id)
    )
    raw_col_counts = {cid: int(cnt or 0) for cid, cnt in all_proj_counts_res.all()}
    total_proj = sum(raw_col_counts.values())
    open_proj = sum(
        cnt for cid, cnt in raw_col_counts.items() if col_map.get(cid) and col_map[cid].category != "done"
    )

    col_outs = [to_column_out(col, raw_col_counts.get(col.id, 0)) for col in cols]
    project_out = TaskProjectOut(
        id=project.id,
        key=project.key,
        name=project.name,
        description=project.description,
        color=project.color,
        sort_order=project.sort_order,
        open_count=open_proj,
        total_count=total_proj,
        columns=col_outs,
        created_at=ensure_utc(project.created_at) or project.created_at,
        updated_at=ensure_utc(project.updated_at) or project.updated_at,
    )

    lanes = [
        TaskBoardLaneOut(
            column=to_column_out(col, len(tasks_by_col.get(col.id, []))),
            tasks=tasks_by_col.get(col.id, []),
        )
        for col in cols
    ]
    return TaskBoardOut(project=project_out, lanes=lanes, total_tasks=total_filtered)


async def list_tasks_page(
    db: AsyncSession,
    tenant_id: str,
    project_id: str | None = None,
    column_id: str | None = None,
    category: str | None = None,
    issue_type: str | None = None,
    priority: str | None = None,
    tag: str | None = None,
    q: str | None = None,
    overdue_only: bool = False,
    due_from: date | None = None,
    due_to: date | None = None,
    today: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> TaskPageOut:
    if due_from is not None and due_to is not None and due_from > due_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="due_from 不能晚于 due_to"
        )
    ref_today = _today_date(today)

    # Load active projects & columns for tenant (project_id accepts UUID or project Key)
    proj_stmt = select(TaskProject).where(
        TaskProject.tenant_id == tenant_id, TaskProject.deleted_at.is_(None)
    )
    if project_id:
        cleaned_pid = project_id.strip()
        proj_stmt = proj_stmt.where(
            (TaskProject.id == cleaned_pid) | (func.upper(TaskProject.key) == cleaned_pid.upper())
        )
    projects = list((await db.execute(proj_stmt)).scalars().all())
    proj_map = {p.id: p for p in projects}
    if not proj_map:
        return TaskPageOut(items=[], total=0, limit=limit, offset=offset, has_more=False)

    col_stmt = select(TaskColumn).where(
        TaskColumn.tenant_id == tenant_id, TaskColumn.project_id.in_(list(proj_map.keys()))
    )
    cols = list((await db.execute(col_stmt)).scalars().all())
    col_map = {c.id: c for c in cols}

    conditions = [
        TaskItem.tenant_id == tenant_id,
        TaskItem.deleted_at.is_(None),
        TaskItem.project_id.in_(list(proj_map.keys())),
    ]
    if column_id:
        cleaned_cid = column_id.strip()
        matched_cids = [
            c.id for c in cols if c.id == cleaned_cid or c.name.strip().lower() == cleaned_cid.lower()
        ]
        if not matched_cids:
            return TaskPageOut(items=[], total=0, limit=limit, offset=offset, has_more=False)
        conditions.append(TaskItem.column_id.in_(matched_cids))
    if category in ("todo", "in_progress", "done"):
        matching_col_ids = [c.id for c in cols if c.category == category]
        if not matching_col_ids:
            return TaskPageOut(items=[], total=0, limit=limit, offset=offset, has_more=False)
        conditions.append(TaskItem.column_id.in_(matching_col_ids))
    if issue_type in ("task", "story", "bug", "epic"):
        conditions.append(TaskItem.issue_type == issue_type)
    if priority in ("low", "medium", "high", "urgent"):
        conditions.append(TaskItem.priority == priority)
    if overdue_only:
        open_col_ids = [c.id for c in cols if c.category != "done"]
        if not open_col_ids:
            return TaskPageOut(items=[], total=0, limit=limit, offset=offset, has_more=False)
        conditions.append(TaskItem.column_id.in_(open_col_ids))
        conditions.append(TaskItem.due_date.is_not(None))
        conditions.append(TaskItem.due_date < ref_today)
    if due_from is not None:
        conditions.append(TaskItem.due_date.is_not(None))
        conditions.append(TaskItem.due_date >= due_from)
    if due_to is not None:
        conditions.append(TaskItem.due_date.is_not(None))
        conditions.append(TaskItem.due_date <= due_to)

    all_rows = list(
        (
            await db.execute(
                select(TaskItem)
                .where(*conditions)
                .order_by(asc(TaskItem.sort_order), desc(TaskItem.updated_at), TaskItem.id)
            )
        )
        .scalars()
        .all()
    )
    sub_map = await _load_subtasks_map(db, tenant_id, [t.id for t in all_rows])

    tl = tag.strip().lower() if tag and tag.strip() else None
    ql = q.strip().lower() if q and q.strip() else None

    filtered: list[TaskItem] = []
    for item in all_rows:
        proj = proj_map.get(item.project_id)
        col = col_map.get(item.column_id)
        if proj is None or col is None:
            continue
        if tl and not any(tg.lower() == tl for tg in (item.tags or [])):
            continue
        if ql:
            subs = sub_map.get(item.id, [])
            issue_key = f"{proj.key}-{item.issue_number}".lower()
            hit = (
                ql in issue_key
                or ql in item.title.lower()
                or ql in (item.description or "").lower()
                or any(ql in tg.lower() for tg in (item.tags or []))
                or any(ql in s.title.lower() for s in subs)
            )
            if not hit:
                continue
        filtered.append(item)

    total = len(filtered)
    sliced = filtered[offset : offset + limit]
    items = [
        to_task_out(
            t,
            proj_map[t.project_id],
            col_map[t.column_id],
            sub_map.get(t.id, []),
            ref_today,
        )
        for t in sliced
    ]
    return TaskPageOut(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )


async def get_task(
    db: AsyncSession, tenant_id: str, task_id: str, today: date | None = None
) -> TaskOut:
    item = await _ensure_task_exists(db, tenant_id, task_id)
    project = await _ensure_project_exists(db, tenant_id, item.project_id)
    column = await _ensure_column_exists(db, tenant_id, project.id, item.column_id)
    sub_map = await _load_subtasks_map(db, tenant_id, [item.id])
    return to_task_out(item, project, column, sub_map.get(item.id, []), today)


async def create_task(db: AsyncSession, actor: ActorContext, data: TaskCreate) -> TaskOut:
    project = await _ensure_project_exists(db, actor.tenant_id, data.project_id)
    cols = await _load_project_columns(db, actor.tenant_id, project.id)
    if not cols:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="该项目暂无状态泳道")

    if data.column_id:
        column = _match_column_in_list(cols, data.column_id)
        if column is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="目标状态泳道不存在")
    else:
        column = cols[0]

    await _validate_linked_note(db, actor.tenant_id, data.linked_note_id)

    max_order_res = await db.execute(
        select(func.max(TaskItem.sort_order)).where(
            TaskItem.tenant_id == actor.tenant_id,
            TaskItem.column_id == column.id,
            TaskItem.deleted_at.is_(None),
        )
    )
    max_order = max_order_res.scalar_one()
    next_sort = 0 if max_order is None else int(max_order) + 1

    issue_number = int(project.next_issue_number or 1)
    project.next_issue_number = issue_number + 1
    now = utcnow()

    item = TaskItem(
        tenant_id=actor.tenant_id,
        project_id=project.id,
        column_id=column.id,
        issue_number=issue_number,
        issue_type=data.issue_type,
        title=data.title.strip(),
        description=data.description.strip() if data.description else "",
        priority=data.priority,
        due_date=data.due_date,
        tags=normalize_tags(data.tags),
        linked_note_id=data.linked_note_id,
        source_type=actor.source_type,
        source_label=actor.source_label,
        source_key_id=actor.api_key_id,
        sort_order=next_sort,
        completed_at=now if column.category == "done" else None,
    )
    db.add(item)
    await db.flush()

    created_subs: list[TaskSubtask] = []
    for idx, raw_sub in enumerate(data.subtasks or []):
        sub_title = raw_sub.strip()
        if not sub_title:
            continue
        sub = TaskSubtask(
            tenant_id=actor.tenant_id,
            task_id=item.id,
            title=sub_title,
            status="todo",
            is_completed=False,
            priority="medium",
            sort_order=idx,
        )
        db.add(sub)
        created_subs.append(sub)

    await record_audit(
        db,
        actor,
        "create_task",
        "task",
        item.id,
        f"新建任务 [{project.key}-{issue_number}]「{item.title}」",
    )
    await db.commit()
    await db.refresh(item)
    for sub in created_subs:
        await db.refresh(sub)
    return to_task_out(item, project, column, created_subs)


async def update_task(
    db: AsyncSession, actor: ActorContext, task_id: str, data: TaskUpdate
) -> TaskOut:
    item = await _ensure_task_exists(db, actor.tenant_id, task_id)
    project = await _ensure_project_exists(db, actor.tenant_id, item.project_id)
    column = await _ensure_column_exists(db, actor.tenant_id, project.id, item.column_id)
    fields_set = data.model_fields_set
    now = utcnow()

    if "column_id" in fields_set and data.column_id is not None and data.column_id.strip():
        new_col = await _ensure_column_exists(db, actor.tenant_id, project.id, data.column_id)
        if new_col.id != item.column_id:
            item.column_id = new_col.id
            column = new_col
            if new_col.category == "done" and item.completed_at is None:
                item.completed_at = now
            elif new_col.category != "done":
                item.completed_at = None

    if "linked_note_id" in fields_set:
        await _validate_linked_note(db, actor.tenant_id, data.linked_note_id)
        item.linked_note_id = data.linked_note_id
    if "issue_type" in fields_set and data.issue_type is not None:
        item.issue_type = data.issue_type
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

    item.updated_at = now
    await record_audit(
        db,
        actor,
        "update_task",
        "task",
        item.id,
        f"更新任务 [{project.key}-{item.issue_number}]「{item.title}」",
    )
    await db.commit()
    await db.refresh(item)
    sub_map = await _load_subtasks_map(db, actor.tenant_id, [item.id])
    return to_task_out(item, project, column, sub_map.get(item.id, []))


async def move_task(
    db: AsyncSession, actor: ActorContext, task_id: str, data: TaskMoveRequest
) -> TaskOut:
    item = await _ensure_task_exists(db, actor.tenant_id, task_id)
    project = await _ensure_project_exists(db, actor.tenant_id, item.project_id)
    target_col = await _ensure_column_exists(
        db, actor.tenant_id, project.id, data.target_column_id
    )
    source_col_id = item.column_id
    now = utcnow()

    # Load destination lane tasks excluding moving item
    dest_res = await db.execute(
        select(TaskItem)
        .where(
            TaskItem.tenant_id == actor.tenant_id,
            TaskItem.column_id == target_col.id,
            TaskItem.deleted_at.is_(None),
            TaskItem.id != item.id,
        )
        .order_by(asc(TaskItem.sort_order), desc(TaskItem.updated_at), TaskItem.id)
    )
    dest_items = list(dest_res.scalars().all())

    insert_at = (
        len(dest_items)
        if data.target_index is None
        else max(0, min(data.target_index, len(dest_items)))
    )
    dest_items.insert(insert_at, item)

    item.column_id = target_col.id
    if target_col.category == "done" and item.completed_at is None:
        item.completed_at = now
    elif target_col.category != "done":
        item.completed_at = None
    item.updated_at = now

    for idx, t in enumerate(dest_items):
        t.sort_order = idx

    # Re-pack source column sort orders if moved across lanes
    if source_col_id != target_col.id:
        src_res = await db.execute(
            select(TaskItem)
            .where(
                TaskItem.tenant_id == actor.tenant_id,
                TaskItem.column_id == source_col_id,
                TaskItem.deleted_at.is_(None),
                TaskItem.id != item.id,
            )
            .order_by(asc(TaskItem.sort_order), desc(TaskItem.updated_at), TaskItem.id)
        )
        for idx, t in enumerate(src_res.scalars().all()):
            t.sort_order = idx

    await record_audit(
        db,
        actor,
        "move_task",
        "task",
        item.id,
        f"将任务 [{project.key}-{item.issue_number}]「{item.title}」移动至泳道「{target_col.name}」",
    )
    await db.commit()
    await db.refresh(item)
    sub_map = await _load_subtasks_map(db, actor.tenant_id, [item.id])
    return to_task_out(item, project, target_col, sub_map.get(item.id, []))


async def soft_delete_task(db: AsyncSession, actor: ActorContext, task_id: str) -> None:
    item = await _ensure_task_exists(db, actor.tenant_id, task_id)
    item.deleted_at = utcnow()
    await record_audit(
        db, actor, "delete_task", "task", item.id, f"软删除任务「{item.title}」"
    )
    await db.commit()


# ---------------------------------------------------------------------------
# Task Subtasks
# ---------------------------------------------------------------------------


async def _ensure_task_exists(
    db: AsyncSession, tenant_id: str, task_id_or_key: str
) -> TaskItem:
    cleaned = task_id_or_key.strip()
    res = await db.execute(
        select(TaskItem).where(
            TaskItem.id == cleaned,
            TaskItem.tenant_id == tenant_id,
            TaskItem.deleted_at.is_(None),
        )
    )
    item = res.scalar_one_or_none()
    if item is None:
        match = _ISSUE_KEY_RE.match(cleaned)
        if match:
            proj_key, issue_num_str = match.group(1).upper(), match.group(2)
            res_by_key = await db.execute(
                select(TaskItem)
                .join(TaskProject, TaskItem.project_id == TaskProject.id)
                .where(
                    TaskItem.tenant_id == tenant_id,
                    TaskItem.deleted_at.is_(None),
                    TaskProject.tenant_id == tenant_id,
                    TaskProject.deleted_at.is_(None),
                    func.upper(TaskProject.key) == proj_key,
                    TaskItem.issue_number == int(issue_num_str),
                )
            )
            item = res_by_key.scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    return item


async def create_subtask(
    db: AsyncSession, actor: ActorContext, task_id: str, data: TaskSubtaskCreate
) -> TaskSubtaskOut:
    task = await _ensure_task_exists(db, actor.tenant_id, task_id)
    if data.sort_order is None:
        max_res = await db.execute(
            select(func.max(TaskSubtask.sort_order)).where(
                TaskSubtask.tenant_id == actor.tenant_id, TaskSubtask.task_id == task.id
            )
        )
        max_order = max_res.scalar_one()
        next_order = 0 if max_order is None else int(max_order) + 1
    else:
        next_order = data.sort_order

    sub = TaskSubtask(
        tenant_id=actor.tenant_id,
        task_id=task.id,
        title=data.title.strip(),
        status=data.status,
        is_completed=(data.status == "done"),
        priority=data.priority,
        sort_order=next_order,
    )
    db.add(sub)
    task.updated_at = utcnow()
    await record_audit(
        db, actor, "update_task", "task", task.id, f"为任务「{task.title}」添加子任务「{sub.title}」"
    )
    await db.commit()
    await db.refresh(sub)
    return to_subtask_out(sub)


async def create_subtasks_batch(
    db: AsyncSession, actor: ActorContext, task_id: str, titles: list[str]
) -> list[TaskSubtaskOut]:
    cleaned_titles = [t.strip() for t in titles if isinstance(t, str) and t.strip()]
    if not cleaned_titles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="至少提供一个非空子任务标题"
        )
    for t in cleaned_titles:
        if len(t) > 255:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="子任务标题长度不能超过 255 个字符"
            )

    task = await _ensure_task_exists(db, actor.tenant_id, task_id)
    max_res = await db.execute(
        select(func.max(TaskSubtask.sort_order)).where(
            TaskSubtask.tenant_id == actor.tenant_id, TaskSubtask.task_id == task.id
        )
    )
    max_order = max_res.scalar_one()
    start_order = 0 if max_order is None else int(max_order) + 1

    created: list[TaskSubtask] = []
    for offset, sub_title in enumerate(cleaned_titles):
        sub = TaskSubtask(
            tenant_id=actor.tenant_id,
            task_id=task.id,
            title=sub_title,
            status="todo",
            is_completed=False,
            priority="medium",
            sort_order=start_order + offset,
        )
        db.add(sub)
        created.append(sub)

    task.updated_at = utcnow()
    await record_audit(
        db,
        actor,
        "update_task",
        "task",
        task.id,
        f"为任务「{task.title}」批量添加 {len(created)} 条子任务",
    )
    await db.commit()
    for sub in created:
        await db.refresh(sub)
    return [to_subtask_out(sub) for sub in created]


async def update_subtask(
    db: AsyncSession,
    actor: ActorContext,
    task_id: str,
    subtask_id: str,
    data: TaskSubtaskUpdate,
) -> TaskSubtaskOut:
    task = await _ensure_task_exists(db, actor.tenant_id, task_id)
    res = await db.execute(
        select(TaskSubtask).where(
            TaskSubtask.id == subtask_id,
            TaskSubtask.task_id == task.id,
            TaskSubtask.tenant_id == actor.tenant_id,
        )
    )
    sub = res.scalar_one_or_none()
    if sub is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="子任务不存在")

    fields_set = data.model_fields_set
    if "title" in fields_set and data.title is not None:
        sub.title = data.title.strip()
    if "priority" in fields_set and data.priority is not None:
        sub.priority = data.priority
    if "sort_order" in fields_set and data.sort_order is not None:
        sub.sort_order = data.sort_order

    if "status" in fields_set and data.status is not None:
        sub.status = data.status
        sub.is_completed = data.status == "done"
    elif "is_completed" in fields_set and data.is_completed is not None:
        sub.is_completed = data.is_completed
        if data.is_completed:
            sub.status = "done"
        elif sub.status == "done":
            sub.status = "todo"

    now = utcnow()
    sub.updated_at = now
    task.updated_at = now
    await record_audit(
        db, actor, "update_task", "task", task.id, f"更新任务「{task.title}」的子任务「{sub.title}」"
    )
    await db.commit()
    await db.refresh(sub)
    return to_subtask_out(sub)


async def delete_subtask(
    db: AsyncSession, actor: ActorContext, task_id: str, subtask_id: str
) -> None:
    task = await _ensure_task_exists(db, actor.tenant_id, task_id)
    res = await db.execute(
        select(TaskSubtask).where(
            TaskSubtask.id == subtask_id,
            TaskSubtask.task_id == task.id,
            TaskSubtask.tenant_id == actor.tenant_id,
        )
    )
    sub = res.scalar_one_or_none()
    if sub is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="子任务不存在")
    sub_title = sub.title
    await db.delete(sub)
    task.updated_at = utcnow()
    await record_audit(
        db, actor, "update_task", "task", task.id, f"删除任务「{task.title}」的子任务「{sub_title}」"
    )
    await db.commit()
