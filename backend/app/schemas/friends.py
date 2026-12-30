from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

CollaboratorRole = Literal["editor", "viewer"]
AccessRole = Literal["owner", "editor", "viewer"]
ShareableResourceType = Literal["note", "note_group", "todo_list", "task_project"]
FriendRelationStatus = Literal["self", "friend", "outgoing_pending", "incoming_pending", "none"]
FriendRequestStatus = Literal["pending", "accepted", "rejected", "cancelled"]


class UserBriefOut(BaseModel):
    id: str
    public_id: str
    username: str
    nickname: str | None = None
    remark: str | None = None
    display_name: str
    avatar: str = "lilac"


class FriendUserSearchOut(BaseModel):
    found: bool
    user: UserBriefOut | None = None
    relation: FriendRelationStatus = "none"
    request_id: str | None = None


class FriendOut(BaseModel):
    id: str
    friend: UserBriefOut
    remark: str | None = None
    created_at: datetime


class FriendRemarkUpdate(BaseModel):
    remark: str | None = Field(default=None, max_length=64)


class FriendRequestCreate(BaseModel):
    target_user_id: str = Field(min_length=1, max_length=36)
    message: str | None = Field(default=None, max_length=200)


class FriendRequestOut(BaseModel):
    id: str
    direction: Literal["incoming", "outgoing"]
    peer: UserBriefOut
    message: str | None = None
    status: FriendRequestStatus
    created_at: datetime
    responded_at: datetime | None = None


class FriendSummaryOut(BaseModel):
    friend_count: int
    pending_incoming_count: int


class CollaboratorOut(BaseModel):
    id: str
    user: UserBriefOut
    role: CollaboratorRole
    created_at: datetime


class CollaboratorUpsert(BaseModel):
    user_id: str = Field(min_length=1, max_length=36)
    role: CollaboratorRole = "editor"


class CollaboratorRoleUpdate(BaseModel):
    role: CollaboratorRole


class ResourceCollaboratorsOut(BaseModel):
    resource_type: ShareableResourceType
    resource_id: str
    owner: UserBriefOut
    my_role: AccessRole
    collaborators: list[CollaboratorOut] = Field(default_factory=list)
    inherited_from_group_id: str | None = None
    inherited_from_group_name: str | None = None
