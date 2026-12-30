from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode

import jwt
from fastapi import HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import ensure_utc, utcnow
from app.core.security import JWT_ALGORITHM, hash_password, verify_password
from app.models.models import FileAsset, Note, NoteShare, User
from app.schemas.note_shares import (
    NoteShareOut,
    NoteShareUpdate,
    PublicShareAttachmentOut,
    PublicShareOut,
)
from app.services.audit import ActorContext, record_audit
from app.services.frontmatter import parse_frontmatter

SHARE_TOKEN_BYTES = 12  # ~16 URL-safe characters (~96-bit entropy)
SHARE_ACCESS_TTL_HOURS = 12


def _generate_share_token() -> str:
    return secrets.token_urlsafe(SHARE_TOKEN_BYTES)


def _password_fingerprint(password_hash: str | None) -> str:
    if not password_hash:
        return ""
    return hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:16]


def _create_share_access_token(share: NoteShare, file_id: str | None = None) -> str:
    settings = get_settings()
    now = utcnow()
    payload = {
        "sub": share.id,
        "tok": share.share_token,
        "ph": _password_fingerprint(share.password_hash),
        "type": "share_access",
        "file_id": file_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=SHARE_ACCESS_TTL_HOURS)).timestamp()),
    }
    return jwt.encode(payload, settings.app_secret_key, algorithm=JWT_ALGORITHM)


def _verify_share_access_token(
    raw_token: str | None, share: NoteShare, file_id: str | None = None
) -> bool:
    if not raw_token or not raw_token.strip():
        return False
    settings = get_settings()
    try:
        payload = jwt.decode(
            raw_token.strip(), settings.app_secret_key, algorithms=[JWT_ALGORITHM]
        )
    except jwt.PyJWTError:
        return False
    return (
        payload.get("type") == "share_access"
        and payload.get("file_id") == file_id
        and payload.get("sub") == share.id
        and payload.get("tok") == share.share_token
        and payload.get("ph") == _password_fingerprint(share.password_hash)
    )


def _is_share_expired(share: NoteShare) -> bool:
    exp = ensure_utc(share.expires_at)
    return exp is not None and exp <= utcnow()


def to_share_out(share: NoteShare, note_title: str) -> NoteShareOut:
    return NoteShareOut(
        id=share.id,
        note_id=share.note_id,
        note_title=note_title,
        share_token=share.share_token,
        share_path=f"/s/{share.share_token}",
        is_enabled=share.is_enabled,
        has_password=bool(share.password_hash),
        expires_at=ensure_utc(share.expires_at),
        is_expired=_is_share_expired(share),
        show_author=share.show_author,
        view_count=share.view_count,
        created_at=ensure_utc(share.created_at) or share.created_at,
        updated_at=ensure_utc(share.updated_at) or share.updated_at,
    )


async def _ensure_active_note(db: AsyncSession, tenant_id: str, note_id: str) -> Note:
    res = await db.execute(
        select(Note).where(
            Note.id == note_id, Note.tenant_id == tenant_id, Note.deleted_at.is_(None)
        )
    )
    note = res.scalar_one_or_none()
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="笔记不存在")
    return note


async def _unique_token(db: AsyncSession) -> str:
    for _ in range(8):
        candidate = _generate_share_token()
        exists = await db.execute(
            select(NoteShare.id).where(NoteShare.share_token == candidate)
        )
        if exists.scalar_one_or_none() is None:
            return candidate
    raise HTTPException(status_code=500, detail="无法生成唯一分享链接，请重试")


# ---------------------------------------------------------------------------
# Authenticated Owner Operations
# ---------------------------------------------------------------------------


async def get_note_share(
    db: AsyncSession, tenant_id: str, note_id: str
) -> NoteShareOut | None:
    note = await _ensure_active_note(db, tenant_id, note_id)
    res = await db.execute(
        select(NoteShare).where(
            NoteShare.tenant_id == tenant_id, NoteShare.note_id == note.id
        )
    )
    share = res.scalar_one_or_none()
    if share is None:
        return None
    return to_share_out(share, note.title)


