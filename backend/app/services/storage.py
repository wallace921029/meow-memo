from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    EmbeddingChunk,
    FileAsset,
    KnowledgeChunk,
    Memory,
    Note,
    NoteGroup,
    TaskItem,
    TaskProject,
    TaskSubtask,
    TodoItem,
    TodoList,
    TodoSubtask,
    User,
)

MIB = 1024 * 1024
GIB = 1024 * 1024 * 1024


@dataclass(frozen=True)
class UserLevelSpec:
    level: int
    code: str
    name_zh: str
    name_en: str
    quota_gb: int | None
    quota_bytes: int | None
    max_file_mb: int = 10
    max_file_bytes: int = 10 * MIB
    is_hidden: bool = False

    @property
    def is_unlimited(self) -> bool:
        return self.quota_bytes is None

    @property
    def max_file_label(self) -> str:
        if self.max_file_mb >= 1024:
            if self.max_file_mb % 1024 == 0:
                return f"{self.max_file_mb // 1024} GB"
            return f"{self.max_file_mb / 1024:.1f} GB"
        return f"{self.max_file_mb} MB"


USER_LEVEL_SPECS: dict[int, UserLevelSpec] = {
    1: UserLevelSpec(
        level=1,
        code="loaf_kitten",
        name_zh="揣手小猫",
        name_en="Loaf Kitten",
        quota_gb=1,
        quota_bytes=1 * GIB,
        max_file_mb=10,
        max_file_bytes=10 * MIB,
    ),
    2: UserLevelSpec(
        level=2,
        code="kneading_cat",
        name_zh="踩奶小猫",
        name_en="Kneading Cat",
        quota_gb=5,
        quota_bytes=5 * GIB,
        max_file_mb=25,
        max_file_bytes=25 * MIB,
    ),
    3: UserLevelSpec(
        level=3,
        code="purring_cat",
        name_zh="呼噜小猫",
        name_en="Purring Cat",
        quota_gb=10,
        quota_bytes=10 * GIB,
        max_file_mb=50,
        max_file_bytes=50 * MIB,
    ),
    4: UserLevelSpec(
        level=4,
        code="belly_up_cat",
        name_zh="翻肚皮猫",
        name_en="Belly-Up Cat",
        quota_gb=50,
        quota_bytes=50 * GIB,
        max_file_mb=100,
        max_file_bytes=100 * MIB,
    ),
    5: UserLevelSpec(
        level=5,
        code="cosmic_tabby",
        name_zh="飞天大橘",
        name_en="Cosmic Tabby",
        quota_gb=100,
        quota_bytes=100 * GIB,
        max_file_mb=200,
        max_file_bytes=200 * MIB,
    ),
    6: UserLevelSpec(
        level=6,
        code="meow_creator",
        name_zh="喵星造物主",
        name_en="Meow Creator",
        quota_gb=None,
        quota_bytes=None,
        max_file_mb=200,
        max_file_bytes=200 * MIB,
        is_hidden=True,
    ),
}

MIN_USER_LEVEL = 1
MAX_USER_LEVEL = 6


def get_level_spec(level: int | None) -> UserLevelSpec:
    clamped = max(MIN_USER_LEVEL, min(MAX_USER_LEVEL, int(level or 1)))
    return USER_LEVEL_SPECS[clamped]


def text_bytes(*parts: str | list[str] | None) -> int:
    total = 0
    for p in parts:
        if not p:
            continue
        if isinstance(p, list):
            for item in p:
                if item:
                    total += len(str(item).encode("utf-8"))
        else:
            total += len(str(p).encode("utf-8"))
    return total


def _col_octet_len(col):
    return func.coalesce(func.octet_length(col), 0)


@dataclass
class StorageBreakdown:
    notes_bytes: int = 0
    todos_bytes: int = 0
    tasks_bytes: int = 0
    knowledge_bytes: int = 0
    memories_bytes: int = 0
    files_bytes: int = 0
    embeddings_bytes: int = 0

    @property
    def total_bytes(self) -> int:
        return (
            self.notes_bytes
            + self.todos_bytes
            + self.tasks_bytes
            + self.knowledge_bytes
            + self.memories_bytes
            + self.files_bytes
            + self.embeddings_bytes
        )


async def compute_storage_breakdown(db: AsyncSession, tenant_id: str) -> StorageBreakdown:
    bulk = await compute_bulk_storage_breakdowns(db, [tenant_id])
    return bulk.get(tenant_id, StorageBreakdown())


