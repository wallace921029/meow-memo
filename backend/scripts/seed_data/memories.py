"""Seed memories: every tier / status / source combination plus promotion chains."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from .specs import MemorySpec, d

# MCP key labels used for AI-written seed items (no real API key is created).
MCP_CURSOR = "Cursor"
MCP_CLAUDE = "Claude Desktop"


@dataclass
class Promotion:
    """One `promote_memories` call; sources are MemorySpec / Promotion keys."""

    key: str
    sources: list[str]
    target_tier: str
    content: str
    created: timedelta
    importance: int = 3
    tags: list[str] = field(default_factory=list)
    summary: str | None = None
    source: str | None = None
    linked: str | None = None
    accesses: int = 0


SPECS: list[MemorySpec] = [
    # ---- long: evergreen preferences / core rules, written directly -------------------------------
    MemorySpec(
        key="la2",
        tier="long",
        importance=5,
        summary="Meow Memo 核心约定：1 账号 = 1 租户",
        content=(
            "Meow Memo 中每个账号即一个独立租户（tenant_id == user.id），所有业务表查询必须附带 "
            "tenant_id 条件；MCP 写操作必须记录审计日志，删除一律软删除进回收站。"
        ),
        tags=["project:meow-memo"],
        created=d(28),
        accesses=2,
    ),
    MemorySpec(
        key="la3",
        tier="long",
        importance=3,
        summary="周报写作风格：结论先行，固定三段式",
        content=(
            "用户的周报习惯：开头一句话总结，正文分「本周完成 / 下周计划 / 风险与需要的支持」三段，"
            "条目以动词开头，整体控制在 300 字以内。"
        ),
        tags=["preference", "writing"],
        linked="weekly-1221",
        source=MCP_CURSOR,
        created=d(14),
        accesses=1,
    ),
    # ---- mid: project background & decisions --------------------------------------------------------
    MemorySpec(
        key="ma2",
        tier="mid",
        importance=4,
        summary="Meow Memo v1 范围：不做团队协作与实时协同",
        content=(
            "v1 明确非目标：团队 / 组织协作与成员邀请、内置 LLM 定时总结、块级富文本编辑器、"
            "实时多人协同。记忆提炼由用户手动或外部 Agent 通过 MCP 触发。"
        ),
        tags=["project:meow-memo"],
        linked="scope",
        created=d(27),
        accesses=1,
    ),
    MemorySpec(
        key="ma3",
        tier="mid",
        importance=4,
        summary="当前迭代（12 月下旬）：MCP 鉴权与审计日志联调",
        content=(
            "12 月迭代重点：MCP Streamable HTTP 鉴权、精细权限 Scope 校验、审计日志页面联调。"
            "剩余事项：导出 ZIP 中文文件名回归测试、manage_memory(promote) 多条合并测试。"
        ),
        tags=["project:meow-memo", "sprint"],
        linked="weekly-1221",
        created=d(8),
        accesses=2,
    ),
    MemorySpec(
        key="ma4",
        tier="mid",
        importance=4,
        summary="外包项目 X：接口鉴权采用 JWT，access 60 分钟 / refresh 14 天",
        content=(
            "外包项目 X 的接口使用 JWT 鉴权，access_token 有效期 60 分钟、refresh_token 14 天；"
            "订单金额单位为「分」，退款接口需要 Idempotency-Key 头。"
        ),
        tags=["project:client-x"],
        linked="client-api",
        source=MCP_CURSOR,
        created=d(18),
    ),
    MemorySpec(
        key="ma5",
        tier="mid",
        importance=3,
        summary="外包项目 X：每周五 17:00 前提交周报",
        content="外包项目 X 需要在每周五 17:00 前把周报发给张经理；周五 18:00 后不发版。",
        tags=["project:client-x", "workflow"],
        created=d(17),
    ),
    MemorySpec(
        key="ma6",
        tier="mid",
        importance=3,
        summary="读书计划：《DDIA》读到第 6 章",
        content="《设计数据密集型应用》已读完第 5～6 章（复制与分区），下周写第 5～9 章总结，重点补「事务」一章。",
        tags=["reading"],
        linked="ddia",
        created=d(4),
    ),
    MemorySpec(
        key="ma7",
        tier="mid",
        importance=3,
        summary="用户正在实践卡片笔记法",
        content=(
            "用户正在实践卡片笔记法：新笔记先进 Inbox，每周日整理到「工作 / 学习 / 生活」分组；"
            "读书笔记先写文献笔记，再沉淀为永久笔记。"
        ),
        tags=["learning"],
        linked="smart-notes",
        source=MCP_CLAUDE,
        created=d(9),
        accesses=1,
    ),
    MemorySpec(
        key="ma8",
        tier="mid",
        importance=3,
        summary="数据库选型倾向",
        content="新项目优先 PostgreSQL，单机小工具用 SQLite（WAL 模式）；不倾向在 ORM 之外再引入迁移工具。",
        tags=["preference", "database"],
        source=MCP_CURSOR,
        created=d(15),
    ),
    MemorySpec(
        key="ma9",
        tier="mid",
        importance=2,
        summary="已废弃：v0 原型采用 Express + lowdb",
        content="v0 原型曾使用 Express + lowdb 存储笔记，因缺少事务与迁移能力，v1 改为 FastAPI + SQLAlchemy（可切换 SQLite / PostgreSQL）。",
        tags=["project:meow-memo"],
        created=d(30),
        edited=d(12),
        archived=True,
    ),
    # ---- short: active task context ---------------------------------------------------------------
    MemorySpec(
        key="sh1",
        importance=3,
        content="今天修一下 dev.sh 的端口检查：部分机器没有 lsof，需要回退到 fuser 或 ss。",
        tags=["todo", "dev-env"],
        created=d(0, 7),
    ),
    MemorySpec(
        key="sh2",
        importance=4,
        content="明天 10:00 与产品对齐「记忆提炼」弹窗交互，记得带线框图。",
        tags=["todo", "meeting"],
        created=d(1),
        accesses=1,
    ),
    MemorySpec(
        key="sh3",
        importance=3,
        content="待查：SQLite 下 DateTime(timezone=True) 读回为 naive datetime，确认 ensure_utc 覆盖所有出口。",
        tags=["todo", "bug"],
        created=d(2),
    ),
    MemorySpec(
        key="sh4",
        importance=2,
        content="周报里要补上 MCP 审计日志的联调结果。",
        tags=["todo", "周报"],
        created=d(0, 12),
    ),
    MemorySpec(
        key="sh5",
        importance=3,
        content="今晚先备份 backend/data/meow_memo.db，再测试 alembic 迁移。",
        tags=["todo", "database"],
        created=d(1),
        expires_at=d(1, 6),  # expires in ~6 hours
    ),
    MemorySpec(
        key="sh6",
        importance=2,
        content="用户提到下周三下午请假半天去办证件。",
        tags=["日程"],
        source=MCP_CLAUDE,
        created=d(2),
    ),
    MemorySpec(
        key="sh7",
        importance=2,
        content="图书馆借的《DDIA》1 月 5 日到期，记得续借或归还。",
        tags=["life", "reading"],
        ttl_days=10,
        created=d(3),
    ),
    MemorySpec(
        key="sh8",
        importance=2,
        content="临时上下文：用户正在把 CORS_ORIGINS 改成高位端口 28418。",
        tags=["context", "dev-env"],
        source=MCP_CURSOR,
        created=d(0, 2),
        accesses=1,
    ),
    # ---- short: already expired (status stays "active", shows up in「已过期」) --------------------
    MemorySpec(
        key="se1",
        importance=2,
        content="上周提醒：给旧笔记本清灰、换硅脂。",
        tags=["todo", "life"],
        created=d(9),
    ),
    MemorySpec(
        key="se2",
        importance=1,
        content="双 12 活动的云服务器优惠券 12 月 15 日到期。",
        tags=["life"],
        created=d(21),
    ),
    MemorySpec(
        key="se3",
        importance=3,
        content="调试上下文：前端 28418 端口访问 /mcp 出现 CORS 报错，待确认 Vite 代理配置。",
        tags=["context", "bug"],
        source=MCP_CLAUDE,
        created=d(6),
        expires_at=d(5, 19),  # expired ~5 hours ago
    ),
    # ---- short: in trash --------------------------------------------------------------------------
    MemorySpec(
        key="st1",
        importance=1,
        content="误记：把周四的评审会记成了周三。",
        tags=["日程"],
        created=d(5),
        edited=d(4),
        trashed=True,
    ),
    # ---- short: sources of the promotion chains below ---------------------------------------------
    MemorySpec(
        key="sa1",
        importance=4,
        content="用户主要使用 Python（FastAPI、SQLAlchemy）和 TypeScript（React）开发，Python 依赖用 uv 管理。",
        tags=["preference", "tech-stack"],
        source=MCP_CLAUDE,
        created=d(21),
    ),
    MemorySpec(
        key="sa2",
        importance=4,
        content="用户习惯用中文交流，技术名词保留英文原文（如 embedding、scope、tenant）。",
        tags=["preference", "communication"],
        source=MCP_CLAUDE,
        created=d(21),
    ),
    MemorySpec(
        key="sa3",
        importance=4,
        content="用户希望回答先给结论再展开细节，并尽量附带可直接运行的代码示例。",
        tags=["preference", "communication"],
        source=MCP_CLAUDE,
        created=d(19),
    ),
    MemorySpec(
        key="sb1",
        importance=4,
        content="本地开发默认 SQLite + aiosqlite，生产环境通过 DATABASE_URL 切换 PostgreSQL（asyncpg）。",
        tags=["dev-env", "database"],
        created=d(26),
    ),
    MemorySpec(
        key="sb2",
        importance=3,
        content="后端命令统一在 backend/ 目录下用 uv run 执行；本地端口固定为前端 28418、后端 28419。",
        tags=["dev-env"],
        created=d(24),
    ),
    MemorySpec(
        key="sc1",
        importance=4,
        content="检索基线是纯文本关键词匹配（标题、正文、摘要、标签），SQLite 与 PostgreSQL 行为一致。",
        tags=["project:meow-memo", "search"],
        created=d(20),
    ),
    MemorySpec(
        key="sc2",
        importance=4,
        content="Embedding 为可选项：租户自行配置 OpenAI-compatible 接口，API Key 用 Fernet 加密落库。",
        tags=["project:meow-memo", "search", "embedding"],
        created=d(20),
    ),
    MemorySpec(
        key="sc3",
        importance=5,
        content="外部向量接口超时或报错时，当次查询立即回退关键词检索，保证搜索永不中断。",
        tags=["project:meow-memo", "search"],
        created=d(19),
    ),
    MemorySpec(
        key="sd1",
        importance=4,
        content="短期记忆默认 7 天 TTL（DEFAULT_SHORT_MEMORY_TTL_DAYS 可配），ttl_days=0 表示永不过期。",
        tags=["project:meow-memo", "memory"],
        created=d(27),
    ),
    MemorySpec(
        key="sd2",
        importance=4,
        content="中期 / 长期记忆默认不过期；升级到 mid 或 long 时自动清空过期时间。",
        tags=["project:meow-memo", "memory"],
        created=d(27),
    ),
]

# Executed in order, so a promotion may consume the result of an earlier one
# (short -> mid -> long chains).
PROMOTIONS: list[Promotion] = [
    Promotion(
        key="ma1",
        sources=["sa1", "sa2", "sa3"],
        target_tier="mid",
        summary="用户画像：全栈开发者，中文交流、结论先行",
        content=(
            "用户是一名全栈开发者，技术栈以 Python（FastAPI / SQLAlchemy）和 TypeScript（React）为主，"
            "Python 依赖使用 uv 管理。沟通偏好：中文为主，技术名词保留英文原文；回答先给结论再展开细节，"
            "尽量附带可直接运行的示例。"
        ),
        importance=5,
        tags=["profile", "preference"],
        source=MCP_CLAUDE,
        created=d(18),
    ),
    Promotion(
        key="la1",
        sources=["ma1"],
        target_tier="long",
        summary="用户画像与沟通偏好",
        content=(
            "全栈开发者：Python（FastAPI / SQLAlchemy）+ TypeScript（React），使用 uv。"
            "中文沟通，技术名词保留英文；偏好结论先行、附带可直接运行的示例。"
        ),
        importance=5,
        tags=["profile", "preference"],
        source=MCP_CLAUDE,
        created=d(17),
        accesses=6,
    ),
    Promotion(
        key="mb1",
        sources=["sb1", "sb2"],
        target_tier="mid",
        summary="开发环境约定：SQLite 开发 / PostgreSQL 生产，uv + 固定高位端口",
        content=(
            "本地开发默认使用 SQLite（aiosqlite，WAL 模式），生产环境通过 DATABASE_URL 切换 PostgreSQL（asyncpg）。"
            "后端命令统一在 backend/ 下用 uv run 执行；本地端口固定为前端 28418、后端 28419，"
            "由 scripts/dev.sh 统一启停。"
        ),
        importance=4,
        tags=["dev-env", "project:meow-memo"],
        created=d(23),
    ),
    Promotion(
        key="lb1",
        sources=["mb1"],
        target_tier="long",
        summary="开发环境与数据库偏好",
        content="开发用 SQLite（WAL），生产用 PostgreSQL；Python 工具链用 uv；本地开发固定使用高位端口（28418 / 28419）。",
        importance=4,
        tags=["preference", "dev-env"],
        created=d(22),
        accesses=3,
    ),
    Promotion(
        key="mc1",
        sources=["sc1", "sc2", "sc3"],
        target_tier="mid",
        summary="Meow Memo 检索方案：关键词为基线，Embedding 可选混合排序",
        content=(
            "检索以纯文本关键词匹配为永远可用的基线；租户可自行配置 OpenAI-compatible Embedding 开启混合排序"
            "（API Key 加密存储）。向量接口超时或报错时，当次查询立即回退关键词检索，并在响应中返回 "
            "search_mode=keyword。"
        ),
        importance=5,
        tags=["project:meow-memo", "search"],
        linked="embedding-research",
        created=d(18),
        accesses=4,
    ),
    Promotion(
        key="md1",
        sources=["sd1", "sd2"],
        target_tier="mid",
        summary="记忆 TTL 策略：短期默认 7 天，中期 / 长期不过期",
        content=(
            "短期记忆默认 7 天过期（可通过 DEFAULT_SHORT_MEMORY_TTL_DAYS 调整，ttl_days=0 为永不过期）；"
            "中期与长期记忆默认不过期，升级到 mid / long 时自动清空过期时间。过期条目保留在「已过期」视图，"
            "可延期、提炼或归档。"
        ),
        importance=4,
        tags=["project:meow-memo", "memory"],
        linked="memory-design",
        created=d(26),
    ),
]