async def upsert_note_share(
    db: AsyncSession, actor: ActorContext, note_id: str, data: NoteShareUpdate
) -> NoteShareOut:
    note = await _ensure_active_note(db, actor.tenant_id, note_id)
    res = await db.execute(
        select(NoteShare).where(
            NoteShare.tenant_id == actor.tenant_id, NoteShare.note_id == note.id
        )
    )
    share = res.scalar_one_or_none()
    fields_set = data.model_fields_set
    now = utcnow()
    created_new = share is None

    if share is None:
        token = await _unique_token(db)
        expires_at = (
            now + timedelta(days=data.expires_in_days)
            if data.expires_in_days and data.expires_in_days > 0
            else None
        )
        pw_hash = (
            hash_password(data.password.strip())
            if data.password is not None and data.password.strip()
            else None
        )
        share = NoteShare(
            tenant_id=actor.tenant_id,
            note_id=note.id,
            share_token=token,
            is_enabled=True if data.is_enabled is None else data.is_enabled,
            password_hash=pw_hash,
            expires_at=expires_at,
            show_author=True if data.show_author is None else data.show_author,
            view_count=0,
        )
        db.add(share)
        await db.flush()
    else:
        if "is_enabled" in fields_set and data.is_enabled is not None:
            share.is_enabled = data.is_enabled
        if "show_author" in fields_set and data.show_author is not None:
            share.show_author = data.show_author
        if "expires_in_days" in fields_set:
            if data.expires_in_days is None or data.expires_in_days == 0:
                share.expires_at = None
            else:
                share.expires_at = now + timedelta(days=data.expires_in_days)
        if "password" in fields_set:
            if data.password is None or not data.password.strip():
                share.password_hash = None
            else:
                share.password_hash = hash_password(data.password.strip())
        if data.regenerate_token:
            share.share_token = await _unique_token(db)
        share.updated_at = now

    action = "share_note" if share.is_enabled else "unshare_note"
    summary = (
        f"开启/更新笔记「{note.title}」的公开分享"
        if share.is_enabled
        else f"关闭笔记「{note.title}」的公开分享"
    )
    if created_new:
        summary = f"开启笔记「{note.title}」的公开分享"
    await record_audit(db, actor, action, "note", note.id, summary)
    await db.commit()
    await db.refresh(share)
    return to_share_out(share, note.title)


async def list_my_shares(db: AsyncSession, tenant_id: str) -> list[NoteShareOut]:
    res = await db.execute(
        select(NoteShare, Note.title)
        .join(Note, NoteShare.note_id == Note.id)
        .where(
            NoteShare.tenant_id == tenant_id,
            Note.tenant_id == tenant_id,
            Note.deleted_at.is_(None),
        )
        .order_by(desc(NoteShare.is_enabled), desc(NoteShare.updated_at))
    )
    return [to_share_out(share, title) for share, title in res.all()]


async def delete_note_share(db: AsyncSession, actor: ActorContext, note_id: str) -> None:
    note = await _ensure_active_note(db, actor.tenant_id, note_id)
    res = await db.execute(
        select(NoteShare).where(
            NoteShare.tenant_id == actor.tenant_id, NoteShare.note_id == note.id
        )
    )
    share = res.scalar_one_or_none()
    if share is None:
        return
    await db.delete(share)
    await record_audit(
        db, actor, "unshare_note", "note", note.id, f"移除笔记「{note.title}」的公开分享链接"
    )
    await db.commit()


# ---------------------------------------------------------------------------
# Anonymous Public Reading Operations (NO authentication required!)
# ---------------------------------------------------------------------------


async def _resolve_public_share_record(
    db: AsyncSession, share_token: str
) -> tuple[NoteShare, Note, User | None]:
    cleaned = share_token.strip()
    if not cleaned:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分享链接不存在或已关闭")

    res = await db.execute(
        select(NoteShare, Note)
        .join(Note, NoteShare.note_id == Note.id)
        .where(
            NoteShare.share_token == cleaned,
            NoteShare.is_enabled.is_(True),
            Note.deleted_at.is_(None),
        )
    )
    row = res.first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分享链接不存在或已关闭")

    share, note = row
    if _is_share_expired(share):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="该分享链接已过期")

    author: User | None = None
    if share.show_author:
        author = await db.get(User, share.tenant_id)
    return share, note, author


