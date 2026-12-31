from __future__ import annotations

import re
from collections import defaultdict
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.models.models import (
    ResourceCollaborator,
    TaskColumn,
    TaskItem,
    TaskProject,
    TaskSubtask,
)
from app.schemas.friends import AccessRole, UserBriefOut
from app.schemas.tasks import (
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
    plan_templates,
)
from app.services.audit import ActorContext, record_audit
from app.services.friends import (
    are_friends,
    get_shared_task_project_roles,
    load_collaborator_counts,
    load_user_briefs,
    resolve_note_access,
    resolve_task_project_access,
    role_at_least,
    validate_assignee_for_resource,
    visible_linked_notes,
)
from app.services.notes import normalize_tags
from app.services.storage import check_storage_quota, text_bytes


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
    *,
    owner: UserBriefOut | None = None,
    my_role: AccessRole = "owner",
    is_shared_with_me: bool = False,
    assignee: UserBriefOut | None = None,
    last_edited_by: UserBriefOut | None = None,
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
        owner=owner,
        my_role=my_role,
        is_shared_with_me=is_shared_with_me,
        assignee_user_id=item.assignee_user_id,
        assignee=assignee,
        last_edited_by=last_edited_by,
        source_type=item.source_type,
        source_label=item.source_label,
        sort_order=item.sort_order,
        subtasks=[to_subtask_out(s) for s in (subtasks or [])],
        created_at=ensure_utc(item.created_at) or item.created_at,
        updated_at=ensure_utc(item.updated_at) or item.updated_at,
    )


async def _load_project_columns(db: AsyncSession, project_id: str) -> list[TaskColumn]:
    res = await db.execute(
        select(TaskColumn)
        .where(TaskColumn.project_id == project_id, TaskColumn.deleted_at.is_(None))
        .order_by(asc(TaskColumn.sort_order), asc(TaskColumn.created_at), TaskColumn.id)
    )
    return list(res.scalars().all())


async def _ensure_column_exists(
    db: AsyncSession, project_id: str, column_id_or_name: str
) -> TaskColumn:
    cleaned = column_id_or_name.strip()
    res = await db.execute(
        select(TaskColumn).where(
            TaskColumn.id == cleaned,
            TaskColumn.project_id == project_id,
            TaskColumn.deleted_at.is_(None),
        )
    )
    col = res.scalar_one_or_none()
    if col is None and cleaned:
        res_by_name = await db.execute(
            select(TaskColumn)
            .where(
                func.lower(TaskColumn.name) == cleaned.lower(),
                TaskColumn.project_id == project_id,
                TaskColumn.deleted_at.is_(None),
            )
            .order_by(asc(TaskColumn.sort_order), TaskColumn.id)
        )
        col = res_by_name.scalars().first()
    if col is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="阶段不存在")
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


async def _validate_linked_note(db: AsyncSession, viewer_id: str, note_id: str | None) -> None:
    if not note_id:
        return
    try:
        await resolve_note_access(db, viewer_id, note_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="关联笔记不存在") from exc
        raise


async def _load_subtasks_map(db: AsyncSession, task_ids: list[str]) -> dict[str, list[TaskSubtask]]:
    if not task_ids:
        return {}
    res = await db.execute(
        select(TaskSubtask)
        .where(TaskSubtask.task_id.in_(task_ids), TaskSubtask.deleted_at.is_(None))
        .order_by(asc(TaskSubtask.sort_order), asc(TaskSubtask.created_at), TaskSubtask.id)
    )
    grouped: dict[str, list[TaskSubtask]] = defaultdict(list)
    for sub in res.scalars().all():
        grouped[sub.task_id].append(sub)
    return grouped


