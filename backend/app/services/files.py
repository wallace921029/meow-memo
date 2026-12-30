from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import mimetypes
import os
import re
import tempfile
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import quote, urlencode

import httpx
from fastapi import HTTPException, UploadFile, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import ensure_utc, utcnow
from app.models.models import (
    FileAsset,
    KnowledgeBase,
    KnowledgeDocument,
    Note,
    NoteShare,
    TaskItem,
    TodoItem,
    User,
    new_uuid,
)
from app.schemas.files import (
    FileAssetOut,
    FileCategory,
    FileListPageOut,
    FileListSummaryOut,
    FileResourceType,
)
from app.schemas.friends import UserBriefOut
from app.services.audit import ActorContext, record_audit
from app.services.file_storage import (
    CHUNK_SIZE,
    StorageObjectNotFoundError,
    get_storage_backend,
)
from app.services.friends import (
    load_user_briefs,
    resolve_note_access,
    resolve_task_project_access,
    resolve_todo_item_access,
    role_at_least,
)
from app.services.note_shares import _is_share_expired, _verify_share_access_token
from app.services.storage import UserLevelSpec, check_storage_quota, get_level_spec

logger = logging.getLogger(__name__)

SIGNED_URL_TTL_SECONDS = 15 * 60

BLOCKED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".exe",
        ".bat",
        ".cmd",
        ".com",
        ".msi",
        ".scr",
        ".pif",
        ".cpl",
        ".dll",
        ".so",
        ".dylib",
        ".ps1",
        ".vbs",
        ".vbe",
        ".wsf",
        ".wsh",
        ".jar",
        ".app",
        ".dmg",
        ".pkg",
        ".deb",
        ".rpm",
        ".hta",
        ".html",
        ".htm",
        ".xhtml",
        ".mhtml",
        ".swf",
        ".php",
        ".jsp",
        ".asp",
        ".aspx",
        ".cgi",
        ".js",
        ".mjs",
        ".cjs",
        ".sh",
        ".bash",
        ".zsh",
    }
)

SAFE_INLINE_MIMES: frozenset[str] = frozenset(
    {
        "image/png",
        "image/jpeg",
        "image/gif",
        "image/webp",
        "image/avif",
        "image/bmp",
        "image/x-icon",
        "application/pdf",
    }
)