async def _load_public_note_files(
    db: AsyncSession, share: NoteShare, note: Note
) -> tuple[list[PublicShareAttachmentOut], list[PublicShareAttachmentOut]]:
    rows = list(
        (
            await db.execute(
                select(FileAsset)
                .where(
                    FileAsset.tenant_id == note.tenant_id,
                    FileAsset.resource_type == "note",
                    FileAsset.resource_id == note.id,
                    FileAsset.placement.in_(("attachment", "inline")),
                    FileAsset.deleted_at.is_(None),
                )
                .order_by(desc(FileAsset.created_at), FileAsset.id)
            )
        )
        .scalars()
        .all()
    )
    attachments: list[PublicShareAttachmentOut] = []
    inline_images: list[PublicShareAttachmentOut] = []
    for asset in rows:
        params: dict[str, str] = {"share_token": share.share_token}
        if share.password_hash:
            # A copied attachment URL must not unlock the entire note.
            params["share_access"] = _create_share_access_token(share, file_id=asset.id)
        base_url = f"/api/v1/files/{asset.id}/content?{urlencode(params)}"
        dl_url = f"{base_url}&download=1"
        target = inline_images if asset.placement == "inline" else attachments
        target.append(
            PublicShareAttachmentOut(
                id=asset.id,
                original_filename=asset.original_filename,
                mime_type=asset.mime_type,
                category=asset.category,
                size_bytes=int(asset.size_bytes),
                is_image=asset.category == "image",
                url=base_url,
                download_url=dl_url,
            )
        )
    return attachments, inline_images


async def _build_unlocked_public_out(
    db: AsyncSession,
    share: NoteShare,
    note: Note,
    author: User | None,
    access_token: str | None = None,
) -> PublicShareOut:
    attachments, inline_images = await _load_public_note_files(db, share, note)
    # Always strip YAML frontmatter so private metadata is never leaked publicly
    _, body = parse_frontmatter(note.content)
    clean_body = body.lstrip("\r\n")
    author_name = None
    author_avatar = None
    if share.show_author and author is not None:
        # Expose only display nickname/username + avatar preset — NEVER email or user_id
        author_name = author.nickname or author.username
        author_avatar = author.avatar
    return PublicShareOut(
        share_token=share.share_token,
        requires_password=False,
        title=note.title,
        content=clean_body,
        tags=list(note.tags or []),
        updated_at=ensure_utc(note.updated_at) or note.updated_at,
        view_count=share.view_count,
        author_name=author_name,
        author_avatar=author_avatar,
        access_token=access_token,
        attachments=attachments,
        inline_images=inline_images,
    )


async def get_public_share(
    db: AsyncSession, share_token: str, access_token: str | None = None
) -> PublicShareOut:
    share, note, author = await _resolve_public_share_record(db, share_token)

    if share.password_hash and not _verify_share_access_token(access_token, share):
        author_name = (
            (author.nickname or author.username) if (share.show_author and author is not None) else None
        )
        author_avatar = author.avatar if (share.show_author and author is not None) else None
        return PublicShareOut(
            share_token=share.share_token,
            requires_password=True,
            title=note.title,
            author_name=author_name,
            author_avatar=author_avatar,
        )

    share.view_count = int(share.view_count or 0) + 1
    await db.commit()
    return await _build_unlocked_public_out(db, share, note, author)


async def verify_public_share_password(
    db: AsyncSession, share_token: str, password: str
) -> PublicShareOut:
    share, note, author = await _resolve_public_share_record(db, share_token)
    if share.password_hash and not verify_password(password.strip(), share.password_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="访问密码错误")

    share.view_count = int(share.view_count or 0) + 1
    await db.commit()
    signed = _create_share_access_token(share) if share.password_hash else None
    return await _build_unlocked_public_out(db, share, note, author, access_token=signed)
