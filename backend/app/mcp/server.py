from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import date
from typing import Any, Literal

from fastapi import HTTPException
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import Resource as MCPResource
from mcp.types import Tool as MCPTool
from mcp.types import ToolAnnotations
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core import database
from app.schemas.memories import MemoryCreate, MemoryPromoteRequest, MemoryUpdate
from app.schemas.note_shares import NoteShareUpdate
from app.schemas.notes import NoteCreate, NoteGroupCreate, NoteGroupUpdate, NoteUpdate
from app.schemas.search import SearchRequest
from app.schemas.tasks import (
    TaskColumnInput,
    TaskColumnUpdate,
    TaskCreate,
    TaskMoveRequest,
    TaskProjectCreate,
    TaskProjectUpdate,
    TaskSubtaskCreate,
    TaskSubtaskUpdate,
    TaskUpdate,
)
from app.schemas.todos import (
    TodoCreate,
    TodoListCreate,
    TodoListUpdate,
    TodoSubtaskCreate,
    TodoSubtaskUpdate,
    TodoUpdate,
)
from app.services import mcp_keys as mcp_keys_service
from app.services import memories as memories_service
from app.services import note_shares as note_shares_service
from app.services import notes as notes_service
from app.services import search as search_service
from app.services import tasks as tasks_service
from app.services import todos as todos_service
from app.services.audit import ActorContext

current_mcp_actor: ContextVar[ActorContext | None] = ContextVar("current_mcp_actor", default=None)

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
CREATE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)
WRITE_MUTATION_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=False,
)

# Scope requirements used to dynamically filter tools/list and resources/list per API Key.
# A tuple means "any of these scopes" (e.g. unified_search requires at least one read scope).
TOOL_REQUIRED_SCOPES: dict[str, str | tuple[str, ...]] = {
    "unified_search": ("notes:read", "todos:read", "tasks:read", "memories:read"),
    "list_notes": "notes:read",
    "get_note": "notes:read",
    "manage_note": "notes:write",
    "manage_note_group": "notes:write",
    "list_todos": "todos:read",
    "manage_todo": "todos:write",
    "manage_todo_list": "todos:write",
    "manage_todo_subtask": "todos:write",
    "query_tasks": "tasks:read",
    "manage_task": "tasks:write",
    "manage_task_project": "tasks:write",
    "manage_task_column": "tasks:write",
    "manage_task_subtask": "tasks:write",
    "get_memory_context": "memories:read",
    "list_memories": "memories:read",
    "manage_memory": "memories:write",
    "promote_memory": "memories:write",
}

RESOURCE_REQUIRED_SCOPES: dict[str, str] = {
    "meow://notes/tree": "notes:read",
    "meow://todos/today": "todos:read",
    "meow://tasks/board": "tasks:read",
    "meow://memories/long": "memories:read",
    "meow://memories/active": "memories:read",
}


def _actor_can_access(actor: ActorContext | None, req: str | tuple[str, ...] | None) -> bool:
    if actor is None or req is None:
        return True
    if isinstance(req, tuple):
        return any(actor.has_scope(s) for s in req)
    return actor.has_scope(req)


class ScopedMCPServer(MCPServer):
    """MCPServer subclass that dynamically filters tools/list and resources/list by API Key scopes."""

    async def list_tools(self) -> list[MCPTool]:
        actor = current_mcp_actor.get()
        all_tools = await super().list_tools()
        if actor is None:
            return all_tools
        return [
            tool
            for tool in all_tools
            if _actor_can_access(actor, TOOL_REQUIRED_SCOPES.get(tool.name))
        ]

    async def list_resources(self) -> list[MCPResource]:
        actor = current_mcp_actor.get()
        all_resources = await super().list_resources()
        if actor is None:
            return all_resources
        return [
            res
            for res in all_resources
            if _actor_can_access(actor, RESOURCE_REQUIRED_SCOPES.get(str(res.uri)))
        ]


def _require_actor(*required_scopes: str) -> ActorContext:
    actor = current_mcp_actor.get()
    if actor is None:
        raise ToolError("未认证的 MCP 请求，请在 Authorization Header 提供有效的 Bearer API Key")
    for scope in required_scopes:
        if not actor.has_scope(scope):
            raise ToolError(f"当前 API Key 缺少所需权限 Scope: {scope}")
    return actor


def _parse_optional_date(raw: str | None) -> date | None:
    if raw is None or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ToolError(f"无效的日期格式「{raw}」，请使用 YYYY-MM-DD 格式") from exc


@asynccontextmanager
async def _mcp_session() -> AsyncIterator[AsyncSession]:
    async with database.AsyncSessionLocal() as db:
        try:
            yield db
        except HTTPException as exc:
            detail = (
                exc.detail
                if isinstance(exc.detail, str)
                else json.dumps(exc.detail, ensure_ascii=False)
            )
            raise ToolError(detail) from exc
        except ValidationError as exc:
            messages = [
                str(err.get("msg", "")).removeprefix("Value error, ")
                for err in exc.errors()
            ]
            raise ToolError("; ".join(m for m in messages if m) or str(exc)) from exc


