"""Seed the local dev database with demo note groups, notes and memories.

Usage (from ``backend/``):

    uv run python scripts/seed_dev_data.py                   # seed the first (superadmin) account
    uv run python scripts/seed_dev_data.py --email a@b.c     # seed a specific account
    uv run python scripts/seed_dev_data.py --reset           # remove previously seeded data, then seed again
    uv run python scripts/seed_dev_data.py --clean           # remove previously seeded data only

Everything goes through the regular service layer (audit logs, frontmatter tags,
TTL, promotion lineage ...), so the data looks exactly like real usage.
Everything written by this script is identifiable and safe to remove:
- seeded notes / memories carry the tag ``测试数据``;
- seeded note groups are tracked via ``seed_dev_data`` entries in ``audit_logs``.
Running it again without ``--reset`` is a no-op when seeded data already exists.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

# Resolve `.env`, the default SQLite path and `app.*` imports exactly the way
# uvicorn sees them when scripts/dev.sh launches it from backend/.
SCRIPTS_DIR = Path(__file__).resolve().parent
BACKEND_DIR = SCRIPTS_DIR.parent
os.chdir(BACKEND_DIR)
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(SCRIPTS_DIR))

from sqlalchemy import delete, select, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import AsyncSessionLocal, engine, init_db, utcnow  # noqa: E402
from app.models.models import (  # noqa: E402
    AuditLog,
    Memory,
    Note,
    NoteGroup,
    TaskColumn,
    TaskItem,
    TaskProject,
    TaskSubtask,
    TodoItem,
    TodoList,
    TodoSubtask,
    User,
)
from app.schemas.memories import MemoryCreate, MemoryPromoteRequest  # noqa: E402
from app.schemas.notes import NoteCreate, NoteGroupCreate  # noqa: E402
from app.schemas.tasks import TaskCreate, TaskProjectCreate, TaskSubtaskUpdate  # noqa: E402
from app.schemas.todos import TodoCreate, TodoListCreate, TodoSubtaskUpdate, TodoUpdate  # noqa: E402
from app.services import memories as memories_service  # noqa: E402
from app.services import notes as notes_service  # noqa: E402
from app.services import tasks as tasks_service  # noqa: E402
from app.services import todos as todos_service  # noqa: E402
from app.services.audit import ActorContext, record_audit  # noqa: E402
from app.services.embedding import delete_item_embedding  # noqa: E402
from seed_data import memories as memory_data  # noqa: E402
from seed_data import notes_personal, notes_work  # noqa: E402
from seed_data import tasks as task_data  # noqa: E402
from seed_data import todos as todo_data  # noqa: E402
from seed_data.memories import Promotion  # noqa: E402
from seed_data.specs import SEED_TAG, MemorySpec, NoteSpec  # noqa: E402

# Audit action used to remember which note groups were created by the seed.
SEED_ACTION = "seed_dev_data"
GROUP_CREATED = timedelta(days=32)


def actor_for(user: User, source: str | None) -> ActorContext:
    """Human actor, or an MCP actor labelled with the given API key name."""
    if source:
        return ActorContext(tenant_id=user.id, actor_type="mcp", api_key_name=source)
    return ActorContext(tenant_id=user.id, actor_type="user")


async def finalize(
    db: AsyncSession, obj, *, created: datetime, updated: datetime | None = None, **attrs
) -> None:
    """Backdate an item so lists look spread over time instead of all "now"."""
    obj.created_at = created
    obj.updated_at = updated or created
    for name, value in attrs.items():
        setattr(obj, name, value)
    await db.commit()


async def create_group_tree(db: AsyncSession, user: User, now: datetime) -> dict[str, NoteGroup]:
    actor = actor_for(user, None)
    stamp = now - GROUP_CREATED
    groups: dict[str, NoteGroup] = {}

    async def walk(tree: dict, parent_path: str | None, parent_id: str | None) -> None:
        for index, (name, children) in enumerate(tree.items(), start=1):
            path = f"{parent_path}/{name}" if parent_path else name
            out = await notes_service.create_group(
                db, actor, NoteGroupCreate(name=name, parent_id=parent_id, sort_order=10 * index)
            )
            group = await db.get(NoteGroup, out.id)
            await finalize(db, group, created=stamp)
            # Doubles as the manifest used by --reset / --clean to find seeded groups.
            await record_audit(db, actor, SEED_ACTION, "note_group", group.id, f"测试数据分组「{path}」")
            await db.commit()
            groups[path] = group
            if children:
                await walk(children, path, group.id)

    await walk(notes_work.GROUP_TREE, None, None)
    return groups


async def create_notes(
    db: AsyncSession, user: User, groups: dict[str, NoteGroup], now: datetime
) -> dict[str, Note]:
    specs: list[NoteSpec] = [*notes_work.NOTES, *notes_personal.NOTES]
    notes: dict[str, Note] = {}
    for spec in specs:
        created = now - spec.created
        updated = now - (spec.edited or spec.created)
        out = await notes_service.create_note(
            db,
            actor_for(user, spec.source),
            NoteCreate(
                title=spec.title,
                note_type=spec.note_type,  # type: ignore[arg-type]
                content=spec.body,
                group_id=groups[spec.group].id if spec.group else None,
                tags=[*spec.tags, SEED_TAG],
                is_pinned=spec.pinned,
            ),
        )
        note = await db.get(Note, out.id)
        extra: dict = {}
        if spec.trashed:
            await notes_service.soft_delete_note(db, actor_for(user, None), note.id)
            extra["deleted_at"] = updated
        await finalize(db, note, created=created, updated=updated, **extra)
        notes[spec.key] = note
    return notes


async def create_memories(
    db: AsyncSession, user: User, notes: dict[str, Note], now: datetime
) -> dict[str, Memory]:
    memories: dict[str, Memory] = {}

    async def add(spec: MemorySpec) -> Memory:
        created = now - spec.created
        if spec.expires_at is not None:
            expires_at = created + spec.expires_at
        elif spec.ttl_days == 0:
            expires_at = None
        elif spec.ttl_days is not None:
            expires_at = created + timedelta(days=spec.ttl_days)
        elif spec.tier == "short":
            expires_at = created + timedelta(days=get_settings().default_short_memory_ttl_days)
        else:
            expires_at = None

        out = await memories_service.create_memory(
            db,
            actor_for(user, spec.source),
            MemoryCreate(
                tier=spec.tier,  # type: ignore[arg-type]
                summary=spec.summary,
                content=spec.content,
                importance=spec.importance,
                tags=[*spec.tags, SEED_TAG],
                expires_at=expires_at,
                linked_note_id=notes[spec.linked].id if spec.linked else None,
            ),
        )
        memory = await db.get(Memory, out.id)
        extra: dict = {"deleted_at": now - (spec.edited or spec.created)} if spec.trashed else {}
        if spec.archived:
            await memories_service.archive_memory(db, actor_for(user, None), memory.id)
        elif spec.trashed:
            await memories_service.soft_delete_memory(db, actor_for(user, None), memory.id)
        if spec.accesses:
            extra["access_count"] = spec.accesses
            extra["last_accessed_at"] = now - timedelta(hours=2)
        await finalize(
            db, memory, created=created, updated=now - (spec.edited or spec.created), **extra
        )
        memories[spec.key] = memory
        return memory

    async def promote(promo: Promotion) -> Memory:
        res = await memories_service.promote_memories(
            db,
            actor_for(user, promo.source),
            MemoryPromoteRequest(
                source_memory_ids=[memories[key].id for key in promo.sources],
                target_tier=promo.target_tier,  # type: ignore[arg-type]
                summary=promo.summary,
                content=promo.content,
                importance=promo.importance,
                tags=[*promo.tags, SEED_TAG],
                linked_note_id=notes[promo.linked].id if promo.linked else None,
            ),
        )
        promoted = await db.get(Memory, res.promoted_memory.id)
        stamp = now - promo.created
        extra: dict = {}
        if promo.accesses:
            extra = {"access_count": promo.accesses, "last_accessed_at": now - timedelta(hours=2)}
        await finalize(db, promoted, created=stamp, **extra)
        for key in promo.sources:
            source = memories[key]
            # Stamp the promotion moment and drop the TTL so the lineage stays
            # visible in the「已提炼」view (expired items are hidden there).
            source.updated_at = stamp
            source.expires_at = None
        await db.commit()
        memories[promo.key] = promoted
        return promoted

    for spec in memory_data.SPECS:
        await add(spec)
    for promo in memory_data.PROMOTIONS:
        await promote(promo)
    return memories


async def create_todos_and_lists(
    db: AsyncSession, user: User, now: datetime
) -> tuple[dict[str, TodoList], dict[str, TodoItem]]:
    actor = actor_for(user, None)
    stamp = now - timedelta(days=14)

    # Load user's existing active notes so todos can link to matching notes
    note_rows = (
        await db.execute(
            select(Note).where(Note.tenant_id == user.id, Note.deleted_at.is_(None))
        )
    ).scalars().all()

    todo_lists: dict[str, TodoList] = {}
    for lspec in todo_data.TODO_LISTS:
        out = await todos_service.create_todo_list(
            db,
            actor,
            TodoListCreate(name=lspec.name, color=lspec.color, sort_order=lspec.sort_order),
        )
        lst = await db.get(TodoList, out.id)
        await finalize(db, lst, created=stamp)
        await record_audit(db, actor, SEED_ACTION, "todo_list", lst.id, f"测试数据清单「{lst.name}」")
        await db.commit()
        todo_lists[lspec.key] = lst

    today = now.date()
    todo_items: dict[str, TodoItem] = {}
    for spec in todo_data.TODO_SPECS:
        due_date = (
            today + timedelta(days=spec.due_offset_days)
            if spec.due_offset_days is not None
            else None
        )
        linked_note_id = None
        if spec.linked_title_contains:
            matched_note = next(
                (n for n in note_rows if spec.linked_title_contains in n.title), None
            )
            if matched_note:
                linked_note_id = matched_note.id

        out = await todos_service.create_todo(
            db,
            actor_for(user, spec.source),
            TodoCreate(
                title=spec.title,
                description=spec.description,
                priority=spec.priority,  # type: ignore[arg-type]
                due_date=due_date,
                list_id=todo_lists[spec.list_key].id if spec.list_key else None,
                tags=[*spec.tags, SEED_TAG],
                linked_note_id=linked_note_id,
                subtasks=[st_title for st_title, _ in spec.subtasks],
            ),
        )
        # Mark pre-completed subtasks
        for sub_out, (_, sub_done) in zip(out.subtasks, spec.subtasks):
            if sub_done:
                await todos_service.update_subtask(
                    db,
                    actor_for(user, spec.source),
                    out.id,
                    sub_out.id,
                    TodoSubtaskUpdate(is_completed=True),
                )

        if spec.completed:
            await todos_service.update_todo(
                db, actor_for(user, spec.source), out.id, TodoUpdate(is_completed=True)
            )
        elif spec.trashed:
            await todos_service.soft_delete_todo(db, actor, out.id)

        todo_obj = await db.get(TodoItem, out.id)
        created = now - spec.created
        extra: dict = {}
        if spec.completed:
            done_at = now - (spec.completed_age or timedelta(hours=2))
            extra["completed_at"] = done_at
            updated = done_at
        elif spec.trashed:
            extra["deleted_at"] = created + timedelta(days=2)
            updated = extra["deleted_at"]
        else:
            updated = created
        await finalize(db, todo_obj, created=created, updated=updated, **extra)
        todo_items[spec.key] = todo_obj

    return todo_lists, todo_items


async def backdate_audit_logs(db: AsyncSession, tenant_id: str, objs: list) -> None:
    """Align the audit trail written by the services with the backdated items."""
    ids = [obj.id for obj in objs]
    if not ids:
        return
    by_id = {obj.id: obj for obj in objs}
    res = await db.execute(
        select(AuditLog).where(AuditLog.tenant_id == tenant_id, AuditLog.resource_id.in_(ids))
    )
    for log in res.scalars().all():
        obj = by_id.get(log.resource_id)
        if obj is None or log.action == SEED_ACTION:
            continue
        if log.action.startswith("create_"):
            log.created_at = obj.created_at
        else:
            log.created_at = obj.deleted_at or obj.updated_at
    await db.commit()


def _is_seeded(item) -> bool:
    return SEED_TAG in (item.tags or [])


async def load_seeded(
    db: AsyncSession, tenant_id: str
) -> tuple[list[Note], list[Memory], list[TodoItem]]:
    notes = (await db.execute(select(Note).where(Note.tenant_id == tenant_id))).scalars().all()
    memories = (await db.execute(select(Memory).where(Memory.tenant_id == tenant_id))).scalars().all()
    todos = (await db.execute(select(TodoItem).where(TodoItem.tenant_id == tenant_id))).scalars().all()
    return (
        [n for n in notes if _is_seeded(n)],
        [m for m in memories if _is_seeded(m)],
        [t for t in todos if _is_seeded(t)],
    )


async def load_seed_logs(db: AsyncSession, tenant_id: str, resource_type: str) -> list[AuditLog]:
    res = await db.execute(
        select(AuditLog).where(
            AuditLog.tenant_id == tenant_id,
            AuditLog.action == SEED_ACTION,
            AuditLog.resource_type == resource_type,
        )
    )
    return list(res.scalars().all())


async def purge_seeded_todos(db: AsyncSession, user: User) -> tuple[int, int]:
    """Hard-delete seeded todos and todo lists. Returns (todos, todo_lists)."""
    tenant_id = user.id
    _, _, seeded_todos = await load_seeded(db, tenant_id)
    todo_ids = [t.id for t in seeded_todos]
    if todo_ids:
        await db.execute(delete(TodoSubtask).where(TodoSubtask.todo_id.in_(todo_ids)))
        await db.execute(delete(TodoItem).where(TodoItem.id.in_(todo_ids)))

    list_logs = await load_seed_logs(db, tenant_id, "todo_list")
    list_ids = [log.resource_id for log in list_logs if log.resource_id]
    if list_ids:
        await db.execute(
            update(TodoItem)
            .where(TodoItem.tenant_id == tenant_id, TodoItem.list_id.in_(list_ids))
            .values(list_id=None)
        )
        await db.execute(delete(TodoList).where(TodoList.id.in_(list_ids)))

    res_ids = [*todo_ids, *list_ids]
    if res_ids:
        await db.execute(
            delete(AuditLog).where(
                AuditLog.tenant_id == tenant_id, AuditLog.resource_id.in_(res_ids)
            )
        )
    await db.commit()
    return len(todo_ids), len(list_ids)


async def purge_seeded(db: AsyncSession, user: User) -> tuple[int, int, int, int, int]:
    """Hard-delete everything this script created. Returns (notes, memories, groups, todos, todo_lists)."""
    tenant_id = user.id
    notes, memories, _ = await load_seeded(db, tenant_id)
    note_ids = [n.id for n in notes]
    memory_ids = [m.id for m in memories]

    for note_id in note_ids:
        await delete_item_embedding(db, tenant_id, "note", note_id)
    for memory_id in memory_ids:
        await delete_item_embedding(db, tenant_id, "memory", memory_id)
    if memory_ids:
        await db.execute(delete(Memory).where(Memory.id.in_(memory_ids)))
    if note_ids:
        await db.execute(delete(Note).where(Note.id.in_(note_ids)))

    group_logs = await load_seed_logs(db, tenant_id, "note_group")
    group_ids = [log.resource_id for log in group_logs if log.resource_id]
    if group_ids:
        # Same semantics as the app's "delete group": remaining notes move to the root.
        await db.execute(
            update(Note)
            .where(Note.tenant_id == tenant_id, Note.group_id.in_(group_ids))
            .values(group_id=None)
        )
        await db.execute(delete(NoteGroup).where(NoteGroup.id.in_(group_ids)))

    # Audit trail of the removed items (create/update/promote/... and the group manifest).
    resource_ids = [*note_ids, *memory_ids, *group_ids]
    if resource_ids:
        await db.execute(
            delete(AuditLog).where(
                AuditLog.tenant_id == tenant_id, AuditLog.resource_id.in_(resource_ids)
            )
        )
    await db.commit()
    todo_cnt, todo_list_cnt = await purge_seeded_todos(db, user)
    return len(notes), len(memories), len(group_ids), todo_cnt, todo_list_cnt


async def create_tasks_and_projects(
    db: AsyncSession, user: User, now: datetime
) -> tuple[dict[str, TaskProject], list[TaskItem]]:
    human = actor_for(user, None)
    projects_by_key: dict[str, TaskProject] = {}
    cols_by_key: dict[str, list[TaskColumn]] = {}

    for idx, pspec in enumerate(task_data.TASK_PROJECTS):
        out = await tasks_service.create_project(
            db,
            human,
            TaskProjectCreate(
                name=pspec.name,
                key=pspec.key,
                description=pspec.description,
                color=pspec.color,
                sort_order=idx,
            ),
        )
        proj = await db.get(TaskProject, out.id)
        await record_audit(db, human, SEED_ACTION, "task_project", proj.id, f"测试数据项目「{proj.name}」")
        await db.commit()
        projects_by_key[pspec.key] = proj
        cols_res = await db.execute(
            select(TaskColumn)
            .where(TaskColumn.tenant_id == user.id, TaskColumn.project_id == proj.id)
            .order_by(TaskColumn.sort_order.asc())
        )
        cols_by_key[pspec.key] = list(cols_res.scalars().all())

    created_tasks: list[TaskItem] = []
    today_date = now.date()
    for tspec in task_data.TASKS:
        proj = projects_by_key[tspec.project_key]
        cols = cols_by_key[tspec.project_key]
        col = cols[min(tspec.lane_index, len(cols) - 1)]
        actor = actor_for(user, tspec.source)
        due = (
            today_date + timedelta(days=tspec.due_offset_days)
            if tspec.due_offset_days is not None
            else None
        )
        out = await tasks_service.create_task(
            db,
            actor,
            TaskCreate(
                project_id=proj.id,
                column_id=col.id,
                issue_type=tspec.issue_type,  # type: ignore[arg-type]
                title=tspec.title,
                description=tspec.description,
                priority=tspec.priority,  # type: ignore[arg-type]
                due_date=due,
                tags=[*tspec.tags, SEED_TAG],
                subtasks=[st[0] for st in tspec.subtasks],
            ),
        )
        # Apply subtask statuses
        for sub_out, (_, sub_status) in zip(out.subtasks, tspec.subtasks):
            if sub_status != "todo":
                await tasks_service.update_subtask(
                    db,
                    actor,
                    out.id,
                    sub_out.id,
                    TaskSubtaskUpdate(status=sub_status),  # type: ignore[arg-type]
                )
        task_obj = await db.get(TaskItem, out.id)
        if task_obj is not None:
            created_tasks.append(task_obj)
    return projects_by_key, created_tasks


async def purge_seeded_tasks(db: AsyncSession, user: User) -> tuple[int, int]:
    tenant_id = user.id
    proj_ids = list(
        (
            await db.execute(
                select(AuditLog.resource_id).where(
                    AuditLog.tenant_id == tenant_id,
                    AuditLog.action == SEED_ACTION,
                    AuditLog.resource_type == "task_project",
                )
            )
        )
        .scalars()
        .all()
    )
    all_tasks = (
        await db.execute(select(TaskItem).where(TaskItem.tenant_id == tenant_id))
    ).scalars().all()
    task_ids = [t.id for t in all_tasks if SEED_TAG in (t.tags or []) or t.project_id in proj_ids]
    if task_ids:
        await db.execute(delete(TaskSubtask).where(TaskSubtask.task_id.in_(task_ids)))
        await db.execute(delete(TaskItem).where(TaskItem.id.in_(task_ids)))
    if proj_ids:
        await db.execute(delete(TaskColumn).where(TaskColumn.project_id.in_(proj_ids)))
        await db.execute(delete(TaskProject).where(TaskProject.id.in_(proj_ids)))
    resource_ids = [*task_ids, *proj_ids]
    if resource_ids:
        await db.execute(
            delete(AuditLog).where(
                AuditLog.tenant_id == tenant_id, AuditLog.resource_id.in_(resource_ids)
            )
        )
    await db.commit()
    return len(task_ids), len(proj_ids)


def describe(notes: dict[str, Note], memories: dict[str, Memory], now: datetime) -> list[str]:
    note_values = list(notes.values())
    live_notes = [n for n in note_values if n.deleted_at is None]
    txt = sum(1 for n in live_notes if n.note_type == "txt")
    lines = [
        f"[seed] 写入 {len(note_values)} 篇笔记：Markdown {len(live_notes) - txt} / TXT {txt}，"
        f"置顶 {sum(1 for n in live_notes if n.is_pinned)}，"
        f"AI 来源 {sum(1 for n in live_notes if n.source_type == 'mcp')}，"
        f"回收站 {len(note_values) - len(live_notes)}"
    ]

    values = list(memories.values())
    trashed = [m for m in values if m.deleted_at is not None]
    live = [m for m in values if m.deleted_at is None]
    expired = [m for m in live if m.status == "active" and memories_service.is_memory_expired(m, now)]
    active = [m for m in live if m.status == "active" and m not in expired]
    promoted = [m for m in live if m.status == "promoted"]
    archived = [m for m in live if m.status == "archived"]
    tiers = Counter(m.tier for m in active)
    lines.append(
        f"[seed] 写入 {len(values)} 条记忆：生效中 {len(active)}"
        f"（长期 {tiers['long']} / 中期 {tiers['mid']} / 短期 {tiers['short']}），"
        f"已过期 {len(expired)}，已提炼 {len(promoted)}，已归档 {len(archived)}，回收站 {len(trashed)}"
    )
    return lines


async def resolve_user(db: AsyncSession, email: str | None) -> User | None:
    if email:
        stmt = select(User).where(User.email == email.strip().lower())
    else:
        stmt = select(User).order_by(User.created_at.asc()).limit(1)
    return (await db.execute(stmt)).scalars().first()


async def run(args: argparse.Namespace) -> int:
    await init_db()
    async with AsyncSessionLocal() as db:
        user = await resolve_user(db, args.email)
        if user is None:
            print("[seed] 未找到目标账户：请先在 Web 界面注册账户，或用 --email 指定已存在的邮箱。")
            return 1
        print(f"[seed] 目标账户：{user.username}（{user.email}）")

        existing_notes, existing_memories, existing_todos = await load_seeded(db, user.id)
        if args.only_tasks:
            existing_tasks = [
                t
                for t in (await db.execute(select(TaskItem).where(TaskItem.tenant_id == user.id)))
                .scalars()
                .all()
                if SEED_TAG in (t.tags or [])
            ]
            if args.reset or args.clean:
                tk_cnt, tp_cnt = await purge_seeded_tasks(db, user)
                print(f"[seed] 已清除任务测试数据：{tk_cnt} 个任务、{tp_cnt} 个项目")
                if args.clean:
                    await engine.dispose()
                    return 0
            elif existing_tasks:
                print(
                    f"[seed] 该账户已有任务测试数据（{len(existing_tasks)} 个），已跳过。加 --reset 可重建。"
                )
                await engine.dispose()
                return 0
            now = utcnow()
            task_projects, seeded_tasks = await create_tasks_and_projects(db, user, now)
            print(
                f"[seed] 写入 {len(task_projects)} 个任务项目、{len(seeded_tasks)} 个任务（含子任务与泳道流转）"
            )
            await engine.dispose()
            return 0

        if args.only_todos:
            if args.reset or args.clean:
                t_cnt, tl_cnt = await purge_seeded_todos(db, user)
                print(f"[seed] 已清除待办测试数据：{t_cnt} 项待办、{tl_cnt} 个清单")
                if args.clean:
                    return 0
            elif existing_todos:
                print(f"[seed] 该账户已有待办测试数据（{len(existing_todos)} 项），已跳过。加 --reset 可重建。")
                return 0
            now = utcnow()
            todo_lists, todos = await create_todos_and_lists(db, user, now)
            await backdate_audit_logs(db, user.id, [*todo_lists.values(), *todos.values()])
            live_todos = [t for t in todos.values() if t.deleted_at is None]
            done_cnt = sum(1 for t in live_todos if t.is_completed)
            print(
                f"[seed] 写入 {len(todo_lists)} 个清单、{len(todos)} 项待办"
                f"（未完成 {len(live_todos) - done_cnt} / 已完成 {done_cnt} / 回收站 {len(todos) - len(live_todos)}）"
            )
            await engine.dispose()
            return 0

        if args.reset or args.clean:
            counts = await purge_seeded(db, user)
            print(
                f"[seed] 已清除测试数据：{counts[0]} 篇笔记、{counts[1]} 条记忆、"
                f"{counts[2]} 个分组、{counts[3]} 项待办、{counts[4]} 个清单"
            )
        elif existing_notes or existing_memories or existing_todos:
            print(
                f"[seed] 该账户已有测试数据（{len(existing_notes)} 篇笔记、{len(existing_memories)} 条记忆、{len(existing_todos)} 项待办），"
                "已跳过。加 --reset 可清除后重新生成，加 --only-todos 仅补齐待办数据。"
            )
            return 0
        if args.clean:
            return 0

        now = utcnow()
        groups = await create_group_tree(db, user, now)
        notes = await create_notes(db, user, groups, now)
        memories = await create_memories(db, user, notes, now)
        todo_lists, todos = await create_todos_and_lists(db, user, now)
        await backdate_audit_logs(
            db,
            user.id,
            [*groups.values(), *notes.values(), *memories.values(), *todo_lists.values(), *todos.values()],
        )

        print(f"[seed] 写入 {len(groups)} 个分组、{len(todo_lists)} 个待办清单")
        for line in describe(notes, memories, now):
            print(line)
        live_todos = [t for t in todos.values() if t.deleted_at is None]
        done_cnt = sum(1 for t in live_todos if t.is_completed)
        print(
            f"[seed] 写入 {len(todos)} 项待办：未完成 {len(live_todos) - done_cnt} / "
            f"已完成 {done_cnt} / 回收站 {len(todos) - len(live_todos)}"
        )
        print(
            f"[seed] 所有测试数据均带「{SEED_TAG}」标签；登录该账户后即可在「笔记」「待办」「记忆」"
            "「回收站」及「设置 → 操作审计日志」中查看。"
        )
    await engine.dispose()
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="为本地开发环境写入笔记 / 待办 / 记忆测试数据")
    parser.add_argument("--email", help="目标账户邮箱（默认：第一个注册的账户，即超级管理员）")
    parser.add_argument("--only-todos", action="store_true", help="仅写入/清除待办测试数据，不动笔记与记忆")
    parser.add_argument("--only-tasks", action="store_true", help="仅写入/清除任务看板测试数据")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reset", action="store_true", help="先清除已有测试数据，再重新写入")
    mode.add_argument("--clean", action="store_true", help="仅清除已有测试数据，不再写入")
    return parser.parse_args()


def main() -> None:
    try:
        sys.exit(asyncio.run(run(parse_args())))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