DOCUMENT_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".pdf",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".odt",
        ".ods",
        ".odp",
        ".rtf",
        ".txt",
        ".md",
        ".markdown",
        ".csv",
        ".tsv",
        ".json",
        ".yaml",
        ".yml",
        ".xml",
        ".log",
        ".sql",
    }
)
# Text formats whose MIME type does not start with text/.
TEXT_EXTENSIONS: frozenset[str] = frozenset({".json", ".yaml", ".yml", ".xml", ".sql", ".log"})
INLINE_TEXT_MAX_BYTES = 100 * 1024
MEDIA_EXTENSIONS: frozenset[str] = frozenset(
    {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac", ".opus", ".mp4", ".webm", ".mov", ".mkv"}
)
ARCHIVE_EXTENSIONS: frozenset[str] = frozenset(
    {".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar"}
)


def sanitize_filename(raw_name: str | None) -> tuple[str, str]:
    base = Path((raw_name or "file").replace("\\", "/")).name.strip()
    base = re.sub(r"[\x00-\x1f\x7f]+", "", base).rstrip(" .")
    if not base or base in (".", ".."):
        base = "file"
    if len(base) > 220:
        stem = Path(base).stem[:190]
        ext = Path(base).suffix[:24]
        base = f"{stem}{ext}"
    ext = Path(base).suffix.lower()[:24]
    return base, ext


def detect_mime_and_category(
    filename: str, ext: str, client_mime: str | None
) -> tuple[str, FileCategory]:
    guessed, _ = mimetypes.guess_type(filename)
    mime = (guessed or client_mime or "application/octet-stream").split(";")[0].strip().lower()
    if len(mime) > 128 or not re.fullmatch(r"[a-z0-9.+-]+/[a-z0-9.+-]+", mime):
        mime = "application/octet-stream"
    if ext == ".webp":
        mime = "image/webp"
    elif ext == ".avif":
        mime = "image/avif"
    elif ext == ".md" or ext == ".markdown":
        mime = "text/markdown"

    if mime.startswith("image/") and mime in SAFE_INLINE_MIMES:
        return mime, "image"
    if ext in MEDIA_EXTENSIONS or mime.startswith(("audio/", "video/")):
        return mime, "media"
    if ext in ARCHIVE_EXTENSIONS:
        return mime, "archive"
    if ext in DOCUMENT_EXTENSIONS or mime.startswith("text/") or mime == "application/pdf":
        return mime, "document"
    return mime, "other"


def sign_file_access(file_id: str, expires_ts: int) -> str:
    secret = get_settings().app_secret_key.encode("utf-8")
    msg = f"file:{file_id}:{expires_ts}".encode()
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()[:32]


def verify_file_signature(file_id: str, exp: int | None, sig: str | None) -> bool:
    if exp is None or not sig:
        return False
    now_ts = int(utcnow().timestamp())
    if exp < now_ts:
        return False
    expected = sign_file_access(file_id, exp)
    return sig.isascii() and hmac.compare_digest(expected, sig.strip())


def build_signed_file_urls(file_id: str) -> tuple[str, str, str]:
    content_url = f"/api/v1/files/{file_id}/content"
    exp = int(utcnow().timestamp()) + SIGNED_URL_TTL_SECONDS
    sig = sign_file_access(file_id, exp)
    qs = urlencode({"exp": exp, "sig": sig})
    signed_url = f"{content_url}?{qs}"
    download_url = f"{content_url}?{qs}&download=1"
    return content_url, signed_url, download_url


def content_disposition_header(filename: str, *, inline: bool) -> str:
    disposition = "inline" if inline else "attachment"
    ascii_fallback = re.sub(r"[^a-zA-Z0-9._\- ]+", "_", filename).strip() or "file"
    utf8_encoded = quote(filename, safe="")
    return f"{disposition}; filename=\"{ascii_fallback}\"; filename*=UTF-8''{utf8_encoded}"


async def _resolve_target_resource(
    db: AsyncSession,
    user_id: str,
    resource_type: FileResourceType | None,
    resource_id: str | None,
    *,
    require_write: bool,
) -> tuple[str, str | None, str]:
    """Validate access to target resource and return (owner_tenant_id, resource_title, effective_role)."""
    if not resource_type:
        if resource_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="指定 resource_id 时必须同时提供 resource_type",
            )
        return user_id, None, "owner"

    if not resource_id or not resource_id.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="指定 resource_type 时必须提供 resource_id",
        )
    rid = resource_id.strip()

    if resource_type == "note":
        note, role, _ = await resolve_note_access(db, user_id, rid)
        if require_write and not role_at_least(role, "editor"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="只读协作者无权上传或删除文件"
            )
        return note.tenant_id, note.title, role

    if resource_type == "todo":
        todo, role = await resolve_todo_item_access(db, user_id, rid)
        if require_write and not role_at_least(role, "editor"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="只读协作者无权上传或删除文件"
            )
        return todo.tenant_id, todo.title, role

    if resource_type == "task":
        task = (
            await db.execute(
                select(TaskItem).where(TaskItem.id == rid, TaskItem.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if task is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
        _, role = await resolve_task_project_access(db, user_id, task.project_id)
        if require_write and not role_at_least(role, "editor"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="只读协作者无权上传或删除文件"
            )
        return task.tenant_id, task.title, role

    if resource_type == "knowledge":
        # A document is made from its file, so files are not attached to it later on.
        if require_write:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="请在知识库中上传文档"
            )
        document = await db.scalar(
            select(KnowledgeDocument)
            .join(KnowledgeBase, KnowledgeBase.id == KnowledgeDocument.base_id)
            .where(
                KnowledgeDocument.id == rid,
                KnowledgeDocument.tenant_id == user_id,
                KnowledgeDocument.deleted_at.is_(None),
                KnowledgeBase.deleted_at.is_(None),
            )
        )
        if document is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档不存在")
        return user_id, document.title, "owner"

    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不支持的文件归属模块")


async def _load_resource_titles(
    db: AsyncSession, assets: list[FileAsset]
) -> dict[tuple[str, str], str]:
    note_ids = [a.resource_id for a in assets if a.resource_type == "note" and a.resource_id]
    todo_ids = [a.resource_id for a in assets if a.resource_type == "todo" and a.resource_id]
    task_ids = [a.resource_id for a in assets if a.resource_type == "task" and a.resource_id]
    titles: dict[tuple[str, str], str] = {}

    if note_ids:
        rows = (await db.execute(select(Note.id, Note.title).where(Note.id.in_(note_ids)))).all()
        for rid, title in rows:
            titles[("note", rid)] = title
    if todo_ids:
        rows = (
            await db.execute(select(TodoItem.id, TodoItem.title).where(TodoItem.id.in_(todo_ids)))
        ).all()
        for rid, title in rows:
            titles[("todo", rid)] = title
    if task_ids:
        rows = (
            await db.execute(select(TaskItem.id, TaskItem.title).where(TaskItem.id.in_(task_ids)))
        ).all()
        for rid, title in rows:
            titles[("task", rid)] = title
    document_ids = [a.resource_id for a in assets if a.resource_type == "knowledge" and a.resource_id]
    if document_ids:
        rows = await db.execute(
            select(KnowledgeDocument.id, KnowledgeDocument.title).where(
                KnowledgeDocument.id.in_(document_ids)
            )
        )
        for rid, title in rows.all():
            titles[("knowledge", rid)] = title
    return titles


def _to_file_out(
    asset: FileAsset,
    *,
    uploader: UserBriefOut | None = None,
    resource_title: str | None = None,
    can_delete: bool = True,
) -> FileAssetOut:
    content_url, signed_url, download_url = build_signed_file_urls(asset.id)
    is_image = asset.category == "image" and asset.mime_type in SAFE_INLINE_MIMES
    return FileAssetOut(
        id=asset.id,
        tenant_id=asset.tenant_id,
        uploaded_by_user_id=asset.uploaded_by_user_id,
        uploader=uploader,
        resource_type=asset.resource_type,  # type: ignore[arg-type]
        resource_id=asset.resource_id,
        resource_title=resource_title,
        placement=asset.placement,
        original_filename=asset.original_filename,
        mime_type=asset.mime_type,
        extension=asset.extension,
        category=asset.category,  # type: ignore[arg-type]
        size_bytes=int(asset.size_bytes),
        sha256=asset.sha256,
        storage_backend=asset.storage_backend,
        is_image=is_image,
        content_url=content_url,
        signed_url=signed_url,
        download_url=download_url,
        can_delete=can_delete,
        created_at=ensure_utc(asset.created_at) or asset.created_at,
    )


def _check_file_size(size: int, spec: UserLevelSpec) -> None:
    if size > spec.max_file_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"单个文件超过当前等级上限（Lv.{spec.level} {spec.name_zh} 单文件上限 {spec.max_file_mb} MB）",
        )


async def upload_file_asset(
    db: AsyncSession,
    actor: ActorContext,
    upload: UploadFile,
    *,
    from_editor: bool = False,
    resource_type: FileResourceType | None = None,
    resource_id: str | None = None,
    document: KnowledgeDocument | None = None,
) -> FileAssetOut:
    """`document` is a new knowledge document, saved together with its file."""
    if document is not None:
        resource_type, resource_id = "knowledge", document.id
        owner_tenant_id, resource_title = document.tenant_id, document.title
    else:
        owner_tenant_id, resource_title, _ = await _resolve_target_resource(
            db, actor.tenant_id, resource_type, resource_id, require_write=True
        )

    filename, ext = sanitize_filename(upload.filename)
    if ext in BLOCKED_EXTENSIONS or filename.lower() in BLOCKED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"出于安全原因，不支持上传 {ext} 类型的可执行或脚本文件",
        )
    mime_type, category = detect_mime_and_category(filename, ext, upload.content_type)

    inline_image = from_editor and resource_type == "note" and category == "image"

    # Determine single-file size limit from the owner's tier
    owner_level = (
        await db.execute(select(User.level).where(User.id == owner_tenant_id))
    ).scalar_one_or_none()
    owner_spec = get_level_spec(owner_level)
    if upload.size is not None:
        _check_file_size(upload.size, owner_spec)

    # Stream upload to temp file while enforcing single-file limit + computing SHA-256
    fd, tmp_name = tempfile.mkstemp(prefix="meow-upload-")
    tmp_path = Path(tmp_name)
    hasher = hashlib.sha256()
    total_size = 0
    stored = False

    try:
        with os.fdopen(fd, "wb") as out_f:
            while True:
                chunk = await upload.read(CHUNK_SIZE)
                if not chunk:
                    break
                total_size += len(chunk)
                _check_file_size(total_size, owner_spec)
                hasher.update(chunk)
                await asyncio.to_thread(out_f.write, chunk)

        if total_size == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="不能上传空文件",
            )

        # Enforce owner's total storage quota before persisting
        await check_storage_quota(db, owner_tenant_id, total_size)

        file_id = new_uuid()
        now = utcnow()
        storage_key = f"{owner_tenant_id}/{now:%Y/%m}/{file_id}"
        try:
            backend = get_storage_backend()
            await backend.put_file(storage_key, tmp_path, mime_type)
        except (ValueError, OSError, httpx.HTTPError) as exc:
            logger.exception("File storage upload failed")
            raise HTTPException(status_code=503, detail="文件存储不可用，请检查存储配置") from exc
        stored = True

        # Serialize the final quota check for concurrent uploads after slow storage I/O.
        # SQLite takes its write lock on flush, PostgreSQL locks the owner row.
        current_level = await db.scalar(
            select(User.level).where(User.id == owner_tenant_id).with_for_update()
        )
        _check_file_size(total_size, get_level_spec(current_level))
        if document is not None:
            db.add(document)
        else:
            await _resolve_target_resource(
                db, actor.tenant_id, resource_type, resource_id, require_write=True
            )
        asset = FileAsset(
            id=file_id,
            tenant_id=owner_tenant_id,
            uploaded_by_user_id=actor.tenant_id,
            resource_type=resource_type,
            resource_id=resource_id.strip() if resource_id else None,
            # Only the saved Markdown may publish a new image.
            placement="unlinked" if inline_image else "attachment",
            original_filename=filename,
            mime_type=mime_type,
            extension=ext,
            category=category,
            size_bytes=total_size,
            sha256=hasher.hexdigest(),
            storage_backend=backend.name,
            storage_key=storage_key,
            created_at=now,
        )
        await record_audit(
            db,
            actor,
            "upload_file",
            resource_type or "file",
            resource_id or asset.id,
            f"上传{'正文图片' if inline_image else '文件'}「{filename}」（{total_size} B）",
        )
        await db.flush()
        await check_storage_quota(db, owner_tenant_id, total_size)
        db.add(asset)
        await db.commit()
    except Exception:
        await db.rollback()
        if stored:
            await cleanup_storage_objects([(backend.name, storage_key)])
        raise
    finally:
        tmp_path.unlink(missing_ok=True)

    briefs = await load_user_briefs(db, actor.tenant_id, [actor.tenant_id])
    return _to_file_out(
        asset,
        uploader=briefs.get(actor.tenant_id),
        resource_title=resource_title,
        can_delete=True,
    )