mcp_server = ScopedMCPServer(
    name="Meow Memo",
    instructions=(
        "Meow Memo 是一个多租户个人知识与效率工作台，包含 4 大模块：笔记（Notes）、待办（Todos）、类 Jira 项目看板（Tasks）与分层记忆（Memories）。"
        "工具按「只读 / 写入」严格分离，并按当前 API Key 权限动态暴露：\n"
        "- 对话开场：优先调用 get_memory_context 拉取长期偏好与近期上下文；调用 list_todos(view='today', today='YYYY-MM-DD') 查看今日待办；调用 query_tasks(mode='projects'|'board') 查看项目看板。\n"
        "- 全局检索：unified_search 统一覆盖 notes / todos / tasks / memories（自动语义或关键词检索，并支持 note_group_id / memory_tier / tag 过滤）。\n"
        "- 笔记：list_notes（可传 include_groups=True 获取分组树）/ get_note（附带公开分享状态 share）/ manage_note（create|update|delete|share|unshare）/ manage_note_group。\n"
        "- 待办：list_todos（传 todo_id 查单条，传 include_lists=True 附带清单）/ manage_todo / manage_todo_list / manage_todo_subtask（支持 titles 批量加子任务）。\n"
        "- 任务看板：query_tasks（mode=projects|board|list|detail）/ manage_task（create|update|move|delete）/ manage_task_project / manage_task_column / manage_task_subtask；所有项目/任务/泳道参数均同时支持 UUID 与可读标识（如项目 Key 'MEOW'、任务编号 'MEOW-3'、泳道名 '评审中'）。\n"
        "- 记忆：get_memory_context / list_memories（传 memory_id 查单条）/ manage_memory（add|update|delete）/ promote_memory（提炼升级并保留溯源）。\n"
        "- 好友协作：笔记、待办清单与任务看板默认包含好友共享内容（返回 is_shared_with_me / my_role / owner / assignee），严格遵守权限（viewer 只读、editor 可维护内容、owner 独有成员管理与容器删除）；记忆始终为个人私密不可共享。\n"
        "- 清空关联字段约定：在 update 操作中传入空字符串 \"\" 可清空分组、清单、截止日期或解除关联笔记。"
    ),
)


