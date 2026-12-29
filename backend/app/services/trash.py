from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import delete, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.models.models import Memory, Note, NoteGroup, TodoItem, TodoList
from app.schemas.trash import TrashItemOut
from app.services.audit import ActorContext, record_audit
from app.services.embedding import (
    build_memory_embed_text,
    build_note_embed_text,
    delete_item_embedding,
    sync_item_embedding,
)
from app.services.notes import make_excerpt


async def list_trash(db: AsyncSession, tenant_id: str) -> list[TrashItemOut]:
    items: list[TrashItemOut] = []

    notes_res = await db.execute(
        select(Note)
        .where(Note.tenant_id == tenant_id, Note.deleted_at.is_not(None))
        .order_by(desc(Note.deleted_at))
    )
    for n in notes_res.scalars().all():
        items.append(
            TrashItemOut(
                resource_type="note",
                id=n.id,
                title=n.title,
                preview=make_excerpt(n.content, 120),
                deleted_at=n.deleted_at or utcnow(),
                extra={"note_type": n.note_type},
            )
        )

    mems_res = await db.execute(
        select(Memory)
        .where(Memory.tenant_id == tenant_id, Memory.deleted_at.is_not(None))
        .order_by(desc(Memory.deleted_at))
    )
    for m in mems_res.scalars().all():
        items.append(
            TrashItemOut(
                resource_type="memory",
                id=m.id,
                title=m.summary or f"[{m.tier.upper()}] 记忆条目",
                preview=make_excerpt(m.content, 120),
                deleted_at=m.deleted_at or utcnow(),
                extra={"tier": m.tier, "importance": m.importance},
            )
        )

    groups_res = await db.execute(
        select(NoteGroup)
        .where(NoteGroup.tenant_id == tenant_id, NoteGroup.deleted_at.is_not(None))
        .order_by(desc(NoteGroup.deleted_at))
    )
    for g in groups_res.scalars().all():
        items.append(
            TrashItemOut(
                resource_type="note_group",
                id=g.id,
                title=g.name,
                preview="笔记分组",
                deleted_at=g.deleted_at or utcnow(),
                extra={},
            )
        )

    todos_res = await db.execute(
        select(TodoItem)
        .where(TodoItem.tenant_id == tenant_id, TodoItem.deleted_at.is_not(None))
        .order_by(desc(TodoItem.deleted_at))
    )
    for todo in todos_res.scalars().all():
        items.append(
            TrashItemOut(
                resource_type="todo",
                id=todo.id,
                title=todo.title,
                preview=make_excerpt(todo.description, 120),
                deleted_at=todo.deleted_at or utcnow(),
                extra={
                    "priority": todo.priority,
                    "due_date": todo.due_date.isoformat() if todo.due_date else None,
                },
            )
        )

    todo_lists_res = await db.execute(
        select(TodoList)
        .where(TodoList.tenant_id == tenant_id, TodoList.deleted_at.is_not(None))
        .order_by(desc(TodoList.deleted_at))
    )
    for tlist in todo_lists_res.scalars().all():
        items.append(
            TrashItemOut(
                resource_type="todo_list",
                id=tlist.id,
                title=tlist.name,
                preview="待办清单",
                deleted_at=tlist.deleted_at or utcnow(),
                extra={"color": tlist.color},
            )
        )

    items.sort(key=lambda x: x.deleted_at, reverse=True)
    return items


