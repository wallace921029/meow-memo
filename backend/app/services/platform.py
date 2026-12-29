from __future__ import annotations

import secrets
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.models.models import PlatformSettings
from app.schemas.auth import InviteCodeOut

INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_invite_code() -> str:
    part1 = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(4))
    part2 = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(4))
    return f"MEOW-{part1}-{part2}"


async def get_or_create_platform_settings(
    db: AsyncSession, updated_by: str | None = None
) -> PlatformSettings:
    res = await db.execute(select(PlatformSettings).where(PlatformSettings.id == 1))
    settings = res.scalar_one_or_none()
    if settings is None:
        settings = PlatformSettings(
            id=1,
            invite_code=generate_invite_code(),
            invite_code_usage_count=0,
            invite_code_updated_at=utcnow(),
            invite_code_updated_by=updated_by,
        )
        db.add(settings)
        await db.flush()
    return settings


def to_invite_code_out(settings: PlatformSettings) -> InviteCodeOut:
    return InviteCodeOut(
        invite_code=settings.invite_code,
        usage_count=settings.invite_code_usage_count,
        updated_at=ensure_utc(settings.invite_code_updated_at) or settings.invite_code_updated_at,
    )
