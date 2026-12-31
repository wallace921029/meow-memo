from __future__ import annotations

import json
from base64 import b64decode
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import date, timedelta
from io import BytesIO
from typing import Annotated, Any, Literal, get_args

from fastapi import HTTPException, UploadFile
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import Resource as MCPResource
from mcp.types import Tool as MCPTool
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core import database
from app.core.security import VALID_MCP_SCOPES, create_upload_ticket
from app.models.models import FileAsset, Note, User
from app.schemas.auth import AdminUserLevelUpdate, PasswordChangeRequest, ProfileUpdateRequest
from app.schemas.files import FileAssetOut, FileCategory, FileResourceType
from app.schemas.friends import (
    CollaboratorRole,
    FriendRemarkUpdate,
    FriendRequestCreate,
    ShareableResourceType,
)
from app.schemas.invite_codes import (
    InviteCodesCreate,
    InviteCodesDelete,
    InviteCodeStatus,
    InviteCodeUpdate,
    RegistrationSettings,
)
from app.schemas.knowledge import (
    KnowledgeBaseCreate,
    KnowledgeBaseUpdate,
    KnowledgeDocumentOut,
    KnowledgeDocumentUpdate,
    KnowledgeTextCreate,
    KnowledgeUrlCreate,
)
from app.schemas.memories import MemoryCreate, MemoryOut, MemoryPromoteRequest, MemoryUpdate
from app.schemas.note_shares import NoteShareUpdate
from app.schemas.notes import NoteCreate, NoteGroupCreate, NoteGroupUpdate, NoteOut, NoteUpdate
from app.schemas.search import SearchRequest
from app.schemas.settings import (
    EmbeddingModelIn,
    EmbeddingModelTest,
    EmbeddingRemoteModelsRequest,
    EmbeddingProvider,
    McpApiKeyCreate,
    McpScope,
    WebSearchIn,
    WebSearchProvider,
)
from app.schemas.tasks import (
    PlanLocale,
    PlanTemplate,
    plan_templates,
    TaskColumnInput,
    TaskColumnUpdate,
    TaskCreate,
    TaskMoveRequest,
    TaskProjectCreate,
    TaskProjectUpdate,
    TaskSubtaskUpdate,
    TaskUpdate,
)
from app.schemas.todos import (
    TodoCreate,
    TodoListCreate,
    TodoListUpdate,
    TodoSubtaskUpdate,
    TodoUpdate,
)
from app.schemas.trash import TrashItemOut, TrashResourceType
from app.schemas.wiki import (
    LlmModelIn,
    LlmModelTest,
    LlmProvider,
    LlmRemoteModelsRequest,
    NoteLinksOut,
    NotePatchRequest,
    WikiConfigUpdate,
    WikiEntryCreate,
    WikiLintRequest,
)
from app.services import account as account_service
from app.services import admin as admin_service
from app.services import audit as audit_service
from app.services import embedding as embedding_service
from app.services import files as files_service
from app.services import friends as friends_service
from app.services import invite_codes as invite_codes_service
from app.services import knowledge as knowledge_service
from app.services import llm as llm_service
from app.services import mcp_keys as mcp_keys_service
from app.services import memories as memories_service
from app.services import note_ranges
from app.services import note_shares as note_shares_service
from app.services import notes as notes_service
from app.services import search as search_service
from app.services import tasks as tasks_service
from app.services import todos as todos_service
from app.services import trash as trash_service
from app.services import web_search as web_search_service
from app.services import wiki_engine as wiki_engine_service
from app.services import wiki_links as wiki_links_service
from app.services import wiki_topics as wiki_topics_service
from app.services.audit import ActorContext

current_mcp_actor: ContextVar[ActorContext | None] = ContextVar("current_mcp_actor", default=None)
# Public origin of the current request, so file links handed to agents are absolute.
current_mcp_origin: ContextVar[str] = ContextVar("current_mcp_origin", default="")

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
WRITE_MUTATION_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=False,
)

# Scope requirements used to dynamically filter tools/list and resources/list per API Key.
# A tuple means "any of these scopes": the tool itself then checks the scope of the module it touches.
# Entries of the Wiki are notes with scopes of their own, see `note_ranges`.
NOTE_READ_SCOPES = ("notes:read", "wiki:read")
NOTE_WRITE_SCOPES = ("notes:write", "wiki:write")
CONTENT_READ_SCOPES = (*NOTE_READ_SCOPES, "todos:read", "tasks:read", "knowledge:read")
TOOL_REQUIRED_SCOPES: dict[str, str | tuple[str, ...]] = {
    "unified_search": (*CONTENT_READ_SCOPES, "memories:read"),
    "list_notes": NOTE_READ_SCOPES,
    "get_note": NOTE_READ_SCOPES,
    "manage_note": NOTE_WRITE_SCOPES,
    "manage_note_group": NOTE_WRITE_SCOPES,
    "list_todos": "todos:read",
    "manage_todo": "todos:write",
    "manage_todo_list": "todos:write",
    "query_tasks": "tasks:read",
    "manage_task": "tasks:write",
    "manage_task_project": "tasks:write",
    "manage_subtask": ("todos:write", "tasks:write"),
    "query_knowledge": "knowledge:read",
    "manage_knowledge": "knowledge:write",
    "query_wiki": "wiki:read",
    "manage_wiki": "wiki:write",
    "get_memory_context": "memories:read",
    "list_memories": "memories:read",
    "manage_memory": "memories:write",
    "list_files": CONTENT_READ_SCOPES,
    "manage_file": (*NOTE_WRITE_SCOPES, "todos:write", "tasks:write", "knowledge:write"),
    "list_trash": (*CONTENT_READ_SCOPES, "memories:read", "account:read"),
    "list_people": (*NOTE_READ_SCOPES, "todos:read", "tasks:read", "friends:read"),
    "manage_friend": "friends:write",
    "manage_collaborator": "friends:write",
    "query_account": "account:read",
    "manage_account": "account:write",
}