async def restore_trash_item(
    db: AsyncSession, actor: ActorContext, resource_type: str, item_id: str
) -> None:
    if resource_type == "note":
        res = await db.execute(
            select(Note).where(
                Note.id == item_id, Note.tenant_id == actor.tenant_id, Note.deleted_at.is_not(None)
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该笔记")
        item.deleted_at = None
        await record_audit(db, actor, "restore_note", "note", item.id, f"从回收站恢复笔记「{item.title}」")
        await db.commit()
        await sync_item_embedding(db, actor.tenant_id, "note", item.id, build_note_embed_text(item))
        return

    if resource_type == "memory":
        res = await db.execute(
            select(Memory).where(
                Memory.id == item_id, Memory.tenant_id == actor.tenant_id, Memory.deleted_at.is_not(None)
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该记忆")
        item.deleted_at = None
        await record_audit(
            db, actor, "restore_memory", "memory", item.id, f"从回收站恢复记忆: {(item.summary or item.content)[:60]}"
        )
        await db.commit()
        await sync_item_embedding(db, actor.tenant_id, "memory", item.id, build_memory_embed_text(item))
        return

    if resource_type == "note_group":
        res = await db.execute(
            select(NoteGroup).where(
                NoteGroup.id == item_id,
                NoteGroup.tenant_id == actor.tenant_id,
                NoteGroup.deleted_at.is_not(None),
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该分组")
        item.deleted_at = None
        await record_audit(db, actor, "restore_note_group", "note_group", item.id, f"从回收站恢复分组「{item.name}」")
        await db.commit()
        return

    if resource_type == "todo":
        res = await db.execute(
            select(TodoItem).where(
                TodoItem.id == item_id,
                TodoItem.tenant_id == actor.tenant_id,
                TodoItem.deleted_at.is_not(None),
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该待办")
        item.deleted_at = None
        await record_audit(db, actor, "restore_todo", "todo", item.id, f"从回收站恢复待办「{item.title}」")
        await db.commit()
        return

    if resource_type == "todo_list":
        res = await db.execute(
            select(TodoList).where(
                TodoList.id == item_id,
                TodoList.tenant_id == actor.tenant_id,
                TodoList.deleted_at.is_not(None),
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该待办清单")
        item.deleted_at = None
        await record_audit(db, actor, "restore_todo_list", "todo_list", item.id, f"从回收站恢复待办清单「{item.name}」")
        await db.commit()
        return

    raise HTTPException(status_code=400, detail="不支持的资源类型")


async def permanently_delete_trash_item(
    db: AsyncSession, actor: ActorContext, resource_type: str, item_id: str
) -> None:
    if resource_type == "note":
        res = await db.execute(
            select(Note).where(
                Note.id == item_id, Note.tenant_id == actor.tenant_id, Note.deleted_at.is_not(None)
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该笔记")
        await delete_item_embedding(db, actor.tenant_id, "note", item.id)
        await db.delete(item)
        await record_audit(db, actor, "purge_note", "note", item_id, f"永久删除笔记「{item.title}」")
        await db.commit()
        return

    if resource_type == "memory":
        res = await db.execute(
            select(Memory).where(
                Memory.id == item_id, Memory.tenant_id == actor.tenant_id, Memory.deleted_at.is_not(None)
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该记忆")
        await delete_item_embedding(db, actor.tenant_id, "memory", item.id)
        await db.delete(item)
        await record_audit(db, actor, "purge_memory", "memory", item_id, "永久删除记忆条目")
        await db.commit()
        return

    if resource_type == "note_group":
        res = await db.execute(
            select(NoteGroup).where(
                NoteGroup.id == item_id,
                NoteGroup.tenant_id == actor.tenant_id,
                NoteGroup.deleted_at.is_not(None),
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该分组")
        await db.delete(item)
        await record_audit(db, actor, "purge_note_group", "note_group", item_id, f"永久删除分组「{item.name}」")
        await db.commit()
        return

    if resource_type == "todo":
        res = await db.execute(
            select(TodoItem).where(
                TodoItem.id == item_id,
                TodoItem.tenant_id == actor.tenant_id,
                TodoItem.deleted_at.is_not(None),
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该待办")
        await db.delete(item)
        await record_audit(db, actor, "purge_todo", "todo", item_id, f"永久删除待办「{item.title}」")
        await db.commit()
        return

    if resource_type == "todo_list":
        res = await db.execute(
            select(TodoList).where(
                TodoList.id == item_id,
                TodoList.tenant_id == actor.tenant_id,
                TodoList.deleted_at.is_not(None),
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该待办清单")
        await db.delete(item)
        await record_audit(db, actor, "purge_todo_list", "todo_list", item_id, f"永久删除待办清单「{item.name}」")
        await db.commit()
        return

    raise HTTPException(status_code=400, detail="不支持的资源类型")


async def empty_trash(db: AsyncSession, actor: ActorContext) -> int:
    notes_res = await db.execute(
        select(Note.id).where(Note.tenant_id == actor.tenant_id, Note.deleted_at.is_not(None))
    )
    note_ids = list(notes_res.scalars().all())
    for nid in note_ids:
        await delete_item_embedding(db, actor.tenant_id, "note", nid)

    mems_res = await db.execute(
        select(Memory.id).where(Memory.tenant_id == actor.tenant_id, Memory.deleted_at.is_not(None))
    )
    mem_ids = list(mems_res.scalars().all())
    for mid in mem_ids:
        await delete_item_embedding(db, actor.tenant_id, "memory", mid)

    groups_res = await db.execute(
        select(NoteGroup.id).where(
            NoteGroup.tenant_id == actor.tenant_id, NoteGroup.deleted_at.is_not(None)
        )
    )
    group_ids = list(groups_res.scalars().all())

    todos_res = await db.execute(
        select(TodoItem.id).where(
            TodoItem.tenant_id == actor.tenant_id, TodoItem.deleted_at.is_not(None)
        )
    )
    todo_ids = list(todos_res.scalars().all())

    todo_lists_res = await db.execute(
        select(TodoList.id).where(
            TodoList.tenant_id == actor.tenant_id, TodoList.deleted_at.is_not(None)
        )
    )
    todo_list_ids = list(todo_lists_res.scalars().all())

    await db.execute(
        delete(Note).where(Note.tenant_id == actor.tenant_id, Note.deleted_at.is_not(None))
    )
    await db.execute(
        delete(Memory).where(Memory.tenant_id == actor.tenant_id, Memory.deleted_at.is_not(None))
    )
    await db.execute(
        delete(NoteGroup).where(
            NoteGroup.tenant_id == actor.tenant_id, NoteGroup.deleted_at.is_not(None)
        )
    )
    await db.execute(
        delete(TodoItem).where(
            TodoItem.tenant_id == actor.tenant_id, TodoItem.deleted_at.is_not(None)
        )
    )
    await db.execute(
        delete(TodoList).where(
            TodoList.tenant_id == actor.tenant_id, TodoList.deleted_at.is_not(None)
        )
    )
    total = len(note_ids) + len(mem_ids) + len(group_ids) + len(todo_ids) + len(todo_list_ids)
    await record_audit(db, actor, "empty_trash", "trash", None, f"清空回收站（共 {total} 项）")
    await db.commit()
    return total