async def list_file_assets(
    db: AsyncSession,
    actor: ActorContext,
    *,
    resource_type: FileResourceType | None = None,
    resource_id: str | None = None,
    category: FileCategory | None = None,
    q: str | None = None,
    limit: int = 20,
    offset: int = 0,
    visible_types: Sequence[FileResourceType | None] | None = None,
) -> FileListPageOut:
    """`visible_types` limits the personal listing to modules an MCP key may read, where None
    stands for files that belong to no module."""
    settings = get_settings()
    owner_id = actor.tenant_id
    if resource_id is not None:
        owner_id, resource_title, role = await _resolve_target_resource(
            db, actor.tenant_id, resource_type, resource_id, require_write=False
        )
    spec = get_level_spec(await db.scalar(select(User.level).where(User.id == owner_id)))

    # Mode 1: Resource-scoped attachment listing (supports shared collaborators)
    if resource_type and resource_id:
        can_delete = role_at_least(role, "editor")
        rows = list(
            (
                await db.execute(
                    select(FileAsset)
                    .where(
                        FileAsset.tenant_id == owner_id,
                        FileAsset.resource_type == resource_type,
                        FileAsset.resource_id == resource_id.strip(),
                        FileAsset.deleted_at.is_(None),
                    )
                    .order_by(desc(FileAsset.created_at), FileAsset.id)
                )
            )
            .scalars()
            .all()
        )
        briefs = await load_user_briefs(db, actor.tenant_id, [a.uploaded_by_user_id for a in rows])
        resources = [
            _to_file_out(
                a,
                uploader=briefs.get(a.uploaded_by_user_id or ""),
                resource_title=resource_title,
                can_delete=can_delete,
            )
            for a in rows
            if a.placement != "unlinked" or actor.tenant_id in {a.tenant_id, a.uploaded_by_user_id}
        ]
        items = [a for a in resources if a.placement == "attachment"]
        inline_images = [a for a in resources if a.placement != "attachment"]
        total_bytes = sum(a.size_bytes for a in items)
        return FileListPageOut(
            items=items,
            inline_images=inline_images,
            total=len(items),
            limit=max(1, len(items)),
            offset=0,
            has_more=False,
            summary=FileListSummaryOut(
                total_files=len(items),
                total_bytes=total_bytes,
                max_file_bytes=spec.max_file_bytes,
                max_file_mb=spec.max_file_mb,
                storage_backend=settings.normalized_storage_backend,
            ),
        )

    # Mode 2: Personal Settings File Manager (all files owned by actor.tenant_id)
    conditions = [FileAsset.tenant_id == actor.tenant_id, FileAsset.deleted_at.is_(None)]
    if visible_types is not None:
        visible = FileAsset.resource_type.in_([kind for kind in visible_types if kind])
        if None in visible_types:
            visible = or_(visible, FileAsset.resource_type.is_(None))
        conditions.append(visible)
    summary_row = (
        await db.execute(
            select(
                func.count(FileAsset.id),
                func.coalesce(func.sum(FileAsset.size_bytes), 0),
            ).where(*conditions)
        )
    ).one()
    summary = FileListSummaryOut(
        total_files=int(summary_row[0] or 0),
        total_bytes=int(summary_row[1] or 0),
        max_file_bytes=spec.max_file_bytes,
        max_file_mb=spec.max_file_mb,
        storage_backend=settings.normalized_storage_backend,
    )

    if resource_type:
        conditions.append(FileAsset.resource_type == resource_type)
    if category:
        conditions.append(FileAsset.category == category)
    if q and q.strip():
        pattern = f"%{q.strip().lower()}%"
        conditions.append(func.lower(FileAsset.original_filename).like(pattern))

    total = int(
        (await db.execute(select(func.count(FileAsset.id)).where(*conditions))).scalar_one() or 0
    )
    rows = list(
        (
            await db.execute(
                select(FileAsset)
                .where(*conditions)
                .order_by(desc(FileAsset.created_at), FileAsset.id)
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    titles = await _load_resource_titles(db, rows)
    briefs = await load_user_briefs(db, actor.tenant_id, [a.uploaded_by_user_id for a in rows])
    items = [
        _to_file_out(
            a,
            uploader=briefs.get(a.uploaded_by_user_id or ""),
            resource_title=(
                titles.get((a.resource_type, a.resource_id))
                if a.resource_type and a.resource_id
                else None
            ),
            can_delete=True,
        )
        for a in rows
    ]
    return FileListPageOut(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
        summary=summary,
    )


async def _verify_public_share_file_access(
    db: AsyncSession,
    asset: FileAsset,
    share_token: str,
    share_access: str | None = None,
) -> bool:
    cleaned = share_token.strip()
    if not cleaned or asset.placement == "unlinked":
        return False
    row = (
        await db.execute(
            select(NoteShare, Note)
            .join(Note, NoteShare.note_id == Note.id)
            .where(
                NoteShare.share_token == cleaned,
                NoteShare.is_enabled.is_(True),
                Note.deleted_at.is_(None),
            )
        )
    ).first()
    if row is None:
        return False
    share, note = row
    if _is_share_expired(share):
        return False
    if share.password_hash and not (
        _verify_share_access_token(share_access, share, file_id=asset.id)
        or _verify_share_access_token(share_access, share)
    ):
        return False

    return (
        asset.tenant_id == note.tenant_id
        and asset.resource_type == "note"
        and asset.resource_id == note.id
    )


async def _load_active_file(db: AsyncSession, file_id: str) -> FileAsset:
    asset = await db.get(FileAsset, file_id)
    if asset is None or asset.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文件不存在")
    return asset


async def _user_can_read_file(db: AsyncSession, asset: FileAsset, user_id: str) -> bool:
    if asset.tenant_id == user_id:
        return True
    if not asset.resource_type or not asset.resource_id:
        return False
    if asset.placement == "unlinked" and asset.uploaded_by_user_id != user_id:
        return False
    try:
        await _resolve_target_resource(
            db,
            user_id,
            asset.resource_type,  # type: ignore[arg-type]
            asset.resource_id,
            require_write=False,
        )
    except HTTPException:
        return False
    return True


async def get_file_asset(db: AsyncSession, actor: ActorContext, file_id: str) -> FileAssetOut:
    asset = await _load_active_file(db, file_id)
    if not await _user_can_read_file(db, asset, actor.tenant_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文件不存在")
    titles = await _load_resource_titles(db, [asset])
    briefs = await load_user_briefs(db, actor.tenant_id, [asset.uploaded_by_user_id])
    return _to_file_out(
        asset,
        uploader=briefs.get(asset.uploaded_by_user_id or ""),
        resource_title=titles.get((asset.resource_type or "", asset.resource_id or "")),
    )


async def read_small_text_file(db: AsyncSession, file_id: str) -> str | None:
    """Decoded content of a small text file, else None. The caller must have authorized access."""
    asset = await _load_active_file(db, file_id)
    if asset.size_bytes > INLINE_TEXT_MAX_BYTES:
        return None
    if not asset.mime_type.startswith("text/") and asset.extension not in TEXT_EXTENSIONS:
        return None
    try:
        raw = await get_storage_backend(asset.storage_backend).get_bytes(asset.storage_key)
    except StorageObjectNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文件内容已丢失或被清理")
    except (ValueError, OSError, httpx.HTTPError) as exc:
        logger.exception("File storage read failed")
        raise HTTPException(status_code=503, detail="文件存储不可用，请检查存储配置") from exc
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("gb18030", errors="replace")


async def authorize_and_open_file(
    db: AsyncSession,
    file_id: str,
    *,
    current_user_id: str | None = None,
    exp: int | None = None,
    sig: str | None = None,
    share_token: str | None = None,
    share_access: str | None = None,
):
    asset = await _load_active_file(db, file_id)

    authorized = False
    if verify_file_signature(asset.id, exp, sig):
        authorized = True
    elif share_token:
        authorized = await _verify_public_share_file_access(db, asset, share_token, share_access)
    elif current_user_id:
        authorized = await _user_can_read_file(db, asset, current_user_id)

    if not authorized:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问该文件")

    try:
        backend = get_storage_backend(asset.storage_backend)
        stream = await backend.open_stream(asset.storage_key)
    except StorageObjectNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文件内容已丢失或被清理")
    except (ValueError, OSError, httpx.HTTPError) as exc:
        logger.exception("File storage read failed")
        raise HTTPException(status_code=503, detail="文件存储不可用，请检查存储配置") from exc
    return asset, stream


async def soft_delete_file_asset(db: AsyncSession, actor: ActorContext, file_id: str) -> None:
    """Move a file to its owner's trash. The stored object stays until the trash is purged."""
    asset = await _load_active_file(db, file_id)

    allowed = asset.tenant_id == actor.tenant_id
    if not allowed and asset.resource_type and asset.resource_id:
        _, _, role = await _resolve_target_resource(
            db,
            actor.tenant_id,
            asset.resource_type,  # type: ignore[arg-type]
            asset.resource_id,
            require_write=True,
        )
        allowed = role_at_least(role, "editor")

    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权删除该文件")

    res_type = asset.resource_type or "file"
    res_id = asset.resource_id or asset.id

    asset.deleted_at = utcnow()
    await record_audit(
        db, actor, "delete_file", res_type, res_id, f"软删除文件「{asset.original_filename}」"
    )
    await db.commit()


async def cleanup_storage_objects(targets: list[tuple[str, str]]) -> None:
    """Only remove objects after the database transaction has committed."""
    for backend_name, storage_key in targets:
        try:
            await get_storage_backend(backend_name).delete(storage_key)
        except Exception:
            logger.warning("Failed to delete storage object %s", storage_key, exc_info=True)


async def delete_files_for_resources(
    db: AsyncSession,
    tenant_id: str,
    resource_type: str,
    resource_ids: list[str],
) -> list[tuple[str, str]]:
    """Remove metadata and return the objects to delete after commit."""
    if not resource_ids:
        return []
    rows = list(
        (
            await db.execute(
                select(FileAsset).where(
                    FileAsset.tenant_id == tenant_id,
                    FileAsset.resource_type == resource_type,
                    FileAsset.resource_id.in_(resource_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    targets = [(a.storage_backend, a.storage_key) for a in rows]
    for asset in rows:
        await db.delete(asset)
    return targets
