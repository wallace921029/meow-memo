from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import and_, delete, desc, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.models.models import (
    EmbeddingModel,
    FileAsset,
    InviteCode,
    KnowledgeBase,
    KnowledgeDocument,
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
)
from app.schemas.trash import TrashItemOut
from app.services.audit import ActorContext, record_audit
from app.services.embedding import (
    build_memory_texts,
    build_note_texts,
    delete_item_embedding,
)
from app.services.embedding_queue import embed_after_save
from app.services.files import cleanup_storage_objects, delete_files_for_resources
from app.services.knowledge_queue import wake_workers
from app.services import wiki_sources
from app.services.notes import make_excerpt

# Records restored and purged without side effects on others: resource type -> (model, name column, label used in messages).
CHILD_RESOURCES = {
    "todo_subtask": (TodoSubtask, "title", "待办子任务"),
    "task_subtask": (TaskSubtask, "title", "任务子任务"),
    "task_column": (TaskColumn, "name", "阶段"),
    "file": (FileAsset, "original_filename", "文件"),
    "invite_code": (InviteCode, "code", "邀请码"),
    "embedding_model": (EmbeddingModel, "model", "Embedding 模型"),
}


KNOWLEDGE_RESOURCES = {
    "knowledge_base": (KnowledgeBase, "name", "知识库"),
    "knowledge_document": (KnowledgeDocument, "title", "知识库文档"),
}


async def _list_deleted_children(db: AsyncSession, tenant_id: str) -> list[TrashItemOut]:
    parent_joins = {
        "todo_subtask": (TodoItem.id, TodoItem.title, TodoSubtask.todo_id),
        "task_subtask": (TaskItem.id, TaskItem.title, TaskSubtask.task_id),
        "task_column": (TaskProject.id, TaskProject.name, TaskColumn.project_id),
    }
    items: list[TrashItemOut] = []
    for resource_type, (parent_id, parent_title, foreign_key) in parent_joins.items():
        model, name, label = CHILD_RESOURCES[resource_type]
        rows = await db.execute(
            select(model, parent_id, parent_title)
            .join(parent_id.class_, parent_id == foreign_key)
            .where(model.tenant_id == tenant_id, model.deleted_at.is_not(None))
        )
        items.extend(
            TrashItemOut(
                resource_type=resource_type,
                id=row.id,
                title=getattr(row, name),
                preview=f"{label}，属于「{title}」",
                deleted_at=row.deleted_at,
                extra={"parent_id": pid},
            )
            for row, pid, title in rows.all()
        )
    files = await db.scalars(
        select(FileAsset).where(FileAsset.tenant_id == tenant_id, FileAsset.deleted_at.is_not(None))
    )
    items.extend(
        TrashItemOut(
            resource_type="file",
            id=asset.id,
            title=asset.original_filename,
            preview="附件与图片",
            deleted_at=asset.deleted_at,
            extra={"module": asset.resource_type, "size_bytes": asset.size_bytes},
        )
        for asset in files.all()
    )
    codes = await db.scalars(
        select(InviteCode).where(
            InviteCode.tenant_id == tenant_id, InviteCode.deleted_at.is_not(None)
        )
    )
    items.extend(
        TrashItemOut(
            resource_type="invite_code",
            id=code.id,
            title=code.code,
            preview=code.note or "注册邀请码",
            deleted_at=code.deleted_at,
            extra={"used_count": code.used_count, "max_uses": code.max_uses},
        )
        for code in codes.all()
    )
    models = await db.scalars(
        select(EmbeddingModel).where(
            EmbeddingModel.tenant_id == tenant_id, EmbeddingModel.deleted_at.is_not(None)
        )
    )
    items.extend(
        TrashItemOut(
            resource_type="embedding_model",
            id=model.id,
            title=model.model,
            preview=model.base_url,
            deleted_at=model.deleted_at,
            extra={"provider": model.provider},
        )
        for model in models.all()
    )
    return items