# ---------------------------------------------------------------------------
# Global Unified Search (1 tool)
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def unified_search(
    query: str,
    scope: Literal["all", "notes", "todos", "tasks", "memories"] = "all",
    tag: str | None = None,
    note_group_id: str | None = None,
    memory_tier: Literal["short", "mid", "long"] | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """跨笔记、待办、任务与记忆统一检索（自动启用混合语义检索或降级关键词检索）；支持按 scope、tag、note_group_id、memory_tier 精准过滤，并自动累计命中记忆的访问次数。"""
    allowed_scopes: set[str] | None = None
    if scope == "notes":
        actor = _require_actor("notes:read")
    elif scope == "todos":
        actor = _require_actor("todos:read")
    elif scope == "tasks":
        actor = _require_actor("tasks:read")
    elif scope == "memories":
        actor = _require_actor("memories:read")
    else:
        actor = _require_actor()
        allowed_scopes = {
            name
            for name, req_scope in (
                ("notes", "notes:read"),
                ("todos", "todos:read"),
                ("tasks", "tasks:read"),
                ("memories", "memories:read"),
            )
            if actor.has_scope(req_scope)
        }
        if not allowed_scopes:
            raise ToolError(
                "当前 API Key 缺少读取权限（至少需要 notes:read / todos:read / tasks:read / memories:read 之一）"
            )

    async with _mcp_session() as db:
        res = await search_service.unified_search(
            db,
            actor.tenant_id,
            SearchRequest(
                query=query,
                scope=scope,
                tag=tag,
                note_group_id=note_group_id,
                memory_tier=memory_tier,
                limit=max(1, min(limit, 50)),
            ),
            allowed_scopes=allowed_scopes,
        )
        mem_hit_ids = [h.id for h in res.hits if h.resource_type == "memory"]
        if mem_hit_ids:
            await memories_service.bump_memory_access(db, actor.tenant_id, mem_hit_ids)
        return res.model_dump(mode="json")


# ---------------------------------------------------------------------------
# Notes & Groups Tools (4 tools)
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_notes(
    group_id: str | None = None,
    tag: str | None = None,
    q: str | None = None,
    include_groups: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """分页列出笔记摘要（返回 items / total / limit / offset / has_more）；传 include_groups=True 可一并返回完整多级分组树 groups。"""
    actor = _require_actor("notes:read")
    async with _mcp_session() as db:
        page = await notes_service.list_notes_page(
            db,
            tenant_id=actor.tenant_id,
            group_id=group_id,
            tag=tag,
            q=q,
            limit=max(1, min(limit, 200)),
            offset=max(0, offset),
        )
        payload = page.model_dump(mode="json")
        if include_groups:
            groups = await notes_service.list_group_tree(db, actor.tenant_id)
            payload["groups"] = [g.model_dump(mode="json") for g in groups]
        return payload


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def get_note(note_id: str) -> dict[str, Any]:
    """按 ID 获取指定笔记的完整 Markdown 正文、元数据及公开分享配置 share（仅所有者可见公开分享配置）。"""
    actor = _require_actor("notes:read")
    async with _mcp_session() as db:
        note = await notes_service.get_note(db, actor.tenant_id, note_id)
        share = (
            await note_shares_service.get_note_share(db, actor.tenant_id, note_id)
            if note.my_role == "owner"
            else None
        )
        payload = note.model_dump(mode="json")
        payload["share"] = share.model_dump(mode="json") if share else None
        return payload


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_note(
    action: Literal["create", "update", "delete", "share", "unshare"],
    note_id: str | None = None,
    title: str | None = None,
    content: str | None = None,
    append_content: str | None = None,
    group_id: str | None = None,
    tags: list[str] | None = None,
    is_pinned: bool | None = None,
    expires_in_days: int | None = None,
    password: str | None = None,
    show_author: bool | None = None,
    regenerate_token: bool = False,
) -> dict[str, Any]:
    """创建、更新、软删除或公开分享笔记：action='create' 新建（需 title）；'update' 更新（需 note_id，支持 append_content 追加，传 group_id=\"\" 移回根目录）；'delete' 软删除入回收站；'share' 开启或更新免登录公开只读分享链接（返回 share_path，可选 expires_in_days/password/show_author/regenerate_token）；'unshare' 关闭公开分享。"""
    actor = _require_actor("notes:write")
    async with _mcp_session() as db:
        if action == "create":
            if not title or not title.strip():
                raise ToolError("创建笔记必须提供 title")
            note = await notes_service.create_note(
                db,
                actor,
                NoteCreate(
                    title=title,
                    content=content or "",
                    note_type="md",
                    group_id=group_id.strip() or None if group_id is not None else None,
                    tags=tags or [],
                    is_pinned=bool(is_pinned),
                ),
            )
            return note.model_dump(mode="json")

        if not note_id:
            raise ToolError(f"action='{action}' 必须提供 note_id")

        if action == "share":
            share_fields: dict[str, Any] = {"is_enabled": True, "regenerate_token": regenerate_token}
            if expires_in_days is not None:
                share_fields["expires_in_days"] = expires_in_days
            if password is not None:
                share_fields["password"] = password
            if show_author is not None:
                share_fields["show_author"] = show_author
            share = await note_shares_service.upsert_note_share(
                db, actor, note_id, NoteShareUpdate(**share_fields)
            )
            return share.model_dump(mode="json")

        if action == "unshare":
            share = await note_shares_service.upsert_note_share(
                db, actor, note_id, NoteShareUpdate(is_enabled=False)
            )
            return share.model_dump(mode="json")

        if action == "update":
            fields: dict[str, Any] = {}
            if title is not None:
                fields["title"] = title
            if content is not None:
                fields["content"] = content
            if group_id is not None:
                fields["group_id"] = group_id.strip() or None
            if tags is not None:
                fields["tags"] = tags
            if is_pinned is not None:
                fields["is_pinned"] = is_pinned
            note = await notes_service.update_note(
                db, actor, note_id, NoteUpdate(**fields), append_content=append_content
            )
            return note.model_dump(mode="json")

        await notes_service.soft_delete_note(db, actor, note_id)
        return {"status": "soft_deleted", "note_id": note_id}


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_note_group(
    action: Literal["create", "update", "delete"],
    group_id: str | None = None,
    name: str | None = None,
    parent_id: str | None = None,
    sort_order: int | None = None,
) -> dict[str, Any]:
    """管理笔记分组文件夹：action='create' 新建（需 name，可选 parent_id）；'update' 重命名/移动/排序（需 group_id，传 parent_id=\"\" 移回根目录）；'delete' 软删除（需 group_id，组内笔记移回根目录）。"""
    actor = _require_actor("notes:write")
    async with _mcp_session() as db:
        if action == "create":
            if not name or not name.strip():
                raise ToolError("创建分组必须提供 name")
            group = await notes_service.create_group(
                db,
                actor,
                NoteGroupCreate(
                    name=name,
                    parent_id=parent_id.strip() or None if parent_id is not None else None,
                    sort_order=sort_order or 0,
                ),
            )
            return group.model_dump(mode="json")

        if not group_id:
            raise ToolError(f"action='{action}' 必须提供 group_id")

        if action == "update":
            fields: dict[str, Any] = {}
            if name is not None:
                fields["name"] = name
            if parent_id is not None:
                fields["parent_id"] = parent_id.strip() or None
            if sort_order is not None:
                fields["sort_order"] = sort_order
            group = await notes_service.update_group(db, actor, group_id, NoteGroupUpdate(**fields))
            return group.model_dump(mode="json")

        await notes_service.delete_group(db, actor, group_id)
        return {"status": "soft_deleted", "group_id": group_id}


# ---------------------------------------------------------------------------
# Todos & Lists Tools (4 tools)
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_todos(
    todo_id: str | None = None,
    view: Literal["inbox", "today", "upcoming", "all", "completed"] = "all",
    list_id: str | None = None,
    priority: Literal["low", "medium", "high"] | None = None,
    tag: str | None = None,
    q: str | None = None,
    include_completed: bool = False,
    overdue_only: bool = False,
    due_from: str | None = None,
    due_to: str | None = None,
    today: str | None = None,
    include_lists: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """查询待办事项：传 todo_id 直接返回单条完整详情；不传则分页返回列表（含 list_name、子任务与 counts）。view='inbox' 对应「未归类」；list_id 可与 view / overdue_only / due_from / due_to 组合；传 include_lists=True 一并返回全部自定义清单 lists；建议传用户本地日期 today（YYYY-MM-DD）。"""
    actor = _require_actor("todos:read")
    parsed_today = _parse_optional_date(today)
    async with _mcp_session() as db:
        if todo_id and todo_id.strip():
            item = await todos_service.get_todo(
                db, actor.tenant_id, todo_id.strip(), today=parsed_today
            )
            return item.model_dump(mode="json")

        page = await todos_service.list_todos_page(
            db,
            tenant_id=actor.tenant_id,
            view=view,
            list_id=list_id.strip() or None if list_id is not None else None,
            priority=priority,
            tag=tag,
            q=q,
            include_completed=include_completed,
            overdue_only=overdue_only,
            due_from=_parse_optional_date(due_from),
            due_to=_parse_optional_date(due_to),
            today=parsed_today,
            limit=max(1, min(limit, 200)),
            offset=max(0, offset),
        )
        payload = page.model_dump(mode="json")
        if include_lists:
            lists = await todos_service.list_todo_lists(db, actor.tenant_id)
            payload["lists"] = [lst.model_dump(mode="json") for lst in lists]
        return payload


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_todo(
    action: Literal["create", "update", "delete"],
    todo_id: str | None = None,
    title: str | None = None,
    description: str | None = None,
    is_completed: bool | None = None,
    priority: Literal["low", "medium", "high"] | None = None,
    due_date: str | None = None,
    list_id: str | None = None,
    tags: list[str] | None = None,
    subtasks: list[str] | None = None,
    linked_note_id: str | None = None,
) -> dict[str, Any]:
    """创建、更新或软删除待办：action='create' 新建（需 title，可一次传 subtasks/due_date/list_id/linked_note_id）；'update' 更新或勾选完成（需 todo_id，传 \"\" 可清空 due_date/list_id/linked_note_id）；'delete' 软删除入回收站（需 todo_id）。"""
    actor = _require_actor("todos:write")
    async with _mcp_session() as db:
        if action == "create":
            if not title or not title.strip():
                raise ToolError("创建待办必须提供 title")
            item = await todos_service.create_todo(
                db,
                actor,
                TodoCreate(
                    title=title,
                    description=description or "",
                    priority=priority or "medium",
                    due_date=_parse_optional_date(due_date),
                    list_id=list_id.strip() or None if list_id is not None else None,
                    tags=tags or [],
                    subtasks=subtasks or [],
                    linked_note_id=linked_note_id.strip() or None if linked_note_id is not None else None,
                ),
            )
            return item.model_dump(mode="json")

        if not todo_id:
            raise ToolError(f"action='{action}' 必须提供 todo_id")

        if action == "update":
            fields: dict[str, Any] = {}
            if title is not None:
                fields["title"] = title
            if description is not None:
                fields["description"] = description
            if is_completed is not None:
                fields["is_completed"] = is_completed
            if priority is not None:
                fields["priority"] = priority
            if due_date is not None:
                fields["due_date"] = _parse_optional_date(due_date)
            if list_id is not None:
                fields["list_id"] = list_id.strip() or None
            if tags is not None:
                fields["tags"] = tags
            if linked_note_id is not None:
                fields["linked_note_id"] = linked_note_id.strip() or None
            item = await todos_service.update_todo(db, actor, todo_id, TodoUpdate(**fields))
            return item.model_dump(mode="json")

        await todos_service.soft_delete_todo(db, actor, todo_id)
        return {"status": "soft_deleted", "todo_id": todo_id}


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_todo_list(
    action: Literal["create", "update", "delete"],
    list_id: str | None = None,
    name: str | None = None,
    color: str | None = None,
    sort_order: int | None = None,
    delete_todos: bool = False,
) -> dict[str, Any]:
    """管理自定义待办清单：action='create' 新建（需 name，color 支持 18 种预设色名或 #RRGGBB）；'update' 修改名称/颜色/排序（需 list_id）；'delete' 软删除（需 list_id，delete_todos=False 时待办保留在「未归类」）。"""
    actor = _require_actor("todos:write")
    async with _mcp_session() as db:
        if action == "create":
            if not name or not name.strip():
                raise ToolError("创建清单必须提供 name")
            lst = await todos_service.create_todo_list(
                db,
                actor,
                TodoListCreate(name=name, color=color, sort_order=sort_order or 0),
            )
            return lst.model_dump(mode="json")

        if not list_id:
            raise ToolError(f"action='{action}' 必须提供 list_id")

        if action == "update":
            fields: dict[str, Any] = {}
            if name is not None:
                fields["name"] = name
            if color is not None:
                fields["color"] = color.strip() or None
            if sort_order is not None:
                fields["sort_order"] = sort_order
            lst = await todos_service.update_todo_list(db, actor, list_id, TodoListUpdate(**fields))
            return lst.model_dump(mode="json")

        await todos_service.delete_todo_list(db, actor, list_id, delete_todos=delete_todos)
        return {"status": "soft_deleted", "list_id": list_id, "delete_todos": delete_todos}


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_todo_subtask(
    todo_id: str,
    action: Literal["add", "update", "delete"],
    subtask_id: str | None = None,
    title: str | None = None,
    titles: list[str] | None = None,
    is_completed: bool | None = None,
) -> dict[str, Any]:
    """管理指定待办的子任务：action='add' 支持单条（title）或批量（titles）新增；'update' 更新名称或勾选状态（需 subtask_id）；'delete' 永久删除子任务（需 subtask_id）。"""
    actor = _require_actor("todos:write")
    async with _mcp_session() as db:
        if action == "add":
            if titles is not None:
                batch_titles = list(titles)
                if title and title.strip():
                    batch_titles.insert(0, title.strip())
                created = await todos_service.create_subtasks_batch(
                    db, actor, todo_id, batch_titles
                )
                return {
                    "todo_id": todo_id,
                    "created": [s.model_dump(mode="json") for s in created],
                    "count": len(created),
                }
            if not title or not title.strip():
                raise ToolError("新增子任务必须提供 title 或 titles")
            sub = await todos_service.create_subtask(
                db, actor, todo_id, TodoSubtaskCreate(title=title.strip())
            )
            return sub.model_dump(mode="json")
        if not subtask_id:
            raise ToolError(f"action='{action}' 必须提供 subtask_id")
        if action == "update":
            fields: dict[str, Any] = {}
            if title is not None:
                fields["title"] = title
            if is_completed is not None:
                fields["is_completed"] = is_completed
            sub = await todos_service.update_subtask(
                db, actor, todo_id, subtask_id, TodoSubtaskUpdate(**fields)
            )
            return sub.model_dump(mode="json")
        await todos_service.delete_subtask(db, actor, todo_id, subtask_id)
        return {"status": "deleted", "todo_id": todo_id, "subtask_id": subtask_id}


# ---------------------------------------------------------------------------
# Jira-Style Task Projects, Swimlanes, Tasks & Subtasks Tools (5 tools)
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def query_tasks(
    mode: Literal["projects", "board", "list", "detail"] = "list",
    project_id: str | None = None,
    task_id: str | None = None,
    column_id: str | None = None,
    category: Literal["todo", "in_progress", "done"] | None = None,
    issue_type: Literal["task", "story", "bug", "epic"] | None = None,
    priority: Literal["low", "medium", "high", "urgent"] | None = None,
    tag: str | None = None,
    q: str | None = None,
    overdue_only: bool = False,
    due_from: str | None = None,
    due_to: str | None = None,
    today: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """统一只读查询任务模块：mode='projects' 列出全部项目与泳道；mode='board' 获取指定项目看板（需 project_id，支持 UUID 或项目 Key 如 MEOW）；mode='detail' 查单条任务详情（需 task_id，支持 UUID 或编号如 MEOW-3）；mode='list' 跨项目/按条件分页查询（column_id 支持 UUID 或泳道名）。"""
    actor = _require_actor("tasks:read")
    parsed_today = _parse_optional_date(today)
    async with _mcp_session() as db:
        if mode == "projects":
            projects = await tasks_service.list_projects(db, actor.tenant_id)
            return {"projects": [p.model_dump(mode="json") for p in projects]}

        if mode == "detail" or (task_id and task_id.strip()):
            if not task_id or not task_id.strip():
                raise ToolError("mode='detail' 必须提供 task_id（UUID 或编号如 MEOW-3）")
            item = await tasks_service.get_task(
                db, actor.tenant_id, task_id.strip(), today=parsed_today
            )
            return item.model_dump(mode="json")

        if mode == "board":
            if not project_id or not project_id.strip():
                raise ToolError("mode='board' 必须提供 project_id（UUID 或项目 Key 如 MEOW）")
            board = await tasks_service.get_project_board(
                db,
                tenant_id=actor.tenant_id,
                project_id=project_id.strip(),
                issue_type=issue_type,
                priority=priority,
                tag=tag,
                q=q,
                today=parsed_today,
            )
            return board.model_dump(mode="json")

        page = await tasks_service.list_tasks_page(
            db,
            tenant_id=actor.tenant_id,
            project_id=project_id.strip() or None if project_id is not None else None,
            column_id=column_id.strip() or None if column_id is not None else None,
            category=category,
            issue_type=issue_type,
            priority=priority,
            tag=tag,
            q=q,
            overdue_only=overdue_only,
            due_from=_parse_optional_date(due_from),
            due_to=_parse_optional_date(due_to),
            today=parsed_today,
            limit=max(1, min(limit, 200)),
            offset=max(0, offset),
        )
        return page.model_dump(mode="json")


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_task(
    action: Literal["create", "update", "move", "delete"],
    project_id: str | None = None,
    task_id: str | None = None,
    column_id: str | None = None,
    target_column_id: str | None = None,
    target_index: int | None = None,
    issue_type: Literal["task", "story", "bug", "epic"] | None = None,
    title: str | None = None,
    description: str | None = None,
    priority: Literal["low", "medium", "high", "urgent"] | None = None,
    due_date: str | None = None,
    tags: list[str] | None = None,
    subtasks: list[str] | None = None,
    linked_note_id: str | None = None,
) -> dict[str, Any]:
    """创建、更新、跨泳道移动或软删除任务（project_id 支持 UUID/项目 Key 如 MEOW；task_id 支持 UUID/编号如 MEOW-3；column_id/target_column_id 支持 UUID/泳道名如 评审中）：action='create' 新建（需 project_id、title）；'update' 修改字段（需 task_id，传 \"\" 清空 due_date/linked_note_id）；'move' 移动到泳道并排序（需 task_id、target_column_id 或 column_id，可选 target_index）；'delete' 软删除（需 task_id）。"""
    actor = _require_actor("tasks:write")
    async with _mcp_session() as db:
        if action == "create":
            if not project_id or not project_id.strip():
                raise ToolError("创建任务必须提供 project_id（UUID 或项目 Key 如 MEOW）")
            if not title or not title.strip():
                raise ToolError("创建任务必须提供 title")
            item = await tasks_service.create_task(
                db,
                actor,
                TaskCreate(
                    project_id=project_id.strip(),
                    column_id=column_id.strip() or None if column_id is not None else None,
                    issue_type=issue_type or "task",
                    title=title,
                    description=description or "",
                    priority=priority or "medium",
                    due_date=_parse_optional_date(due_date),
                    tags=tags or [],
                    subtasks=subtasks or [],
                    linked_note_id=linked_note_id.strip() or None if linked_note_id is not None else None,
                ),
            )
            return item.model_dump(mode="json")

        if not task_id or not task_id.strip():
            raise ToolError(f"action='{action}' 必须提供 task_id（UUID 或编号如 MEOW-3）")

        if action == "move":
            dest_col = (target_column_id or column_id or "").strip()
            if not dest_col:
                raise ToolError("action='move' 必须提供 target_column_id（UUID 或泳道名称）")
            item = await tasks_service.move_task(
                db,
                actor,
                task_id.strip(),
                TaskMoveRequest(target_column_id=dest_col, target_index=target_index),
            )
            return item.model_dump(mode="json")

        if action == "update":
            fields: dict[str, Any] = {}
            dest_col = target_column_id if target_column_id is not None else column_id
            if dest_col is not None and dest_col.strip():
                fields["column_id"] = dest_col.strip()
            if issue_type is not None:
                fields["issue_type"] = issue_type
            if title is not None:
                fields["title"] = title
            if description is not None:
                fields["description"] = description
            if priority is not None:
                fields["priority"] = priority
            if due_date is not None:
                fields["due_date"] = _parse_optional_date(due_date)
            if tags is not None:
                fields["tags"] = tags
            if linked_note_id is not None:
                fields["linked_note_id"] = linked_note_id.strip() or None
            item = await tasks_service.update_task(db, actor, task_id.strip(), TaskUpdate(**fields))
            if target_index is not None:
                item = await tasks_service.move_task(
                    db,
                    actor,
                    item.id,
                    TaskMoveRequest(target_column_id=item.column_id, target_index=target_index),
                )
            return item.model_dump(mode="json")

        await tasks_service.soft_delete_task(db, actor, task_id.strip())
        return {"status": "soft_deleted", "task_id": task_id.strip()}


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_task_project(
    action: Literal["create", "update", "delete"],
    project_id: str | None = None,
    name: str | None = None,
    key: str | None = None,
    description: str | None = None,
    color: str | None = None,
    columns: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """管理任务看板项目（project_id 支持 UUID 或项目 Key 如 MEOW）：action='create' 新建（需 name，不传 columns 默认建 4 条泳道，也可自定义 columns 列表）；'update' 更新名称/Key/简介/标识色（需 project_id）；'delete' 软删除项目及任务入回收站（需 project_id）。"""
    actor = _require_actor("tasks:write")
    async with _mcp_session() as db:
        if action == "create":
            if not name or not name.strip():
                raise ToolError("创建项目必须提供 name")
            parsed_cols = [TaskColumnInput(**c) for c in columns] if columns is not None else None
            proj = await tasks_service.create_project(
                db,
                actor,
                TaskProjectCreate(
                    name=name,
                    key=key,
                    description=description or "",
                    color=color if color is not None else "violet",
                    columns=parsed_cols,
                ),
            )
            return proj.model_dump(mode="json")

        if not project_id or not project_id.strip():
            raise ToolError(f"action='{action}' 必须提供 project_id（UUID 或项目 Key）")

        if action == "update":
            fields: dict[str, Any] = {}
            if name is not None:
                fields["name"] = name
            if key is not None:
                fields["key"] = key
            if description is not None:
                fields["description"] = description
            if color is not None:
                fields["color"] = color.strip() or None
            proj = await tasks_service.update_project(
                db, actor, project_id.strip(), TaskProjectUpdate(**fields)
            )
            return proj.model_dump(mode="json")

        await tasks_service.delete_project(db, actor, project_id.strip())
        return {"status": "soft_deleted", "project_id": project_id.strip()}


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_task_column(
    project_id: str,
    action: Literal["add", "update", "reorder", "delete"],
    column_id: str | None = None,
    name: str | None = None,
    category: Literal["todo", "in_progress", "done"] | None = None,
    color: str | None = None,
    wip_limit: int | None = None,
    column_ids: list[str] | None = None,
    target_column_id: str | None = None,
) -> dict[str, Any]:
    """管理项目状态泳道（project_id 支持 UUID/项目 Key；column_id/target_column_id 支持 UUID/泳道名）：action='add' 新增；'update' 修改名称/分类/颜色/WIP上限（传 wip_limit=0 清除上限）；'reorder' 按 column_ids 重排；'delete' 删除并将任务迁移至 target_column_id。"""
    actor = _require_actor("tasks:write")
    async with _mcp_session() as db:
        if action == "add":
            if not name or not name.strip():
                raise ToolError("新增泳道必须提供 name")
            col = await tasks_service.create_column(
                db,
                actor,
                project_id,
                TaskColumnInput(
                    name=name,
                    category=category or "todo",
                    color=color,
                    wip_limit=wip_limit,
                ),
            )
            return col.model_dump(mode="json")
        if action == "reorder":
            if not column_ids:
                raise ToolError("action='reorder' 必须提供 column_ids 列表")
            cols = await tasks_service.reorder_columns(db, actor, project_id, column_ids)
            return {"columns": [c.model_dump(mode="json") for c in cols]}
        if not column_id:
            raise ToolError(f"action='{action}' 必须提供 column_id")
        if action == "update":
            fields: dict[str, Any] = {}
            if name is not None:
                fields["name"] = name
            if category is not None:
                fields["category"] = category
            if color is not None:
                fields["color"] = color.strip() or None
            if wip_limit is not None:
                fields["wip_limit"] = wip_limit if wip_limit > 0 else None
            col = await tasks_service.update_column(
                db, actor, project_id, column_id, TaskColumnUpdate(**fields)
            )
            return col.model_dump(mode="json")
        await tasks_service.delete_column(
            db, actor, project_id, column_id, target_column_id=target_column_id
        )
        return {"status": "deleted", "project_id": project_id, "column_id": column_id}


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_task_subtask(
    task_id: str,
    action: Literal["add", "update", "delete"],
    subtask_id: str | None = None,
    title: str | None = None,
    titles: list[str] | None = None,
    status: Literal["todo", "in_progress", "done"] | None = None,
    is_completed: bool | None = None,
    priority: Literal["low", "medium", "high"] | None = None,
) -> dict[str, Any]:
    """管理指定任务的子任务（task_id 支持 UUID 或编号如 MEOW-3）：action='add' 支持单条（title）或批量（titles）新增；'update' 更新名称、三态状态（todo/in_progress/done）或优先级（需 subtask_id）；'delete' 永久删除子任务（需 subtask_id）。"""
    actor = _require_actor("tasks:write")
    async with _mcp_session() as db:
        if action == "add":
            if titles is not None:
                batch_titles = list(titles)
                if title and title.strip():
                    batch_titles.insert(0, title.strip())
                created = await tasks_service.create_subtasks_batch(db, actor, task_id, batch_titles)
                return {
                    "task_id": task_id,
                    "created": [s.model_dump(mode="json") for s in created],
                    "count": len(created),
                }
            if not title or not title.strip():
                raise ToolError("新增子任务必须提供 title 或 titles")
            sub = await tasks_service.create_subtask(
                db,
                actor,
                task_id,
                TaskSubtaskCreate(
                    title=title.strip(),
                    status=status or ("done" if is_completed else "todo"),
                    priority=priority or "medium",
                ),
            )
            return sub.model_dump(mode="json")
        if not subtask_id:
            raise ToolError(f"action='{action}' 必须提供 subtask_id")
        if action == "update":
            fields: dict[str, Any] = {}
            if title is not None:
                fields["title"] = title
            if status is not None:
                fields["status"] = status
            if is_completed is not None:
                fields["is_completed"] = is_completed
            if priority is not None:
                fields["priority"] = priority
            sub = await tasks_service.update_subtask(
                db, actor, task_id, subtask_id, TaskSubtaskUpdate(**fields)
            )
            return sub.model_dump(mode="json")
        await tasks_service.delete_subtask(db, actor, task_id, subtask_id)
        return {"status": "deleted", "task_id": task_id, "subtask_id": subtask_id}


# ---------------------------------------------------------------------------
# Memories Tools (4 tools)
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def get_memory_context(
    query: str | None = None,
    limit_long: int = 15,
    limit_mid: int = 10,
    limit_short: int = 10,
) -> dict[str, Any]:
    """AI Agent 对话开场专用：一次性拉取长期核心记忆、活跃中期记忆、近期短期记忆及去重后的 query 相关召回，并累计命中次数。"""
    actor = _require_actor("memories:read")
    clamped_long = max(0, min(limit_long, 50))
    clamped_mid = max(0, min(limit_mid, 50))
    clamped_short = max(0, min(limit_short, 50))

    async with _mcp_session() as db:
        long_items = (
            await memories_service.list_memories(
                db, actor.tenant_id, tier="long", status_filter="active", limit=clamped_long
            )
            if clamped_long > 0
            else []
        )
        mid_items = (
            await memories_service.list_memories(
                db, actor.tenant_id, tier="mid", status_filter="active", limit=clamped_mid
            )
            if clamped_mid > 0
            else []
        )
        short_items = (
            await memories_service.list_memories(
                db, actor.tenant_id, tier="short", status_filter="active", limit=clamped_short
            )
            if clamped_short > 0
            else []
        )

        returned_ids = {m.id for m in long_items + mid_items + short_items}
        recalled_hits: list[dict[str, Any]] = []
        search_mode = None
        accessed_ids = list(returned_ids)

        if query and query.strip():
            search_res = await search_service.unified_search(
                db,
                actor.tenant_id,
                SearchRequest(query=query.strip(), scope="memories", limit=10),
            )
            search_mode = search_res.search_mode
            for h in search_res.hits:
                if h.id not in returned_ids:
                    recalled_hits.append(h.model_dump(mode="json"))
                    accessed_ids.append(h.id)

        if accessed_ids:
            await memories_service.bump_memory_access(db, actor.tenant_id, accessed_ids)

        return {
            "long_term": [m.model_dump(mode="json") for m in long_items],
            "mid_term": [m.model_dump(mode="json") for m in mid_items],
            "short_term": [m.model_dump(mode="json") for m in short_items],
            "recalled": recalled_hits,
            "search_mode": search_mode,
        }


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_memories(
    memory_id: str | None = None,
    tier: Literal["short", "mid", "long"] | None = None,
    status: Literal["active", "promoted", "archived"] = "active",
    tag: str | None = None,
    q: str | None = None,
    include_expired: bool = False,
    expired_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """查询记忆条目：传 memory_id 直接获取单条完整详情（含关联笔记与溯源）；不传则分页列出过滤结果（items / total / limit / offset / has_more）。"""
    actor = _require_actor("memories:read")
    async with _mcp_session() as db:
        if memory_id and memory_id.strip():
            mem = await memories_service.get_memory(db, actor.tenant_id, memory_id.strip())
            return mem.model_dump(mode="json")

        page = await memories_service.list_memories_page(
            db,
            tenant_id=actor.tenant_id,
            tier=tier,
            status_filter=status,
            tag=tag,
            q=q,
            include_expired=include_expired,
            expired_only=expired_only,
            limit=max(1, min(limit, 200)),
            offset=max(0, offset),
        )
        return page.model_dump(mode="json")


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_memory(
    action: Literal["add", "update", "delete"],
    memory_id: str | None = None,
    content: str | None = None,
    summary: str | None = None,
    tier: Literal["short", "mid", "long"] | None = None,
    importance: int | None = None,
    tags: list[str] | None = None,
    status: Literal["active", "promoted", "archived"] | None = None,
    ttl_days: int | None = None,
    linked_note_id: str | None = None,
) -> dict[str, Any]:
    """新增、更新或软删除记忆：action='add' 写入新记忆（需 content；short 默认 7 天过期，mid 默认不过期，long 永不过期）；'update' 修改字段/归档/绑定或解除笔记（需 memory_id，传 linked_note_id=\"\" 解除关联）；'delete' 软删除入回收站（需 memory_id）。"""
    actor = _require_actor("memories:write")
    async with _mcp_session() as db:
        if action == "add":
            if not content or not content.strip():
                raise ToolError("新增记忆必须提供 content")
            mem = await memories_service.create_memory(
                db,
                actor,
                MemoryCreate(
                    tier=tier or "short",
                    summary=summary,
                    content=content,
                    importance=max(1, min(importance if importance is not None else 3, 5)),
                    tags=tags or [],
                    ttl_days=ttl_days,
                    linked_note_id=linked_note_id.strip() or None if linked_note_id is not None else None,
                ),
            )
            return mem.model_dump(mode="json")

        if not memory_id:
            raise ToolError(f"action='{action}' 必须提供 memory_id")

        if action == "update":
            fields: dict[str, Any] = {}
            if content is not None:
                fields["content"] = content
            if summary is not None:
                fields["summary"] = summary
            if tier is not None:
                fields["tier"] = tier
            if importance is not None:
                fields["importance"] = max(1, min(importance, 5))
            if tags is not None:
                fields["tags"] = tags
            if status is not None:
                fields["status"] = status
            if ttl_days is not None:
                fields["ttl_days"] = ttl_days
            if linked_note_id is not None:
                fields["linked_note_id"] = linked_note_id.strip() or None
            mem = await memories_service.update_memory(db, actor, memory_id, MemoryUpdate(**fields))
            return mem.model_dump(mode="json")

        await memories_service.soft_delete_memory(db, actor, memory_id)
        return {"status": "soft_deleted", "memory_id": memory_id}


@mcp_server.tool(annotations=CREATE_ANNOTATIONS)
async def promote_memory(
    source_memory_ids: list[str],
    target_tier: Literal["mid", "long"],
    content: str | None = None,
    summary: str | None = None,
    importance: int | None = None,
    tags: list[str] | None = None,
    ttl_days: int | None = None,
    linked_note_id: str | None = None,
) -> dict[str, Any]:
    """将一条或多条低层级记忆提炼/合并升级为中期（mid）或长期（long）记忆，并保留溯源链路与可选关联笔记。"""
    actor = _require_actor("memories:write")
    async with _mcp_session() as db:
        result = await memories_service.promote_memories(
            db,
            actor,
            MemoryPromoteRequest(
                source_memory_ids=source_memory_ids,
                target_tier=target_tier,
                content=content,
                summary=summary,
                importance=max(1, min(importance, 5)) if importance is not None else None,
                tags=tags,
                ttl_days=ttl_days,
                linked_note_id=linked_note_id.strip() or None if linked_note_id is not None else None,
            ),
        )
        return result.model_dump(mode="json")


# ---------------------------------------------------------------------------
# MCP Resources (5 resources, dynamically filtered by API Key scopes)
# ---------------------------------------------------------------------------


@mcp_server.resource("meow://notes/tree")
async def resource_notes_tree() -> str:
    """当前账户的完整轻量笔记目录树（分组树与全部笔记的 id / group_id / title）。"""
    actor = _require_actor("notes:read")
    async with _mcp_session() as db:
        tree = await notes_service.get_note_tree(db, actor.tenant_id)
        return json.dumps(tree.model_dump(mode="json"), ensure_ascii=False, indent=2)


@mcp_server.resource("meow://todos/today")
async def resource_today_todos() -> str:
    """当前账户今日到期与逾期未完成待办概览。"""
    actor = _require_actor("todos:read")
    async with _mcp_session() as db:
        page = await todos_service.list_todos_page(
            db, actor.tenant_id, view="today", limit=100, offset=0
        )
        return json.dumps(page.model_dump(mode="json"), ensure_ascii=False, indent=2)


@mcp_server.resource("meow://tasks/board")
async def resource_tasks_board() -> str:
    """当前账户全部任务项目及首个活跃项目的完整看板泳道概览。"""
    actor = _require_actor("tasks:read")
    async with _mcp_session() as db:
        projects = await tasks_service.list_projects(db, actor.tenant_id)
        active_board = (
            await tasks_service.get_project_board(db, actor.tenant_id, projects[0].id)
            if projects
            else None
        )
        return json.dumps(
            {
                "projects": [p.model_dump(mode="json") for p in projects],
                "active_board": active_board.model_dump(mode="json") if active_board else None,
            },
            ensure_ascii=False,
            indent=2,
        )


@mcp_server.resource("meow://memories/long")
async def resource_long_memories() -> str:
    """当前账户所有活跃的长期记忆列表。"""
    actor = _require_actor("memories:read")
    async with _mcp_session() as db:
        items = await memories_service.list_memories(
            db, actor.tenant_id, tier="long", status_filter="active", limit=200
        )
        return json.dumps([m.model_dump(mode="json") for m in items], ensure_ascii=False, indent=2)


@mcp_server.resource("meow://memories/active")
async def resource_active_memories() -> str:
    """当前账户所有活跃记忆概览（长期 + 中期 + 未过期短期）。"""
    actor = _require_actor("memories:read")
    async with _mcp_session() as db:
        items = await memories_service.list_memories(
            db, actor.tenant_id, status_filter="active", include_expired=False, limit=200
        )
        return json.dumps([m.model_dump(mode="json") for m in items], ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# ASGI Streamable HTTP App + Bearer API Key Middleware
# ---------------------------------------------------------------------------


class McpBearerAuthASGI:
    """Authenticates Authorization: Bearer mm_live_... per request and sets ActorContext."""

    def __init__(self, inner_app: ASGIApp) -> None:
        self.inner_app = inner_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.inner_app(scope, receive, send)
            return

        if scope.get("method") == "OPTIONS":
            await self.inner_app(scope, receive, send)
            return

        auth_header = ""
        for key, value in scope.get("headers", []):
            if key.lower() == b"authorization":
                auth_header = value.decode("latin1")
                break

        raw_key = ""
        if auth_header.lower().startswith("bearer "):
            raw_key = auth_header[7:].strip()

        if not raw_key:
            response = JSONResponse(
                {"detail": "Missing Authorization: Bearer <MCP_API_KEY>"},
                status_code=401,
            )
            await response(scope, receive, send)
            return

        async with database.AsyncSessionLocal() as db:
            actor = await mcp_keys_service.authenticate_mcp_key(db, raw_key)

        if actor is None:
            response = JSONResponse(
                {"detail": "Invalid, expired, or deleted MCP API key"},
                status_code=401,
            )
            await response(scope, receive, send)
            return

        token = current_mcp_actor.set(actor)
        try:
            await self.inner_app(scope, receive, send)
        finally:
            current_mcp_actor.reset(token)


def build_mcp_asgi_app() -> ASGIApp:
    starlette_mcp = mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return McpBearerAuthASGI(starlette_mcp)