RESOURCE_REQUIRED_SCOPES: dict[str, str | tuple[str, ...]] = {
    "meow://notes/tree": NOTE_READ_SCOPES,
    "meow://wiki/schema": "wiki:read",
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


def _compact_schema(node: Any) -> Any:
    """Turn `anyOf: [X, null], default: null` into plain X; optional already means "may be omitted"."""
    if isinstance(node, list):
        return [_compact_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    result = {key: _compact_schema(value) for key, value in node.items()}
    options = result.get("anyOf")
    if isinstance(options, list) and len(options) == 2 and {"type": "null"} in options:
        inner = next(option for option in options if option != {"type": "null"})
        del result["anyOf"]
        if result.get("default", ...) is None:
            del result["default"]
        result = {**inner, **result}
    return result


def _compact_tool(tool: MCPTool) -> MCPTool:
    # Every tool returns a free-form object, so its output schema says nothing useful to an agent.
    return tool.model_copy(
        update={"input_schema": _compact_schema(tool.input_schema), "output_schema": None}
    )


class ScopedMCPServer(MCPServer):
    """MCPServer that filters tools and resources by API Key scopes and keeps tools/list small."""

    async def list_tools(self) -> list[MCPTool]:
        actor = current_mcp_actor.get()
        all_tools = await super().list_tools()
        return [
            _compact_tool(tool)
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


def _can(actor: ActorContext, family: str, access: note_ranges.Access) -> bool:
    """For notes, either of the scopes will do: `note_ranges` then tells which notes it covers."""
    families = ("notes", "wiki") if family == "notes" else (family,)
    return any(actor.has_scope(f"{name}:{access}") for name in families)


def _require_family(family: str, access: note_ranges.Access) -> ActorContext:
    actor = _require_actor()
    if not _can(actor, family, access):
        scopes = f"{family}:{access}" + (f" 或 wiki:{access}" if family == "notes" else "")
        raise ToolError(f"当前 API Key 缺少所需权限 Scope: {scopes}")
    return actor


def _parse_optional_date(raw: str | None) -> date | None:
    if raw is None or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ToolError(f"无效的日期格式「{raw}」，请使用 YYYY-MM-DD 格式") from exc


@asynccontextmanager
async def _mcp_session(*, all_notes: bool = False) -> AsyncIterator[AsyncSession]:
    """Finds no notes but those that the key may read. With `all_notes` it does, and the tool has
    to check the notes and folders it works on by itself."""
    async with database.AsyncSessionLocal() as db:
        try:
            if not all_notes:
                await note_ranges.limit_reads(db, _require_actor())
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
        "Meow Memo 是个人知识与效率工作台：笔记 notes、Wiki 词条 wiki、待办 todos、计划看板 tasks、知识库 knowledge、分层记忆 memories，外加附件、回收站与好友协作。"
        "工具列表按当前 API Key 的 Scope 过滤，某项能力没有对应工具即表示该 Key 未获授权。\n"
        "按意图选工具：\n"
        "- 对话开场 → get_memory_context；今日安排 → 按已有权限合并 list_todos(view='today') 和 query_tasks(mode='today')，均传 today=用户本地日期\n"
        "- 只知道关键词、不确定在哪个模块 → unified_search，再用对应读取工具按 id 取全文\n"
        "- 独立事项、提醒 → 待办 todo；旅行、搬家、学习等多阶段目标 → 计划 tasks。先查 query_tasks(mode='projects') 避免重复。\n"
        "- 从笔记规划 → get_note 读原文，manage_task_project 创建计划，再用 manage_task 逐项设置 linked_note_id、步骤 subtasks 和日期。回顾用 query_tasks(mode='board') 核对进度与下一步\n"
        "- 子任务（检查项）→ manage_subtask，待办和任务通用\n"
        "- 回答需要依据用户收集的资料、手册、论文 → query_knowledge(view='search')，并注明文档名与页码；用户给的资料要存档 → manage_knowledge\n"
        "- 用户希望以后记住的偏好、事实 → manage_memory；用户自己成篇的内容 → manage_note\n"
        "- 整理 Wiki 词条 → 先 query_wiki(view='config') 读编纂规范，再用 manage_wiki / manage_note\n"
        "- 误删恢复 → list_trash 取 id，再用对应 manage_* 的 action='restore'\n"
        "- 好友、协作成员、可指派的负责人 → list_people\n"
        "- 用户信息、存储用量、操作日志、语义检索配置、API Key、平台管理 → query_account / manage_account\n"
        "通用约定：\n"
        "- manage_* 用 action 选择操作；update 只改传入的字段，可清空的字段传空字符串 \"\"。\n"
        "- 所有内容的删除（含附件、子任务、阶段）都先进回收站，可用 restore 恢复。彻底删除与清空回收站只能由用户在网页端操作。\n"
        "- 结果含好友共享内容（is_shared_with_me / my_role / owner）：viewer 只读，editor 可改内容，owner 才能管理成员和删除容器。记忆始终私密。\n"
        "- Wiki 词条就是 Wiki 目录中的笔记，用同一组笔记工具读写，但权限分开：wiki:* 只管 Wiki 目录之内，notes:* 只管之外，跨界移动两者都需要。\n"
        "- 任务相关的 id 参数也接受可读标识：计划 Key（MEOW）、任务编号（MEOW-3）、阶段名（进行中）。"
    ),
)


# ---------------------------------------------------------------------------
# Shared parameter types & helpers
# ---------------------------------------------------------------------------

# Which scope family guards each resource type (used by files, trash and collaboration tools).
# Files are absent: they follow the record they belong to, see _can_use_file.
RESOURCE_SCOPE_FAMILY: dict[str, str] = {
    "note": "notes",
    "note_group": "notes",
    "todo": "todos",
    "todo_list": "todos",
    "task": "tasks",
    "task_project": "tasks",
    "task_column": "tasks",
    "todo_subtask": "todos",
    "task_subtask": "tasks",
    "knowledge": "knowledge",
    "knowledge_base": "knowledge",
    "knowledge_document": "knowledge",
    "memory": "memories",
    "invite_code": "account",
    "embedding_model": "account",
}

Limit = Annotated[int, Field(description="每页条数，最大 200")]
Offset = Annotated[int, Field(description="分页偏移；has_more 为真时加上 limit 继续取")]
Tag = Annotated[str | None, Field(description="按单个标签精确过滤")]
Tags = Annotated[list[str] | None, Field(description="标签；更新时整体替换")]
Today = Annotated[
    str | None, Field(description="用户本地日期 YYYY-MM-DD，用于判定今日 / 逾期，建议总是传入")
]
DueFrom = Annotated[str | None, Field(description="截止日期下限 YYYY-MM-DD（含）")]
DueTo = Annotated[str | None, Field(description="截止日期上限 YYYY-MM-DD（含）")]
DueDate = Annotated[str | None, Field(description="截止日期 YYYY-MM-DD；\"\" 清空")]
LinkedNoteId = Annotated[str | None, Field(description="关联笔记 id，需有该笔记读权限；\"\" 解除关联")]
AssigneeFilter = Annotated[
    str | None, Field(description="按负责人过滤：用户 id，或 \"me\" 表示当前用户")
]
Assignee = Annotated[
    str | None,
    Field(description="负责人：成员用户 id（见 list_people）或 \"me\"；\"\" 取消指派"),
]
InitialSubtasks = Annotated[
    list[str] | None, Field(description="仅 create：初始子任务标题；之后用 manage_subtask")
]
Color = Annotated[
    str | None, Field(description="预设色名（如 red/amber/emerald/sky/violet/slate）或 #RRGGBB")
]
ProjectRef = Annotated[str | None, Field(description="计划 UUID 或 Key，如 MEOW")]
TaskRef = Annotated[str | None, Field(description="任务 UUID 或编号，如 MEOW-3")]


MAX_INLINE_UPLOAD_BYTES = 10 * 1024 * 1024
INLINE_UPLOAD_HINT = "小文件（≤ 10 MB）可直接传 text 或 base64；更大文件（按用户等级上限）或本地已有文件请用 create_upload_url"
UPLOAD_URL_TTL = timedelta(minutes=15)


def _upload_link(path: str) -> dict[str, Any]:
    url = f"{current_mcp_origin.get()}{path}"
    return {
        "upload_url": url,
        "curl": f"curl -F 'file=@<本地文件路径>' '{url}'",
        "expires_in_seconds": int(UPLOAD_URL_TTL.total_seconds()),
    }


def _clean(value: str | None) -> str | None:
    """Blank strings mean "clear this field" / "not provided"."""
    return (value.strip() or None) if value is not None else None


def _given(**fields: Any) -> dict[str, Any]:
    """Keep only the arguments the caller actually passed, so updates stay partial."""
    return {name: value for name, value in fields.items() if value is not None}


def _need(value: str | None, message: str) -> str:
    cleaned = _clean(value)
    if cleaned is None:
        raise ToolError(message)
    return cleaned


def _assignee(actor: ActorContext, value: str | None) -> str | None:
    cleaned = _clean(value)
    return actor.tenant_id if cleaned == "me" else cleaned


def _page_args(limit: int, offset: int) -> dict[str, int]:
    return {"limit": max(1, min(limit, 200)), "offset": max(0, offset)}


def _dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")


NOTE_CHUNK_CHARS = 20_000
MAX_NOTE_CHUNK_CHARS = 100_000


def _dump_note(note: NoteOut, start: int = 0, max_chars: int = NOTE_CHUNK_CHARS) -> dict[str, Any]:
    """A note with at most `max_chars` of its content, so a long one does not flood the context."""
    result = _dump(note)
    content = note.content or ""
    end = start + max_chars
    if start == 0 and len(content) <= end:
        return result
    result["content"] = content[start:end]
    result["content_range"] = {
        "start": start,
        "end": min(end, len(content)),
        "total_chars": len(content),
        "next_start": end if end < len(content) else None,
    }
    result["content_notice"] = (
        "content 只是正文的一段，用 get_note(start=next_start) 继续读。"
        "修改请用 manage_note 的 patch 或 append_content；用 content 更新会以这一段覆盖全文"
    )
    return result


def _reject_subtasks_on_update(subtasks: list[str] | None) -> None:
    if subtasks is not None:
        raise ToolError("subtasks 仅用于 action='create'；增改已有子任务请使用 manage_subtask")


async def _restore(
    db: AsyncSession, actor: ActorContext, resource_type: TrashResourceType, item_id: str
) -> dict[str, Any]:
    await trash_service.restore_trash_item(db, actor, resource_type, item_id)
    return {"status": "restored", "resource_type": resource_type, "id": item_id}


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def unified_search(
    query: Annotated[str, Field(description="关键词或自然语言问题")],
    scope: Annotated[
        Literal["all", "notes", "todos", "tasks", "knowledge", "memories"],
        Field(description="限定模块，notes 含 Wiki 词条；all 时知识库最多返回 5 篇"),
    ] = "all",
    tag: Tag = None,
    note_group_id: Annotated[str | None, Field(description="仅搜索该笔记分组及其子分组")] = None,
    memory_tier: Annotated[
        Literal["short", "mid", "long"] | None, Field(description="仅搜索该层级记忆")
    ] = None,
    limit: Annotated[int, Field(description="最多返回条数，最大 50")] = 20,
) -> dict[str, Any]:
    """全局搜索 search：按关键词或语义跨笔记、待办、任务、知识库、记忆查找。不确定内容在哪里时首选。返回摘要片段与 id；全文用 get_note，或 list_todos / query_tasks / query_knowledge / list_memories 传 id 获取。"""
    if scope == "all":
        actor = _require_actor()
        allowed_scopes = {
            name
            for name in ("notes", "todos", "tasks", "knowledge", "memories")
            if _can(actor, name, "read")
        }
        if not allowed_scopes:
            raise ToolError(
                "当前 API Key 缺少读取权限（至少需要 notes:read / wiki:read / todos:read / tasks:read / knowledge:read / memories:read 之一）"
            )
    else:
        actor = _require_family(scope, "read")
        allowed_scopes = None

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
        return _dump(res)


# ---------------------------------------------------------------------------
# Notes
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_notes(
    view: Annotated[
        Literal["all", "ungrouped", "public_shares"],
        Field(description="ungrouped 仅未分组；public_shares 改为返回全部公开分享链接及访问量"),
    ] = "all",
    group_id: Annotated[str | None, Field(description="仅该分组内的笔记（不含子分组）")] = None,
    tag: Tag = None,
    q: Annotated[str | None, Field(description="标题 / 正文 / 标签包含的文字")] = None,
    include_groups: Annotated[
        bool, Field(description="附带完整的多级分组树 groups（查找分组 id 时使用）")
    ] = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """浏览笔记 notes 列表与分组 folder 树，或查看已公开分享的笔记。只返回摘要，正文用 get_note。"""
    actor = _require_family("notes", "read")
    async with _mcp_session() as db:
        if view == "public_shares":
            shares = await note_shares_service.list_my_shares(db, actor.tenant_id)
            return {"shares": [_dump(s) for s in shares], "total": len(shares)}

        page = await notes_service.list_notes_page(
            db,
            tenant_id=actor.tenant_id,
            group_id=_clean(group_id),
            ungrouped_only=view == "ungrouped",
            tag=tag,
            q=q,
            **_page_args(limit, offset),
        )
        payload = _dump(page)
        if include_groups:
            groups = await notes_service.list_group_tree(db, actor.tenant_id)
            payload["groups"] = [_dump(g) for g in groups]
        return payload


async def _hide_linked_notes(db: AsyncSession, actor: ActorContext, links: NoteLinksOut) -> None:
    """A link to a note that the key may not read is not broken, it just does not tell more."""
    visible = await note_ranges.load_range(db, actor, "read")
    if visible.is_full:
        return
    linked = {link.target_note_id for link in links.outlinks} | {b.note_id for b in links.backlinks}
    shown = set(
        await db.scalars(
            select(Note.id).where(Note.id.in_(linked - {None}), visible.note_filter)
        )
    )
    links.backlinks = [b for b in links.backlinks if b.note_id in shown]
    for link in links.outlinks:
        if link.target_note_id is not None and link.target_note_id not in shown:
            link.target_note_id = link.resolved_title = None


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def get_note(
    note_id: Annotated[str, Field(description="笔记 id")],
    start: Annotated[
        int, Field(description="长笔记分段读取：从第几个字符开始，传上次返回的 content_range.next_start")
    ] = 0,
    max_chars: Annotated[int, Field(description="本次最多返回的正文字符数，最大 100000")] = NOTE_CHUNK_CHARS,
    include_revisions: Annotated[
        bool, Field(description="为 true 时一并返回最近的历史版本快照列表")
    ] = False,
) -> dict[str, Any]:
    """读取一篇笔记的 Markdown 正文（超过 max_chars 时分段返回，见 content_range）、标签、version、双链与反向链接（links）、公开分享状态（share）及可选历史版本（revisions）。附件用 list_files 查看。"""
    actor = _require_family("notes", "read")
    async with _mcp_session(all_notes=True) as db:
        await note_ranges.check_note(db, actor, note_id, "read")
        note = await notes_service.get_note(db, actor.tenant_id, note_id)
        share = (
            await note_shares_service.get_note_share(db, actor.tenant_id, note_id)
            if note.my_role == "owner"
            else None
        )
        links = await wiki_links_service.get_note_links(db, actor.tenant_id, note_id)
        await _hide_linked_notes(db, actor, links)
        if not actor.has_scope("knowledge:read"):
            links.cited_sources = []
            for link in links.outlinks:
                if link.target_type == "knowledge":
                    link.resolved_title = None
        size = max(1, min(max_chars, MAX_NOTE_CHUNK_CHARS))
        result: dict[str, Any] = {
            **_dump_note(note, max(0, start), size),
            "share": _dump(share) if share else None,
            "links": _dump(links),
        }
        if include_revisions:
            revs = await notes_service.list_note_revisions(db, actor.tenant_id, note_id)
            result["revisions"] = [_dump(r) for r in revs]
        return result


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_note(
    action: Annotated[
        Literal["create", "update", "patch", "restore_revision", "delete", "restore", "share", "unshare"],
        Field(description="create 需 title；patch 需 old_text 做局部精准替换；restore_revision 需 revision_id；其余需 note_id"),
    ],
    note_id: Annotated[str | None, Field(description="笔记 id")] = None,
    title: Annotated[str | None, Field(description="标题")] = None,
    content: Annotated[
        str | None, Field(description="完整 Markdown 正文；update 时会覆盖全文；支持 [[笔记标题]] 双链与 [[kb:文档id|标题]] 原文引用")
    ] = None,
    append_content: Annotated[
        str | None, Field(description="仅 update：追加到正文末尾，无需重传全文")
    ] = None,
    old_text: Annotated[
        str | None, Field(description="仅 patch：原正文中需要被替换的精确片段（避免全文重写）")
    ] = None,
    new_text: Annotated[
        str | None, Field(description="仅 patch：替换后的新内容，空字符串表示删除该片段")
    ] = None,
    replace_all: Annotated[
        bool, Field(description="仅 patch：为 true 时替换所有匹配处，默认仅替换唯一匹配")
    ] = False,
    change_summary: Annotated[
        str | None, Field(description="update / patch 可选：记录在版本历史中的修改说明")
    ] = None,
    revision_id: Annotated[
        str | None, Field(description="仅 restore_revision：要恢复的历史版本 id，见 get_note(include_revisions=true)")
    ] = None,
    group_id: Annotated[str | None, Field(description="所属分组 id；\"\" 移回根目录")] = None,
    tags: Tags = None,
    is_pinned: Annotated[bool | None, Field(description="是否置顶")] = None,
    expected_version: Annotated[
        int | None,
        Field(description="仅 update / patch：get_note 返回的 version；他人已改动时报冲突而不覆盖"),
    ] = None,
    expires_in_days: Annotated[
        int | None, Field(description="仅 share：链接有效天数；0 为永久")
    ] = None,
    password: Annotated[str | None, Field(description="仅 share：访问密码；\"\" 取消")] = None,
    show_author: Annotated[bool | None, Field(description="仅 share：是否显示作者")] = None,
    regenerate_token: Annotated[
        bool, Field(description="仅 share：更换链接，旧链接失效")
    ] = False,
) -> dict[str, Any]:
    """新建、编辑、局部精准替换（patch）、追加、恢复历史版本、移动、删除、恢复笔记 note，或开启 / 关闭公开分享链接。每次正文改写会自动保存版本快照并同步 [[双链]] 与 [[kb:id|标题]] 溯源索引。"""
    actor = _require_family("notes", "write")
    async with _mcp_session(all_notes=True) as db:
        if action == "create":
            await note_ranges.check_folder(db, actor, _clean(group_id), "write")
            note = await notes_service.create_note(
                db,
                actor,
                NoteCreate(
                    title=_need(title, "创建笔记必须提供 title"),
                    content=content or "",
                    group_id=_clean(group_id),
                    tags=tags or [],
                    is_pinned=bool(is_pinned),
                ),
            )
            return _dump_note(note)

        note_id = _need(note_id, f"action='{action}' 必须提供 note_id")
        await note_ranges.check_note(db, actor, note_id, "write")

        if action == "patch":
            req = NotePatchRequest(
                old_text=_need(old_text, "action='patch' 必须提供 old_text"),
                new_text=new_text or "",
                replace_all=replace_all,
                expected_version=expected_version,
                change_summary=_clean(change_summary),
            )
            return _dump_note(await notes_service.patch_note(db, actor, note_id, req))

        if action == "restore_revision":
            rev_id = _need(revision_id, "action='restore_revision' 必须提供 revision_id")
            return _dump_note(
                await notes_service.restore_note_revision(db, actor, note_id, rev_id)
            )

        if action in ("share", "unshare"):
            data = (
                NoteShareUpdate(
                    is_enabled=True,
                    regenerate_token=regenerate_token,
                    **_given(
                        expires_in_days=expires_in_days,
                        password=password,
                        show_author=show_author,
                    ),
                )
                if action == "share"
                else NoteShareUpdate(is_enabled=False)
            )
            return _dump(await note_shares_service.upsert_note_share(db, actor, note_id, data))

        if action == "update":
            fields = _given(
                title=title,
                content=content,
                tags=tags,
                is_pinned=is_pinned,
                expected_version=expected_version,
            )
            if group_id is not None:
                fields["group_id"] = _clean(group_id)
                await note_ranges.check_folder(db, actor, _clean(group_id), "write")
            note = await notes_service.update_note(
                db,
                actor,
                note_id,
                NoteUpdate(**fields),
                append_content=append_content,
                change_summary=_clean(change_summary),
            )
            return _dump_note(note)

        if action == "restore":
            return await _restore(db, actor, "note", note_id)

        await notes_service.soft_delete_note(db, actor, note_id)
        return {"status": "soft_deleted", "note_id": note_id}


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_note_group(
    action: Annotated[
        Literal["create", "update", "delete", "restore"],
        Field(description="create 需 name；其余需 group_id"),
    ],
    group_id: Annotated[str | None, Field(description="分组 id")] = None,
    name: Annotated[str | None, Field(description="分组名称")] = None,
    parent_id: Annotated[str | None, Field(description="上级分组 id；\"\" 移回根目录")] = None,
    sort_order: Annotated[int | None, Field(description="同级排序，小的在前")] = None,
    delete_notes: Annotated[
        bool, Field(description="仅 delete：组内笔记一并移入回收站；默认保留并移回根目录，Wiki 主题的词条则移回 Wiki 目录")
    ] = False,
) -> dict[str, Any]:
    """新建、重命名、移动、删除、恢复笔记分组（文件夹 folder）。查看分组树用 list_notes(include_groups=true)。"""
    actor = _require_family("notes", "write")
    async with _mcp_session(all_notes=True) as db:
        if action == "create":
            await note_ranges.check_folder(db, actor, _clean(parent_id), "write")
            group = await notes_service.create_group(
                db,
                actor,
                NoteGroupCreate(
                    name=_need(name, "创建分组必须提供 name"),
                    parent_id=_clean(parent_id),
                    sort_order=sort_order or 0,
                ),
            )
            return _dump(group)

        group_id = _need(group_id, f"action='{action}' 必须提供 group_id")
        # Moving or deleting a folder does the same to those in it, and one may be the Wiki.
        whole = parent_id is not None or action == "delete"
        await note_ranges.check_folder(db, actor, group_id, "write", whole=whole)

        if action == "update":
            fields = _given(name=name, sort_order=sort_order)
            if parent_id is not None:
                fields["parent_id"] = _clean(parent_id)
                await note_ranges.check_folder(db, actor, _clean(parent_id), "write")
            return _dump(
                await notes_service.update_group(db, actor, group_id, NoteGroupUpdate(**fields))
            )

        if action == "restore":
            return await _restore(db, actor, "note_group", group_id)

        # The entries of a topic stay in the Wiki.
        root_id = await wiki_topics_service.get_root_id(db, actor.tenant_id)
        topics = (
            await wiki_topics_service.load_topics(db, actor.tenant_id, root_id) if root_id else None
        )
        in_topic = topics is not None and group_id in topics.name_by_group
        keep_notes_in = root_id if in_topic else None
        if not delete_notes:
            await note_ranges.check_folder(db, actor, keep_notes_in, "write")
        removed = [g.name for g in topics.groups if g.id == group_id] if topics else []
        await notes_service.delete_group(
            db, actor, group_id, delete_notes=delete_notes, keep_notes_in=keep_notes_in
        )
        if in_topic:
            await wiki_topics_service.update_index(db, actor, root_id, removed=removed)
        return {"status": "soft_deleted", "group_id": group_id, "delete_notes": delete_notes}


# ---------------------------------------------------------------------------
# Todos
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_todos(
    todo_id: Annotated[str | None, Field(description="传入则只返回该条详情，忽略其他条件")] = None,
    view: Annotated[
        Literal["inbox", "today", "upcoming", "all", "completed"],
        Field(description="inbox 未归类；today 今日到期及逾期；upcoming 今日之后；completed 已完成"),
    ] = "all",
    linked_note_id: Annotated[str | None, Field(description="只列出关联此笔记的待办")] = None,
    list_id: Annotated[str | None, Field(description="仅该清单")] = None,
    priority: Annotated[
        Literal["low", "medium", "high"] | None, Field(description="优先级")
    ] = None,
    assignee_user_id: AssigneeFilter = None,
    tag: Tag = None,
    q: Annotated[str | None, Field(description="标题 / 描述 / 标签 / 子任务包含的文字")] = None,
    include_completed: Annotated[bool, Field(description="view='all' 时包含已完成")] = False,
    overdue_only: Annotated[bool, Field(description="仅逾期未完成")] = False,
    due_from: DueFrom = None,
    due_to: DueTo = None,
    today: Today = None,
    include_lists: Annotated[
        bool, Field(description="附带全部清单 lists（查找清单 id 时使用）")
    ] = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """查询个人待办 todos（含子任务、清单名、各视图计数 counts），例如今日待办、逾期、某清单或指派给我的事项。计划任务用 query_tasks。"""
    actor = _require_actor("todos:read")
    parsed_today = _parse_optional_date(today)
    async with _mcp_session() as db:
        if single_id := _clean(todo_id):
            return _dump(
                await todos_service.get_todo(db, actor.tenant_id, single_id, today=parsed_today)
            )

        page = await todos_service.list_todos_page(
            db,
            tenant_id=actor.tenant_id,
            view=view,
            list_id=_clean(list_id),
            linked_note_id=_clean(linked_note_id),
            priority=priority,
            assignee_user_id=_assignee(actor, assignee_user_id),
            tag=tag,
            q=q,
            include_completed=include_completed,
            overdue_only=overdue_only,
            due_from=_parse_optional_date(due_from),
            due_to=_parse_optional_date(due_to),
            today=parsed_today,
            **_page_args(limit, offset),
        )
        payload = _dump(page)
        if include_lists:
            lists = await todos_service.list_todo_lists(db, actor.tenant_id)
            payload["lists"] = [_dump(lst) for lst in lists]
        return payload


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_todo(
    action: Annotated[
        Literal["create", "update", "delete", "restore"],
        Field(description="create 需 title；其余需 todo_id"),
    ],
    todo_id: Annotated[str | None, Field(description="待办 id")] = None,
    title: Annotated[str | None, Field(description="标题")] = None,
    description: Annotated[str | None, Field(description="详细描述")] = None,
    is_completed: Annotated[
        bool | None, Field(description="仅 update：true 完成，false 重新打开")
    ] = None,
    priority: Annotated[
        Literal["low", "medium", "high"] | None, Field(description="优先级，默认 medium")
    ] = None,
    due_date: DueDate = None,
    list_id: Annotated[str | None, Field(description="所属清单 id；\"\" 移到未归类")] = None,
    tags: Tags = None,
    subtasks: InitialSubtasks = None,
    linked_note_id: LinkedNoteId = None,
    assignee_user_id: Assignee = None,
) -> dict[str, Any]:
    """新建、完成（勾选）、编辑、指派、删除、恢复个人待办 todo / 提醒事项。"""
    actor = _require_actor("todos:write")
    async with _mcp_session() as db:
        if action == "create":
            item = await todos_service.create_todo(
                db,
                actor,
                TodoCreate(
                    title=_need(title, "创建待办必须提供 title"),
                    description=description or "",
                    priority=priority or "medium",
                    due_date=_parse_optional_date(due_date),
                    list_id=_clean(list_id),
                    tags=tags or [],
                    subtasks=subtasks or [],
                    linked_note_id=_clean(linked_note_id),
                    assignee_user_id=_assignee(actor, assignee_user_id),
                ),
            )
            return _dump(item)

        todo_id = _need(todo_id, f"action='{action}' 必须提供 todo_id")

        if action == "update":
            _reject_subtasks_on_update(subtasks)
            fields = _given(
                title=title,
                description=description,
                is_completed=is_completed,
                priority=priority,
                tags=tags,
            )
            if due_date is not None:
                fields["due_date"] = _parse_optional_date(due_date)
            if list_id is not None:
                fields["list_id"] = _clean(list_id)
            if linked_note_id is not None:
                fields["linked_note_id"] = _clean(linked_note_id)
            if assignee_user_id is not None:
                fields["assignee_user_id"] = _assignee(actor, assignee_user_id)
            return _dump(await todos_service.update_todo(db, actor, todo_id, TodoUpdate(**fields)))

        if action == "restore":
            return await _restore(db, actor, "todo", todo_id)

        await todos_service.soft_delete_todo(db, actor, todo_id)
        return {"status": "soft_deleted", "todo_id": todo_id}


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_todo_list(
    action: Annotated[
        Literal["create", "update", "delete", "restore"],
        Field(description="create 需 name；其余需 list_id"),
    ],
    list_id: Annotated[str | None, Field(description="清单 id")] = None,
    name: Annotated[str | None, Field(description="清单名称")] = None,
    color: Color = None,
    sort_order: Annotated[int | None, Field(description="排序，小的在前")] = None,
    delete_todos: Annotated[
        bool, Field(description="仅 delete：清单内待办一并移入回收站；默认保留到未归类")
    ] = False,
) -> dict[str, Any]:
    """新建、重命名、改色、删除、恢复待办清单（待办的分类容器）。查看清单用 list_todos(include_lists=true)。"""
    actor = _require_actor("todos:write")
    async with _mcp_session(all_notes=True) as db:
        if action == "create":
            lst = await todos_service.create_todo_list(
                db,
                actor,
                TodoListCreate(
                    name=_need(name, "创建清单必须提供 name"),
                    color=color,
                    sort_order=sort_order or 0,
                ),
            )
            return _dump(lst)

        list_id = _need(list_id, f"action='{action}' 必须提供 list_id")

        if action == "update":
            fields = _given(name=name, sort_order=sort_order)
            if color is not None:
                fields["color"] = _clean(color)
            return _dump(
                await todos_service.update_todo_list(db, actor, list_id, TodoListUpdate(**fields))
            )

        if action == "restore":
            return await _restore(db, actor, "todo_list", list_id)

        await todos_service.delete_todo_list(db, actor, list_id, delete_todos=delete_todos)
        return {"status": "soft_deleted", "list_id": list_id, "delete_todos": delete_todos}


# ---------------------------------------------------------------------------
# Task boards
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def query_tasks(
    mode: Annotated[
        Literal["projects", "board", "list", "detail", "templates", "today"],
        Field(
            description="templates 计划模板；today 今日到期与逾期未完成任务（排除归档）；projects 全部计划及阶段；board 单个计划看板（需 project_id）；list 按条件跨计划分页；detail 单条任务（需 task_id）"
        ),
    ] = "list",
    locale: Annotated[PlanLocale, Field(description="模板语言")] = "zh-CN",
    linked_note_id: Annotated[str | None, Field(description="projects / list / today 按关联笔记筛选")] = None,
    archived: Annotated[bool | None, Field(description="projects / list 按计划归档状态筛选，默认全部")] = None,
    project_id: ProjectRef = None,
    task_id: TaskRef = None,
    column_id: Annotated[str | None, Field(description="仅 list 和 today：阶段 UUID 或名称")] = None,
    category: Annotated[
        Literal["todo", "in_progress", "done"] | None,
        Field(description="仅 list 和 today：阶段状态分类；查未完成时分别查 todo 与 in_progress"),
    ] = None,
    issue_type: Annotated[
        Literal["task", "story", "bug", "epic"] | None, Field(description="高级类型（可选）")
    ] = None,
    priority: Annotated[
        Literal["low", "medium", "high", "urgent"] | None, Field(description="优先级")
    ] = None,
    assignee_user_id: AssigneeFilter = None,
    tag: Tag = None,
    q: Annotated[str | None, Field(description="标题 / 描述 / 标签 / 编号包含的文字")] = None,
    overdue_only: Annotated[bool, Field(description="list 和 today：仅逾期未完成")] = False,
    due_from: DueFrom = None,
    due_to: DueTo = None,
    today: Today = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """查询个人或共同计划、阶段进度和具体任务。完成数为 total_count 减 open_count。按日期范围查 list 可生成日历。独立待办用 list_todos。"""
    actor = _require_actor("tasks:read")
    parsed_today = _parse_optional_date(today)
    async with _mcp_session() as db:
        if mode == "templates":
            return {"templates": plan_templates(locale)}
        if mode == "projects":
            projects = await tasks_service.list_projects(db, actor.tenant_id)
            return {"projects": [
                _dump(p) for p in projects
                if (archived is None or (p.archived_at is not None) == archived)
                and (not linked_note_id or p.linked_note_id == linked_note_id)
            ]}

        if mode == "detail" or _clean(task_id):
            ref = _need(task_id, "mode='detail' 必须提供 task_id（UUID 或编号如 MEOW-3）")
            return _dump(
                await tasks_service.get_task(db, actor.tenant_id, ref, today=parsed_today)
            )

        filters: dict[str, Any] = {
            "issue_type": issue_type,
            "priority": priority,
            "assignee_user_id": _assignee(actor, assignee_user_id),
            "tag": tag,
            "q": q,
            "today": parsed_today,
        }
        if mode == "board":
            board = await tasks_service.get_project_board(
                db,
                tenant_id=actor.tenant_id,
                project_id=_need(
                    project_id, "mode='board' 必须提供 project_id（UUID 或计划 Key 如 MEOW）"
                ),
                **filters,
            )
            return _dump(board)

        page = await tasks_service.list_tasks_page(
            db,
            tenant_id=actor.tenant_id,
            project_id=_clean(project_id),
            column_id=_clean(column_id),
            category=category,
            archived=archived,
            today_only=mode == "today",
            linked_note_id=_clean(linked_note_id),
            overdue_only=overdue_only,
            due_from=_parse_optional_date(due_from),
            due_to=_parse_optional_date(due_to),
            **filters,
            **_page_args(limit, offset),
        )
        return _dump(page)


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_task(
    action: Annotated[
        Literal["create", "update", "move", "delete", "restore"],
        Field(description="create 需 project_id + title；move 需 task_id + column_id；其余需 task_id"),
    ],
    task_id: Annotated[
        str | None, Field(description="任务 UUID 或编号，如 MEOW-3；restore 仅支持 UUID")
    ] = None,
    project_id: ProjectRef = None,
    column_id: Annotated[
        str | None, Field(description="所在 / 目标阶段的 UUID 或名称；create 默认首个阶段")
    ] = None,
    target_index: Annotated[
        int | None, Field(description="move / update：在阶段内的位置，0 为最前；默认排到末尾")
    ] = None,
    issue_type: Annotated[
        Literal["task", "story", "bug", "epic"] | None, Field(description="高级类型（可选），默认 task")
    ] = None,
    title: Annotated[str | None, Field(description="标题")] = None,
    description: Annotated[str | None, Field(description="详细描述")] = None,
    priority: Annotated[
        Literal["low", "medium", "high", "urgent"] | None,
        Field(description="优先级，默认 medium"),
    ] = None,
    due_date: DueDate = None,
    tags: Tags = None,
    subtasks: InitialSubtasks = None,
    linked_note_id: LinkedNoteId = None,
    assignee_user_id: Assignee = None,
) -> dict[str, Any]:
    """为计划添加、编辑、指派、删除或恢复任务。用 move 更新阶段，移至 done 类阶段即完成。可关联笔记并用 subtasks 拆分步骤。"""
    actor = _require_actor("tasks:write")
    async with _mcp_session() as db:
        if action == "create":
            item = await tasks_service.create_task(
                db,
                actor,
                TaskCreate(
                    project_id=_need(
                        project_id, "创建任务必须提供 project_id（UUID 或计划 Key 如 MEOW）"
                    ),
                    column_id=_clean(column_id),
                    issue_type=issue_type or "task",
                    title=_need(title, "创建任务必须提供 title"),
                    description=description or "",
                    priority=priority or "medium",
                    due_date=_parse_optional_date(due_date),
                    tags=tags or [],
                    subtasks=subtasks or [],
                    linked_note_id=_clean(linked_note_id),
                    assignee_user_id=_assignee(actor, assignee_user_id),
                ),
            )
            return _dump(item)

        task_id = _need(task_id, f"action='{action}' 必须提供 task_id（UUID 或编号如 MEOW-3）")

        if action == "move":
            dest = _need(column_id, "action='move' 必须提供 column_id（目标阶段 UUID 或名称）")
            item = await tasks_service.move_task(
                db,
                actor,
                task_id,
                TaskMoveRequest(target_column_id=dest, target_index=target_index),
            )
            return _dump(item)

        if action == "update":
            _reject_subtasks_on_update(subtasks)
            fields = _given(
                column_id=_clean(column_id),
                issue_type=issue_type,
                title=title,
                description=description,
                priority=priority,
                tags=tags,
            )
            if due_date is not None:
                fields["due_date"] = _parse_optional_date(due_date)
            if linked_note_id is not None:
                fields["linked_note_id"] = _clean(linked_note_id)
            if assignee_user_id is not None:
                fields["assignee_user_id"] = _assignee(actor, assignee_user_id)
            item = await tasks_service.update_task(db, actor, task_id, TaskUpdate(**fields))
            if target_index is not None:
                item = await tasks_service.move_task(
                    db,
                    actor,
                    item.id,
                    TaskMoveRequest(target_column_id=item.column_id, target_index=target_index),
                )
            return _dump(item)

        if action == "restore":
            return await _restore(db, actor, "task", task_id)

        await tasks_service.soft_delete_task(db, actor, task_id)
        return {"status": "soft_deleted", "task_id": task_id}


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_task_project(
    action: Annotated[
        Literal[
            "create",
            "update",
            "delete",
            "restore",
            "create_column",
            "update_column",
            "delete_column",
            "restore_column",
            "reorder_columns",
        ],
        Field(description="create 需 name；其余需 project_id；*_column 操作阶段"),
    ],
    project_id: Annotated[
        str | None, Field(description="计划 UUID 或 Key，如 MEOW；restore 仅支持 UUID")
    ] = None,
    name: Annotated[
        str | None, Field(description="计划名称；create_column / update_column 时为阶段名称")
    ] = None,
    key: Annotated[
        str | None, Field(description="计划 Key，2~10 位大写字母或数字；create 可省略自动生成")
    ] = None,
    description: Annotated[str | None, Field(description="计划简介")] = None,
    color: Color = None,
    template: Annotated[PlanTemplate, Field(description="新建计划模板，见 query_tasks(mode='templates')")] = "general",
    locale: Annotated[PlanLocale, Field(description="新建模板的阶段语言")] = "zh-CN",
    icon: Annotated[str | None, Field(description="计划图标，如 ✈️；空字符串清除")] = None,
    cover: Annotated[Literal["sky", "forest", "sunset", "lavender", ""] | None, Field(description="计划封面；空字符串清除")] = None,
    archived: Annotated[bool | None, Field(description="update 时 true 归档，false 取消归档")] = None,
    linked_note_id: LinkedNoteId = None,
    columns: Annotated[
        list[TaskColumnInput] | None,
        Field(description="仅 create：自定义阶段优先于模板；通用模板为 待开始 / 进行中 / 已完成"),
    ] = None,
    column_id: Annotated[
        str | None, Field(description="update_column / delete_column：阶段 UUID 或名称；restore_column 仅支持 UUID")
    ] = None,
    category: Annotated[
        Literal["todo", "in_progress", "done"] | None,
        Field(description="阶段状态分类；done 类阶段中的任务视为已完成"),
    ] = None,
    wip_limit: Annotated[int | None, Field(description="阶段任务数量上限；0 清除")] = None,
    target_column_id: Annotated[
        str | None, Field(description="仅 delete_column：原有任务迁入的阶段 UUID 或名称")
    ] = None,
    column_ids: Annotated[
        list[str] | None, Field(description="仅 reorder_columns：按新顺序排列的全部阶段")
    ] = None,
) -> dict[str, Any]:
    """创建、编辑、归档、删除或恢复计划，管理计划阶段。用 query_tasks(mode='projects') 查看进度。"""
    actor = _require_actor("tasks:write")
    async with _mcp_session() as db:
        if action == "create":
            proj = await tasks_service.create_project(
                db,
                actor,
                TaskProjectCreate(
                    name=_need(name, "创建计划必须提供 name"),
                    key=key,
                    description=description or "",
                    color=color if color is not None else "violet",
                    columns=columns,
                    template=template,
                    locale=locale,
                    icon=icon,
                    cover=cover or None,
                    linked_note_id=_clean(linked_note_id),
                ),
            )
            return _dump(proj)

        project_id = _need(project_id, f"action='{action}' 必须提供 project_id（UUID 或计划 Key）")

        if action == "update":
            fields = _given(name=name, key=key, description=description, icon=icon, archived=archived)
            if linked_note_id is not None:
                fields["linked_note_id"] = _clean(linked_note_id)
            if cover is not None:
                fields["cover"] = cover or None
            if color is not None:
                fields["color"] = _clean(color)
            return _dump(
                await tasks_service.update_project(
                    db, actor, project_id, TaskProjectUpdate(**fields)
                )
            )

        if action == "delete":
            await tasks_service.delete_project(db, actor, project_id)
            return {"status": "soft_deleted", "project_id": project_id}

        if action == "restore":
            return await _restore(db, actor, "task_project", project_id)

        if action == "create_column":
            col = await tasks_service.create_column(
                db,
                actor,
                project_id,
                TaskColumnInput(
                    name=_need(name, "新增阶段必须提供 name"),
                    category=category or "todo",
                    color=color,
                    wip_limit=wip_limit or None,
                ),
            )
            return _dump(col)

        if action == "reorder_columns":
            if not column_ids:
                raise ToolError("action='reorder_columns' 必须提供 column_ids 列表")
            cols = await tasks_service.reorder_columns(db, actor, project_id, column_ids)
            return {"columns": [_dump(c) for c in cols]}

        column_id = _need(column_id, f"action='{action}' 必须提供 column_id")

        if action == "update_column":
            fields = _given(name=name, category=category)
            if color is not None:
                fields["color"] = _clean(color)
            if wip_limit is not None:
                fields["wip_limit"] = wip_limit or None
            return _dump(
                await tasks_service.update_column(
                    db, actor, project_id, column_id, TaskColumnUpdate(**fields)
                )
            )

        if action == "restore_column":
            return await _restore(db, actor, "task_column", column_id)

        await tasks_service.delete_column(
            db, actor, project_id, column_id, target_column_id=target_column_id
        )
        return {"status": "soft_deleted", "project_id": project_id, "column_id": column_id}


# ---------------------------------------------------------------------------
# Subtasks (shared by todos and tasks)
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_subtask(
    parent_type: Annotated[
        Literal["todo", "task"], Field(description="所属对象：todo 待办，task 计划任务")
    ],
    parent_id: Annotated[str, Field(description="待办 id，或任务 UUID / 编号如 MEOW-3")],
    action: Annotated[
        Literal["create", "update", "delete", "restore"],
        Field(description="create 需 titles；其余需 subtask_id"),
    ],
    titles: Annotated[list[str] | None, Field(description="仅 create：一条或多条标题")] = None,
    subtask_id: Annotated[str | None, Field(description="子任务 id，见父项详情 subtasks")] = None,
    title: Annotated[str | None, Field(description="仅 update：新标题")] = None,
    is_completed: Annotated[bool | None, Field(description="仅 update：勾选 / 取消勾选")] = None,
    status: Annotated[
        Literal["todo", "in_progress", "done"] | None,
        Field(description="仅 update 且 parent_type='task'：三态状态"),
    ] = None,
    priority: Annotated[
        Literal["low", "medium", "high"] | None,
        Field(description="仅 update 且 parent_type='task'：优先级"),
    ] = None,
) -> dict[str, Any]:
    """为待办 todo 或计划任务 task 批量添加、勾选完成、修改、删除、恢复子任务 subtask / 检查项 checklist。"""
    actor = _require_actor(f"{parent_type}s:write")
    is_todo = parent_type == "todo"
    parent_id = _need(parent_id, "必须提供 parent_id")
    if is_todo and (status is not None or priority is not None):
        raise ToolError("待办子任务没有 status / priority，请使用 is_completed")

    async with _mcp_session(all_notes=True) as db:
        if action == "create":
            if status is not None or priority is not None or is_completed is not None:
                raise ToolError("新建子任务仅支持 titles；状态与优先级请在创建后用 update 设置")
            batch = [*(titles or []), *([title] if title else [])]
            service = todos_service if is_todo else tasks_service
            created = await service.create_subtasks_batch(db, actor, parent_id, batch)
            return {"created": [_dump(s) for s in created], "count": len(created)}

        subtask_id = _need(subtask_id, f"action='{action}' 必须提供 subtask_id")

        if action == "update":
            fields = _given(
                title=title, is_completed=is_completed, status=status, priority=priority
            )
            if is_todo:
                return _dump(
                    await todos_service.update_subtask(
                        db, actor, parent_id, subtask_id, TodoSubtaskUpdate(**fields)
                    )
                )
            return _dump(
                await tasks_service.update_subtask(
                    db, actor, parent_id, subtask_id, TaskSubtaskUpdate(**fields)
                )
            )

        if action == "restore":
            return await _restore(db, actor, f"{parent_type}_subtask", subtask_id)

        service = todos_service if is_todo else tasks_service
        await service.delete_subtask(db, actor, parent_id, subtask_id)
        return {"status": "soft_deleted", "subtask_id": subtask_id}


# ---------------------------------------------------------------------------
# Knowledge bases
# ---------------------------------------------------------------------------


def _dump_document(document: KnowledgeDocumentOut) -> dict[str, Any]:
    payload = document.model_dump(mode="json", exclude={"file"})
    if document.file is not None:
        payload["file"] = {
            "filename": document.file.filename,
            "size_bytes": document.file.size_bytes,
            "download_url": f"{current_mcp_origin.get()}{document.file.download_url}",
        }
    return payload


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def query_knowledge(
    view: Annotated[
        Literal["search", "bases", "documents", "read", "text", "citations"],
        Field(
            description="search 按问题查找原文片段（需 query）；bases 列出知识库；documents 列出文档及处理状态；read 按顺序读取一篇文档（需 document_id）；text 读取文本文档的可编辑完整正文（需 document_id）；citations 查看引用了该文档的所有笔记/Wiki 词条（需 document_id）"
        ),
    ] = "search",
    query: Annotated[str | None, Field(description="仅 search：关键词或自然语言问题")] = None,
    base_id: Annotated[str | None, Field(description="仅该知识库（search / documents）")] = None,
    document_id: Annotated[
        str | None, Field(description="search 时仅搜索该文档；documents 时只返回该文档；read / text 时必填")
    ] = None,
    q: Annotated[str | None, Field(description="仅 documents：标题包含的文字")] = None,
    tag: Tag = None,
    status: Annotated[
        Literal["failed", "unindexed"] | None,
        Field(description="仅 documents：按状态筛选（failed 解析失败 / unindexed 缺少向量）"),
    ] = None,
    start: Annotated[
        int, Field(description="仅 read：从第几个片段开始，可传搜索结果的 passage_index")
    ] = 0,
    page: Annotated[int | None, Field(description="仅 read：从第几页开始（PDF），代替 start")] = None,
    limit: Annotated[int, Field(description="search 与 read 最多 50 个片段，documents 最多 100 篇")] = 10,
    offset: Offset = 0,
) -> dict[str, Any]:
    """查询知识库 knowledge base：在用户收集的 PDF、Word、手册、论文等资料中查找依据。search 返回完整的原文片段及出处（文档、章节 headings、页码 page），引用时请注明，写入笔记或记忆时附上链接 [《标题》第 N 页](/knowledge/<document_id>?passage=<passage_index>)；需要上下文时用 read 从 passage_index 附近继续读。"""
    actor = _require_actor("knowledge:read")
    doc_ref = _clean(document_id)
    async with _mcp_session() as db:
        if view == "bases":
            return {
                "items": [
                    _dump(b) for b in await knowledge_service.list_bases(db, actor.tenant_id)
                ]
            }
        if view == "documents":
            if doc_ref:
                return _dump_document(
                    await knowledge_service.get_document(db, actor.tenant_id, doc_ref)
                )
            page = await knowledge_service.list_documents(
                db,
                actor.tenant_id,
                base_id=_clean(base_id),
                q=q,
                tag=tag,
                status_filter=status,
                limit=max(1, min(limit, 100)),
                offset=max(0, offset),
            )
            return {
                **page.model_dump(mode="json", exclude={"items"}),
                "items": [_dump_document(d) for d in page.items],
            }
        if view == "text":
            return _dump(
                await knowledge_service.get_text_content(
                    db,
                    actor.tenant_id,
                    _need(doc_ref, "view='text' 必须提供 document_id"),
                )
            )
        if view == "citations":
            items = await wiki_links_service.get_knowledge_doc_citations(
                db,
                actor,
                _need(doc_ref, "view='citations' 必须提供 document_id"),
            )
            return {"items": [_dump(i) for i in items]}
        if view == "read":
            passages = await knowledge_service.read_passages(
                db,
                actor.tenant_id,
                _need(doc_ref, "view='read' 必须提供 document_id"),
                start=max(0, start),
                page=max(1, page) if page is not None else None,
                limit=max(1, min(limit, 50)),
            )
            following = passages.items[-1].index + 1 if passages.items else 0
            return {
                "document_id": passages.document_id,
                "title": passages.title,
                "total": passages.total,
                "items": [
                    p.model_dump(include={"index", "page", "headings", "text"})
                    for p in passages.items
                ],
                "next_start": following if passages.items and following < passages.total else None,
            }
        return _dump(
            await knowledge_service.search_knowledge(
                db,
                actor.tenant_id,
                _need(query, "view='search' 必须提供 query")[:500],
                base_id=_clean(base_id),
                document_id=doc_ref,
                tag=tag,
                limit=max(1, min(limit, 50)),
            )
        )


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_knowledge(
    action: Annotated[
        Literal[
            "create_base",
            "update_base",
            "delete_base",
            "restore_base",
            "add_text",
            "add_url",
            "upload",
            "create_upload_url",
            "update_document",
            "delete_document",
            "restore_document",
            "retry_document",
        ],
        Field(
            description="add_text / add_url / upload / create_upload_url 需 base_id。add_url 由服务器抓取公开网页的正文，也可以是 PDF 链接。retry_document 重新解析失败的文档，或补算缺少的向量。"
            + INLINE_UPLOAD_HINT
        ),
    ],
    base_id: Annotated[
        str | None, Field(description="知识库 id；update_document 时表示移动到该知识库")
    ] = None,
    document_id: Annotated[str | None, Field(description="文档 id，*_document 操作必填")] = None,
    name: Annotated[str | None, Field(description="知识库名称")] = None,
    description: Annotated[str | None, Field(description="知识库说明；\"\" 清空")] = None,
    color: Annotated[
        str | None,
        Field(description="知识库标记颜色（create_base / update_base）：预设色名或 #RRGGBB；\"\" 清空"),
    ] = None,
    title: Annotated[str | None, Field(description="文档标题；add_text 必填")] = None,
    tags: Tags = None,
    url: Annotated[str | None, Field(description="仅 add_url：网址")] = None,
    text: Annotated[
        str | None, Field(description="add_text / update_document：正文，支持 Markdown；upload：文本文件内容")
    ] = None,
    filename: Annotated[
        str | None, Field(description="仅 upload：含扩展名的文件名，支持 pdf / docx / md / txt")
    ] = None,
    base64: Annotated[str | None, Field(description="仅 upload：二进制文件的 Base64")] = None,
) -> dict[str, Any]:
    """管理知识库 knowledge base 与其中的文档：建库，添加文本、网页、PDF、Word、Markdown 资料，改名、编辑文本文档、移动、打标签、删除与恢复。网页和文件在后台解析，用 query_knowledge(view='documents') 查看 status。文本文档可直接通过 update_document(text=...) 更新正文，文件和网页文档正文只读。"""
    actor = _require_actor("knowledge:write")
    async with _mcp_session(all_notes=True) as db:
        if action == "create_base":
            data = KnowledgeBaseCreate(
                name=_need(name, "action='create_base' 必须提供 name"),
                description=description or "",
                color=color,
            )
            return _dump(await knowledge_service.create_base(db, actor, data))

        if action in ("add_text", "add_url", "upload", "create_upload_url", "update_base", "delete_base", "restore_base"):
            base_ref = _need(base_id, f"action='{action}' 必须提供 base_id")
            if action == "update_base":
                changes = KnowledgeBaseUpdate(**_given(name=name, description=description, color=color))
                return _dump(await knowledge_service.update_base(db, actor, base_ref, changes))
            if action == "delete_base":
                await knowledge_service.delete_base(db, actor, base_ref)
                return {"status": "soft_deleted", "base_id": base_ref}
            if action == "restore_base":
                return await _restore(db, actor, "knowledge_base", base_ref)
            if action == "add_text":
                content = KnowledgeTextCreate(
                    base_id=base_ref,
                    title=_need(title, "action='add_text' 必须提供 title"),
                    text=_need(text, "action='add_text' 必须提供 text"),
                    tags=tags or [],
                )
                return _dump_document(
                    await knowledge_service.create_text_document(db, actor, content)
                )
            if action == "add_url":
                link = KnowledgeUrlCreate(
                    base_id=base_ref,
                    url=_need(url, "action='add_url' 必须提供 url"),
                    tags=tags or [],
                )
                return _dump_document(await knowledge_service.import_web_page(db, actor, link))
            if action == "create_upload_url":
                await knowledge_service.get_base(db, actor.tenant_id, base_ref)
                ticket = create_upload_ticket(
                    actor.api_key_id or "", "knowledge_base", base_ref, UPLOAD_URL_TTL
                )
                return _upload_link(f"/api/v1/knowledge/documents/upload-by-ticket?ticket={ticket}")
            raw = _decode_upload(text, base64)
            document = await knowledge_service.upload_document(
                db,
                actor,
                base_ref,
                UploadFile(
                    BytesIO(raw),
                    size=len(raw),
                    filename=_need(filename, "action='upload' 必须提供 filename"),
                ),
            )
            updates = _given(title=_clean(title), tags=tags)
            if updates:
                document = await knowledge_service.update_document(
                    db, actor, document.id, KnowledgeDocumentUpdate(**updates)
                )
            return _dump_document(document)

        doc_ref = _need(document_id, f"action='{action}' 必须提供 document_id")
        if action == "delete_document":
            await knowledge_service.delete_document(db, actor, doc_ref)
            return {"status": "soft_deleted", "document_id": doc_ref}
        if action == "restore_document":
            return await _restore(db, actor, "knowledge_document", doc_ref)
        if action == "retry_document":
            return _dump_document(await knowledge_service.retry_document(db, actor, doc_ref))
        changes = KnowledgeDocumentUpdate(
            **_given(base_id=_clean(base_id), title=title, tags=tags, text=text)
        )
        return _dump_document(
            await knowledge_service.update_document(db, actor, doc_ref, changes)
        )


# ---------------------------------------------------------------------------
# Memories
# ---------------------------------------------------------------------------


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def query_wiki(
    view: Annotated[
        Literal["config", "automation", "lint"],
        Field(
            description="config 查看 Wiki 目录与编纂规范 schema，编写词条前先读；lint 巡检断链、孤立词条与未编译的知识库文档；automation 查看自动向量化与自动编译的开关和队列状态"
        ),
    ] = "lint",
    group_id: Annotated[
        str | None, Field(description="仅 lint：只检查该笔记分组及其子分组；默认为 Wiki 目录")
    ] = None,
) -> dict[str, Any]:
    """查看 LLM Wiki 的编纂规范、健康巡检结果与自动化状态。查找词条用 unified_search(scope='notes', note_group_id=Wiki 目录 id)，全文用 get_note。"""
    actor = _require_actor("wiki:read")
    sees_documents = actor.has_scope("knowledge:read")
    sees_notes = actor.has_scope("notes:read")
    async with _mcp_session(all_notes=True) as db:
        if view == "config":
            return _dump(await wiki_engine_service.get_wiki_config(db, actor.tenant_id))
        if view == "automation":
            status = await wiki_engine_service.get_automation_status(db, actor.tenant_id)
            status.wiki_held_items = [
                item
                for item in status.wiki_held_items
                if (sees_notes if item.kind == "note" else sees_documents)
            ]
            if not (sees_documents and sees_notes):
                # These do not tell whether they are about a document or a note.
                status.wiki_current_item = status.wiki_last_error = None
            return _dump(status)
        target_id = _clean(group_id)
        if target_id is None and not sees_notes:
            target_id = await wiki_topics_service.get_root_id(db, actor.tenant_id)
            if target_id is None:
                raise ToolError("还没有 Wiki 目录。用 manage_wiki(create_entry) 新建词条时会自动创建")
        await note_ranges.check_folder(db, actor, target_id, "read", whole=True)
        report = await wiki_engine_service.run_wiki_lint(
            db, actor, WikiLintRequest(group_id=target_id)
        )
        if not sees_documents:
            report.uncompiled_documents = []
        # The semantic check needs the built-in model. An agent judges by itself.
        return report.model_dump(
            mode="json",
            exclude={"semantic_issues", "next_cursor", "checked_entries", "total_entries"},
        )


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_wiki(
    action: Annotated[
        Literal["create_entry", "mark_compiled", "update_config"],
        Field(
            description="create_entry 新建词条，并自动更新目录 index 与日志 log，需 title + content；mark_compiled 将已读完并写入词条的知识库文档标记为已编译，需 document_ids，用于已注明出处但巡检仍列为未编译的文档；update_config 修改 Wiki 目录、编纂规范或自动化开关"
        ),
    ],
    title: Annotated[str | None, Field(description="仅 create_entry：词条标题，不能与已有词条重名")] = None,
    content: Annotated[
        str | None,
        Field(description="仅 create_entry：Markdown 正文；用 [[词条标题]] 互链，用 [[kb:文档id|标题]] 注明出处"),
    ] = None,
    summary: Annotated[
        str | None, Field(description="仅 create_entry：目录中显示的一句话摘要，最多 200 字")
    ] = None,
    topic_id: Annotated[
        str | None,
        Field(description="仅 create_entry：所属主题，即 Wiki 目录下的子分组 id；省略则放在 Wiki 目录"),
    ] = None,
    tags: Tags = None,
    document_ids: Annotated[
        list[str] | None, Field(description="仅 mark_compiled：知识库文档 id，须已被词条引用")
    ] = None,
    wiki_group_id: Annotated[
        str | None, Field(description="仅 update_config：作为 Wiki 目录的笔记分组 id，需同时有 notes:read 与 notes:write 权限；\"\" 取消指定")
    ] = None,
    custom_schema: Annotated[
        str | None, Field(description="仅 update_config：追加的自定义编纂规范")
    ] = None,
    auto_embedding: Annotated[
        bool | None, Field(description="仅 update_config：是否自动向量化")
    ] = None,
    auto_wiki_compile: Annotated[
        bool | None, Field(description="仅 update_config：是否由内置大模型自动编译资料，开启需有 notes:read 与 knowledge:read 权限")
    ] = None,
    auto_wiki_organize: Annotated[
        bool | None, Field(description="仅 update_config：是否每天自动整理主题")
    ] = None,
) -> dict[str, Any]:
    """整理 LLM Wiki：新建词条，或修改 Wiki 设置。词条就是 Wiki 目录中的笔记：修改用 manage_note(patch / update)，移动到主题用 manage_note(update, group_id)，增删主题用 manage_note_group。流程：query_wiki(view='config') 读规范 → query_wiki(view='lint') 找未编译的资料 → query_knowledge(view='read') 读原文 → 新建或更新词条并用 [[kb:文档id|标题]] 注明出处，该资料即视为已编译 → 再次巡检。"""
    actor = _require_actor("wiki:write")
    async with _mcp_session(all_notes=True) as db:
        if action == "create_entry":
            entry = await wiki_engine_service.create_entry(
                db,
                actor,
                WikiEntryCreate(
                    title=_need(title, "action='create_entry' 必须提供 title"),
                    content=_need(content, "action='create_entry' 必须提供 content"),
                    summary=_clean(summary),
                    topic_id=_clean(topic_id),
                    tags=tags or [],
                ),
            )
            return _dump_note(entry)
        if action == "mark_compiled":
            _require_actor("knowledge:read")
            if not document_ids:
                raise ToolError("action='mark_compiled' 必须提供 document_ids")
            await wiki_engine_service.mark_documents_compiled(db, actor, document_ids)
            return {"status": "compiled", "document_ids": document_ids}
        fields = _given(
            custom_schema=custom_schema,
            auto_embedding=auto_embedding,
            auto_wiki_compile=auto_wiki_compile,
            auto_wiki_organize=auto_wiki_organize,
        )
        if wiki_group_id is not None:
            # It decides which notes are in the Wiki, and with that what a key gives access to.
            _require_actor("notes:read", "notes:write")
            fields["wiki_group_id"] = _clean(wiki_group_id)
        if auto_wiki_compile:
            # The entries will tell what is in the notes and documents.
            _require_actor("notes:read", "knowledge:read")
        return _dump(
            await wiki_engine_service.update_wiki_config(db, actor, WikiConfigUpdate(**fields))
        )


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def get_memory_context(
    query: Annotated[
        str | None, Field(description="当前话题；额外召回相关记忆到 recalled")
    ] = None,
    limit_long: Annotated[int, Field(description="长期记忆条数，0~50")] = 15,
    limit_mid: Annotated[int, Field(description="中期记忆条数，0~50")] = 10,
    limit_short: Annotated[int, Field(description="短期记忆条数，0~50")] = 10,
) -> dict[str, Any]:
    """每次对话开始时调用：一次取回用户的长期偏好、中期与近期记忆，并可按话题召回相关记忆。"""
    actor = _require_actor("memories:read")
    async with _mcp_session() as db:
        by_tier: dict[str, list[MemoryOut]] = {}
        for tier, limit in (("long", limit_long), ("mid", limit_mid), ("short", limit_short)):
            clamped = max(0, min(limit, 50))
            by_tier[tier] = (
                await memories_service.list_memories(
                    db, actor.tenant_id, tier=tier, status_filter="active", limit=clamped
                )
                if clamped
                else []
            )

        accessed_ids = [m.id for items in by_tier.values() for m in items]
        returned_ids = set(accessed_ids)
        recalled_hits: list[dict[str, Any]] = []
        search_mode = None

        if topic := _clean(query):
            search_res = await search_service.unified_search(
                db,
                actor.tenant_id,
                SearchRequest(query=topic, scope="memories", limit=10),
            )
            search_mode = search_res.search_mode
            for h in search_res.hits:
                if h.id not in returned_ids:
                    recalled_hits.append(_dump(h))
                    accessed_ids.append(h.id)

        if accessed_ids:
            await memories_service.bump_memory_access(db, actor.tenant_id, accessed_ids)

        return {
            "long_term": [_dump(m) for m in by_tier["long"]],
            "mid_term": [_dump(m) for m in by_tier["mid"]],
            "short_term": [_dump(m) for m in by_tier["short"]],
            "recalled": recalled_hits,
            "search_mode": search_mode,
        }


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_memories(
    memory_id: Annotated[
        str | None, Field(description="传入则只返回该条详情，忽略其他条件")
    ] = None,
    tier: Annotated[
        Literal["short", "mid", "long"] | None, Field(description="记忆层级")
    ] = None,
    status: Annotated[
        Literal["active", "promoted", "archived"],
        Field(description="active 有效；promoted 已被提炼；archived 已归档"),
    ] = "active",
    min_importance: Annotated[int | None, Field(description="最低重要度 1~5")] = None,
    tag: Tag = None,
    q: Annotated[str | None, Field(description="内容 / 摘要 / 标签包含的文字")] = None,
    include_expired: Annotated[bool, Field(description="包含已过期")] = False,
    expired_only: Annotated[bool, Field(description="仅已过期（用于整理）")] = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """浏览、筛选记忆 memories 或查看单条详情与提炼溯源，用于整理记忆。对话开场用 get_memory_context，按语义找记忆用 unified_search。"""
    actor = _require_actor("memories:read")
    async with _mcp_session() as db:
        if single_id := _clean(memory_id):
            return _dump(await memories_service.get_memory(db, actor.tenant_id, single_id))

        page = await memories_service.list_memories_page(
            db,
            tenant_id=actor.tenant_id,
            tier=tier,
            status_filter=status,
            min_importance=min_importance,
            tag=tag,
            q=q,
            include_expired=include_expired,
            expired_only=expired_only,
            **_page_args(limit, offset),
        )
        return _dump(page)


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_memory(
    action: Annotated[
        Literal["create", "update", "promote", "delete", "restore"],
        Field(description="create 需 content；promote 需 source_memory_ids + tier；其余需 memory_id"),
    ],
    memory_id: Annotated[str | None, Field(description="记忆 id")] = None,
    source_memory_ids: Annotated[
        list[str] | None, Field(description="仅 promote：被提炼的记忆 id，一条或多条")
    ] = None,
    content: Annotated[
        str | None, Field(description="一条独立的事实或偏好；promote 合并多条时必填提炼后的内容")
    ] = None,
    summary: Annotated[str | None, Field(description="简短摘要")] = None,
    tier: Annotated[
        Literal["short", "mid", "long"] | None,
        Field(description="short 临时上下文（默认，7 天过期）；mid 阶段性；long 长期偏好与事实。promote 时为目标层级 mid / long"),
    ] = None,
    importance: Annotated[int | None, Field(description="重要度 1~5，默认 3")] = None,
    tags: Tags = None,
    status: Annotated[
        Literal["active", "promoted", "archived"] | None,
        Field(description="仅 update：archived 归档，active 重新启用"),
    ] = None,
    ttl_days: Annotated[int | None, Field(description="有效天数；0 不过期")] = None,
    linked_note_id: LinkedNoteId = None,
) -> dict[str, Any]:
    """记住 remember 用户的偏好、事实或上下文；也可更新、归档、删除、恢复记忆 memory，或将多条低层级记忆提炼合并升级（promote，保留溯源）。"""
    actor = _require_actor("memories:write")
    clamped = max(1, min(importance, 5)) if importance is not None else None
    async with _mcp_session(all_notes=True) as db:
        if action == "create":
            mem = await memories_service.create_memory(
                db,
                actor,
                MemoryCreate(
                    tier=tier or "short",
                    summary=summary,
                    content=_need(content, "新增记忆必须提供 content"),
                    importance=clamped or 3,
                    tags=tags or [],
                    ttl_days=ttl_days,
                    linked_note_id=_clean(linked_note_id),
                ),
            )
            return _dump(mem)

        if action == "promote":
            if not source_memory_ids:
                raise ToolError("action='promote' 必须提供 source_memory_ids")
            if tier not in ("mid", "long"):
                raise ToolError("action='promote' 必须提供目标层级 tier（mid 或 long）")
            result = await memories_service.promote_memories(
                db,
                actor,
                MemoryPromoteRequest(
                    source_memory_ids=source_memory_ids,
                    target_tier=tier,
                    content=content,
                    summary=summary,
                    importance=clamped,
                    tags=tags,
                    ttl_days=ttl_days,
                    linked_note_id=_clean(linked_note_id),
                ),
            )
            return _dump(result)

        memory_id = _need(memory_id, f"action='{action}' 必须提供 memory_id")

        if action == "update":
            fields = _given(
                content=content,
                summary=summary,
                tier=tier,
                importance=clamped,
                tags=tags,
                status=status,
                ttl_days=ttl_days,
            )
            if linked_note_id is not None:
                fields["linked_note_id"] = _clean(linked_note_id)
            return _dump(
                await memories_service.update_memory(db, actor, memory_id, MemoryUpdate(**fields))
            )

        if action == "restore":
            return await _restore(db, actor, "memory", memory_id)

        await memories_service.soft_delete_memory(db, actor, memory_id)
        return {"status": "soft_deleted", "memory_id": memory_id}


# ---------------------------------------------------------------------------
# Files, trash & collaboration (cross-module, guarded by each resource's own scope)
# ---------------------------------------------------------------------------

AttachableType = Literal["note", "todo", "task"]
ATTACHABLE: tuple[AttachableType, ...] = get_args(AttachableType)
FILE_RESOURCES: tuple[FileResourceType, ...] = get_args(FileResourceType)
# Internal bookkeeping an agent has no use for.
FILE_HIDDEN_FIELDS = {
    "tenant_id",
    "uploaded_by_user_id",
    "sha256",
    "storage_backend",
    "signed_url",
    "extension",
    "can_delete",
}




def _can_use_file(actor: ActorContext, module: str | None, access: note_ranges.Access) -> bool:
    """A file follows the record it belongs to; an unattached one needs access to every module
    that has attachments."""
    if module:
        return _can(actor, RESOURCE_SCOPE_FAMILY[module], access)
    return all(actor.has_scope(f"{RESOURCE_SCOPE_FAMILY[m]}:{access}") for m in ATTACHABLE)


async def _check_file(
    db: AsyncSession,
    actor: ActorContext,
    module: str | None,
    record_id: str | None,
    access: note_ranges.Access,
) -> None:
    if not _can_use_file(actor, module, access):
        modules = (module,) if module else ATTACHABLE
        for name in modules:
            _require_family(RESOURCE_SCOPE_FAMILY[name], access)
        raise ToolError(f"当前 API Key 缺少所需权限 Scope: notes:{access}")
    if module == "note" and record_id:
        await note_ranges.check_note(db, actor, record_id, access)


def _dump_file(file: FileAssetOut) -> dict[str, Any]:
    payload = file.model_dump(mode="json", exclude=FILE_HIDDEN_FIELDS)
    payload["download_url"] = f"{current_mcp_origin.get()}{file.download_url}"
    return payload


async def _file_resource_id(
    db: AsyncSession, actor: ActorContext, resource_type: FileResourceType, resource_id: str
) -> str:
    """Files are keyed by UUID, while agents may refer to tasks as MEOW-3."""
    if resource_type != "task":
        return resource_id
    return (await tasks_service.get_task(db, actor.tenant_id, resource_id)).id


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_files(
    file_id: Annotated[
        str | None, Field(description="传入则只返回该文件；小型文本文件附带内容 text_content")
    ] = None,
    resource_type: Annotated[
        FileResourceType | None, Field(description="仅该模块的文件；传 resource_id 时必填")
    ] = None,
    resource_id: Annotated[
        str | None, Field(description="列出该笔记 / 待办 / 任务的附件，或知识库文档的原文件；任务可用编号如 MEOW-3")
    ] = None,
    category: Annotated[
        FileCategory | None, Field(description="文件类型（未传 resource_id 时有效）")
    ] = None,
    q: Annotated[str | None, Field(description="文件名包含的文字（未传 resource_id 时有效）")] = None,
    limit: Annotated[int, Field(description="每页条数，最大 100")] = 20,
    offset: Offset = 0,
) -> dict[str, Any]:
    """查看附件 attachments、图片与文件：某条笔记 / 待办 / 任务的附件，或全部文件及占用空间；也可读取文本附件内容。download_url 可直接下载，15 分钟内有效。"""
    actor = _require_actor()
    readable = [
        r for r in FILE_RESOURCES if _can(actor, RESOURCE_SCOPE_FAMILY[r], "read")
    ]
    if not readable:
        raise ToolError("当前 API Key 缺少读取权限（需要 notes:read / wiki:read / todos:read / tasks:read / knowledge:read 之一）")
    if resource_type is not None:
        _require_family(RESOURCE_SCOPE_FAMILY[resource_type], "read")
    unattached = [None] if _can_use_file(actor, None, "read") else []

    async with _mcp_session() as db:
        if single_id := _clean(file_id):
            asset = await files_service.get_file_asset(db, actor, single_id)
            await _check_file(db, actor, asset.resource_type, asset.resource_id, "read")
            payload = _dump_file(asset)
            text = await files_service.read_small_text_file(db, single_id)
            if text is not None:
                payload["text_content"] = text
            return payload

        target_id = _clean(resource_id)
        if target_id is not None:
            if resource_type is None:
                raise ToolError("传 resource_id 时必须同时提供 resource_type")
            target_id = await _file_resource_id(db, actor, resource_type, target_id)
        page = await files_service.list_file_assets(
            db,
            actor,
            resource_type=resource_type,
            resource_id=target_id,
            category=category,
            q=q,
            limit=max(1, min(limit, 100)),
            offset=max(0, offset),
            visible_types=[*readable, *unattached],
        )
        return {
            **page.model_dump(mode="json", exclude={"items", "inline_images"}),
            "items": [_dump_file(f) for f in page.items],
            "inline_images": [_dump_file(f) for f in page.inline_images],
        }


def _decode_upload(text: str | None, base64: str | None) -> bytes:
    if (text is None) == (base64 is None):
        raise ToolError("text 与 base64 必须且只能提供一个")
    if text is not None:
        raw = text.encode("utf-8")
    else:
        encoded = "".join((base64 or "").split())
        if encoded.startswith("data:"):
            encoded = encoded.partition(",")[2]
        if len(encoded) > (MAX_INLINE_UPLOAD_BYTES * 4 // 3) + 16:
            raise ToolError(
                f"内联上传单次不能超过 {MAX_INLINE_UPLOAD_BYTES // 1024 // 1024} MB，更大文件（按账户等级上限）请改用 create_upload_url 获取直传链接"
            )
        try:
            raw = b64decode(encoded, validate=True)
        except ValueError as exc:
            raise ToolError("base64 内容无效") from exc
    if len(raw) > MAX_INLINE_UPLOAD_BYTES:
        raise ToolError(
            f"内联上传单次不能超过 {MAX_INLINE_UPLOAD_BYTES // 1024 // 1024} MB，更大文件（按账户等级上限）请改用 create_upload_url 获取直传链接"
        )
    return raw


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_file(
    action: Annotated[
        Literal["upload", "create_upload_url", "delete", "restore"],
        Field(
            description="upload / create_upload_url 需 resource_type + resource_id；delete / restore 需 file_id。"
            + INLINE_UPLOAD_HINT
        ),
    ],
    file_id: Annotated[str | None, Field(description="文件 id，见 list_files / list_trash")] = None,
    resource_type: Annotated[
        AttachableType | None,
        Field(description="上传时：附加到哪类对象。知识库文档用 manage_knowledge 上传"),
    ] = None,
    resource_id: Annotated[
        str | None, Field(description="上传时：笔记 / 待办 id，或任务 UUID / 编号如 MEOW-3")
    ] = None,
    filename: Annotated[
        str | None, Field(description="仅 upload：含扩展名的文件名，如 report.csv")
    ] = None,
    text: Annotated[str | None, Field(description="仅 upload：文本文件内容")] = None,
    base64: Annotated[str | None, Field(description="仅 upload：二进制文件的 Base64")] = None,
) -> dict[str, Any]:
    """给笔记、待办或任务上传附件 attachment / 图片，删除或恢复文件。create_upload_url 返回 15 分钟内有效的直传链接与 curl 命令，适合大文件。要在笔记正文显示图片，上传后用 manage_note 将 ![](content_url) 写入正文。"""
    async with _mcp_session(all_notes=True) as db:
        if action in ("delete", "restore"):
            actor = _require_actor()
            ref = _need(file_id, f"action='{action}' 必须提供 file_id")
            if action == "restore":
                asset = await db.get(FileAsset, ref)
                if asset is not None and asset.tenant_id == actor.tenant_id:
                    await _check_file(db, actor, asset.resource_type, asset.resource_id, "write")
                return await _restore(db, actor, "file", ref)
            file = await files_service.get_file_asset(db, actor, ref)
            await _check_file(db, actor, file.resource_type, file.resource_id, "write")
            await files_service.soft_delete_file_asset(db, actor, ref)
            return {"status": "soft_deleted", "file_id": ref}

        if resource_type is None:
            raise ToolError(f"action='{action}' 必须提供 resource_type")
        actor = _require_family(RESOURCE_SCOPE_FAMILY[resource_type], "write")
        target_id = await _file_resource_id(
            db,
            actor,
            resource_type,
            _need(resource_id, f"action='{action}' 必须提供 resource_id"),
        )
        await _check_file(db, actor, resource_type, target_id, "write")

        if action == "create_upload_url":
            page = await files_service.list_file_assets(
                db, actor, resource_type=resource_type, resource_id=target_id
            )
            ticket = create_upload_ticket(
                actor.api_key_id or "", resource_type, target_id, UPLOAD_URL_TTL
            )
            return {
                **_upload_link(f"/api/v1/files/upload-by-ticket?ticket={ticket}"),
                "max_file_mb": page.summary.max_file_mb,
            }

        raw = _decode_upload(text, base64)
        asset_out = await files_service.upload_file_asset(
            db,
            actor,
            UploadFile(
                BytesIO(raw),
                size=len(raw),
                filename=_need(filename, "action='upload' 必须提供 filename"),
            ),
            resource_type=resource_type,
            resource_id=target_id,
        )
        return _dump_file(asset_out)


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_trash(
    resource_type: Annotated[TrashResourceType | None, Field(description="仅该类型")] = None,
    q: Annotated[str | None, Field(description="标题包含的文字")] = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """查看回收站 trash 中已删除的内容（笔记、待办、任务、知识库与文档、记忆、附件、子任务、阶段、邀请码、Embedding 模型及各类容器），最近删除的在前。恢复时将 id 传给对应 manage_* 工具的 restore 操作。"""
    actor = _require_actor()

    def visible(item: TrashItemOut) -> bool:
        if item.resource_type == "file":
            module = item.extra.get("module")
            return _can_use_file(actor, str(module) if module else None, "read")
        return _can(actor, RESOURCE_SCOPE_FAMILY[item.resource_type], "read")

    if not any(_can(actor, family, "read") for family in RESOURCE_SCOPE_FAMILY.values()):
        raise ToolError("当前 API Key 缺少读取权限")
    if resource_type is not None and resource_type != "file":
        _require_family(RESOURCE_SCOPE_FAMILY[resource_type], "read")
    needle = (_clean(q) or "").lower()
    async with _mcp_session() as db:
        items = [
            item
            for item in await trash_service.list_trash(db, actor.tenant_id)
            if resource_type in (None, item.resource_type)
            and visible(item)
            and needle in item.title.lower()
        ]
    page = _page_args(limit, offset)
    end = page["offset"] + page["limit"]
    return {
        "items": [_dump(item) for item in items[page["offset"] : end]],
        "total": len(items),
        **page,
        "has_more": end < len(items),
    }


async def _collab_resource_id(
    db: AsyncSession, actor: ActorContext, resource_type: ShareableResourceType, resource_id: str
) -> str:
    """Collaborators are keyed by UUID, while agents may refer to projects by key."""
    if resource_type != "task_project":
        return resource_id
    project, _ = await friends_service.resolve_task_project_access(
        db, actor.tenant_id, resource_id
    )
    return project.id


async def _find_user_id(db: AsyncSession, actor: ActorContext, ref: str | None) -> str:
    """Accept a user id, "me", an 8-digit public id or an exact email."""
    cleaned = _need(ref, "必须提供 user")
    if cleaned == "me":
        return actor.tenant_id
    if "@" not in cleaned and not (cleaned.isdigit() and len(cleaned) == 8):
        return cleaned
    found = await friends_service.search_user_for_friend(db, actor.tenant_id, cleaned)
    if found.user is None:
        raise ToolError(f"未找到用户「{cleaned}」")
    return found.user.id


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def list_people(
    resource_type: Annotated[
        ShareableResourceType | None, Field(description="查看该类对象的成员；与 resource_id 同传")
    ] = None,
    resource_id: Annotated[
        str | None, Field(description="笔记 / 分组 / 清单 id，或计划 UUID / Key 如 MEOW")
    ] = None,
    lookup: Annotated[
        str | None, Field(description="按 8 位用户 ID 或完整邮箱精确查找用户及好友关系")
    ] = None,
) -> dict[str, Any]:
    """查人：不传参数列出好友 friends 与好友申请；传 resource_type + resource_id 列出该对象的所有者与协作成员 collaborators（即可指派的负责人 assignee）及角色。"""
    actor = _require_actor()
    target_id = _clean(resource_id)
    if (resource_type is None) != (target_id is None):
        raise ToolError("resource_type 与 resource_id 必须同时提供")
    async with _mcp_session() as db:
        if resource_type is not None and target_id is not None:
            _require_family(RESOURCE_SCOPE_FAMILY[resource_type], "read")
            target_id = await _collab_resource_id(db, actor, resource_type, target_id)
            return _dump(
                await friends_service.list_resource_collaborators(
                    db, actor.tenant_id, resource_type, target_id
                )
            )

        _require_actor("friends:read")
        if needle := _clean(lookup):
            return _dump(await friends_service.search_user_for_friend(db, actor.tenant_id, needle))
        friends = await friends_service.list_friends(db, actor.tenant_id)
        requests = await friends_service.list_friend_requests(db, actor.tenant_id)
        return {
            "friends": [_dump(f) for f in friends],
            "pending_requests": [_dump(r) for r in requests if r.status == "pending"],
        }


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_friend(
    action: Annotated[
        Literal["request", "accept", "reject", "cancel", "set_remark", "remove"],
        Field(
            description="request / set_remark / remove 需 user；accept / reject 收到的申请、cancel 发出的申请需 request_id"
        ),
    ],
    user: Annotated[str | None, Field(description="用户 id、8 位用户 ID 或完整邮箱")] = None,
    request_id: Annotated[str | None, Field(description="好友申请 id，见 list_people")] = None,
    message: Annotated[str | None, Field(description="仅 request：附言")] = None,
    remark: Annotated[str | None, Field(description="仅 set_remark：备注名；\"\" 清除")] = None,
) -> dict[str, Any]:
    """管理好友关系 friend：发送、同意、拒绝、撤回好友申请，修改备注，解除好友（会同时取消双方全部共享与指派）。"""
    actor = _require_actor("friends:write")
    async with _mcp_session(all_notes=True) as db:
        if action in ("accept", "reject", "cancel"):
            ref = _need(request_id, f"action='{action}' 必须提供 request_id")
            return _dump(await friends_service.respond_friend_request(db, actor, ref, action))

        user_id = await _find_user_id(db, actor, user)
        if action == "request":
            data = FriendRequestCreate(target_user_id=user_id, message=message)
            return _dump(
                await friends_service.send_friend_request(
                    db, actor, data.target_user_id, data.message
                )
            )
        if action == "set_remark":
            if remark is None:
                raise ToolError("action='set_remark' 必须提供 remark")
            return _dump(
                await friends_service.update_friend_remark(
                    db, actor, user_id, FriendRemarkUpdate(remark=remark).remark
                )
            )
        await friends_service.remove_friend(db, actor, user_id)
        return {"status": "removed", "user_id": user_id}


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_collaborator(
    action: Annotated[
        Literal["set", "remove"],
        Field(description="set 邀请或修改角色；remove 移除成员，user=\"me\" 则退出他人的共享"),
    ],
    resource_type: Annotated[ShareableResourceType, Field(description="共享对象类型")],
    resource_id: Annotated[
        str, Field(description="笔记 / 分组 / 清单 id，或计划 UUID / Key 如 MEOW")
    ],
    user: Annotated[str, Field(description="好友的用户 id、8 位用户 ID 或邮箱；\"me\" 为自己")],
    role: Annotated[
        CollaboratorRole, Field(description="仅 set：editor 可编辑，viewer 只读")
    ] = "editor",
) -> dict[str, Any]:
    """与好友共享 share 笔记、笔记分组、待办清单或计划：邀请协作者 collaborator、调整权限、移除成员或退出协作。单条待办 / 任务通过其清单 / 计划共享。"""
    actor = _require_actor("friends:write")
    _require_family(RESOURCE_SCOPE_FAMILY[resource_type], "write")
    async with _mcp_session(all_notes=True) as db:
        target_id = await _collab_resource_id(
            db, actor, resource_type, _need(resource_id, "必须提供 resource_id")
        )
        if resource_type == "note":
            await note_ranges.check_note(db, actor, target_id, "write")
        elif resource_type == "note_group":
            await note_ranges.check_folder(db, actor, target_id, "write", whole=True)
        user_id = await _find_user_id(db, actor, user)
        if action == "set":
            return _dump(
                await friends_service.upsert_resource_collaborator(
                    db, actor, resource_type, target_id, user_id, role
                )
            )
        await friends_service.remove_resource_collaborator(
            db, actor, resource_type, target_id, user_id
        )
        return {"status": "removed", "resource_id": target_id, "user_id": user_id}


# ---------------------------------------------------------------------------
# Account & platform administration
# ---------------------------------------------------------------------------


async def _load_user(db: AsyncSession, actor: ActorContext) -> User:
    user = await db.get(User, actor.tenant_id)
    if user is None:
        raise ToolError("用户不存在")
    return user


async def _require_superadmin(db: AsyncSession, actor: ActorContext) -> None:
    if not (await _load_user(db, actor)).is_superadmin:
        raise ToolError("仅超级管理员可执行此操作")


@mcp_server.tool(annotations=READ_ONLY_ANNOTATIONS)
async def query_account(
    section: Annotated[
        Literal[
            "profile", "audit_logs", "embedding", "llm", "web_search", "mcp_keys", "users", "invite_codes"
        ],
        Field(
            description="profile 用户信息与存储用量；audit_logs 操作日志；embedding 语义检索模型；llm 内置对话大模型配置；web_search 联网搜索服务，built_in 表示当前大模型自带联网；mcp_keys 已签发的 API Key；users 平台用户、invite_codes 注册邀请码及是否开放注册（仅超级管理员）"
        ),
    ] = "profile",
    actor_type: Annotated[
        Literal["user", "mcp"] | None,
        Field(description="仅 audit_logs：user 人工操作，mcp AI 操作"),
    ] = None,
    q: Annotated[
        str | None,
        Field(description="users：用户名 / 昵称 / 邮箱 / 用户 ID 包含的文字；invite_codes：邀请码或备注"),
    ] = None,
    status: Annotated[
        InviteCodeStatus | None,
        Field(description="仅 invite_codes：active 可用，used_up 次数用完，expired 已过期"),
    ] = None,
    level: Annotated[int | None, Field(description="仅 users：用户等级 1~6")] = None,
    limit: Annotated[int, Field(description="audit_logs / users / invite_codes 每页条数，最大 100")] = 20,
    offset: Offset = 0,
) -> dict[str, Any]:
    """查看账户 account：个人资料、存储空间 storage、操作审计日志 audit log、语义检索 embedding 配置、API Key 列表；超级管理员还可查看平台用户与邀请码。"""
    actor = _require_actor("account:read")
    page = {"limit": max(1, min(limit, 100)), "offset": max(0, offset)}
    async with _mcp_session(all_notes=True) as db:
        if section == "profile":
            user = await _load_user(db, actor)
            return {
                **_dump(await account_service.build_user_out(db, user)),
                "storage": _dump(await account_service.get_user_storage(db, user)),
            }
        if section == "audit_logs":
            return _dump(
                await audit_service.list_audit_logs_page(
                    db, actor.tenant_id, actor_type=actor_type, **page
                )
            )
        if section == "embedding":
            return _dump(await embedding_service.get_embedding_overview(db, actor.tenant_id))
        if section == "llm":
            return _dump(await llm_service.get_llm_overview(db, actor.tenant_id))
        if section == "web_search":
            return _dump(await web_search_service.get_overview(db, actor.tenant_id))
        if section == "mcp_keys":
            keys = await mcp_keys_service.list_mcp_keys(db, actor.tenant_id)
            # Raw keys stay out: reading one would hand over scopes this key does not have.
            return {"keys": [k.model_dump(mode="json", exclude={"raw_key"}) for k in keys]}

        await _require_superadmin(db, actor)
        if section == "users":
            return _dump(await admin_service.list_platform_users(db, q=q, level=level, **page))
        return _dump(
            await invite_codes_service.list_invite_codes(db, q=q, status_filter=status, **page)
        )


@mcp_server.tool(annotations=WRITE_MUTATION_ANNOTATIONS)
async def manage_account(
    action: Annotated[
        Literal[
            "update_profile",
            "change_password",
            "add_embedding_model",
            "update_embedding_model",
            "delete_embedding_model",
            "restore_embedding_model",
            "use_embedding_model",
            "test_embedding_model",
            "fetch_embedding_models",
            "reindex_embedding",
            "add_llm_model",
            "update_llm_model",
            "delete_llm_model",
            "use_llm_model",
            "test_llm_model",
            "fetch_llm_models",
            "set_web_search",
            "test_web_search",
            "delete_web_search",
            "create_mcp_key",
            "delete_mcp_key",
            "create_invite_codes",
            "update_invite_code",
            "delete_invite_code",
            "restore_invite_code",
            "set_open_registration",
            "set_user_level",
        ],
        Field(
            description="*_embedding_model 语义检索模型，切换或更新后需 reindex_embedding，旧向量不通用；*_llm_model 内置大模型，删除后不可恢复；*_web_search 联网搜索服务，用于没有自带联网的大模型；*_invite_code(s)、set_open_registration 与 set_user_level 仅超级管理员"
        ),
    ],
    nickname: Annotated[str | None, Field(description="update_profile：昵称；\"\" 清除")] = None,
    avatar: Annotated[
        str | None, Field(description="update_profile：头像预设名，如 lilac / ginger / panda")
    ] = None,
    current_password: Annotated[str | None, Field(description="change_password：当前密码")] = None,
    new_password: Annotated[
        str | None, Field(description="change_password：新密码，至少 6 位")
    ] = None,
    embedding_model_id: Annotated[
        str | None,
        Field(
            description="*_embedding_model 与 *_llm_model 的模型配置 id，见 query_account(section='embedding' / 'llm')；update / delete / restore / use 必填，use 时 \"\" 为关闭；test 时可省略"
        ),
    ] = None,
    provider: Annotated[
        Literal[LlmProvider, WebSearchProvider] | None,
        Field(
            description="*_embedding_model / *_llm_model：openrouter / openai / anthropic / deepseek / zhipu / kimi / volcengine / bailian / custom（*_embedding_model 仅 openrouter / bailian / custom）；set / test_web_search：tavily / exa / querit / firecrawl"
        ),
    ] = None,
    base_url: Annotated[
        str | None,
        Field(
            description="*_embedding_model / *_llm_model：custom 必填，如 https://example.com/v1；bailian 新加坡填 https://dashscope-intl.aliyuncs.com/compatible-mode/v1，默认北京"
        ),
    ] = None,
    embedding_api_key: Annotated[
        str | None,
        Field(
            description="*_embedding_model / *_llm_model / set 与 test_web_search：服务商密钥；更新时省略则沿用，更换服务商或地址时必填"
        ),
    ] = None,
    model: Annotated[
        str | None,
        Field(description="*_embedding_model / *_llm_model：服务商的模型名，可用 fetch_embedding_models / fetch_llm_models 查询"),
    ] = None,
    dimensions: Annotated[
        int | None, Field(description="*_embedding_model：向量维度；0 使用模型默认")
    ] = None,
    key_name: Annotated[str | None, Field(description="create_mcp_key：名称")] = None,
    scopes: Annotated[
        list[McpScope] | None,
        Field(description="create_mcp_key：权限，不能超出当前 Key；省略则与当前 Key 相同"),
    ] = None,
    expires_in_days: Annotated[
        int | None,
        Field(
            description="有效天数，从现在算起。create_mcp_key：不能晚于当前 Key；create_invite_codes：省略为永久；update_invite_code：0 改为永久"
        ),
    ] = None,
    key_id: Annotated[str | None, Field(description="delete_mcp_key：API Key 的 id")] = None,
    invite_code_id: Annotated[
        str | None, Field(description="update / delete / restore_invite_code：邀请码的 id（不是码本身）")
    ] = None,
    invite_code_ids: Annotated[
        list[str] | None, Field(description="delete_invite_code：批量删除时代替 invite_code_id，最多 1000 个 id")
    ] = None,
    count: Annotated[
        int, Field(description="create_invite_codes：生成个数，最大 100；以下限制对每个码分别生效")
    ] = 1,
    max_uses: Annotated[
        int | None, Field(description="*_invite_code(s)：每个码可注册的人数；省略为不限，更新时 0 改为不限")
    ] = None,
    note: Annotated[
        str | None, Field(description="*_invite_code(s)：备注，如发给谁；更新时 \"\" 清除")
    ] = None,
    open_registration: Annotated[
        bool | None,
        Field(description="set_open_registration：true 任何人无需邀请码即可注册，false 只能凭邀请码注册"),
    ] = None,
    user_id: Annotated[str | None, Field(description="set_user_level：目标用户 id")] = None,
    level: Annotated[int | None, Field(description="set_user_level：等级 1~6")] = None,
) -> dict[str, Any]:
    """修改账户 account 设置：昵称头像、登录密码 password、语义检索 embedding 模型（添加 / 切换 / 测试 / 重建索引）、内置大模型 LLM、联网搜索服务、签发或删除 API Key（删除后立即失效且不可恢复）；超级管理员还可批量创建、修改、删除邀请码 invite code，开放或关闭注册，调整用户等级。"""
    actor = _require_actor("account:write")
    async with _mcp_session(all_notes=True) as db:
        if action == "update_profile":
            user = await _load_user(db, actor)
            data = ProfileUpdateRequest(
                nickname=_clean(nickname) if nickname is not None else user.nickname,
                avatar=avatar or user.avatar,  # type: ignore[arg-type]
            )
            return _dump(await account_service.update_profile(db, actor, user, data))

        if action == "change_password":
            passwords = PasswordChangeRequest(
                current_password=current_password or "", new_password=new_password or ""
            )
            await account_service.change_password(
                db, actor, await _load_user(db, actor), passwords
            )
            return {"status": "password_changed"}

        if action.endswith("_embedding_model"):
            ref = _clean(embedding_model_id)
            if action == "use_embedding_model":
                if embedding_model_id is None:
                    raise ToolError("action='use_embedding_model' 必须提供 embedding_model_id")
                await embedding_service.use_embedding_model(db, actor, ref)
                return _dump(await embedding_service.get_embedding_overview(db, actor.tenant_id))
            if action not in ("add_embedding_model", "test_embedding_model"):
                ref = _need(embedding_model_id, f"action='{action}' 必须提供 embedding_model_id")
            if action == "delete_embedding_model":
                await embedding_service.delete_embedding_model(db, actor, ref)
                return {"status": "deleted", "embedding_model_id": ref}
            if action == "restore_embedding_model":
                return await _restore(db, actor, "embedding_model", ref)

            # Updates and tests start from the saved model, so only changes have to be passed.
            overview = await embedding_service.get_embedding_overview(db, actor.tenant_id)
            saved = next((m for m in overview.models if m.id == ref), None)
            if action != "add_embedding_model" and ref and saved is None:
                raise ToolError("Embedding 模型不存在")
            same_provider = saved is not None and provider in (None, saved.provider)
            if dimensions is None and saved is not None and _clean(model) in (None, saved.model):
                dimensions = saved.dimensions
            fields = {
                "provider": provider or (saved.provider if saved else None),
                "base_url": _clean(base_url) or (saved.base_url if same_provider else None),
                "api_key": embedding_api_key,
                "model": _clean(model) or (saved.model if saved else None),
                "dimensions": dimensions or None,
            }
            if not fields["provider"] or not fields["model"]:
                raise ToolError(f"action='{action}' 必须提供 provider 和 model")
            if action == "test_embedding_model":
                return _dump(
                    await embedding_service.test_embedding_model(
                        db, actor.tenant_id, EmbeddingModelTest(**fields, model_id=ref)
                    )
                )
            data = EmbeddingModelIn(**fields)
            if action == "add_embedding_model":
                return _dump(await embedding_service.create_embedding_model(db, actor, data))
            return _dump(await embedding_service.update_embedding_model(db, actor, ref, data))

        if action == "reindex_embedding":
            return _dump(await embedding_service.reindex_tenant_embeddings(db, actor.tenant_id))

        if action == "fetch_embedding_models":
            ref = _clean(embedding_model_id)
            overview = await embedding_service.get_embedding_overview(db, actor.tenant_id)
            saved = next((m for m in overview.models if m.id == ref), None)
            same_provider = saved is not None and provider in (None, saved.provider)
            resolved_provider = provider or (saved.provider if saved else None)
            if not resolved_provider:
                raise ToolError("action='fetch_embedding_models' 必须提供 provider")
            return _dump(
                await embedding_service.fetch_remote_embedding_models(
                    db,
                    actor.tenant_id,
                    EmbeddingRemoteModelsRequest(
                        model_id=ref,
                        provider=resolved_provider,
                        base_url=_clean(base_url) or (saved.base_url if same_provider else None),
                        api_key=embedding_api_key,
                    ),
                )
            )

        if action == "fetch_llm_models":
            ref = _clean(embedding_model_id)
            overview = await llm_service.get_llm_overview(db, actor.tenant_id)
            saved = next((m for m in overview.models if m.id == ref), None)
            same_provider = saved is not None and provider in (None, saved.provider)
            resolved_provider = provider or (saved.provider if saved else None)
            if not resolved_provider:
                raise ToolError("action='fetch_llm_models' 必须提供 provider")
            return _dump(
                await llm_service.fetch_remote_llm_models(
                    db,
                    actor.tenant_id,
                    LlmRemoteModelsRequest(
                        model_id=ref,
                        provider=resolved_provider,
                        base_url=_clean(base_url) or (saved.base_url if same_provider else None),
                        api_key=embedding_api_key,
                    ),
                )
            )

        if action == "delete_web_search":
            await web_search_service.delete_config(db, actor)
            return {"status": "deleted"}
        if action in ("set_web_search", "test_web_search"):
            if provider not in get_args(WebSearchProvider):
                raise ToolError(f"action='{action}' 必须提供 provider：tavily / exa / querit / firecrawl")
            data = WebSearchIn(provider=provider, api_key=embedding_api_key)
            if action == "test_web_search":
                return _dump(await web_search_service.test_config(db, actor.tenant_id, data))
            return _dump(await web_search_service.save_config(db, actor, data))

        if action.endswith("_llm_model"):
            ref = _clean(embedding_model_id)
            if action == "use_llm_model":
                if embedding_model_id is None:
                    raise ToolError("action='use_llm_model' 必须提供 embedding_model_id")
                await llm_service.use_llm_model(db, actor, ref)
                return _dump(await llm_service.get_llm_overview(db, actor.tenant_id))
            if action not in ("add_llm_model", "test_llm_model"):
                ref = _need(embedding_model_id, f"action='{action}' 必须提供 embedding_model_id")
            if action == "delete_llm_model":
                await llm_service.delete_llm_model(db, actor, ref)
                return {"status": "deleted", "llm_model_id": ref}

            overview = await llm_service.get_llm_overview(db, actor.tenant_id)
            saved = next((m for m in overview.models if m.id == ref), None)
            if action != "add_llm_model" and ref and saved is None:
                raise ToolError("AI 大模型配置不存在")
            same_provider = saved is not None and provider in (None, saved.provider)
            fields = {
                "provider": provider or (saved.provider if saved else None),
                "base_url": _clean(base_url) or (saved.base_url if same_provider else None),
                "api_key": embedding_api_key,
                "model": _clean(model) or (saved.model if saved else None),
                "temperature": saved.temperature if saved else None,
                "top_p": saved.top_p if saved else None,
                "max_tokens": saved.max_tokens if saved else None,
                "timeout_seconds": saved.timeout_seconds if saved else None,
                "context_length": saved.context_length if saved else None,
            }
            if not fields["provider"] or not fields["model"]:
                raise ToolError(f"action='{action}' 必须提供 provider 和 model")
            if action == "test_llm_model":
                return _dump(
                    await llm_service.test_llm_model(
                        db, actor.tenant_id, LlmModelTest(**fields, model_id=ref)
                    )
                )
            data = LlmModelIn(**fields)
            if action == "add_llm_model":
                return _dump(await llm_service.create_llm_model(db, actor, data))
            return _dump(await llm_service.update_llm_model(db, actor, ref, data))

        if action == "create_mcp_key":
            requested = scopes or [s for s in VALID_MCP_SCOPES if actor.has_scope(s)]
            key = McpApiKeyCreate(
                name=_need(key_name, "action='create_mcp_key' 必须提供 key_name"),
                scopes=requested,  # type: ignore[arg-type]
                expires_in_days=expires_in_days,
            )
            return _dump(await mcp_keys_service.create_mcp_key(db, actor, key))

        if action == "delete_mcp_key":
            ref = _need(key_id, "action='delete_mcp_key' 必须提供 key_id")
            await mcp_keys_service.revoke_mcp_key(db, actor, ref)
            return {"status": "deleted", "key_id": ref}

        await _require_superadmin(db, actor)
        if action == "set_open_registration":
            if open_registration is None:
                raise ToolError("action='set_open_registration' 必须提供 open_registration")
            return _dump(
                await invite_codes_service.update_registration(
                    db, actor, RegistrationSettings(open_registration=open_registration)
                )
            )
        if action == "create_invite_codes":
            created = await invite_codes_service.create_invite_codes(
                db,
                actor,
                InviteCodesCreate(
                    count=count, max_uses=max_uses, expires_in_days=expires_in_days, note=note
                ),
            )
            return {"items": [_dump(code) for code in created]}
        if action == "delete_invite_code" and invite_code_ids:
            batch = InviteCodesDelete(ids=invite_code_ids)
            deleted = await invite_codes_service.delete_invite_codes(db, actor, batch.ids)
            return {"status": "deleted", "deleted": deleted}
        if action.endswith("_invite_code"):
            code_id = _need(invite_code_id, f"action='{action}' 必须提供 invite_code_id")
            if action == "delete_invite_code":
                await invite_codes_service.delete_invite_code(db, actor, code_id)
                return {"status": "deleted", "invite_code_id": code_id}
            if action == "restore_invite_code":
                return await _restore(db, actor, "invite_code", code_id)
            changes = _given(max_uses=max_uses, expires_in_days=expires_in_days, note=note)
            limits = {name: value or None for name, value in changes.items()}
            return _dump(
                await invite_codes_service.update_invite_code(
                    db, actor, code_id, InviteCodeUpdate(**limits)
                )
            )
        if level is None:
            raise ToolError("action='set_user_level' 必须提供 level")
        return _dump(
            await admin_service.update_user_level(
                db,
                actor,
                _need(user_id, "action='set_user_level' 必须提供 user_id"),
                AdminUserLevelUpdate(level=level),
            )
        )


# ---------------------------------------------------------------------------
# MCP Resources (5 resources, dynamically filtered by API Key scopes)
# ---------------------------------------------------------------------------


@mcp_server.resource("meow://notes/tree")
async def resource_notes_tree() -> str:
    """当前账户的完整轻量笔记目录树（分组树与全部笔记的 id / group_id / title）。"""
    actor = _require_family("notes", "read")
    async with _mcp_session() as db:
        tree = await notes_service.get_note_tree(db, actor.tenant_id)
        return json.dumps(tree.model_dump(mode="json"), ensure_ascii=False, indent=2)


@mcp_server.resource("meow://wiki/schema")
async def resource_wiki_schema() -> str:
    """当前账户的 LLM Wiki 根目录、双链/溯源语法约定与自定义编纂规范。"""
    actor = _require_actor("wiki:read")
    async with _mcp_session() as db:
        cfg = await wiki_engine_service.get_wiki_config(db, actor.tenant_id)
        return json.dumps(cfg.model_dump(mode="json"), ensure_ascii=False, indent=2)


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
    """当前账户全部计划及首个活跃计划的完整看板阶段概览。"""
    actor = _require_actor("tasks:read")
    async with _mcp_session() as db:
        projects = await tasks_service.list_projects(db, actor.tenant_id)
        active = next((p for p in projects if not p.archived_at), None)
        active_board = (
            await tasks_service.get_project_board(db, actor.tenant_id, active.id)
            if active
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


def _request_origin(request: Request) -> str:
    """Origin the caller used, honouring a reverse proxy. Only echoed back to that same caller."""
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    host = request.headers.get("x-forwarded-host", "").split(",")[0].strip()
    return f"{proto or request.url.scheme}://{host or request.url.netloc}"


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
        origin_token = current_mcp_origin.set(_request_origin(Request(scope)))
        try:
            await self.inner_app(scope, receive, send)
        finally:
            current_mcp_origin.reset(origin_token)
            current_mcp_actor.reset(token)


def build_mcp_asgi_app() -> ASGIApp:
    starlette_mcp = mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return McpBearerAuthASGI(starlette_mcp)
