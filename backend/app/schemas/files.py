from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.friends import UserBriefOut

FileResourceType = Literal["note", "todo", "task", "knowledge"]
FileCategory = Literal["image", "document", "media", "archive", "other"]


class FileAssetOut(BaseModel):
    id: str
    tenant_id: str
    uploaded_by_user_id: str | None = None
    uploader: UserBriefOut | None = None
    resource_type: FileResourceType | None = None
    resource_id: str | None = None
    resource_title: str | None = None
    placement: Literal["attachment", "inline", "unlinked"]
    original_filename: str
    mime_type: str
    extension: str
    category: FileCategory
    size_bytes: int
    sha256: str
    storage_backend: str
    is_image: bool
    content_url: str
    signed_url: str
    download_url: str
    can_delete: bool = True
    created_at: datetime


class FileListSummaryOut(BaseModel):
    total_files: int = 0
    total_bytes: int = 0
    max_file_bytes: int = 20 * 1024 * 1024
    max_file_mb: int = 20
    storage_backend: str = "local"


class FileListPageOut(BaseModel):
    items: list[FileAssetOut] = Field(default_factory=list)
    inline_images: list[FileAssetOut] = Field(default_factory=list)
    total: int = 0
    limit: int = 10
    offset: int = 0
    has_more: bool = False
    summary: FileListSummaryOut
