from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class NoteShareUpdate(BaseModel):
    is_enabled: bool | None = None
    expires_in_days: int | None = Field(
        default=None,
        ge=0,
        le=3650,
        description="Days until expiry. Pass 0 to remove expiry (never expires).",
    )
    password: str | None = Field(
        default=None,
        max_length=128,
        description="Optional access password. Pass empty string '' to remove password.",
    )
    show_author: bool | None = None
    regenerate_token: bool = False


class NoteShareOut(BaseModel):
    id: str
    note_id: str
    note_title: str
    share_token: str
    share_path: str
    is_enabled: bool
    has_password: bool
    expires_at: datetime | None
    is_expired: bool
    show_author: bool
    view_count: int
    created_at: datetime
    updated_at: datetime


class PublicShareVerifyRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class PublicShareAttachmentOut(BaseModel):
    id: str
    original_filename: str
    mime_type: str
    category: str
    size_bytes: int
    is_image: bool
    url: str
    download_url: str


class PublicShareOut(BaseModel):
    share_token: str
    requires_password: bool
    title: str
    content: str | None = None
    tags: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None
    view_count: int | None = None
    author_name: str | None = None
    author_avatar: str | None = None
    access_token: str | None = None
    attachments: list[PublicShareAttachmentOut] = Field(default_factory=list)
    inline_images: list[PublicShareAttachmentOut] = Field(default_factory=list)
