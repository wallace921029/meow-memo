from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import and_, asc, delete, desc, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import ensure_utc, utcnow
from app.models.models import (
    FriendRequest,
    Friendship,
    Note,
    NoteGroup,
    ResourceCollaborator,
    TaskItem,
    TaskProject,
    TodoItem,
    TodoList,
    User,
)
from app.schemas.friends import (
    AccessRole,
    CollaboratorOut,
    CollaboratorRole,
    FriendOut,
    FriendRequestOut,
    FriendSummaryOut,
    FriendUserSearchOut,
    ResourceCollaboratorsOut,
    ShareableResourceType,
    UserBriefOut,
)
from app.services.audit import ActorContext, record_audit

ROLE_RANK: dict[str, int] = {"viewer": 1, "editor": 2, "owner": 3}


def role_at_least(role: str | None, minimum: str) -> bool:
    if not role:
        return False
    return ROLE_RANK.get(role, 0) >= ROLE_RANK.get(minimum, 99)


def pick_higher_role(a: AccessRole | None, b: AccessRole | None) -> AccessRole | None:
    if a is None:
        return b
    if b is None:
        return a
    return a if ROLE_RANK[a] >= ROLE_RANK[b] else b


def build_user_brief(user: User, remark: str | None = None) -> UserBriefOut:
    cleaned_remark = remark.strip() if remark and remark.strip() else None
    display_name = cleaned_remark or (user.nickname.strip() if user.nickname else "") or user.username
    return UserBriefOut(
        id=user.id,
        public_id=user.public_id,
        username=user.username,
        nickname=user.nickname,
        remark=cleaned_remark,
        display_name=display_name,
        avatar=user.avatar or "lilac",
    )


async def load_user_briefs(
    db: AsyncSession, viewer_id: str, user_ids: Iterable[str | None]
) -> dict[str, UserBriefOut]:
    unique_ids = list({uid for uid in user_ids if uid})
    if not unique_ids:
        return {}

    users_res = await db.execute(select(User).where(User.id.in_(unique_ids)))
    users = list(users_res.scalars().all())
    if not users:
        return {}

    remarks_res = await db.execute(
        select(Friendship.friend_id, Friendship.remark).where(
            Friendship.user_id == viewer_id,
            Friendship.friend_id.in_(unique_ids),
        )
    )
    remarks_map = {fid: rem for fid, rem in remarks_res.all()}

    return {u.id: build_user_brief(u, remarks_map.get(u.id)) for u in users}


async def are_friends(db: AsyncSession, user_id: str, other_user_id: str) -> bool:
    if user_id == other_user_id:
        return False
    res = await db.execute(
        select(Friendship.id).where(
            Friendship.user_id == user_id,
            Friendship.friend_id == other_user_id,
        )
    )
    return res.scalar_one_or_none() is not None


# ---------------------------------------------------------------------------
# Friends Management
# ---------------------------------------------------------------------------


async def get_friend_summary(db: AsyncSession, user_id: str) -> FriendSummaryOut:
    friend_count = int(
        (
            await db.execute(
                select(func.count(Friendship.id)).where(Friendship.user_id == user_id)
            )
        ).scalar_one()
        or 0
    )
    pending_incoming_count = int(
        (
            await db.execute(
                select(func.count(FriendRequest.id)).where(
                    FriendRequest.recipient_id == user_id,
                    FriendRequest.status == "pending",
                )
            )
        ).scalar_one()
        or 0
    )
    return FriendSummaryOut(
        friend_count=friend_count,
        pending_incoming_count=pending_incoming_count,
    )


