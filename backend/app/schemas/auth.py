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
    created_at: datetime

    model_config = {"from_attributes": True}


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
