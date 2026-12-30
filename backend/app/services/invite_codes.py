"""Registration invite codes. Management callers must have verified that the actor is a superadmin."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import and_, desc, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.models.models import InviteCode, RegistrationSettingsRecord
from app.schemas.invite_codes import (
    InviteCodeOut,
    InviteCodesCreate,
    InviteCodesPageOut,
    InviteCodesSummaryOut,
    InviteCodeStatus,
    InviteCodeUpdate,
    RegistrationSettings,
)
from app.services.audit import ActorContext, record_audit

INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_invite_code() -> str:
    part1 = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(4))
    part2 = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(4))
    return f"MEOW-{part1}-{part2}"


def _status_of(code: InviteCode, now: datetime) -> InviteCodeStatus:
    expires_at = ensure_utc(code.expires_at)
    if expires_at is not None and expires_at <= now:
        return "expired"
    if code.max_uses is not None and code.used_count >= code.max_uses:
        return "used_up"
    return "active"


def _status_condition(value: InviteCodeStatus, now: datetime):
    """SQL counterpart of `_status_of`."""
    not_expired = or_(InviteCode.expires_at.is_(None), InviteCode.expires_at > now)
    if value == "expired":
        return InviteCode.expires_at <= now
    if value == "used_up":
        return and_(not_expired, InviteCode.used_count >= InviteCode.max_uses)
    return and_(
        not_expired,
        or_(InviteCode.max_uses.is_(None), InviteCode.used_count < InviteCode.max_uses),
    )


def _to_out(code: InviteCode, now: datetime) -> InviteCodeOut:
    return InviteCodeOut(
        id=code.id,
        code=code.code,
        note=code.note,
        status=_status_of(code, now),
        max_uses=code.max_uses,
        used_count=code.used_count,
        expires_at=ensure_utc(code.expires_at),
        created_at=ensure_utc(code.created_at) or code.created_at,
    )


def _describe_limits(max_uses: int | None, expires_at: datetime | None) -> str:
    uses = f"可用 {max_uses} 次" if max_uses else "不限次数"
    expiry = ensure_utc(expires_at)
    return f"{uses}，{f'有效期至 {expiry:%Y-%m-%d %H:%M} UTC' if expiry else '永久有效'}"


async def is_registration_open(db: AsyncSession) -> bool:
    """Registration needs an invite code until a superadmin opens it."""
    return bool(await db.scalar(select(RegistrationSettingsRecord.open_registration)))


async def update_registration(
    db: AsyncSession, actor: ActorContext, data: RegistrationSettings
) -> RegistrationSettings:
    record = await db.get(RegistrationSettingsRecord, 1)
    if record is None:
        record = RegistrationSettingsRecord(id=1, open_registration=False)
        db.add(record)
    if record.open_registration != data.open_registration:
        record.open_registration = data.open_registration
        await record_audit(
            db,
            actor,
            "update_registration",
            "registration_settings",
            None,
            "开放注册：无需邀请码即可注册" if data.open_registration else "关闭开放注册：仅限凭邀请码注册",
        )
    await db.commit()
    return data


async def list_invite_codes(
    db: AsyncSession,
    q: str | None = None,
    status_filter: InviteCodeStatus | None = None,
    limit: int = 10,
    offset: int = 0,
) -> InviteCodesPageOut:
    now = utcnow()
    not_deleted = InviteCode.deleted_at.is_(None)

    total_codes, registrations = (
        await db.execute(
            select(func.count(), func.coalesce(func.sum(InviteCode.used_count), 0)).where(not_deleted)
        )
    ).one()
    active_codes = await db.scalar(
        select(func.count()).select_from(InviteCode).where(not_deleted, _status_condition("active", now))
    )

    conditions = [not_deleted]
    if status_filter is not None:
        conditions.append(_status_condition(status_filter, now))
    if q and q.strip():
        pattern = f"%{q.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(InviteCode.code).like(pattern),
                func.lower(func.coalesce(InviteCode.note, "")).like(pattern),
            )
        )

    total = await db.scalar(select(func.count()).select_from(InviteCode).where(*conditions)) or 0
    codes = await db.scalars(
        select(InviteCode)
        .where(*conditions)
        .order_by(desc(InviteCode.created_at), InviteCode.id)
        .limit(limit)
        .offset(offset)
    )
    items = [_to_out(code, now) for code in codes.all()]
    return InviteCodesPageOut(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=offset + len(items) < total,
        summary=InviteCodesSummaryOut(
            total_codes=total_codes,
            active_codes=active_codes or 0,
            total_registrations=registrations,
        ),
        open_registration=await is_registration_open(db),
    )


async def create_invite_codes(
    db: AsyncSession, actor: ActorContext, data: InviteCodesCreate
) -> list[InviteCodeOut]:
    now = utcnow()
    expires_at = now + timedelta(days=data.expires_in_days) if data.expires_in_days else None
    codes: set[str] = set()
    while len(codes) < data.count:
        codes.add(generate_invite_code())
    records = [
        InviteCode(
            tenant_id=actor.tenant_id,
            code=code,
            note=data.note,
            max_uses=data.max_uses,
            used_count=0,
            expires_at=expires_at,
            created_at=now,
            updated_at=now,
        )
        for code in codes
    ]
    db.add_all(records)
    await db.flush()
    await record_audit(
        db,
        actor,
        "create_invite_codes",
        "invite_code",
        records[0].id if len(records) == 1 else None,
        f"创建 {len(records)} 个邀请码（{_describe_limits(data.max_uses, expires_at)}）",
    )
    await db.commit()
    # Same order as the list, where codes of one batch are sorted by id.
    return [_to_out(record, now) for record in sorted(records, key=lambda r: r.id)]


async def _get_invite_code(db: AsyncSession, code_id: str) -> InviteCode:
    record = await db.get(InviteCode, code_id)
    if record is None or record.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="邀请码不存在")
    return record


async def update_invite_code(
    db: AsyncSession, actor: ActorContext, code_id: str, data: InviteCodeUpdate
) -> InviteCodeOut:
    record = await _get_invite_code(db, code_id)
    now = utcnow()
    if "max_uses" in data.model_fields_set:
        record.max_uses = data.max_uses
    if "expires_in_days" in data.model_fields_set:
        record.expires_at = (
            now + timedelta(days=data.expires_in_days) if data.expires_in_days else None
        )
    if "note" in data.model_fields_set:
        record.note = data.note
    await record_audit(
        db,
        actor,
        "update_invite_code",
        "invite_code",
        record.id,
        f"更新邀请码「{record.code}」（{_describe_limits(record.max_uses, record.expires_at)}）",
    )
    await db.commit()
    await db.refresh(record)
    return _to_out(record, now)


async def delete_invite_code(db: AsyncSession, actor: ActorContext, code_id: str) -> None:
    record = await _get_invite_code(db, code_id)
    record.deleted_at = utcnow()
    await record_audit(
        db, actor, "delete_invite_code", "invite_code", record.id, f"将邀请码「{record.code}」移入回收站"
    )
    await db.commit()


async def delete_invite_codes(db: AsyncSession, actor: ActorContext, code_ids: list[str]) -> int:
    """Move several codes to the trash; ids that are already gone are skipped."""
    records = (
        await db.scalars(
            select(InviteCode)
            .where(InviteCode.id.in_(set(code_ids)), InviteCode.deleted_at.is_(None))
            .order_by(InviteCode.code)
        )
    ).all()
    if not records:
        return 0
    now = utcnow()
    for record in records:
        record.deleted_at = now
    await record_audit(
        db,
        actor,
        "delete_invite_code",
        "invite_code",
        records[0].id if len(records) == 1 else None,
        f"将 {len(records)} 个邀请码移入回收站：{'、'.join(record.code for record in records)}",
    )
    await db.commit()
    return len(records)


async def check_invite_code(db: AsyncSession, submitted: str | None) -> InviteCode:
    """Return the usable code a new user typed in, or explain why it is refused."""
    value = (submitted or "").strip().upper()
    if not value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="平台已开启邀请注册，请输入邀请码"
        )
    record = await db.scalar(
        select(InviteCode).where(InviteCode.code == value, InviteCode.deleted_at.is_(None))
    )
    if record is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="邀请码无效")
    state = _status_of(record, utcnow())
    if state == "expired":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="邀请码已过期")
    if state == "used_up":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="邀请码已达使用次数上限")
    return record


async def claim_invite_code(db: AsyncSession, record: InviteCode) -> None:
    """Count one use in the caller's transaction.

    The limits are part of the UPDATE, so concurrent signups cannot exceed them.
    """
    claimed = await db.execute(
        update(InviteCode)
        .where(
            InviteCode.id == record.id,
            InviteCode.deleted_at.is_(None),
            _status_condition("active", utcnow()),
        )
        .values(used_count=InviteCode.used_count + 1)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="邀请码已失效，请更换后重试")