async def _get_deleted_child(db: AsyncSession, tenant_id: str, resource_type: str, item_id: str):
    model, name, label = CHILD_RESOURCES[resource_type]
    item = await db.get(model, item_id)
    if item is None or item.tenant_id != tenant_id or item.deleted_at is None:
        raise HTTPException(status_code=404, detail=f"回收站中未找到该{label}")
    return item, getattr(item, name), label


async def _get_deleted_knowledge(
    db: AsyncSession, tenant_id: str, resource_type: str, item_id: str
):
    model, name, label = KNOWLEDGE_RESOURCES[resource_type]
    item = await db.get(model, item_id)
    if item is None or item.tenant_id != tenant_id or item.deleted_at is None:
        raise HTTPException(status_code=404, detail=f"回收站中未找到该{label}")
    return item, getattr(item, name), label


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

    proj_map_res = await db.execute(
        select(TaskProject.id, TaskProject.key).where(TaskProject.tenant_id == tenant_id)
    )
    proj_key_map = {pid: key for pid, key in proj_map_res.all()}

    tasks_res = await db.execute(
        select(TaskItem)
        .where(TaskItem.tenant_id == tenant_id, TaskItem.deleted_at.is_not(None))
        .order_by(desc(TaskItem.deleted_at))
    )
    for task in tasks_res.scalars().all():
        pkey = proj_key_map.get(task.project_id, "TASK")
        items.append(
            TrashItemOut(
                resource_type="task",
                id=task.id,
                title=task.title,
                preview=make_excerpt(task.description, 120),
                deleted_at=task.deleted_at or utcnow(),
                extra={
                    "priority": task.priority,
                    "issue_type": task.issue_type,
                    "issue_key": f"{pkey}-{task.issue_number}",
                    "due_date": task.due_date.isoformat() if task.due_date else None,
                },
            )
        )

    task_projects_res = await db.execute(
        select(TaskProject)
        .where(TaskProject.tenant_id == tenant_id, TaskProject.deleted_at.is_not(None))
        .order_by(desc(TaskProject.deleted_at))
    )
    for proj in task_projects_res.scalars().all():
        items.append(
            TrashItemOut(
                resource_type="task_project",
                id=proj.id,
                title=proj.name,
                preview=make_excerpt(proj.description, 120) or "计划",
                deleted_at=proj.deleted_at or utcnow(),
                extra={"color": proj.color, "key": proj.key},
            )
        )

    bases = await db.scalars(
        select(KnowledgeBase).where(
            KnowledgeBase.tenant_id == tenant_id, KnowledgeBase.deleted_at.is_not(None)
        )
    )
    items.extend(
        TrashItemOut(
            resource_type="knowledge_base",
            id=base.id,
            title=base.name,
            preview=base.description or "知识库及其中的文档",
            deleted_at=base.deleted_at,
        )
        for base in bases.all()
    )
    documents = await db.execute(
        select(KnowledgeDocument, KnowledgeBase.name)
        .join(KnowledgeBase, KnowledgeBase.id == KnowledgeDocument.base_id)
        .where(
            KnowledgeDocument.tenant_id == tenant_id, KnowledgeDocument.deleted_at.is_not(None)
        )
    )
    items.extend(
        TrashItemOut(
            resource_type="knowledge_document",
            id=document.id,
            title=document.title,
            preview=f"知识库「{base_name}」的文档",
            deleted_at=document.deleted_at,
            extra={"parent_id": document.base_id},
        )
        for document, base_name in documents.all()
    )

    items.extend(await _list_deleted_children(db, tenant_id))
    items.sort(key=lambda x: ensure_utc(x.deleted_at), reverse=True)
    return items


async def _live_group_id(db: AsyncSession, group_id: str | None) -> str | None:
    """The folder, or the closest one above it that is not in the trash itself."""
    while group_id is not None:
        group = await db.get(NoteGroup, group_id)
        if group is None:
            return None
        if group.deleted_at is None:
            return group.id
        group_id = group.parent_id
    return None


