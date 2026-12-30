from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import UUID4, BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    invite_code: str | None = Field(default=None, max_length=64)


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=1, description="Email or username")
    password: str = Field(min_length=1)


class RefreshRequest(BaseModel):
    refresh_token: str


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=6, max_length=128)


AvatarPreset = Literal[
    "lilac", "ginger", "snow", "midnight", "calico", "mint", "peach", "mocha",
    "tux", "berry", "latte", "sunny", "sailor", "panda", "cherry", "honey",
    "pumpkin", "cloud", "lucky", "melon", "cookie", "pearl", "frog", "royal",
]


class ProfileUpdateRequest(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}

    nickname: str | None = Field(min_length=1, max_length=32)
    avatar: AvatarPreset


class UserOut(BaseModel):
    id: str
    uuid: UUID4
    public_id: str = Field(pattern=r"^[1-9][0-9]{7}$")
    username: str
    nickname: str | None
    avatar: AvatarPreset
    email: str
    is_superadmin: bool
    level: int = 1
    storage_used_bytes: int = 0
    storage_quota_bytes: int | None = 1024 * 1024 * 1024
    is_storage_unlimited: bool = False
    max_file_bytes: int = 20 * 1024 * 1024
    created_at: datetime

    model_config = {"from_attributes": True}


class UserLevelTierOut(BaseModel):
    level: int
    code: str
    name_zh: str
    name_en: str
    quota_gb: int | None = None
    quota_bytes: int | None = None
    max_file_mb: int = 20
    max_file_bytes: int = 20 * 1024 * 1024
    is_hidden: bool = False
    is_unlimited: bool = False


class StorageBreakdownOut(BaseModel):
    notes_bytes: int = 0
    todos_bytes: int = 0
    tasks_bytes: int = 0
    memories_bytes: int = 0
    files_bytes: int = 0
    embeddings_bytes: int = 0


class UserStorageOut(BaseModel):
    level: int
    level_code: str
    level_name_zh: str
    level_name_en: str
    quota_gb: int | None = None
    quota_bytes: int | None = None
    max_file_mb: int = 20
    max_file_bytes: int = 20 * 1024 * 1024
    is_unlimited: bool = False
    is_hidden_tier: bool = False
    used_bytes: int
    usage_percent: float
    breakdown: StorageBreakdownOut
    tiers: list[UserLevelTierOut]


class AdminUserOut(BaseModel):
    id: str
    public_id: str
    username: str
    nickname: str | None
    avatar: AvatarPreset
    email: str
    is_superadmin: bool
    level: int
    storage_used_bytes: int
    storage_quota_bytes: int | None = None
    is_storage_unlimited: bool = False
    breakdown: StorageBreakdownOut
    created_at: datetime


class AdminUserLevelUpdate(BaseModel):
    level: int = Field(ge=1, le=6)


class AdminUsersSummaryOut(BaseModel):
    total_users: int = 0
    total_storage_bytes: int = 0
    unlimited_users: int = 0


class AdminUsersPageOut(BaseModel):
    items: list[AdminUserOut]
    total: int
    limit: int
    offset: int
    has_more: bool
    summary: AdminUsersSummaryOut


class AuthTokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserOut


class RegistrationStatusOut(BaseModel):
    has_users: bool
    requires_invite_code: bool


class InviteCodeOut(BaseModel):
    invite_code: str
    usage_count: int
    updated_at: datetime