async def search_user_for_friend(
    db: AsyncSession, viewer_id: str, query: str
) -> FriendUserSearchOut:
    q = query.strip()
    if not q:
        return FriendUserSearchOut(found=False)

    user: User | None = None
    if "@" in q:
        res = await db.execute(select(User).where(func.lower(User.email) == q.lower()))
        user = res.scalar_one_or_none()
    elif q.isdigit() and len(q) == 8:
        res = await db.execute(select(User).where(User.public_id == q))
        user = res.scalar_one_or_none()
    else:
        # Strict exact match only on 8-digit public_id or full email
        return FriendUserSearchOut(found=False)

    if user is None:
        return FriendUserSearchOut(found=False)

    if user.id == viewer_id:
        return FriendUserSearchOut(
            found=True,
            user=build_user_brief(user),
            relation="self",
        )

    friend_row = (
        await db.execute(
            select(Friendship).where(
                Friendship.user_id == viewer_id,
                Friendship.friend_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if friend_row is not None:
        return FriendUserSearchOut(
            found=True,
            user=build_user_brief(user, friend_row.remark),
            relation="friend",
        )

    pending_req = (
        await db.execute(
            select(FriendRequest)
            .where(
                FriendRequest.status == "pending",
                or_(
                    and_(
                        FriendRequest.requester_id == viewer_id,
                        FriendRequest.recipient_id == user.id,
                    ),
                    and_(
                        FriendRequest.requester_id == user.id,
                        FriendRequest.recipient_id == viewer_id,
                    ),
                ),
            )
            .order_by(desc(FriendRequest.created_at))
        )
    ).scalars().first()

    if pending_req is not None:
        rel = "outgoing_pending" if pending_req.requester_id == viewer_id else "incoming_pending"
        return FriendUserSearchOut(
            found=True,
            user=build_user_brief(user),
            relation=rel,
            request_id=pending_req.id,
        )

    return FriendUserSearchOut(
        found=True,
        user=build_user_brief(user),
        relation="none",
    )


async def list_friends(db: AsyncSession, user_id: str) -> list[FriendOut]:
    rows = list(
        (
            await db.execute(
                select(Friendship)
                .where(Friendship.user_id == user_id)
                .order_by(desc(Friendship.created_at), Friendship.id)
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return []

    briefs = await load_user_briefs(db, user_id, [r.friend_id for r in rows])
    result: list[FriendOut] = []
    for row in rows:
        brief = briefs.get(row.friend_id)
        if brief is None:
            continue
        result.append(
            FriendOut(
                id=row.id,
                friend=brief,
                remark=row.remark,
                created_at=ensure_utc(row.created_at) or row.created_at,
            )
        )
    return result


async def list_friend_requests(db: AsyncSession, user_id: str) -> list[FriendRequestOut]:
    rows = list(
        (
            await db.execute(
                select(FriendRequest)
                .where(
                    or_(
                        FriendRequest.recipient_id == user_id,
                        FriendRequest.requester_id == user_id,
                    )
                )
                .order_by(desc(FriendRequest.created_at), FriendRequest.id)
                .limit(100)
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return []

    peer_ids = [r.requester_id if r.recipient_id == user_id else r.recipient_id for r in rows]
    briefs = await load_user_briefs(db, user_id, peer_ids)

    result: list[FriendRequestOut] = []
    for r in rows:
        is_incoming = r.recipient_id == user_id
        peer_id = r.requester_id if is_incoming else r.recipient_id
        peer = briefs.get(peer_id)
        if peer is None:
            continue
        result.append(
            FriendRequestOut(
                id=r.id,
                direction="incoming" if is_incoming else "outgoing",
                peer=peer,
                message=r.message,
                status=r.status,  # type: ignore[arg-type]
                created_at=ensure_utc(r.created_at) or r.created_at,
                responded_at=ensure_utc(r.responded_at),
            )
        )
    return result


async def _create_mutual_friendship(db: AsyncSession, user_a: str, user_b: str) -> None:
    now = utcnow()
    existing = {
        (r.user_id, r.friend_id)
        for r in (
            await db.execute(
                select(Friendship).where(
                    or_(
                        and_(Friendship.user_id == user_a, Friendship.friend_id == user_b),
                        and_(Friendship.user_id == user_b, Friendship.friend_id == user_a),
                    )
                )
            )
        )
        .scalars()
        .all()
    }
    if (user_a, user_b) not in existing:
        db.add(Friendship(user_id=user_a, friend_id=user_b, created_at=now, updated_at=now))
    if (user_b, user_a) not in existing:
        db.add(Friendship(user_id=user_b, friend_id=user_a, created_at=now, updated_at=now))


async def send_friend_request(
    db: AsyncSession,
    actor: ActorContext,
    target_user_id: str,
    message: str | None = None,
) -> FriendRequestOut:
    me = actor.tenant_id
    if target_user_id == me:
        raise HTTPException(status_code=400, detail="不能添加自己为好友")

    target = (await db.execute(select(User).where(User.id == target_user_id))).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="目标用户不存在")

    if await are_friends(db, me, target_user_id):
        raise HTTPException(status_code=409, detail="你们已经是好友了")

    # Check if there is already an incoming pending request from target -> auto-accept!
    incoming = (
        await db.execute(
            select(FriendRequest).where(
                FriendRequest.requester_id == target_user_id,
                FriendRequest.recipient_id == me,
                FriendRequest.status == "pending",
            )
        )
    ).scalars().first()
    if incoming is not None:
        now = utcnow()
        incoming.status = "accepted"
        incoming.responded_at = now
        incoming.updated_at = now
        await _create_mutual_friendship(db, me, target_user_id)
        await record_audit(
            db, actor, "accept_friend_request", "friendship", target_user_id, f"添加好友 {target.public_id}"
        )
        await db.commit()
        await db.refresh(incoming)
        briefs = await load_user_briefs(db, me, [target_user_id])
        return FriendRequestOut(
            id=incoming.id,
            direction="incoming",
            peer=briefs[target_user_id],
            message=incoming.message,
            status="accepted",
            created_at=ensure_utc(incoming.created_at) or incoming.created_at,
            responded_at=ensure_utc(incoming.responded_at),
        )

    existing_outgoing = (
        await db.execute(
            select(FriendRequest).where(
                FriendRequest.requester_id == me,
                FriendRequest.recipient_id == target_user_id,
                FriendRequest.status == "pending",
            )
        )
    ).scalars().first()
    if existing_outgoing is not None:
        raise HTTPException(status_code=409, detail="已发送过好友申请，请等待对方处理")

    cleaned_msg = message.strip() if message and message.strip() else None
    req = FriendRequest(
        requester_id=me,
        recipient_id=target_user_id,
        message=cleaned_msg,
        status="pending",
    )
    db.add(req)
    await db.flush()
    await record_audit(
        db, actor, "send_friend_request", "friend_request", req.id, f"向 {target.public_id} 发送好友申请"
    )
    await db.commit()
    await db.refresh(req)

    return FriendRequestOut(
        id=req.id,
        direction="outgoing",
        peer=build_user_brief(target),
        message=req.message,
        status="pending",
        created_at=ensure_utc(req.created_at) or req.created_at,
        responded_at=None,
    )


async def respond_friend_request(
    db: AsyncSession,
    actor: ActorContext,
    request_id: str,
    action: str,
) -> FriendRequestOut:
    me = actor.tenant_id
    req = (
        await db.execute(select(FriendRequest).where(FriendRequest.id == request_id))
    ).scalar_one_or_none()
    if req is None:
        raise HTTPException(status_code=404, detail="好友申请不存在")

    if action in ("accept", "reject"):
        if req.recipient_id != me:
            raise HTTPException(status_code=403, detail="无权处理该好友申请")
    elif action == "cancel":
        if req.requester_id != me:
            raise HTTPException(status_code=403, detail="无权撤回该好友申请")
    else:
        raise HTTPException(status_code=400, detail="无效的操作")

    if req.status != "pending":
        raise HTTPException(status_code=409, detail="该好友申请已被处理")

    now = utcnow()
    if action == "accept":
        req.status = "accepted"
        req.responded_at = now
        req.updated_at = now
        await _create_mutual_friendship(db, req.requester_id, req.recipient_id)
        await record_audit(
            db, actor, "accept_friend_request", "friend_request", req.id, "同意好友申请"
        )
    elif action == "reject":
        req.status = "rejected"
        req.responded_at = now
        req.updated_at = now
        await record_audit(
            db, actor, "reject_friend_request", "friend_request", req.id, "拒绝好友申请"
        )
    elif action == "cancel":
        req.status = "cancelled"
        req.responded_at = now
        req.updated_at = now
        await record_audit(
            db, actor, "cancel_friend_request", "friend_request", req.id, "撤回好友申请"
        )

    await db.commit()
    await db.refresh(req)

    is_incoming = req.recipient_id == me
    peer_id = req.requester_id if is_incoming else req.recipient_id
    briefs = await load_user_briefs(db, me, [peer_id])
    return FriendRequestOut(
        id=req.id,
        direction="incoming" if is_incoming else "outgoing",
        peer=briefs[peer_id],
        message=req.message,
        status=req.status,  # type: ignore[arg-type]
        created_at=ensure_utc(req.created_at) or req.created_at,
        responded_at=ensure_utc(req.responded_at),
    )


async def update_friend_remark(
    db: AsyncSession, actor: ActorContext, friend_user_id: str, remark: str | None
) -> FriendOut:
    me = actor.tenant_id
    row = (
        await db.execute(
            select(Friendship).where(
                Friendship.user_id == me,
                Friendship.friend_id == friend_user_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="好友关系不存在")

    row.remark = remark.strip() if remark and remark.strip() else None
    row.updated_at = utcnow()
    await db.commit()
    await db.refresh(row)

    briefs = await load_user_briefs(db, me, [friend_user_id])
    return FriendOut(
        id=row.id,
        friend=briefs[friend_user_id],
        remark=row.remark,
        created_at=ensure_utc(row.created_at) or row.created_at,
    )


async def remove_friend(db: AsyncSession, actor: ActorContext, friend_user_id: str) -> None:
    me = actor.tenant_id
    if not await are_friends(db, me, friend_user_id):
        raise HTTPException(status_code=404, detail="好友关系不存在")

    # 1. Remove bilateral friendships
    await db.execute(
        delete(Friendship).where(
            or_(
                and_(Friendship.user_id == me, Friendship.friend_id == friend_user_id),
                and_(Friendship.user_id == friend_user_id, Friendship.friend_id == me),
            )
        )
    )

    # 2. Revoke all resource collaborations in both directions
    await db.execute(
        delete(ResourceCollaborator).where(
            or_(
                and_(
                    ResourceCollaborator.owner_id == me,
                    ResourceCollaborator.user_id == friend_user_id,
                ),
                and_(
                    ResourceCollaborator.owner_id == friend_user_id,
                    ResourceCollaborator.user_id == me,
                ),
            )
        )
    )

    # 3. Clear cross-tenant assignees on TodoItem and TaskItem so orphaned assignees don't linger
    await db.execute(
        update(TodoItem)
        .where(
            or_(
                and_(TodoItem.tenant_id == me, TodoItem.assignee_user_id == friend_user_id),
                and_(TodoItem.tenant_id == friend_user_id, TodoItem.assignee_user_id == me),
            )
        )
        .values(assignee_user_id=None)
    )
    await db.execute(
        update(TaskItem)
        .where(
            or_(
                and_(TaskItem.tenant_id == me, TaskItem.assignee_user_id == friend_user_id),
                and_(TaskItem.tenant_id == friend_user_id, TaskItem.assignee_user_id == me),
            )
        )
        .values(assignee_user_id=None)
    )

    await record_audit(
        db, actor, "remove_friend", "friendship", friend_user_id, "解除好友关系并取消共享"
    )
    await db.commit()


# ---------------------------------------------------------------------------
# Unified Access Resolution Engine
# ---------------------------------------------------------------------------


@dataclass
class SharedNoteGroupScope:
    """Computed recursive folder sharing scope for a single user."""

    group_roles: dict[str, CollaboratorRole]
    group_owner_ids: dict[str, str]
    group_root_map: dict[str, str]  # group_id -> directly shared ancestor group_id
    direct_group_ids: set[str]
    groups_by_id: dict[str, NoteGroup]


async def get_shared_note_group_scope(
    db: AsyncSession, user_id: str
) -> SharedNoteGroupScope:
    collab_rows = list(
        (
            await db.execute(
                select(ResourceCollaborator).where(
                    ResourceCollaborator.user_id == user_id,
                    ResourceCollaborator.resource_type == "note_group",
                )
            )
        )
        .scalars()
        .all()
    )
    if not collab_rows:
        return SharedNoteGroupScope({}, {}, {}, set(), {})

    direct_roles: dict[str, CollaboratorRole] = {}
    owner_ids: set[str] = set()
    for row in collab_rows:
        direct_roles[row.resource_id] = row.role  # type: ignore[assignment]
        owner_ids.add(row.owner_id)

    all_owner_groups = list(
        (
            await db.execute(
                select(NoteGroup)
                .where(
                    NoteGroup.tenant_id.in_(list(owner_ids)),
                    NoteGroup.deleted_at.is_(None),
                )
                .order_by(asc(NoteGroup.sort_order), asc(NoteGroup.created_at), NoteGroup.id)
            )
        )
        .scalars()
        .all()
    )
    groups_by_id = {g.id: g for g in all_owner_groups}
    children_map: dict[str, list[NoteGroup]] = defaultdict(list)
    for g in all_owner_groups:
        if g.parent_id:
            children_map[g.parent_id].append(g)

    group_roles: dict[str, CollaboratorRole] = {}
    group_owner_ids: dict[str, str] = {}
    group_root_map: dict[str, str] = {}
    valid_direct_ids: set[str] = set()

    for root_id, root_role in direct_roles.items():
        root_group = groups_by_id.get(root_id)
        if root_group is None:
            continue
        valid_direct_ids.add(root_id)
        queue: deque[NoteGroup] = deque([root_group])
        visited: set[str] = {root_id}
        while queue:
            curr = queue.popleft()
            existing_role = group_roles.get(curr.id)
            chosen = pick_higher_role(existing_role, root_role)
            group_roles[curr.id] = chosen  # type: ignore[assignment]
            group_owner_ids[curr.id] = curr.tenant_id
            if curr.id not in group_root_map or curr.id == root_id:
                group_root_map[curr.id] = root_id
            for child in children_map.get(curr.id, []):
                if child.id not in visited:
                    visited.add(child.id)
                    queue.append(child)

    filtered_groups = {gid: groups_by_id[gid] for gid in group_roles if gid in groups_by_id}
    return SharedNoteGroupScope(
        group_roles=group_roles,
        group_owner_ids=group_owner_ids,
        group_root_map=group_root_map,
        direct_group_ids=valid_direct_ids,
        groups_by_id=filtered_groups,
    )


async def get_direct_shared_note_roles(
    db: AsyncSession, user_id: str
) -> dict[str, CollaboratorRole]:
    rows = (
        await db.execute(
            select(ResourceCollaborator.resource_id, ResourceCollaborator.role).where(
                ResourceCollaborator.user_id == user_id,
                ResourceCollaborator.resource_type == "note",
            )
        )
    ).all()
    return {rid: role for rid, role in rows}  # type: ignore[misc]


async def visible_linked_notes(
    db: AsyncSession, viewer_id: str, note_ids: Iterable[str | None]
) -> set[str]:
    """Sharing a plan or list does not share the underlying notes or their identifiers."""
    ids = {value for value in note_ids if value}
    if not ids:
        return set()
    rows = (await db.execute(
        select(Note.id, Note.tenant_id, Note.group_id).where(
            Note.id.in_(ids), Note.deleted_at.is_(None)
        )
    )).all()
    visible = {row.id for row in rows if row.tenant_id == viewer_id}
    if len(rows) > len(visible):
        direct = await get_direct_shared_note_roles(db, viewer_id)
        scope = await get_shared_note_group_scope(db, viewer_id)
        visible.update(row.id for row in rows if row.id in direct or row.group_id in scope.group_roles)
    return visible


async def resolve_note_group_access(
    db: AsyncSession, user_id: str, group_id: str
) -> tuple[NoteGroup, AccessRole, str | None]:
    """Returns (group, role, shared_root_group_id)."""
    group = (
        await db.execute(
            select(NoteGroup).where(NoteGroup.id == group_id, NoteGroup.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if group is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分组不存在")

    if group.tenant_id == user_id:
        return group, "owner", None

    scope = await get_shared_note_group_scope(db, user_id)
    role = scope.group_roles.get(group.id)
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分组不存在")
    return group, role, scope.group_root_map.get(group.id)


async def resolve_note_access(
    db: AsyncSession, user_id: str, note_id: str
) -> tuple[Note, AccessRole, str | None]:
    """Returns (note, effective_role, inherited_shared_group_id)."""
    note = (
        await db.execute(select(Note).where(Note.id == note_id, Note.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="笔记不存在")

    if note.tenant_id == user_id:
        return note, "owner", None

    direct_role_row = (
        await db.execute(
            select(ResourceCollaborator.role).where(
                ResourceCollaborator.resource_type == "note",
                ResourceCollaborator.resource_id == note.id,
                ResourceCollaborator.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    direct_role: AccessRole | None = direct_role_row  # type: ignore[assignment]

    inherited_role: AccessRole | None = None
    inherited_root_id: str | None = None
    if note.group_id:
        scope = await get_shared_note_group_scope(db, user_id)
        if note.group_id in scope.group_roles:
            inherited_role = scope.group_roles[note.group_id]
            inherited_root_id = scope.group_root_map.get(note.group_id)

    effective = pick_higher_role(direct_role, inherited_role)
    if effective is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="笔记不存在")
    return note, effective, inherited_root_id


async def get_shared_todo_list_roles(
    db: AsyncSession, user_id: str
) -> dict[str, CollaboratorRole]:
    rows = (
        await db.execute(
            select(ResourceCollaborator.resource_id, ResourceCollaborator.role)
            .join(TodoList, TodoList.id == ResourceCollaborator.resource_id)
            .where(
                ResourceCollaborator.user_id == user_id,
                ResourceCollaborator.resource_type == "todo_list",
                TodoList.deleted_at.is_(None),
            )
        )
    ).all()
    return {rid: role for rid, role in rows}  # type: ignore[misc]


async def resolve_todo_list_access(
    db: AsyncSession, user_id: str, list_id: str
) -> tuple[TodoList, AccessRole]:
    lst = (
        await db.execute(
            select(TodoList).where(TodoList.id == list_id, TodoList.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if lst is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="待办清单不存在")
    if lst.tenant_id == user_id:
        return lst, "owner"

    role = (
        await db.execute(
            select(ResourceCollaborator.role).where(
                ResourceCollaborator.resource_type == "todo_list",
                ResourceCollaborator.resource_id == lst.id,
                ResourceCollaborator.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="待办清单不存在")
    return lst, role  # type: ignore[return-value]


async def resolve_todo_item_access(
    db: AsyncSession, user_id: str, todo_id: str
) -> tuple[TodoItem, AccessRole]:
    item = (
        await db.execute(
            select(TodoItem).where(TodoItem.id == todo_id, TodoItem.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="待办不存在")
    if item.tenant_id == user_id:
        return item, "owner"
    if not item.list_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="待办不存在")

    _, role = await resolve_todo_list_access(db, user_id, item.list_id)
    return item, role


async def get_shared_task_project_roles(
    db: AsyncSession, user_id: str
) -> dict[str, CollaboratorRole]:
    rows = (
        await db.execute(
            select(ResourceCollaborator.resource_id, ResourceCollaborator.role)
            .join(TaskProject, TaskProject.id == ResourceCollaborator.resource_id)
            .where(
                ResourceCollaborator.user_id == user_id,
                ResourceCollaborator.resource_type == "task_project",
                TaskProject.deleted_at.is_(None),
            )
        )
    ).all()
    return {rid: role for rid, role in rows}  # type: ignore[misc]


async def resolve_task_project_access(
    db: AsyncSession, user_id: str, project_id_or_key: str
) -> tuple[TaskProject, AccessRole]:
    cleaned = project_id_or_key.strip()
    if not cleaned:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="计划不存在")

    # 1. Own project by ID
    own_by_id = (
        await db.execute(
            select(TaskProject).where(
                TaskProject.id == cleaned,
                TaskProject.tenant_id == user_id,
                TaskProject.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if own_by_id is not None:
        return own_by_id, "owner"

    # 2. Shared project by ID
    shared_roles = await get_shared_task_project_roles(db, user_id)
    if cleaned in shared_roles:
        proj = (
            await db.execute(
                select(TaskProject).where(
                    TaskProject.id == cleaned,
                    TaskProject.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if proj is not None:
            return proj, shared_roles[cleaned]

    # 3. Own project by key
    own_by_key = (
        await db.execute(
            select(TaskProject).where(
                func.upper(TaskProject.key) == cleaned.upper(),
                TaskProject.tenant_id == user_id,
                TaskProject.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if own_by_key is not None:
        return own_by_key, "owner"

    # 4. Shared project by key
    if shared_roles:
        shared_by_key = (
            await db.execute(
                select(TaskProject).where(
                    TaskProject.id.in_(list(shared_roles.keys())),
                    func.upper(TaskProject.key) == cleaned.upper(),
                    TaskProject.deleted_at.is_(None),
                )
            )
        ).scalars().first()
        if shared_by_key is not None:
            return shared_by_key, shared_roles[shared_by_key.id]

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="计划不存在")


async def load_collaborator_counts(
    db: AsyncSession, resource_type: ShareableResourceType, resource_ids: list[str]
) -> dict[str, int]:
    unique_ids = list({rid for rid in resource_ids if rid})
    if not unique_ids:
        return {}
    rows = (
        await db.execute(
            select(ResourceCollaborator.resource_id, func.count(ResourceCollaborator.id))
            .where(
                ResourceCollaborator.resource_type == resource_type,
                ResourceCollaborator.resource_id.in_(unique_ids),
            )
            .group_by(ResourceCollaborator.resource_id)
        )
    ).all()
    return {rid: int(cnt) for rid, cnt in rows}


async def get_resource_member_ids(
    db: AsyncSession,
    resource_type: ShareableResourceType,
    resource_id: str,
    owner_id: str,
) -> set[str]:
    rows = (
        await db.execute(
            select(ResourceCollaborator.user_id).where(
                ResourceCollaborator.resource_type == resource_type,
                ResourceCollaborator.resource_id == resource_id,
            )
        )
    ).scalars().all()
    return {owner_id, *rows}


async def validate_assignee_for_resource(
    db: AsyncSession,
    resource_type: ShareableResourceType | None,
    resource_id: str | None,
    owner_id: str,
    assignee_user_id: str | None,
) -> None:
    if not assignee_user_id:
        return
    if not resource_type or not resource_id:
        if assignee_user_id != owner_id:
            raise HTTPException(status_code=400, detail="负责人必须是协作成员")
        return
    members = await get_resource_member_ids(db, resource_type, resource_id, owner_id)
    if assignee_user_id not in members:
        raise HTTPException(status_code=400, detail="负责人必须是该共享对象的成员")


# ---------------------------------------------------------------------------
# Resource Collaborators CRUD
# ---------------------------------------------------------------------------


async def _resolve_shareable_resource(
    db: AsyncSession,
    user_id: str,
    resource_type: ShareableResourceType,
    resource_id: str,
) -> tuple[str, AccessRole, str | None, str | None]:
    """Returns (owner_id, my_role, inherited_group_id, inherited_group_name)."""
    if resource_type == "note":
        note, role, inherited_gid = await resolve_note_access(db, user_id, resource_id)
        inherited_name: str | None = None
        if inherited_gid:
            g = (
                await db.execute(select(NoteGroup.name).where(NoteGroup.id == inherited_gid))
            ).scalar_one_or_none()
            inherited_name = g
        return note.tenant_id, role, inherited_gid, inherited_name
    if resource_type == "note_group":
        group, role, root_gid = await resolve_note_group_access(db, user_id, resource_id)
        inherited_gid = root_gid if root_gid and root_gid != group.id else None
        inherited_name = None
        if inherited_gid:
            inherited_name = (
                await db.execute(select(NoteGroup.name).where(NoteGroup.id == inherited_gid))
            ).scalar_one_or_none()
        return group.tenant_id, role, inherited_gid, inherited_name
    if resource_type == "todo_list":
        lst, role = await resolve_todo_list_access(db, user_id, resource_id)
        return lst.tenant_id, role, None, None
    if resource_type == "task_project":
        proj, role = await resolve_task_project_access(db, user_id, resource_id)
        return proj.tenant_id, role, None, None
    raise HTTPException(status_code=400, detail="不支持的资源类型")


async def list_resource_collaborators(
    db: AsyncSession,
    viewer_id: str,
    resource_type: ShareableResourceType,
    resource_id: str,
) -> ResourceCollaboratorsOut:
    owner_id, my_role, inherited_gid, inherited_name = await _resolve_shareable_resource(
        db, viewer_id, resource_type, resource_id
    )

    collab_rows = list(
        (
            await db.execute(
                select(ResourceCollaborator)
                .where(
                    ResourceCollaborator.resource_type == resource_type,
                    ResourceCollaborator.resource_id == resource_id,
                )
                .order_by(asc(ResourceCollaborator.created_at), ResourceCollaborator.id)
            )
        )
        .scalars()
        .all()
    )

    user_ids = [owner_id, *[c.user_id for c in collab_rows]]
    briefs = await load_user_briefs(db, viewer_id, user_ids)

    return ResourceCollaboratorsOut(
        resource_type=resource_type,
        resource_id=resource_id,
        owner=briefs[owner_id],
        my_role=my_role,
        collaborators=[
            CollaboratorOut(
                id=c.id,
                user=briefs[c.user_id],
                role=c.role,  # type: ignore[arg-type]
                created_at=ensure_utc(c.created_at) or c.created_at,
            )
            for c in collab_rows
            if c.user_id in briefs
        ],
        inherited_from_group_id=inherited_gid,
        inherited_from_group_name=inherited_name,
    )


async def upsert_resource_collaborator(
    db: AsyncSession,
    actor: ActorContext,
    resource_type: ShareableResourceType,
    resource_id: str,
    target_user_id: str,
    role: CollaboratorRole,
) -> ResourceCollaboratorsOut:
    owner_id, my_role, _, _ = await _resolve_shareable_resource(
        db, actor.tenant_id, resource_type, resource_id
    )
    if my_role != "owner":
        raise HTTPException(status_code=403, detail="只有所有者可以管理协作成员")

    if target_user_id == owner_id:
        raise HTTPException(status_code=400, detail="不能将所有者添加为协作者")

    if not await are_friends(db, owner_id, target_user_id):
        raise HTTPException(status_code=400, detail="只能邀请好友进行协作")

    existing = (
        await db.execute(
            select(ResourceCollaborator).where(
                ResourceCollaborator.resource_type == resource_type,
                ResourceCollaborator.resource_id == resource_id,
                ResourceCollaborator.user_id == target_user_id,
            )
        )
    ).scalar_one_or_none()

    now = utcnow()
    if existing is None:
        db.add(
            ResourceCollaborator(
                resource_type=resource_type,
                resource_id=resource_id,
                owner_id=owner_id,
                user_id=target_user_id,
                role=role,
                created_at=now,
                updated_at=now,
            )
        )
    else:
        existing.role = role
        existing.updated_at = now

    await record_audit(
        db,
        actor,
        "upsert_collaborator",
        resource_type,
        resource_id,
        f"设置协作者权限为 {role}",
    )
    await db.commit()
    return await list_resource_collaborators(db, actor.tenant_id, resource_type, resource_id)


async def remove_resource_collaborator(
    db: AsyncSession,
    actor: ActorContext,
    resource_type: ShareableResourceType,
    resource_id: str,
    target_user_id: str,
) -> None:
    owner_id, my_role, _, _ = await _resolve_shareable_resource(
        db, actor.tenant_id, resource_type, resource_id
    )
    is_self_leave = target_user_id == actor.tenant_id and my_role != "owner"
    if my_role != "owner" and not is_self_leave:
        raise HTTPException(status_code=403, detail="只有所有者可以移除其他协作者")

    existing = (
        await db.execute(
            select(ResourceCollaborator).where(
                ResourceCollaborator.resource_type == resource_type,
                ResourceCollaborator.resource_id == resource_id,
                ResourceCollaborator.user_id == target_user_id,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        raise HTTPException(status_code=404, detail="该协作者记录不存在")

    await db.delete(existing)

    # Clear assignee if removed from todo_list or task_project
    if resource_type == "todo_list":
        await db.execute(
            update(TodoItem)
            .where(
                TodoItem.list_id == resource_id,
                TodoItem.assignee_user_id == target_user_id,
            )
            .values(assignee_user_id=None)
        )
    elif resource_type == "task_project":
        await db.execute(
            update(TaskItem)
            .where(
                TaskItem.project_id == resource_id,
                TaskItem.assignee_user_id == target_user_id,
            )
            .values(assignee_user_id=None)
        )

    await record_audit(
        db,
        actor,
        "leave_collaboration" if is_self_leave else "remove_collaborator",
        resource_type,
        resource_id,
        "退出协作" if is_self_leave else "移除协作者",
    )
    await db.commit()