async def _restore_notes(db: AsyncSession, actor: ActorContext, notes: list[Note]) -> None:
    """Commits. The notes have to be in folders that are not in the trash."""
    from app.services.wiki_links import relink_broken_links_for_note, sync_note_links
    from app.services.wiki_topics import list_restored

    for note in notes:
        note.deleted_at = None
    await db.flush()
    for note in notes:
        await sync_note_links(db, note)
        await relink_broken_links_for_note(db, note)
    await db.commit()
    await list_restored(db, actor, notes)
    for note in notes:
        await embed_after_save(db, actor.tenant_id, "note", note.id, build_note_texts(note))


async def _entries_of(
    db: AsyncSession, actor: ActorContext, notes: list[Note], deleted_at: datetime | None
) -> list[Note]:
    """Wiki entries that went to the trash because these notes did."""
    if deleted_at is None:
        return []
    ids = {note.id for note in notes}
    sources = {("note", note.id): note.title for note in notes}
    found = await wiki_sources.find_trashed_entries(db, actor.tenant_id, sources, {deleted_at})
    return [entry for entry in found if entry.id not in ids]


async def _restore_group(db: AsyncSession, actor: ActorContext, group: NoteGroup) -> None:
    """Also restores what was deleted together with the folder, but nothing deleted before that."""
    deleted_at = group.deleted_at
    group.parent_id = await _live_group_id(db, group.parent_id)
    deleted = await db.scalars(
        select(NoteGroup).where(
            NoteGroup.tenant_id == actor.tenant_id, NoteGroup.deleted_at == deleted_at
        )
    )
    children: dict[str | None, list[NoteGroup]] = {}
    for other in deleted.all():
        if other.id != group.id:
            children.setdefault(other.parent_id, []).append(other)
    groups = [group]
    for parent in groups:
        groups.extend(children.get(parent.id, []))
    notes = await db.scalars(
        select(Note).where(
            Note.tenant_id == actor.tenant_id,
            Note.group_id.in_([g.id for g in groups]),
            Note.deleted_at == deleted_at,
        )
    )
    restored = list(notes.all())
    restored += await _entries_of(db, actor, restored, deleted_at)
    for g in groups:
        g.deleted_at = None
    await _restore_notes(db, actor, restored)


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
        entries = await _entries_of(db, actor, [item], item.deleted_at)
        item.group_id = await _live_group_id(db, item.group_id)
        await record_audit(db, actor, "restore_note", "note", item.id, f"从回收站恢复笔记「{item.title}」")
        await _restore_notes(db, actor, [item, *entries])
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
        await embed_after_save(db, actor.tenant_id, "memory", item.id, build_memory_texts(item))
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
        await record_audit(db, actor, "restore_note_group", "note_group", item.id, f"从回收站恢复分组「{item.name}」")
        await _restore_group(db, actor, item)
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
        if item.list_id is not None:
            lst = await db.get(TodoList, item.list_id)
            if lst is None or lst.deleted_at is not None:
                item.list_id = None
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
        # Also what was deleted together with the list, but nothing deleted before that.
        await db.execute(
            update(TodoItem)
            .where(TodoItem.list_id == item.id, TodoItem.deleted_at == item.deleted_at)
            .values(deleted_at=None)
        )
        item.deleted_at = None
        await record_audit(db, actor, "restore_todo_list", "todo_list", item.id, f"从回收站恢复待办清单「{item.name}」")
        await db.commit()
        return

    if resource_type == "task":
        res = await db.execute(
            select(TaskItem).where(
                TaskItem.id == item_id,
                TaskItem.tenant_id == actor.tenant_id,
                TaskItem.deleted_at.is_not(None),
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该任务")
        # Ensure parent project is also active (restore it if needed so task is visible)
        proj = await db.get(TaskProject, item.project_id)
        if proj is not None and proj.tenant_id == actor.tenant_id and proj.deleted_at is not None:
            proj.deleted_at = None
        item.deleted_at = None
        await record_audit(db, actor, "restore_task", "task", item.id, f"从回收站恢复任务「{item.title}」")
        await db.commit()
        return

    if resource_type == "task_project":
        res = await db.execute(
            select(TaskProject).where(
                TaskProject.id == item_id,
                TaskProject.tenant_id == actor.tenant_id,
                TaskProject.deleted_at.is_not(None),
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该计划")
        await db.execute(
            update(TaskItem)
            .where(TaskItem.project_id == item.id, TaskItem.deleted_at == item.deleted_at)
            .values(deleted_at=None)
        )
        item.deleted_at = None
        await record_audit(
            db, actor, "restore_task_project", "task_project", item.id, f"从回收站恢复计划「{item.name}」"
        )
        await db.commit()
        return

    if resource_type in KNOWLEDGE_RESOURCES:
        item, name, label = await _get_deleted_knowledge(db, actor.tenant_id, resource_type, item_id)
        times = {item.deleted_at}
        base_id = item.id
        if isinstance(item, KnowledgeDocument):
            # A document is only visible in a base that is not deleted itself.
            base_id = item.base_id
            base = await db.get(KnowledgeBase, item.base_id)
            if base is not None and base.deleted_at is not None:
                times.add(base.deleted_at)
                base.deleted_at = None
        item.deleted_at = None
        await db.flush()
        documents = await db.execute(
            select(KnowledgeDocument.id, KnowledgeDocument.title).where(
                KnowledgeDocument.base_id == base_id, KnowledgeDocument.deleted_at.is_(None)
            )
        )
        sources = {("document", id_): title for id_, title in documents}
        entries = await wiki_sources.find_trashed_entries(db, actor.tenant_id, sources, times)
        await record_audit(
            db, actor, f"restore_{resource_type}", resource_type, item_id, f"从回收站恢复{label}「{name}」"
        )
        await _restore_notes(db, actor, entries)
        # It may have been deleted before it was processed.
        wake_workers()
        return

    if resource_type in CHILD_RESOURCES:
        item, name, label = await _get_deleted_child(db, actor.tenant_id, resource_type, item_id)
        item.deleted_at = None
        await record_audit(
            db, actor, f"restore_{resource_type}", resource_type, item_id, f"从回收站恢复{label}「{name}」"
        )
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
        objects = await delete_files_for_resources(db, actor.tenant_id, "note", [item.id])
        await db.delete(item)
        await record_audit(db, actor, "purge_note", "note", item_id, f"永久删除笔记「{item.title}」")
        await db.commit()
        await cleanup_storage_objects(objects)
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
        objects = await delete_files_for_resources(db, actor.tenant_id, "todo", [item.id])
        await db.delete(item)
        await record_audit(db, actor, "purge_todo", "todo", item_id, f"永久删除待办「{item.title}」")
        await db.commit()
        await cleanup_storage_objects(objects)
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

    if resource_type == "task":
        res = await db.execute(
            select(TaskItem).where(
                TaskItem.id == item_id,
                TaskItem.tenant_id == actor.tenant_id,
                TaskItem.deleted_at.is_not(None),
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该任务")
        objects = await delete_files_for_resources(db, actor.tenant_id, "task", [item.id])
        await db.delete(item)
        await record_audit(db, actor, "purge_task", "task", item_id, f"永久删除任务「{item.title}」")
        await db.commit()
        await cleanup_storage_objects(objects)
        return

    if resource_type == "task_project":
        res = await db.execute(
            select(TaskProject).where(
                TaskProject.id == item_id,
                TaskProject.tenant_id == actor.tenant_id,
                TaskProject.deleted_at.is_not(None),
            )
        )
        item = res.scalar_one_or_none()
        if not item:
            raise HTTPException(status_code=404, detail="回收站中未找到该计划")
        task_ids = list(await db.scalars(select(TaskItem.id).where(TaskItem.project_id == item.id)))
        objects = await delete_files_for_resources(db, actor.tenant_id, "task", task_ids)
        await db.delete(item)
        await record_audit(
            db, actor, "purge_task_project", "task_project", item_id, f"永久删除计划「{item.name}」"
        )
        await db.commit()
        await cleanup_storage_objects(objects)
        return

    if resource_type in KNOWLEDGE_RESOURCES:
        item, name, label = await _get_deleted_knowledge(db, actor.tenant_id, resource_type, item_id)
        column = KnowledgeDocument.id if isinstance(item, KnowledgeDocument) else KnowledgeDocument.base_id
        document_ids = list(
            await db.scalars(select(KnowledgeDocument.id).where(column == item.id))
        )
        objects = await delete_files_for_resources(db, actor.tenant_id, "knowledge", document_ids)
        # Documents and passages are removed by the database along with their parent.
        await db.delete(item)
        await record_audit(
            db, actor, f"purge_{resource_type}", resource_type, item_id, f"永久删除{label}「{name}」"
        )
        await db.commit()
        await cleanup_storage_objects(objects)
        return

    if resource_type in CHILD_RESOURCES:
        item, name, label = await _get_deleted_child(db, actor.tenant_id, resource_type, item_id)
        await db.delete(item)
        await record_audit(
            db, actor, f"purge_{resource_type}", resource_type, item_id, f"永久删除{label}「{name}」"
        )
        await db.commit()
        if resource_type == "file":
            await cleanup_storage_objects([(item.storage_backend, item.storage_key)])
        return

    raise HTTPException(status_code=400, detail="不支持的资源类型")


async def empty_trash(db: AsyncSession, actor: ActorContext) -> int:
    # Children first, so records removed along with their parent are not handled twice.
    objects: list[tuple[str, str]] = []
    child_count = 0
    for model, _, _ in CHILD_RESOURCES.values():
        rows = await db.scalars(
            select(model).where(model.tenant_id == actor.tenant_id, model.deleted_at.is_not(None))
        )
        for row in rows.all():
            if isinstance(row, FileAsset):
                objects.append((row.storage_backend, row.storage_key))
            await db.delete(row)
            child_count += 1
    await db.flush()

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

    tasks_res = await db.execute(
        select(TaskItem.id).where(
            TaskItem.tenant_id == actor.tenant_id, TaskItem.deleted_at.is_not(None)
        )
    )
    task_ids = list(tasks_res.scalars().all())

    task_projects_res = await db.execute(
        select(TaskProject.id).where(
            TaskProject.tenant_id == actor.tenant_id, TaskProject.deleted_at.is_not(None)
        )
    )
    task_project_ids = list(task_projects_res.scalars().all())

    # Documents of a deleted base go with it, whether they were deleted themselves or not.
    trashed_bases = select(KnowledgeBase.id).where(
        KnowledgeBase.tenant_id == actor.tenant_id, KnowledgeBase.deleted_at.is_not(None)
    )
    trashed_documents = and_(
        KnowledgeDocument.tenant_id == actor.tenant_id,
        or_(KnowledgeDocument.deleted_at.is_not(None), KnowledgeDocument.base_id.in_(trashed_bases)),
    )
    base_ids = list(await db.scalars(trashed_bases))
    document_ids = list(await db.scalars(select(KnowledgeDocument.id).where(trashed_documents)))
    objects += await delete_files_for_resources(db, actor.tenant_id, "knowledge", document_ids)
    await db.flush()
    await db.execute(delete(KnowledgeDocument).where(trashed_documents))
    await db.execute(delete(KnowledgeBase).where(KnowledgeBase.id.in_(base_ids)))

    objects += await delete_files_for_resources(db, actor.tenant_id, "note", note_ids)
    objects += await delete_files_for_resources(db, actor.tenant_id, "todo", todo_ids)
    objects += await delete_files_for_resources(db, actor.tenant_id, "task", task_ids)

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
    await db.execute(
        delete(TaskItem).where(
            TaskItem.tenant_id == actor.tenant_id, TaskItem.deleted_at.is_not(None)
        )
    )
    await db.execute(
        delete(TaskProject).where(
            TaskProject.tenant_id == actor.tenant_id, TaskProject.deleted_at.is_not(None)
        )
    )
    total = (
        len(note_ids)
        + len(mem_ids)
        + len(group_ids)
        + len(todo_ids)
        + len(todo_list_ids)
        + len(task_ids)
        + len(task_project_ids)
        + len(base_ids)
        + len(document_ids)
        + child_count
    )
    await record_audit(db, actor, "empty_trash", "trash", None, f"清空回收站（共 {total} 项）")
    await db.commit()
    await cleanup_storage_objects(objects)
    return total