async def compute_bulk_storage_breakdowns(
    db: AsyncSession, tenant_ids: list[str]
) -> dict[str, StorageBreakdown]:
    """Batch compute per-module storage breakdowns for multiple users."""
    result: dict[str, StorageBreakdown] = {tid: StorageBreakdown() for tid in tenant_ids}
    if not tenant_ids:
        return result

    async def _accumulate(stmt, attr: str) -> None:
        for tid, b in (await db.execute(stmt)).all():
            bd = result.get(tid)
            if bd is not None:
                setattr(bd, attr, getattr(bd, attr) + int(b or 0))

    await _accumulate(
        select(
            Note.tenant_id,
            func.coalesce(func.sum(_col_octet_len(Note.title) + _col_octet_len(Note.content)), 0),
        )
        .where(Note.tenant_id.in_(tenant_ids))
        .group_by(Note.tenant_id),
        "notes_bytes",
    )
    await _accumulate(
        select(NoteGroup.tenant_id, func.coalesce(func.sum(_col_octet_len(NoteGroup.name)), 0))
        .where(NoteGroup.tenant_id.in_(tenant_ids))
        .group_by(NoteGroup.tenant_id),
        "notes_bytes",
    )
    await _accumulate(
        select(
            TodoItem.tenant_id,
            func.coalesce(
                func.sum(_col_octet_len(TodoItem.title) + _col_octet_len(TodoItem.description)),
                0,
            ),
        )
        .where(TodoItem.tenant_id.in_(tenant_ids))
        .group_by(TodoItem.tenant_id),
        "todos_bytes",
    )
    await _accumulate(
        select(TodoList.tenant_id, func.coalesce(func.sum(_col_octet_len(TodoList.name)), 0))
        .where(TodoList.tenant_id.in_(tenant_ids))
        .group_by(TodoList.tenant_id),
        "todos_bytes",
    )
    await _accumulate(
        select(
            TodoSubtask.tenant_id, func.coalesce(func.sum(_col_octet_len(TodoSubtask.title)), 0)
        )
        .where(TodoSubtask.tenant_id.in_(tenant_ids))
        .group_by(TodoSubtask.tenant_id),
        "todos_bytes",
    )
    await _accumulate(
        select(
            TaskItem.tenant_id,
            func.coalesce(
                func.sum(_col_octet_len(TaskItem.title) + _col_octet_len(TaskItem.description)),
                0,
            ),
        )
        .where(TaskItem.tenant_id.in_(tenant_ids))
        .group_by(TaskItem.tenant_id),
        "tasks_bytes",
    )
    await _accumulate(
        select(
            TaskProject.tenant_id,
            func.coalesce(
                func.sum(
                    _col_octet_len(TaskProject.name) + _col_octet_len(TaskProject.description)
                ),
                0,
            ),
        )
        .where(TaskProject.tenant_id.in_(tenant_ids))
        .group_by(TaskProject.tenant_id),
        "tasks_bytes",
    )
    await _accumulate(
        select(
            TaskSubtask.tenant_id, func.coalesce(func.sum(_col_octet_len(TaskSubtask.title)), 0)
        )
        .where(TaskSubtask.tenant_id.in_(tenant_ids))
        .group_by(TaskSubtask.tenant_id),
        "tasks_bytes",
    )
    await _accumulate(
        select(
            Memory.tenant_id,
            func.coalesce(
                func.sum(_col_octet_len(Memory.summary) + _col_octet_len(Memory.content)), 0
            ),
        )
        .where(Memory.tenant_id.in_(tenant_ids))
        .group_by(Memory.tenant_id),
        "memories_bytes",
    )
    await _accumulate(
        select(
            FileAsset.tenant_id,
            func.coalesce(func.sum(FileAsset.size_bytes), 0),
        )
        .where(FileAsset.tenant_id.in_(tenant_ids))
        .group_by(FileAsset.tenant_id),
        "files_bytes",
    )
    await _accumulate(
        select(
            EmbeddingChunk.tenant_id,
            func.coalesce(func.sum(func.length(EmbeddingChunk.vector_bytes)), 0),
        )
        .where(EmbeddingChunk.tenant_id.in_(tenant_ids))
        .group_by(EmbeddingChunk.tenant_id),
        "embeddings_bytes",
    )
    knowledge = (
        ("knowledge_bytes", _col_octet_len(KnowledgeChunk.text)),
        ("embeddings_bytes", func.coalesce(func.length(KnowledgeChunk.vector_bytes), 0)),
    )
    for attr, size in knowledge:
        await _accumulate(
            select(KnowledgeChunk.tenant_id, func.sum(size))
            .where(KnowledgeChunk.tenant_id.in_(tenant_ids))
            .group_by(KnowledgeChunk.tenant_id),
            attr,
        )

    return result


async def check_storage_quota(
    db: AsyncSession, owner_tenant_id: str, additional_bytes: int
) -> None:
    """Enforce owner's tier storage quota on write operations with positive growth."""
    if additional_bytes <= 0:
        return
    level = (
        await db.execute(select(User.level).where(User.id == owner_tenant_id))
    ).scalar_one_or_none()
    spec = get_level_spec(level)
    if spec.quota_bytes is None:
        # Hidden Lv.6 unlimited storage
        return
    breakdown = await compute_storage_breakdown(db, owner_tenant_id)
    if breakdown.total_bytes + additional_bytes > spec.quota_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=(
                f"存储空间已达上限（当前等级 Lv.{spec.level} {spec.name_zh}，配额 {spec.quota_gb} GB），"
                "请清理回收站或联系管理员升级等级"
            ),
        )
