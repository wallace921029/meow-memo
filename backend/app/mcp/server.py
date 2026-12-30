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
from mcp.types import ToolAnnotations
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core import database
from app.schemas.memories import MemoryCreate, MemoryPromoteRequest, MemoryUpdate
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
UPDATE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
DELETE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=True,
    open_world_hint=False,
)
SUBTASK_MANAGE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=False,
)


def _require_actor(*required_scopes: str) -> ActorContext:
    actor = current_mcp_actor.get()
    if actor is None:
        raise ToolError("未认证的 MCP 请求，请在 Authorization Header 提供有效的 Bearer API Key")
    for scope in required_scopes:
        if not actor.has_scope(scope):
            raise ToolError(f"当前 API Key 缺少所需权限 Scope: {scope}")
    return actor


@asynccontextmanager
async def _mcp_session() -> AsyncIterator[AsyncSession]:
    async with database.AsyncSessionLocal() as db:
        try:
            yield db
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, str) else json.dumps(exc.detail, ensure_ascii=False)
            raise ToolError(detail) from exc
        except ValidationError as exc:
            messages = [
                str(err.get("msg", "")).removeprefix("Value error, ")
                for err in exc.errors()
            ]
            raise ToolError("; ".join(m for m in messages if m) or str(exc)) from exc


mcp_server = MCPServer(
    name="Meow Memo",
    instructions=(
        "Meow Memo 是一个多租户 Markdown 笔记、待办清单（TODO）、类 Jira 看板项目管理（任务/泳道/子任务）与分层记忆（短期/中期/长期）系统。"
        "对话开始时可优先调用 get_memory_context 获取用户的长期偏好与近期记忆，调用 list_todos(view='today', today='YYYY-MM-DD') 查看今日待办，或调用 list_task_projects / get_task_board 查看项目看板泳道；"
        "需要按 ID 查看完整详情时调用 get_note / get_todo / get_task / get_memory；列表工具（list_notes / list_todos / list_tasks / list_memories）均返回含 total 与 has_more 的分页结构并支持 limit/offset 翻页；"
        "轻量个人日程使用待办工具（create_todo / update_todo / manage_todo_subtask），需要项目泳道流转与状态跟踪的研发/项目工作使用任务看板工具（create_task_project / get_task_board / create_task / move_task / manage_task_subtask，均兼容 UUID 及项目 Key 如 MEOW、任务编号如 MEOW-3、泳道名称如 评审中），重要结论使用记忆工具（add_memory / promote_memory），长文档使用笔记工具（create_note / update_note）；"
        "在 update_note / update_note_group / update_todo / update_task / update_memory 中传入空字符串 \"\" 可清空分组、清单、截止日期或解除关联笔记。"
    ),
)


# ---------------------------------------------------------------------------
# Notes & Groups Tools
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_note_groups() -> dict[str, Any]:
    """获取当前账户的多级笔记分组树结构。"""
    actor = _require_actor("notes:read")
    async with _mcp_session() as db:
        groups = await notes_service.list_group_tree(db, actor.tenant_id)
        return {"groups": [g.model_dump(mode="json") for g in groups]}


@mcp_server.tool(annotations=CREATE_ANNOTATIONS)
async def create_note_group(
    name: str,
    parent_id: str | None = None,
    sort_order: int = 0,
) -> dict[str, Any]:
    """创建笔记分组（支持通过 parent_id 创建子分组）。"""
    actor = _require_actor("notes:write")
    async with _mcp_session() as db:
        group = await notes_service.create_group(
            db,
            actor,
            NoteGroupCreate(
                name=name,
                parent_id=parent_id or None,
                sort_order=sort_order,
            ),
        )
        return group.model_dump(mode="json")


@mcp_server.tool(annotations=UPDATE_ANNOTATIONS)
async def update_note_group(
    group_id: str,
    name: str | None = None,
    parent_id: str | None = None,
    sort_order: int | None = None,
) -> dict[str, Any]:
    """更新笔记分组的名称、父分组或排序；传入 parent_id=\"\" 可将分组移回根目录。"""
    actor = _require_actor("notes:write")
    fields: dict[str, Any] = {}
    if name is not None:
        fields["name"] = name
    if parent_id is not None:
        fields["parent_id"] = parent_id.strip() or None
    if sort_order is not None:
        fields["sort_order"] = sort_order

    async with _mcp_session() as db:
        group = await notes_service.update_group(db, actor, group_id, NoteGroupUpdate(**fields))
        return group.model_dump(mode="json")