async def _resolve_task_access(
    db: AsyncSession, viewer_id: str, task_id_or_key: str
) -> tuple[TaskItem, TaskProject, AccessRole]:
    cleaned = task_id_or_key.strip()
    if not cleaned:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")

    # 1. Lookup by UUID
    item = (
        await db.execute(
            select(TaskItem).where(TaskItem.id == cleaned, TaskItem.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if item is not None:
        project, role = await resolve_task_project_access(db, viewer_id, item.project_id)
        return item, project, role

    # 2. Lookup by KEY-NUM
    match = _ISSUE_KEY_RE.match(cleaned)
    if match:
        proj_key, issue_num_str = match.group(1).upper(), match.group(2)
        issue_num = int(issue_num_str)
        # Prefer own project
        own_row = (
            await db.execute(
                select(TaskItem, TaskProject)
                .join(TaskProject, TaskItem.project_id == TaskProject.id)
                .where(
                    TaskItem.tenant_id == viewer_id,
                    TaskItem.deleted_at.is_(None),
                    TaskProject.tenant_id == viewer_id,
                    TaskProject.deleted_at.is_(None),
                    func.upper(TaskProject.key) == proj_key,
                    TaskItem.issue_number == issue_num,
                )
            )
        ).first()
        if own_row is not None:
            return own_row[0], own_row[1], "owner"

        shared_roles = await get_shared_task_project_roles(db, viewer_id)
        if shared_roles:
            shared_row = (
                await db.execute(
                    select(TaskItem, TaskProject)
                    .join(TaskProject, TaskItem.project_id == TaskProject.id)
                    .where(
                        TaskItem.deleted_at.is_(None),
                        TaskProject.id.in_(list(shared_roles.keys())),
                        TaskProject.deleted_at.is_(None),
                        func.upper(TaskProject.key) == proj_key,
                        TaskItem.issue_number == issue_num,
                    )
                )
            ).first()
            if shared_row is not None:
                return shared_row[0], shared_row[1], shared_roles[shared_row[1].id]

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")


async def _build_task_outs(
    db: AsyncSession,
    viewer_id: str,
    items: list[TaskItem],
    proj_map: dict[str, TaskProject],
    col_map: dict[str, TaskColumn],
    sub_map: dict[str, list[TaskSubtask]],
    role_by_project: dict[str, AccessRole],
    ref_today: date | None = None,
) -> list[TaskOut]:
    if not items:
        return []
    user_ids: set[str] = set()
    for t in items:
        user_ids.add(t.tenant_id)
        if t.assignee_user_id:
            user_ids.add(t.assignee_user_id)
        if t.updated_by_user_id:
            user_ids.add(t.updated_by_user_id)
    briefs = await load_user_briefs(db, viewer_id, user_ids)

    outs: list[TaskOut] = []
    for t in items:
        proj = proj_map.get(t.project_id)
        col = col_map.get(t.column_id)
        if proj is None or col is None:
            continue
        role = role_by_project.get(t.project_id, "owner" if t.tenant_id == viewer_id else "viewer")
        outs.append(
            to_task_out(
                t,
                proj,
                col,
                sub_map.get(t.id, []),
                ref_today,
                owner=briefs.get(t.tenant_id),
                my_role=role,
                is_shared_with_me=(t.tenant_id != viewer_id),
                assignee=briefs.get(t.assignee_user_id) if t.assignee_user_id else None,
                last_edited_by=briefs.get(t.updated_by_user_id or t.tenant_id),
            )
        )
    visible = await visible_linked_notes(db, viewer_id, (item.linked_note_id for item in outs))
    for item in outs:
        if item.linked_note_id not in visible:
            item.linked_note_id = None
    return outs


# ---------------------------------------------------------------------------
# Projects & Swimlane Columns
# ---------------------------------------------------------------------------


async def list_projects(db: AsyncSession, tenant_id: str) -> list[TaskProjectOut]:
    own_projects = list(
        (
            await db.execute(
                select(TaskProject)
                .where(TaskProject.tenant_id == tenant_id, TaskProject.deleted_at.is_(None))
                .order_by(asc(TaskProject.sort_order), asc(TaskProject.created_at), TaskProject.id)
            )
        )
        .scalars()
        .all()
    )
    shared_roles = await get_shared_task_project_roles(db, tenant_id)
    shared_projects: list[TaskProject] = []
    if shared_roles:
        shared_projects = list(
            (
                await db.execute(
                    select(TaskProject)
                    .where(
                        TaskProject.id.in_(list(shared_roles.keys())),
                        TaskProject.deleted_at.is_(None),
                    )
                    .order_by(
                        asc(TaskProject.sort_order), asc(TaskProject.created_at), TaskProject.id
                    )
                )
            )
            .scalars()
            .all()
        )

    projects = own_projects + shared_projects
    if not projects:
        return []

    project_ids = [p.id for p in projects]
    cols_res = await db.execute(
        select(TaskColumn)
        .where(TaskColumn.project_id.in_(project_ids), TaskColumn.deleted_at.is_(None))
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

    collab_counts = await load_collaborator_counts(db, "task_project", project_ids)
    briefs = await load_user_briefs(db, tenant_id, [p.tenant_id for p in projects])

    visible = await visible_linked_notes(db, tenant_id, (p.linked_note_id for p in projects))
    result: list[TaskProjectOut] = []
    for p in projects:
        p_cols = [to_column_out(col, col_counts.get(col.id, 0)) for col in cols_by_project[p.id]]
        is_shared = p.tenant_id != tenant_id
        role: AccessRole = "owner" if not is_shared else shared_roles.get(p.id, "viewer")  # type: ignore[assignment]
        result.append(
            TaskProjectOut(
                id=p.id,
                key=p.key,
                name=p.name,
                description=p.description,
                color=p.color,
                icon=p.icon,
                cover=p.cover,
                linked_note_id=p.linked_note_id if p.linked_note_id in visible else None,
                archived_at=ensure_utc(p.archived_at),
                sort_order=p.sort_order,
                open_count=proj_open.get(p.id, 0),
                total_count=proj_total.get(p.id, 0),
                owner=briefs.get(p.tenant_id),
                my_role=role,
                is_shared_with_me=is_shared,
                collaborator_count=collab_counts.get(p.id, 0),
                columns=p_cols,
                created_at=ensure_utc(p.created_at) or p.created_at,
                updated_at=ensure_utc(p.updated_at) or p.updated_at,
            )
        )
    return result


async def create_project(
    db: AsyncSession, actor: ActorContext, data: TaskProjectCreate
) -> TaskProjectOut:
    collab_ids: list[str] = []
    for cid in dict.fromkeys(data.collaborator_ids or []):
        if cid == actor.tenant_id:
            continue
        if not await are_friends(db, actor.tenant_id, cid):
            raise HTTPException(status_code=400, detail="只能邀请好友进行协作")
        collab_ids.append(cid)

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
                detail=f"计划标识 Key「{data.key}」已存在，请换一个",
            )
        proj_key = data.key
    else:
        proj_key = _derive_project_key(data.name, existing_keys)

    await _validate_linked_note(db, actor.tenant_id, data.linked_note_id)
    preset = next(p for p in plan_templates(data.locale) if p["id"] == data.template)
    project = TaskProject(
        cover=data.cover,
        icon=data.icon if data.icon is not None else preset["icon"],
        linked_note_id=data.linked_note_id,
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

    now = utcnow()
    for cid in collab_ids:
        db.add(
            ResourceCollaborator(
                resource_type="task_project",
                resource_id=project.id,
                owner_id=actor.tenant_id,
                user_id=cid,
                role="editor",
                created_at=now,
                updated_at=now,
            )
        )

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
        for idx, default_col in enumerate(preset["columns"]):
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
        f"创建计划「{project.name}」({project.key})",
    )
    await db.commit()
    await db.refresh(project)
    for col in created_cols:
        await db.refresh(col)

    briefs = await load_user_briefs(db, actor.tenant_id, [actor.tenant_id])
    return TaskProjectOut(
        id=project.id,
        key=project.key,
        name=project.name,
        description=project.description,
        color=project.color,
        icon=project.icon,
        cover=project.cover,
        linked_note_id=project.linked_note_id,
        archived_at=ensure_utc(project.archived_at),
        sort_order=project.sort_order,
        open_count=0,
        total_count=0,
        owner=briefs.get(actor.tenant_id),
        my_role="owner",
        is_shared_with_me=False,
        collaborator_count=len(collab_ids),
        columns=[to_column_out(col, 0) for col in created_cols],
        created_at=ensure_utc(project.created_at) or project.created_at,
        updated_at=ensure_utc(project.updated_at) or project.updated_at,
    )


async def update_project(
    db: AsyncSession, actor: ActorContext, project_id: str, data: TaskProjectUpdate
) -> TaskProjectOut:
    project, role = await resolve_task_project_access(db, actor.tenant_id, project_id)
    if role != "owner":
        raise HTTPException(status_code=403, detail="只有计划所有者可以修改计划设置")

    fields_set = data.model_fields_set
    if data.archived is not None and data.archived != (project.archived_at is not None):
        project.archived_at = utcnow() if data.archived else None
    if "icon" in fields_set:
        project.icon = data.icon
    if "cover" in fields_set:
        project.cover = data.cover
    if "linked_note_id" in fields_set:
        await _validate_linked_note(db, actor.tenant_id, data.linked_note_id)
        project.linked_note_id = data.linked_note_id
    if "key" in fields_set and data.key is not None and data.key != project.key:
        dup_res = await db.execute(
            select(TaskProject.id).where(
                TaskProject.tenant_id == project.tenant_id,
                TaskProject.key == data.key,
                TaskProject.id != project.id,
                TaskProject.deleted_at.is_(None),
            )
        )
        if dup_res.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"计划标识 Key「{data.key}」已存在",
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
        f"更新计划「{project.name}」({project.key})",
    )
    await db.commit()

    all_projects = await list_projects(db, actor.tenant_id)
    for p in all_projects:
        if p.id == project.id:
            return p
    raise HTTPException(status_code=404, detail="计划不存在")


async def delete_project(db: AsyncSession, actor: ActorContext, project_id: str) -> None:
    project, role = await resolve_task_project_access(db, actor.tenant_id, project_id)
    if role != "owner":
        raise HTTPException(status_code=403, detail="只有计划所有者可以删除计划")

    now = utcnow()
    project.deleted_at = now

    tasks_res = await db.execute(
        select(TaskItem).where(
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
        f"软删除计划「{project.name}」({project.key})",
    )
    await db.commit()


async def create_column(
    db: AsyncSession, actor: ActorContext, project_id: str, data: TaskColumnInput
) -> TaskColumnOut:
    project, role = await resolve_task_project_access(db, actor.tenant_id, project_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法管理阶段")

    if data.sort_order is None:
        max_res = await db.execute(
            select(func.max(TaskColumn.sort_order)).where(TaskColumn.project_id == project.id)
        )
        max_order = max_res.scalar_one()
        next_order = 0 if max_order is None else int(max_order) + 1
    else:
        next_order = data.sort_order

    col = TaskColumn(
        tenant_id=project.tenant_id,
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
        f"为计划「{project.name}」新增阶段「{col.name}」",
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
    project, role = await resolve_task_project_access(db, actor.tenant_id, project_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法管理阶段")
    col = await _ensure_column_exists(db, project.id, column_id)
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

    if prev_category != col.category:
        tasks_res = await db.execute(
            select(TaskItem).where(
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
        f"更新计划「{project.name}」的阶段「{col.name}」",
    )
    await db.commit()
    await db.refresh(col)

    cnt_res = await db.execute(
        select(func.count(TaskItem.id)).where(
            TaskItem.column_id == col.id,
            TaskItem.deleted_at.is_(None),
        )
    )
    return to_column_out(col, int(cnt_res.scalar_one() or 0))


async def reorder_columns(
    db: AsyncSession, actor: ActorContext, project_id: str, column_ids: list[str]
) -> list[TaskColumnOut]:
    project, role = await resolve_task_project_access(db, actor.tenant_id, project_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法调整阶段顺序")
    cols = await _load_project_columns(db, project.id)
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
        f"调整计划「{project.name}」阶段顺序",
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
    project, role = await resolve_task_project_access(db, actor.tenant_id, project_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法删除阶段")
    cols = await _load_project_columns(db, project.id)
    col = _match_column_in_list(cols, column_id)
    if col is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="阶段不存在")

    remaining = [c for c in cols if c.id != col.id]
    if not remaining:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="计划至少需要保留一个阶段，无法删除最后一个阶段",
        )

    if target_column_id:
        target = _match_column_in_list(remaining, target_column_id)
        if target is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="目标迁移阶段不存在")
    else:
        target = remaining[0]

    now = utcnow()
    tasks_res = await db.execute(select(TaskItem).where(TaskItem.column_id == col.id))
    for item in tasks_res.scalars().all():
        item.column_id = target.id
        if target.category == "done" and item.completed_at is None:
            item.completed_at = now
        elif target.category != "done" and item.completed_at is not None:
            item.completed_at = None

    col_name = col.name
    col.deleted_at = now
    await record_audit(
        db,
        actor,
        "update_task_project",
        "task_project",
        project.id,
        f"删除计划「{project.name}」的阶段「{col_name}」（任务移至「{target.name}」）",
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
    assignee_user_id: str | None = None,
    tag: str | None = None,
    q: str | None = None,
    today: date | None = None,
) -> TaskBoardOut:
    ref_today = _today_date(today)
    project, role = await resolve_task_project_access(db, tenant_id, project_id)
    cols = await _load_project_columns(db, project.id)
    col_map = {c.id: c for c in cols}

    conditions = [
        TaskItem.project_id == project.id,
        TaskItem.deleted_at.is_(None),
    ]
    if issue_type in ("task", "story", "bug", "epic"):
        conditions.append(TaskItem.issue_type == issue_type)
    if priority in ("low", "medium", "high", "urgent"):
        conditions.append(TaskItem.priority == priority)
    if assignee_user_id:
        conditions.append(TaskItem.assignee_user_id == assignee_user_id)

    rows_res = await db.execute(
        select(TaskItem)
        .where(*conditions)
        .order_by(asc(TaskItem.sort_order), desc(TaskItem.updated_at), TaskItem.id)
    )
    all_rows = list(rows_res.scalars().all())
    sub_map = await _load_subtasks_map(db, [t.id for t in all_rows])

    tl = tag.strip().lower() if tag and tag.strip() else None
    ql = q.strip().lower() if q and q.strip() else None

    filtered_items: list[TaskItem] = []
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
        filtered_items.append(item)

    task_outs = await _build_task_outs(
        db,
        tenant_id,
        filtered_items,
        {project.id: project},
        col_map,
        sub_map,
        {project.id: role},
        ref_today,
    )
    tasks_by_col: dict[str, list[TaskOut]] = defaultdict(list)
    for t_out in task_outs:
        tasks_by_col[t_out.column_id].append(t_out)

    all_proj_counts_res = await db.execute(
        select(TaskItem.column_id, func.count(TaskItem.id))
        .where(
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

    collab_counts = await load_collaborator_counts(db, "task_project", [project.id])
    briefs = await load_user_briefs(db, tenant_id, [project.tenant_id])

    col_outs = [to_column_out(col, raw_col_counts.get(col.id, 0)) for col in cols]
    visible = await visible_linked_notes(db, tenant_id, [project.linked_note_id])
    project_out = TaskProjectOut(
        id=project.id,
        key=project.key,
        name=project.name,
        description=project.description,
        color=project.color,
        icon=project.icon,
        cover=project.cover,
        linked_note_id=project.linked_note_id if project.linked_note_id in visible else None,
        archived_at=ensure_utc(project.archived_at),
        sort_order=project.sort_order,
        open_count=open_proj,
        total_count=total_proj,
        owner=briefs.get(project.tenant_id),
        my_role=role,
        is_shared_with_me=(project.tenant_id != tenant_id),
        collaborator_count=collab_counts.get(project.id, 0),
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
    return TaskBoardOut(project=project_out, lanes=lanes, total_tasks=len(task_outs))


async def list_tasks_page(
    db: AsyncSession,
    tenant_id: str,
    project_id: str | None = None,
    column_id: str | None = None,
    category: str | None = None,
    issue_type: str | None = None,
    priority: str | None = None,
    assignee_user_id: str | None = None,
    tag: str | None = None,
    q: str | None = None,
    overdue_only: bool = False,
    due_from: date | None = None,
    due_to: date | None = None,
    today: date | None = None,
    limit: int = 50,
    offset: int = 0,
    linked_note_id: str | None = None,
    today_only: bool = False,
    archived: bool | None = None,
) -> TaskPageOut:
    if due_from is not None and due_to is not None and due_from > due_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="due_from 不能晚于 due_to"
        )
    ref_today = _today_date(today)

    shared_roles = await get_shared_task_project_roles(db, tenant_id)
    role_by_project: dict[str, AccessRole] = {}

    if project_id:
        try:
            proj, role = await resolve_task_project_access(db, tenant_id, project_id)
        except HTTPException:
            return TaskPageOut(items=[], total=0, limit=limit, offset=offset, has_more=False)
        projects = [proj]
        role_by_project[proj.id] = role
    else:
        own_projects = list(
            (
                await db.execute(
                    select(TaskProject).where(
                        TaskProject.tenant_id == tenant_id, TaskProject.deleted_at.is_(None)
                    )
                )
            )
            .scalars()
            .all()
        )
        shared_projects: list[TaskProject] = []
        if shared_roles:
            shared_projects = list(
                (
                    await db.execute(
                        select(TaskProject).where(
                            TaskProject.id.in_(list(shared_roles.keys())),
                            TaskProject.deleted_at.is_(None),
                        )
                    )
                )
                .scalars()
                .all()
            )
        projects = own_projects + shared_projects
        for p in own_projects:
            role_by_project[p.id] = "owner"
        for p in shared_projects:
            role_by_project[p.id] = shared_roles.get(p.id, "viewer")  # type: ignore[assignment]

    if today_only:
        archived = False
    proj_map = {p.id: p for p in projects if archived is None or (p.archived_at is not None) == archived}
    if not proj_map:
        return TaskPageOut(items=[], total=0, limit=limit, offset=offset, has_more=False)

    cols = list(
        (
            await db.execute(
                select(TaskColumn).where(
                    TaskColumn.project_id.in_(list(proj_map.keys())),
                    TaskColumn.deleted_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    col_map = {c.id: c for c in cols}

    conditions = [
        TaskItem.deleted_at.is_(None),
        TaskItem.project_id.in_(list(proj_map.keys())),
    ]
    if linked_note_id:
        await _validate_linked_note(db, tenant_id, linked_note_id)
        conditions.append(TaskItem.linked_note_id == linked_note_id)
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
    if assignee_user_id:
        conditions.append(TaskItem.assignee_user_id == assignee_user_id)
    if overdue_only or today_only:
        open_col_ids = [c.id for c in cols if c.category != "done"]
        if not open_col_ids:
            return TaskPageOut(items=[], total=0, limit=limit, offset=offset, has_more=False)
        conditions.append(TaskItem.column_id.in_(open_col_ids))
        conditions.append(TaskItem.due_date.is_not(None))
        conditions.append(TaskItem.due_date < ref_today if overdue_only else TaskItem.due_date <= ref_today)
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
                .order_by(asc(TaskItem.due_date if today_only else TaskItem.sort_order), desc(TaskItem.updated_at), TaskItem.id)
            )
        )
        .scalars()
        .all()
    )
    sub_map = await _load_subtasks_map(db, [t.id for t in all_rows])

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
    items = await _build_task_outs(
        db, tenant_id, sliced, proj_map, col_map, sub_map, role_by_project, ref_today
    )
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
    item, project, role = await _resolve_task_access(db, tenant_id, task_id)
    column = await _ensure_column_exists(db, project.id, item.column_id)
    sub_map = await _load_subtasks_map(db, [item.id])
    outs = await _build_task_outs(
        db,
        tenant_id,
        [item],
        {project.id: project},
        {column.id: column},
        sub_map,
        {project.id: role},
        today,
    )
    return outs[0]


async def create_task(db: AsyncSession, actor: ActorContext, data: TaskCreate) -> TaskOut:
    project, role = await resolve_task_project_access(db, actor.tenant_id, data.project_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法在该计划中新建任务")

    cols = await _load_project_columns(db, project.id)
    if not cols:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="该计划暂无阶段")

    if data.column_id:
        column = _match_column_in_list(cols, data.column_id)
        if column is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="目标阶段不存在")
    else:
        column = cols[0]

    await _validate_linked_note(db, actor.tenant_id, data.linked_note_id)
    await validate_assignee_for_resource(
        db, "task_project", project.id, project.tenant_id, data.assignee_user_id
    )

    await check_storage_quota(
        db,
        project.tenant_id,
        text_bytes(data.title, data.description, data.subtasks),
    )

    max_order_res = await db.execute(
        select(func.max(TaskItem.sort_order)).where(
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
        tenant_id=project.tenant_id,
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
        assignee_user_id=data.assignee_user_id,
        created_by_user_id=actor.tenant_id,
        updated_by_user_id=actor.tenant_id,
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
            tenant_id=project.tenant_id,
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

    outs = await _build_task_outs(
        db,
        actor.tenant_id,
        [item],
        {project.id: project},
        {column.id: column},
        {item.id: created_subs},
        {project.id: role},
    )
    return outs[0]


async def update_task(
    db: AsyncSession, actor: ActorContext, task_id: str, data: TaskUpdate
) -> TaskOut:
    item, project, role = await _resolve_task_access(db, actor.tenant_id, task_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法编辑该任务")

    column = await _ensure_column_exists(db, project.id, item.column_id)
    fields_set = data.model_fields_set
    now = utcnow()

    if "column_id" in fields_set and data.column_id is not None and data.column_id.strip():
        new_col = await _ensure_column_exists(db, project.id, data.column_id)
        if new_col.id != item.column_id:
            item.column_id = new_col.id
            column = new_col
            if new_col.category == "done" and item.completed_at is None:
                item.completed_at = now
            elif new_col.category != "done":
                item.completed_at = None

    if "assignee_user_id" in fields_set:
        await validate_assignee_for_resource(
            db, "task_project", project.id, project.tenant_id, data.assignee_user_id
        )
        item.assignee_user_id = data.assignee_user_id

    if "linked_note_id" in fields_set:
        await _validate_linked_note(db, actor.tenant_id, data.linked_note_id)
        item.linked_note_id = data.linked_note_id
    if "issue_type" in fields_set and data.issue_type is not None:
        item.issue_type = data.issue_type
    old_bytes = text_bytes(item.title, item.description)
    if "title" in fields_set and data.title is not None:
        item.title = data.title.strip()
    if "description" in fields_set and data.description is not None:
        item.description = data.description.strip()
    new_bytes = text_bytes(item.title, item.description)
    if new_bytes > old_bytes:
        await check_storage_quota(db, item.tenant_id, new_bytes - old_bytes)
    if "priority" in fields_set and data.priority is not None:
        item.priority = data.priority
    if "due_date" in fields_set:
        item.due_date = data.due_date
    if "tags" in fields_set and data.tags is not None:
        item.tags = normalize_tags(data.tags)
    if "sort_order" in fields_set and data.sort_order is not None:
        item.sort_order = data.sort_order

    item.updated_by_user_id = actor.tenant_id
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
    sub_map = await _load_subtasks_map(db, [item.id])
    outs = await _build_task_outs(
        db,
        actor.tenant_id,
        [item],
        {project.id: project},
        {column.id: column},
        sub_map,
        {project.id: role},
    )
    return outs[0]


async def move_task(
    db: AsyncSession, actor: ActorContext, task_id: str, data: TaskMoveRequest
) -> TaskOut:
    item, project, role = await _resolve_task_access(db, actor.tenant_id, task_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法移动任务")

    target_col = await _ensure_column_exists(db, project.id, data.target_column_id)
    source_col_id = item.column_id
    now = utcnow()

    dest_res = await db.execute(
        select(TaskItem)
        .where(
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
    item.updated_by_user_id = actor.tenant_id
    item.updated_at = now

    for idx, t in enumerate(dest_items):
        t.sort_order = idx

    if source_col_id != target_col.id:
        src_res = await db.execute(
            select(TaskItem)
            .where(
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
        f"将任务 [{project.key}-{item.issue_number}]「{item.title}」移动至阶段「{target_col.name}」",
    )
    await db.commit()
    await db.refresh(item)
    sub_map = await _load_subtasks_map(db, [item.id])
    outs = await _build_task_outs(
        db,
        actor.tenant_id,
        [item],
        {project.id: project},
        {target_col.id: target_col},
        sub_map,
        {project.id: role},
    )
    return outs[0]


async def soft_delete_task(db: AsyncSession, actor: ActorContext, task_id: str) -> None:
    item, _, role = await _resolve_task_access(db, actor.tenant_id, task_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法删除任务")
    item.deleted_at = utcnow()
    item.updated_by_user_id = actor.tenant_id
    await record_audit(db, actor, "delete_task", "task", item.id, f"软删除任务「{item.title}」")
    await db.commit()


# ---------------------------------------------------------------------------
# Task Subtasks
# ---------------------------------------------------------------------------


async def create_subtask(
    db: AsyncSession, actor: ActorContext, task_id: str, data: TaskSubtaskCreate
) -> TaskSubtaskOut:
    task, project, role = await _resolve_task_access(db, actor.tenant_id, task_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法添加子任务")

    if data.sort_order is None:
        max_res = await db.execute(
            select(func.max(TaskSubtask.sort_order)).where(TaskSubtask.task_id == task.id)
        )
        max_order = max_res.scalar_one()
        next_order = 0 if max_order is None else int(max_order) + 1
    else:
        next_order = data.sort_order

    sub = TaskSubtask(
        tenant_id=project.tenant_id,
        task_id=task.id,
        title=data.title.strip(),
        status=data.status,
        is_completed=(data.status == "done"),
        priority=data.priority,
        sort_order=next_order,
    )
    db.add(sub)
    task.updated_by_user_id = actor.tenant_id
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

    task, project, role = await _resolve_task_access(db, actor.tenant_id, task_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法添加子任务")

    max_res = await db.execute(
        select(func.max(TaskSubtask.sort_order)).where(TaskSubtask.task_id == task.id)
    )
    max_order = max_res.scalar_one()
    start_order = 0 if max_order is None else int(max_order) + 1

    created: list[TaskSubtask] = []
    for offset, sub_title in enumerate(cleaned_titles):
        sub = TaskSubtask(
            tenant_id=project.tenant_id,
            task_id=task.id,
            title=sub_title,
            status="todo",
            is_completed=False,
            priority="medium",
            sort_order=start_order + offset,
        )
        db.add(sub)
        created.append(sub)

    task.updated_by_user_id = actor.tenant_id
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
    task, _, role = await _resolve_task_access(db, actor.tenant_id, task_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法更新子任务")

    res = await db.execute(
        select(TaskSubtask).where(
            TaskSubtask.id == subtask_id,
            TaskSubtask.task_id == task.id,
            TaskSubtask.deleted_at.is_(None),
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
    task.updated_by_user_id = actor.tenant_id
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
    task, _, role = await _resolve_task_access(db, actor.tenant_id, task_id)
    if not role_at_least(role, "editor"):
        raise HTTPException(status_code=403, detail="当前为只读权限，无法删除子任务")

    res = await db.execute(
        select(TaskSubtask).where(
            TaskSubtask.id == subtask_id,
            TaskSubtask.task_id == task.id,
            TaskSubtask.deleted_at.is_(None),
        )
    )
    sub = res.scalar_one_or_none()
    if sub is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="子任务不存在")
    sub_title = sub.title
    sub.deleted_at = utcnow()
    task.updated_by_user_id = actor.tenant_id
    task.updated_at = utcnow()
    await record_audit(
        db, actor, "update_task", "task", task.id, f"删除任务「{task.title}」的子任务「{sub_title}」"
    )
    await db.commit()
