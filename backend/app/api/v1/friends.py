from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.models import User
from app.schemas.friends import (
    CollaboratorRoleUpdate,
    CollaboratorUpsert,
    FriendOut,
    FriendRemarkUpdate,
    FriendRequestCreate,
    FriendRequestOut,
    FriendSummaryOut,
    FriendUserSearchOut,
    ResourceCollaboratorsOut,
    ShareableResourceType,
)
from app.services import friends as svc
from app.services.audit import ActorContext

router = APIRouter(tags=["friends"])


@router.get("/friends/summary", response_model=FriendSummaryOut)
async def get_friend_summary(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FriendSummaryOut:
    return await svc.get_friend_summary(db, user.id)


@router.get("/friends/search", response_model=FriendUserSearchOut)
async def search_user(
    q: str = Query(min_length=1, max_length=255),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FriendUserSearchOut:
    return await svc.search_user_for_friend(db, user.id, q)


@router.get("/friends", response_model=list[FriendOut])
async def list_friends(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[FriendOut]:
    return await svc.list_friends(db, user.id)


@router.patch("/friends/{friend_user_id}/remark", response_model=FriendOut)
async def update_friend_remark(
    friend_user_id: str,
    data: FriendRemarkUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FriendOut:
    actor = ActorContext(tenant_id=user.id, actor_type="user")
    return await svc.update_friend_remark(db, actor, friend_user_id, data.remark)


@router.delete("/friends/{friend_user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_friend(
    friend_user_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    actor = ActorContext(tenant_id=user.id, actor_type="user")
    await svc.remove_friend(db, actor, friend_user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/friends/requests", response_model=list[FriendRequestOut])
async def list_friend_requests(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[FriendRequestOut]:
    return await svc.list_friend_requests(db, user.id)


@router.post(
    "/friends/requests",
    response_model=FriendRequestOut,
    status_code=status.HTTP_201_CREATED,
)
async def send_friend_request(
    data: FriendRequestCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FriendRequestOut:
    actor = ActorContext(tenant_id=user.id, actor_type="user")
    return await svc.send_friend_request(db, actor, data.target_user_id, data.message)


@router.post("/friends/requests/{request_id}/accept", response_model=FriendRequestOut)
async def accept_friend_request(
    request_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FriendRequestOut:
    actor = ActorContext(tenant_id=user.id, actor_type="user")
    return await svc.respond_friend_request(db, actor, request_id, "accept")


@router.post("/friends/requests/{request_id}/reject", response_model=FriendRequestOut)
async def reject_friend_request(
    request_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FriendRequestOut:
    actor = ActorContext(tenant_id=user.id, actor_type="user")
    return await svc.respond_friend_request(db, actor, request_id, "reject")


@router.post("/friends/requests/{request_id}/cancel", response_model=FriendRequestOut)
async def cancel_friend_request(
    request_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FriendRequestOut:
    actor = ActorContext(tenant_id=user.id, actor_type="user")
    return await svc.respond_friend_request(db, actor, request_id, "cancel")


# ---------------------------------------------------------------------------
# Unified Resource Collaborators
# ---------------------------------------------------------------------------


@router.get(
    "/collaborations/{resource_type}/{resource_id}",
    response_model=ResourceCollaboratorsOut,
)
async def list_collaborators(
    resource_type: ShareableResourceType,
    resource_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ResourceCollaboratorsOut:
    return await svc.list_resource_collaborators(db, user.id, resource_type, resource_id)


@router.post(
    "/collaborations/{resource_type}/{resource_id}",
    response_model=ResourceCollaboratorsOut,
)
async def add_or_update_collaborator(
    resource_type: ShareableResourceType,
    resource_id: str,
    data: CollaboratorUpsert,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ResourceCollaboratorsOut:
    actor = ActorContext(tenant_id=user.id, actor_type="user")
    return await svc.upsert_resource_collaborator(
        db, actor, resource_type, resource_id, data.user_id, data.role
    )


@router.patch(
    "/collaborations/{resource_type}/{resource_id}/{target_user_id}",
    response_model=ResourceCollaboratorsOut,
)
async def update_collaborator_role(
    resource_type: ShareableResourceType,
    resource_id: str,
    target_user_id: str,
    data: CollaboratorRoleUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ResourceCollaboratorsOut:
    actor = ActorContext(tenant_id=user.id, actor_type="user")
    return await svc.upsert_resource_collaborator(
        db, actor, resource_type, resource_id, target_user_id, data.role
    )


@router.delete(
    "/collaborations/{resource_type}/{resource_id}/{target_user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_collaborator(
    resource_type: ShareableResourceType,
    resource_id: str,
    target_user_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    actor = ActorContext(tenant_id=user.id, actor_type="user")
    await svc.remove_resource_collaborator(db, actor, resource_type, resource_id, target_user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