@mcp_server.tool(annotations=DELETE_ANNOTATIONS)
async def delete_note_group(
    group_id: str,
    delete_notes: bool = False,
) -> dict[str, Any]:
    """软删除指定笔记分组及其子分组（移入回收站）；delete_notes=False 时组内笔记会安全移回根目录。"""
    actor = _require_actor("notes:write")
    async with _mcp_session() as db:
        await notes_service.delete_group(db, actor, group_id, delete_notes=delete_notes)
        return {
            "status": "soft_deleted",
            "group_id": group_id,
            "delete_notes": delete_notes,
        }


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_notes(
    group_id: str | None = None,
    ungrouped_only: bool = False,
    tag: str | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """分页列出 Markdown 笔记摘要（不含完整正文以节省上下文 Token），返回 items / total / limit / offset / has_more。"""
    actor = _require_actor("notes:read")
    async with _mcp_session() as db:
        page = await notes_service.list_notes_page(
            db,
            tenant_id=actor.tenant_id,
            group_id=group_id,
            ungrouped_only=ungrouped_only,
            tag=tag,
            q=q,
            limit=max(1, min(limit, 200)),
            offset=max(0, offset),
        )
        return page.model_dump(mode="json")


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def get_note(note_id: str) -> dict[str, Any]:
    """获取指定笔记的完整 Markdown 内容与元数据。"""
    actor = _require_actor("notes:read")
    async with _mcp_session() as db:
        note = await notes_service.get_note(db, actor.tenant_id, note_id)
        return note.model_dump(mode="json")


@mcp_server.tool(annotations=CREATE_ANNOTATIONS)
async def create_note(
    content: str = "",
    title: str = "",
    group_id: str | None = None,
    tags: list[str] | None = None,
    is_pinned: bool = False,
) -> dict[str, Any]:
    """创建一篇新的 Markdown 笔记（若未提供 title，自动提取 YAML frontmatter 或正文第一行作为标题）。"""
    actor = _require_actor("notes:write")
    async with _mcp_session() as db:
        note = await notes_service.create_note(
            db,
            actor,
            NoteCreate(
                title=title,
                content=content,
                note_type="md",
                group_id=group_id.strip() or None if group_id is not None else None,
                tags=tags or [],
                is_pinned=is_pinned,
            ),
        )
        return note.model_dump(mode="json")


@mcp_server.tool(annotations=UPDATE_ANNOTATIONS)
async def update_note(
    note_id: str,
    title: str | None = None,
    content: str | None = None,
    append_content: str | None = None,
    group_id: str | None = None,
    tags: list[str] | None = None,
    is_pinned: bool | None = None,
) -> dict[str, Any]:
    """更新笔记标题、正文（可覆盖 content 或追加 append_content）、分组或标签；传入 group_id=\"\" 可将笔记移回根目录。"""
    actor = _require_actor("notes:write")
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

    async with _mcp_session() as db:
        note = await notes_service.update_note(
            db,
            actor,
            note_id,
            NoteUpdate(**fields),
            append_content=append_content,
        )
        return note.model_dump(mode="json")


@mcp_server.tool(annotations=DELETE_ANNOTATIONS)
async def delete_note(note_id: str) -> dict[str, str]:
    """软删除指定笔记（移入回收站，可由用户在界面恢复）。"""
    actor = _require_actor("notes:write")
    async with _mcp_session() as db:
        await notes_service.soft_delete_note(db, actor, note_id)
        return {"status": "soft_deleted", "note_id": note_id}


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def search_notes(
    query: str,
    group_id: str | None = None,
    tag: str | None = None,
    limit: int = 15,
) -> dict[str, Any]:
    """搜索笔记（若账户已配置 Embedding 模型则自动走混合语义检索，否则降级纯文本检索）。"""
    actor = _require_actor("notes:read")
    async with _mcp_session() as db:
        res = await search_service.unified_search(
            db,
            actor.tenant_id,
            SearchRequest(
                query=query,
                scope="notes",
                note_group_id=group_id,
                tag=tag,
                limit=max(1, min(limit, 50)),
            ),
        )
        return res.model_dump(mode="json")


# ---------------------------------------------------------------------------
# Todos & Lists Tools
# ---------------------------------------------------------------------------


def _parse_optional_date(raw: str | None) -> date | None:
    if raw is None or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ToolError(f"无效的日期格式「{raw}」，请使用 YYYY-MM-DD 格式") from exc


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_todo_lists() -> dict[str, Any]:
    """获取当前账户的全部自定义待办清单及其待办计数。"""
    actor = _require_actor("todos:read")
    async with _mcp_session() as db:
        lists = await todos_service.list_todo_lists(db, actor.tenant_id)
        return {"lists": [lst.model_dump(mode="json") for lst in lists]}


@mcp_server.tool(annotations=CREATE_ANNOTATIONS)
async def create_todo_list(
    name: str,
    color: str | None = None,
    sort_order: int = 0,
) -> dict[str, Any]:
    """创建一个新的自定义待办清单（color 可选 18 种预设色名如 violet/sky/emerald/amber/rose/indigo/teal 等，或任意 #RRGGBB 十六进制色值）。"""
    actor = _require_actor("todos:write")
    async with _mcp_session() as db:
        lst = await todos_service.create_todo_list(
            db, actor, TodoListCreate(name=name, color=color, sort_order=sort_order)
        )
        return lst.model_dump(mode="json")


@mcp_server.tool(annotations=UPDATE_ANNOTATIONS)
async def update_todo_list(
    list_id: str,
    name: str | None = None,
    color: str | None = None,
    sort_order: int | None = None,
) -> dict[str, Any]:
    """更新待办清单名称、颜色或排序。"""
    actor = _require_actor("todos:write")
    fields: dict[str, Any] = {}
    if name is not None:
        fields["name"] = name
    if color is not None:
        fields["color"] = color.strip() or None
    if sort_order is not None:
        fields["sort_order"] = sort_order
    async with _mcp_session() as db:
        lst = await todos_service.update_todo_list(db, actor, list_id, TodoListUpdate(**fields))
        return lst.model_dump(mode="json")


@mcp_server.tool(annotations=DELETE_ANNOTATIONS)
async def delete_todo_list(list_id: str, delete_todos: bool = False) -> dict[str, Any]:
    """软删除待办清单（移入回收站）；delete_todos=False 时清单内待办会保留并移回「未归类」。"""
    actor = _require_actor("todos:write")
    async with _mcp_session() as db:
        await todos_service.delete_todo_list(db, actor, list_id, delete_todos=delete_todos)
        return {"status": "soft_deleted", "list_id": list_id, "delete_todos": delete_todos}


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_todos(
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
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """分页列出待办事项（含 list_name、子任务与各智能视图计数 counts）。view='inbox' 对应界面「未归类」；list_id 可与 view / overdue_only / due_from / due_to 组合过滤；q 同时检索标题、备注、标签和子任务（默认仅含未完成，除非传 include_completed=True 或 view='completed'）；建议传入用户本地日期 today（YYYY-MM-DD）以准确判断今日与逾期。"""
    actor = _require_actor("todos:read")
    parsed_today = _parse_optional_date(today)
    parsed_due_from = _parse_optional_date(due_from)
    parsed_due_to = _parse_optional_date(due_to)
    async with _mcp_session() as db:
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
            due_from=parsed_due_from,
            due_to=parsed_due_to,
            today=parsed_today,
            limit=max(1, min(limit, 200)),
            offset=max(0, offset),
        )
        return page.model_dump(mode="json")


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def get_todo(todo_id: str, today: str | None = None) -> dict[str, Any]:
    """按 ID 获取单条待办的完整详情（含 list_name 与全部子任务）；可传 today（YYYY-MM-DD）按用户本地日期计算 is_overdue。"""
    actor = _require_actor("todos:read")
    parsed_today = _parse_optional_date(today)
    async with _mcp_session() as db:
        item = await todos_service.get_todo(db, actor.tenant_id, todo_id, today=parsed_today)
        return item.model_dump(mode="json")


@mcp_server.tool(annotations=CREATE_ANNOTATIONS)
async def create_todo(
    title: str,
    description: str = "",
    priority: Literal["low", "medium", "high"] = "medium",
    due_date: str | None = None,
    list_id: str | None = None,
    tags: list[str] | None = None,
    subtasks: list[str] | None = None,
    linked_note_id: str | None = None,
) -> dict[str, Any]:
    """创建一条新的待办事项（due_date 格式 YYYY-MM-DD，可一次传入 subtasks 列表与 linked_note_id）。"""
    actor = _require_actor("todos:write")
    parsed_due = _parse_optional_date(due_date)
    async with _mcp_session() as db:
        item = await todos_service.create_todo(
            db,
            actor,
            TodoCreate(
                title=title,
                description=description,
                priority=priority,
                due_date=parsed_due,
                list_id=list_id.strip() or None if list_id is not None else None,
                tags=tags or [],
                subtasks=subtasks or [],
                linked_note_id=linked_note_id.strip() or None if linked_note_id is not None else None,
            ),
        )
        return item.model_dump(mode="json")


@mcp_server.tool(annotations=UPDATE_ANNOTATIONS)
async def update_todo(
    todo_id: str,
    title: str | None = None,
    description: str | None = None,
    is_completed: bool | None = None,
    priority: Literal["low", "medium", "high"] | None = None,
    due_date: str | None = None,
    list_id: str | None = None,
    tags: list[str] | None = None,
    linked_note_id: str | None = None,
) -> dict[str, Any]:
    """更新待办标题、备注、完成状态、优先级、截止日期（YYYY-MM-DD）、清单、标签或关联笔记；传入 \"\" 可清空 due_date / list_id / linked_note_id。"""
    actor = _require_actor("todos:write")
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

    async with _mcp_session() as db:
        item = await todos_service.update_todo(db, actor, todo_id, TodoUpdate(**fields))
        return item.model_dump(mode="json")


@mcp_server.tool(annotations=DELETE_ANNOTATIONS)
async def delete_todo(todo_id: str) -> dict[str, str]:
    """软删除指定待办（移入回收站，可由用户恢复）。"""
    actor = _require_actor("todos:write")
    async with _mcp_session() as db:
        await todos_service.soft_delete_todo(db, actor, todo_id)
        return {"status": "soft_deleted", "todo_id": todo_id}


@mcp_server.tool(annotations=SUBTASK_MANAGE_ANNOTATIONS)
async def manage_todo_subtask(
    todo_id: str,
    action: Literal["add", "update", "delete"],
    subtask_id: str | None = None,
    title: str | None = None,
    titles: list[str] | None = None,
    is_completed: bool | None = None,
) -> dict[str, Any]:
    """管理指定待办的子任务：action='add' 支持单条新增（传 title）或批量新增（传 titles 列表）；'update' 更新名称或勾选状态（需 subtask_id）；'delete' 永久删除子任务（需 subtask_id，不可恢复）。"""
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
# Jira-Style Task Projects, Swimlanes, Tasks & Subtasks Tools
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_task_projects() -> dict[str, Any]:
    """获取当前账户的全部任务项目（含每个项目的状态泳道列表 columns 及未完成/总任务数）。"""
    actor = _require_actor("tasks:read")
    async with _mcp_session() as db:
        projects = await tasks_service.list_projects(db, actor.tenant_id)
        return {"projects": [p.model_dump(mode="json") for p in projects]}


@mcp_server.tool(annotations=CREATE_ANNOTATIONS)
async def create_task_project(
    name: str,
    key: str | None = None,
    description: str = "",
    color: str | None = "violet",
    columns: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """创建一个新的任务看板项目（不传 columns 时自动创建默认 4 条状态泳道：待规划/进行中/评审中/已完成；也可传自定义 columns 列表，每项含 name 及可选 category/color/wip_limit；key 可选 2~10 位大写字母数字如 MEOW）。"""
    actor = _require_actor("tasks:write")
    async with _mcp_session() as db:
        parsed_cols = [TaskColumnInput(**c) for c in columns] if columns is not None else None
        proj = await tasks_service.create_project(
            db,
            actor,
            TaskProjectCreate(
                name=name,
                key=key,
                description=description,
                color=color,
                columns=parsed_cols,
            ),
        )
        return proj.model_dump(mode="json")


@mcp_server.tool(annotations=UPDATE_ANNOTATIONS)
async def update_task_project(
    project_id: str,
    name: str | None = None,
    key: str | None = None,
    description: str | None = None,
    color: str | None = None,
) -> dict[str, Any]:
    """更新任务项目名称、Key、简介或标识色（project_id 支持 UUID 或项目 Key 如 MEOW）。"""
    actor = _require_actor("tasks:write")
    fields: dict[str, Any] = {}
    if name is not None:
        fields["name"] = name
    if key is not None:
        fields["key"] = key
    if description is not None:
        fields["description"] = description
    if color is not None:
        fields["color"] = color.strip() or None
    async with _mcp_session() as db:
        proj = await tasks_service.update_project(db, actor, project_id, TaskProjectUpdate(**fields))
        return proj.model_dump(mode="json")


@mcp_server.tool(annotations=DELETE_ANNOTATIONS)
async def delete_task_project(project_id: str) -> dict[str, str]:
    """软删除任务项目及其下任务（移入回收站，可恢复；project_id 支持 UUID 或项目 Key）。"""
    actor = _require_actor("tasks:write")
    async with _mcp_session() as db:
        await tasks_service.delete_project(db, actor, project_id)
        return {"status": "soft_deleted", "project_id": project_id}


@mcp_server.tool(annotations=SUBTASK_MANAGE_ANNOTATIONS)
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
    """管理项目状态泳道（project_id 支持 UUID 或项目 Key；column_id / target_column_id 支持 UUID 或泳道名称）：action='add' 新增泳道；'update' 更新名称/分类/颜色/WIP上限（传 wip_limit=0 可清除 WIP 上限）；'reorder' 按 column_ids 重排泳道；'delete' 删除泳道并将其中任务迁移到 target_column_id。"""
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


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def get_task_board(
    project_id: str,
    issue_type: Literal["task", "story", "bug", "epic"] | None = None,
    priority: Literal["low", "medium", "high", "urgent"] | None = None,
    tag: str | None = None,
    q: str | None = None,
    today: str | None = None,
) -> dict[str, Any]:
    """获取指定项目的完整看板视图（按状态泳道 lanes 分组返回任务及子任务；project_id 支持 UUID 或项目 Key 如 MEOW）。"""
    actor = _require_actor("tasks:read")
    parsed_today = _parse_optional_date(today)
    async with _mcp_session() as db:
        board = await tasks_service.get_project_board(
            db,
            tenant_id=actor.tenant_id,
            project_id=project_id,
            issue_type=issue_type,
            priority=priority,
            tag=tag,
            q=q,
            today=parsed_today,
        )
        return board.model_dump(mode="json")


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_tasks(
    project_id: str | None = None,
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
    """分页跨项目或按项目/泳道/状态分类/类型/优先级/日期范围列出任务（含 issue_key、project_name、column_name 与子任务）。"""
    actor = _require_actor("tasks:read")
    async with _mcp_session() as db:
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
            today=_parse_optional_date(today),
            limit=max(1, min(limit, 200)),
            offset=max(0, offset),
        )
        return page.model_dump(mode="json")


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def get_task(task_id: str, today: str | None = None) -> dict[str, Any]:
    """按 ID 或任务编号（如 MEOW-3）获取单条任务的完整详情（含 issue_key、所属项目/泳道及全部子任务）；可传 today（YYYY-MM-DD）按本地日期计算 is_overdue。"""
    actor = _require_actor("tasks:read")
    async with _mcp_session() as db:
        item = await tasks_service.get_task(
            db, actor.tenant_id, task_id, today=_parse_optional_date(today)
        )
        return item.model_dump(mode="json")


@mcp_server.tool(annotations=CREATE_ANNOTATIONS)
async def create_task(
    project_id: str,
    title: str,
    column_id: str | None = None,
    issue_type: Literal["task", "story", "bug", "epic"] = "task",
    description: str = "",
    priority: Literal["low", "medium", "high", "urgent"] = "medium",
    due_date: str | None = None,
    tags: list[str] | None = None,
    subtasks: list[str] | None = None,
    linked_note_id: str | None = None,
) -> dict[str, Any]:
    """在指定项目创建一条任务卡片（project_id 支持 UUID 或项目 Key 如 MEOW；column_id 支持 UUID 或泳道名如 进行中，不传默认放入第一条泳道；支持一次传入 subtasks 列表与 linked_note_id）。"""
    actor = _require_actor("tasks:write")
    parsed_due = _parse_optional_date(due_date)
    async with _mcp_session() as db:
        item = await tasks_service.create_task(
            db,
            actor,
            TaskCreate(
                project_id=project_id,
                column_id=column_id.strip() or None if column_id is not None else None,
                issue_type=issue_type,
                title=title,
                description=description,
                priority=priority,
                due_date=parsed_due,
                tags=tags or [],
                subtasks=subtasks or [],
                linked_note_id=linked_note_id.strip() or None if linked_note_id is not None else None,
            ),
        )
        return item.model_dump(mode="json")


@mcp_server.tool(annotations=UPDATE_ANNOTATIONS)
async def update_task(
    task_id: str,
    column_id: str | None = None,
    issue_type: Literal["task", "story", "bug", "epic"] | None = None,
    title: str | None = None,
    description: str | None = None,
    priority: Literal["low", "medium", "high", "urgent"] | None = None,
    due_date: str | None = None,
    tags: list[str] | None = None,
    linked_note_id: str | None = None,
) -> dict[str, Any]:
    """更新任务标题、描述、类型、状态泳道、优先级、截止日期（YYYY-MM-DD）、标签或关联笔记（task_id 支持 UUID 或编号如 MEOW-3；column_id 支持 UUID 或泳道名；传入 \"\" 可清空 due_date / linked_note_id）。"""
    actor = _require_actor("tasks:write")
    fields: dict[str, Any] = {}
    if column_id is not None and column_id.strip():
        fields["column_id"] = column_id.strip()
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

    async with _mcp_session() as db:
        item = await tasks_service.update_task(db, actor, task_id, TaskUpdate(**fields))
        return item.model_dump(mode="json")


@mcp_server.tool(annotations=UPDATE_ANNOTATIONS)
async def move_task(
    task_id: str,
    target_column_id: str,
    target_index: int | None = None,
) -> dict[str, Any]:
    """将任务卡片拖拽/移动到目标状态泳道并可选指定排序位置（task_id 支持 UUID 或编号如 MEOW-3；target_column_id 支持 UUID 或泳道名如 评审中/已完成；移入 done 分类泳道自动标记完成时间）。"""
    actor = _require_actor("tasks:write")
    async with _mcp_session() as db:
        item = await tasks_service.move_task(
            db,
            actor,
            task_id,
            TaskMoveRequest(target_column_id=target_column_id, target_index=target_index),
        )
        return item.model_dump(mode="json")


@mcp_server.tool(annotations=DELETE_ANNOTATIONS)
async def delete_task(task_id: str) -> dict[str, str]:
    """软删除指定任务（移入回收站，可由用户恢复；task_id 支持 UUID 或编号如 MEOW-3）。"""
    actor = _require_actor("tasks:write")
    async with _mcp_session() as db:
        await tasks_service.soft_delete_task(db, actor, task_id)
        return {"status": "soft_deleted", "task_id": task_id}


@mcp_server.tool(annotations=SUBTASK_MANAGE_ANNOTATIONS)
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
    """管理指定任务的子任务（task_id 支持 UUID 或编号如 MEOW-3）：action='add' 支持单条（title）或批量（titles）新增；'update' 更新名称、状态（todo/in_progress/done）或优先级（需 subtask_id）；'delete' 永久删除子任务（需 subtask_id）。"""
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
# Memories Tools
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_memories(
    tier: Literal["short", "mid", "long"] | None = None,
    status: Literal["active", "promoted", "archived"] = "active",
    tag: str | None = None,
    q: str | None = None,
    include_expired: bool = False,
    expired_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """分页列出记忆条目（支持层级、状态、标签与关键词过滤），返回 items / total / limit / offset / has_more。"""
    actor = _require_actor("memories:read")
    async with _mcp_session() as db:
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


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def get_memory(memory_id: str) -> dict[str, Any]:
    """按 ID 获取单条记忆的完整内容、层级、过期时间、关联笔记与提炼溯源信息。"""
    actor = _require_actor("memories:read")
    async with _mcp_session() as db:
        mem = await memories_service.get_memory(db, actor.tenant_id, memory_id)
        return mem.model_dump(mode="json")


@mcp_server.tool(annotations=CREATE_ANNOTATIONS)
async def add_memory(
    content: str,
    tier: Literal["short", "mid", "long"] = "short",
    summary: str | None = None,
    importance: int = 3,
    tags: list[str] | None = None,
    ttl_days: int | None = None,
    linked_note_id: str | None = None,
) -> dict[str, Any]:
    """写入一条新的原子化记忆（short 默认 7 天过期，mid 默认不过期，long 永不过期）。"""
    actor = _require_actor("memories:write")
    async with _mcp_session() as db:
        mem = await memories_service.create_memory(
            db,
            actor,
            MemoryCreate(
                tier=tier,
                summary=summary,
                content=content,
                importance=max(1, min(importance, 5)),
                tags=tags or [],
                ttl_days=ttl_days,
                linked_note_id=linked_note_id.strip() or None if linked_note_id is not None else None,
            ),
        )
        return mem.model_dump(mode="json")


@mcp_server.tool(annotations=UPDATE_ANNOTATIONS)
async def update_memory(
    memory_id: str,
    content: str | None = None,
    summary: str | None = None,
    tier: Literal["short", "mid", "long"] | None = None,
    importance: int | None = None,
    tags: list[str] | None = None,
    status: Literal["active", "promoted", "archived"] | None = None,
    ttl_days: int | None = None,
    linked_note_id: str | None = None,
) -> dict[str, Any]:
    """更新一条记忆的正文、摘要、层级、重要度、标签、状态、过期天数或关联笔记；传入 linked_note_id=\"\" 可解除关联。"""
    actor = _require_actor("memories:write")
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

    async with _mcp_session() as db:
        mem = await memories_service.update_memory(db, actor, memory_id, MemoryUpdate(**fields))
        return mem.model_dump(mode="json")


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


@mcp_server.tool(annotations=DELETE_ANNOTATIONS)
async def delete_memory(memory_id: str) -> dict[str, str]:
    """软删除指定记忆（移入回收站，可由用户恢复）。"""
    actor = _require_actor("memories:write")
    async with _mcp_session() as db:
        await memories_service.soft_delete_memory(db, actor, memory_id)
        return {"status": "soft_deleted", "memory_id": memory_id}


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def search_memories(
    query: str,
    tier: Literal["short", "mid", "long"] | None = None,
    tag: str | None = None,
    limit: int = 15,
) -> dict[str, Any]:
    """检索相关记忆（自动走混合语义或纯文本检索，并记录命中次数）。"""
    actor = _require_actor("memories:read")
    async with _mcp_session() as db:
        res = await search_service.unified_search(
            db,
            actor.tenant_id,
            SearchRequest(
                query=query,
                scope="memories",
                memory_tier=tier,
                tag=tag,
                limit=max(1, min(limit, 50)),
            ),
        )
        hit_ids = [h.id for h in res.hits if h.resource_type == "memory"]
        if hit_ids:
            await memories_service.bump_memory_access(db, actor.tenant_id, hit_ids)
        return res.model_dump(mode="json")


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def get_memory_context(
    query: str | None = None,
    limit_long: int = 15,
    limit_mid: int = 10,
    limit_short: int = 10,
) -> dict[str, Any]:
    """AI Agent 对话开场专用：一次性拉取长期核心记忆、活跃中期记忆、近期短期记忆及去重后的 query 相关召回。"""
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
async def unified_search(
    query: str,
    scope: Literal["all", "notes", "todos", "tasks", "memories"] = "all",
    tag: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """跨笔记、待办、任务与记忆统一搜索（根据租户配置自动启用混合语义检索或降级关键词检索）。"""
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
            SearchRequest(query=query, scope=scope, tag=tag, limit=max(1, min(limit, 50))),
            allowed_scopes=allowed_scopes,
        )
        return res.model_dump(mode="json")


# ---------------------------------------------------------------------------
# MCP Resources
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
