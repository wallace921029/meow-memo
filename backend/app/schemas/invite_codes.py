from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

InviteCodeStatus = Literal["active", "used_up", "expired"]

MAX_BATCH_SIZE = 100
MAX_DELETE_SIZE = 1000


class InviteCodeLimits(BaseModel):
    """Both limits are optional and combine: the code stops working once either one is reached."""

    max_uses: int | None = Field(default=None, ge=1, le=100_000)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)
    note: str | None = Field(default=None, max_length=120)

    @field_validator("note")
    @classmethod
    def _blank_note_is_none(cls, value: str | None) -> str | None:
        return (value or "").strip() or None


class InviteCodesCreate(InviteCodeLimits):
    count: int = Field(default=1, ge=1, le=MAX_BATCH_SIZE)


class InviteCodeUpdate(InviteCodeLimits):
    """Only the fields that were sent change; null removes the limit. Days count from now."""


class InviteCodesDelete(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=MAX_DELETE_SIZE)


class InviteCodesDeletedOut(BaseModel):
    deleted: int


class RegistrationSettings(BaseModel):
    """While registration is open nobody needs an invite code, and codes are not counted."""

    open_registration: bool


class InviteCodeOut(BaseModel):
    id: str
    code: str
    note: str | None
    status: InviteCodeStatus
    max_uses: int | None
    used_count: int
    expires_at: datetime | None
    created_at: datetime


class InviteCodesSummaryOut(BaseModel):
    total_codes: int = 0
    active_codes: int = 0
    total_registrations: int = 0


class InviteCodesPageOut(BaseModel):
    items: list[InviteCodeOut]
    total: int
    limit: int
    offset: int
    has_more: bool
    summary: InviteCodesSummaryOut
    open_registration: bool
