"""Work-related seed notes and the group tree."""

from __future__ import annotations

from .specs import NoteSpec, d, md

# name -> children (same shape) or None for a leaf. Order defines sort_order.
GROUP_TREE: dict[str, dict | None] = {
    "工作": {
        "Meow Memo": {
            "设计文档": None,
            "会议与周报": None,
        },
        "外包项目 X": None,
    },
    "学习": {
        "读书笔记": None,
        "技术摘录": None,
    },
    "生活": None,
}


def weekly_report(start: str, end: str, done: list[str], planned: list[str], risks: list[str]) -> str:
    def tasks(items: list[str], checked: bool) -> str:
        return "\n".join(f"- [{'x' if checked else ' '}] {item}" for item in items)

    risk_lines = "\n".join(f"- {risk}" for risk in risks) if risks else "- 无。"
    return f"""# 工作周报（{start} ~ {end}）

**项目**：Meow Memo（个人项目）

## 本周完成

{tasks(done, True)}

## 下周计划

{tasks(planned, False)}

## 风险与需要的支持

{risk_lines}
"""


NOTES: list[NoteSpec] = [
    NoteSpec(
        key="readme",
        title="README — 我的笔记使用说明",
        group=None,
        pinned=True,
        tags=["索引"],
        created=d(45),
        edited=d(1),
        body=md(r"""
            # 我的笔记使用说明

            > 置顶索引：记录我的分组、标签约定与常用入口。新笔记先进「待办与灵感（Inbox）」，每周日整理归档。

            ## 目录结构

            | 分组 | 放什么 |
            | --- | --- |
            | 工作 | Meow Memo 项目文档、周报、会议纪要、外包项目 |
            | 学习 | 读书笔记、技术摘录 |
            | 生活 | 跑步记录、菜谱、采购清单 |
            | 未分组 | Inbox、临时记录、测试草稿 |

            ## 标签约定

            - `meow-memo`：Meow Memo 项目相关
            - `外包`：外包项目 X 相关
            - `读书` / `paper`：阅读笔记
            - `todo`：需要跟进的事项
            - `测试数据`：脚本生成的演示数据，可随时清理

            ## 常用入口

            - 待办与灵感（Inbox）：没想好放哪的内容先放这里
            - Meow Memo 的需求与范围：工作 / Meow Memo
            - 周报与会议纪要：工作 / Meow Memo / 会议与周报

            ## 写作习惯

            1. 标题用「对象：主题」，例如「外包项目 X：接口对接备忘」。
            2. 代码块必须标注语言。
            3. 会议纪要固定四段：基本信息、讨论要点、决议、Action Items。
        """),
    ),
    NoteSpec(
        key="scope",
        group="工作/Meow Memo",
        created=d(28),
        edited=d(3),
        body=md(r"""
            ---
            title: Meow Memo v1 需求与范围
            tags: [meow-memo, 需求]
            status: 进行中
            created: 2026-12-01
            ---

            # 目标

            面向人类与 AI Agent 协同使用的多租户笔记 + 分层记忆系统，v1 聚焦「个人可用、Agent 可接」。

            ## 范围内

            - [x] 账号注册 / 登录，1 账号 = 1 租户
            - [x] 笔记：Markdown / TXT、多级分组、标签、置顶、导入导出、回收站
            - [x] 记忆：短期 / 中期 / 长期，TTL、提炼升级、溯源链路
            - [x] 检索：关键词基线 + 可选 Embedding 混合排序
            - [x] MCP：Streamable HTTP、精细权限 API Key、审计日志
            - [ ] 全量端到端测试与发布清单

            ## 范围外（Non-Goals）

            - 团队 / 组织协作与成员邀请
            - 内置 LLM 定时总结
            - 所见即所得块级编辑器
            - 实时多人协同编辑

            ## 里程碑

            | 阶段 | 内容 | 状态 |
            | --- | --- | --- |
            | M1 | 鉴权与多租户隔离 | ✅ |
            | M2 | 笔记 / 记忆核心 API | ✅ |
            | M3 | 检索与 Embedding | ✅ |
            | M4 | MCP 服务与审计 | 🟡 联调中 |
            | M5 | 前端联调与 e2e | ⏳ |
        """),
    ),
    NoteSpec(
        key="memory-design",
        title="分层记忆设计：短期 / 中期 / 长期",
        group="工作/Meow Memo/设计文档",
        tags=["meow-memo", "设计"],
        created=d(27),
        edited=d(5),
        body=md(r"""
            # 分层记忆设计：短期 / 中期 / 长期

            记忆是面向人机共享的**原子化短文本**，按生命周期分三层，并可向上提炼。

            | 层级 | 定位 | 默认 TTL | 典型内容 |
            | --- | --- | --- | --- |
            | 短期 `short` | 当前任务上下文、临时结论 | 7 天 | 今天要修的 bug、会议提醒 |
            | 中期 `mid` | 项目背景、近期决策 | 不过期 | 迭代重点、接口约定 |
            | 长期 `long` | 偏好、身份、通用原则 | 永不过期 | 沟通偏好、技术栈 |

            ## 提炼升级（Promote）

            1. **单条升级**：一条 short → mid / long，默认继承正文、标签与重要度。
            2. **多条合并**：必须提供提炼后的正文，标签自动并集，重要度取最大值。
            3. 原条目标记为 `promoted`，新条目通过 `promoted_from_ids` 记录溯源。

            ```python
            resp = await memories_service.promote_memories(
                db,
                actor,
                MemoryPromoteRequest(
                    source_memory_ids=[s1.id, s2.id],
                    target_tier="mid",
                    content="提炼后的正文",
                ),
            )
            ```

            ## 过期处理

            - `expires_at <= now` 视为过期，默认列表不再返回（`include_expired=True` 可包含）。
            - 前端提供「已过期」视图，可延期、提炼、归档或删除。

            > 待确认：过期记忆是否自动转为 `archived`？目前保持 `active`，仅标记为过期。
        """),
    ),
    NoteSpec(
        key="mcp-tools",
        title="MCP 工具清单与权限 Scope",
        group="工作/Meow Memo/设计文档",
        tags=["meow-memo", "mcp"],
        created=d(25),
        edited=d(6),
        body=md(r"""
            # MCP 工具清单与权限 Scope

            所有工具通过 `Authorization: Bearer mm_live_xxx` 鉴权，按 Scope 放行。

            ## Notes

            | 工具 | Scope | 说明 |
            | --- | --- | --- |
            | `list_note_groups` | `notes:read` | 分组树 |
            | `list_notes` | `notes:read` | 分页列出元数据（不含正文） |
            | `get_note` | `notes:read` | 单篇正文 |
            | `search_notes` | `notes:read` | 搜索笔记 |
            | `create_note` / `update_note` | `notes:write` | 创建 / 更新 |
            | `delete_note` | `notes:write` | 软删除到回收站 |

            ## Memories

            | 工具 | Scope | 说明 |
            | --- | --- | --- |
            | `list_memories` | `memories:read` | 按层级 / 状态 / 标签列出 |
            | `search_memories` | `memories:read` | 检索并更新命中计数 |
            | `get_memory_context` | `memories:read` | Agent 开场上下文聚合包 |
            | `add_memory` / `update_memory` | `memories:write` | 新增 / 更新 |
            | `promote_memory` | `memories:write` | 提炼升级 |
            | `delete_memory` | `memories:write` | 软删除 |

            ## 调用示例

            ```ts
            const res = await fetch(`${MCP_URL}/mcp`, {
              method: "POST",
              headers: {
                "Content-Type": "application/json",
                Accept: "application/json, text/event-stream",
                Authorization: `Bearer ${apiKey}`,
              },
              body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }),
            });
            ```
        """),
    ),
    NoteSpec(
        key="embedding-research",
        title="Embedding 降级策略调研",
        group="工作/Meow Memo/设计文档",
        tags=["meow-memo", "检索", "调研"],
        source="Cursor",
        created=d(20),
        body=md(r"""
            # Embedding 降级策略调研

            > 由 Cursor 整理，来源：v1 设计文档 §3.4 与 `embedding.py` 实现。

            ## 结论

            1. 关键词检索是**永远可用**的基线，Embedding 只是增强项。
            2. 写入时同步计算向量，失败仅记录 warning，不阻塞写入。
            3. 查询向量化超时（12s）或报错 → 当次立即回退关键词，`search_mode` 返回 `keyword`。

            ## 降级触发条件

            | 条件 | 行为 |
            | --- | --- |
            | 未配置 / 未启用 / 无 API Key | 纯关键词 |
            | 向量接口 4xx / 5xx | 纯关键词，`fallback_reason` 带错误 |
            | 向量维度不一致 | 余弦相似度按 0 处理 |
            | 模型切换（`model_signature` 变化） | 需手动「重建索引」 |

            ## 待办

            - [ ] 为「查询向量化超时」补一条集成测试（mock httpx 超时）
            - [ ] 评估 Ollama 本地模型（`nomic-embed-text`）的延迟
        """),
    ),
    NoteSpec(
        key="weekly-1207",
        title="工作周报（2026-12-07 ~ 2026-12-13）",
        group="工作/Meow Memo/会议与周报",
        tags=["周报"],
        created=d(22),
        edited=d(21),
        body=weekly_report(
            "2026-12-07",
            "2026-12-13",
            done=[
                "笔记模块：多级分组树、拖拽移动、标签筛选",
                "记忆模块：三层切换与提炼升级弹窗",
                "回收站恢复 / 永久删除接口联调",
            ],
            planned=[
                "全局搜索（Command Palette）接入 /search",
                "Embedding 配置页与「测试连接」",
                "TXT 笔记编辑体验回归",
            ],
            risks=[],
        ),
    ),
    NoteSpec(
        key="weekly-1214",
        title="工作周报（2026-12-14 ~ 2026-12-20）",
        group="工作/Meow Memo/会议与周报",
        tags=["周报"],
        created=d(15),
        edited=d(14),
        body=weekly_report(
            "2026-12-14",
            "2026-12-20",
            done=[
                "全局搜索 Cmd/Ctrl+K 接入，显示检索模式角标",
                "Embedding 配置：Fernet 加密、测试连接、一键重建索引",
                "MCP 服务：tools/list、resources/read 打通",
            ],
            planned=[
                "MCP API Key 管理页与审计日志页",
                "四个 Scope 的权限拦截测试",
                "导出 ZIP 中文文件名回归",
            ],
            risks=["OpenRouter 在当前网络下不稳定，已加 12s 超时与关键词回退。"],
        ),
    ),
    NoteSpec(
        key="weekly-1221",
        title="工作周报（2026-12-21 ~ 2026-12-27）",
        group="工作/Meow Memo/会议与周报",
        tags=["周报"],
        created=d(8),
        edited=d(2),
        body=weekly_report(
            "2026-12-21",
            "2026-12-27",
            done=[
                "MCP 鉴权：API Key 哈希校验与 Scope 拦截",
                "审计日志页面联调，支持「仅 AI / 仅人工」筛选",
                "修复回收站恢复笔记后分组计数不刷新的问题",
            ],
            planned=[
                "导出 ZIP 中文文件名回归测试",
                "promote_memory 多条合并测试",
                "整理 v1 发布清单",
            ],
            risks=["Embedding 服务连通性不稳定，需要准备 Ollama 回退方案。"],
        ),
    ),
    NoteSpec(
        key="review-1218",
        title="评审会议纪要（2026-12-18）",
        group="工作/Meow Memo/会议与周报",
        tags=["会议", "meow-memo"],
        created=d(11),
        body=md(r"""
            # 评审会议纪要（2026-12-18）

            - **主题**：Meow Memo v1 MCP 接口与权限设计评审
            - **时间**：2026-12-18 14:00 ~ 15:00
            - **参与**：我、产品、后端同事 ×2

            ## 讨论要点

            1. 是否需要「只读 Key」？→ 需要，默认模板提供「只读助手」。
            2. 删除是否允许物理删除？→ 不允许，MCP 只做软删除。
            3. 审计日志保留多久？→ v1 不做清理，后续按租户配置。

            ## 决议

            - Scope 固定为四个：`notes:read`、`notes:write`、`memories:read`、`memories:write`。
            - 创建 Key 时明文只展示一次。

            ## Action Items

            - [ ] 我：补 `promote_memory` 的审计摘要格式（12-22 前）
            - [x] 产品：更新设置页文案
            - [ ] 后端：评估 Key 过期时间的选择范围
        """),
    ),
    NoteSpec(
        key="client-api",
        title="外包项目 X：接口对接备忘",
        group="工作/外包项目 X",
        tags=["外包", "api"],
        created=d(18),
        edited=d(1),
        body=md(r"""
            # 外包项目 X：接口对接备忘

            ## 基本信息

            - 环境地址：`https://api.example-x.com/v1`（测试）/ `https://api.example-x.com`（生产）
            - 鉴权：`Authorization: Bearer <access_token>`，access 60 分钟，refresh 14 天
            - 联系人：对方后端李工（工作日 10:00 - 18:00 在线）

            ## 主要接口

            | 方法 | 路径 | 说明 | 备注 |
            | --- | --- | --- | --- |
            | `POST` | `/auth/login` | 登录换取 token | 需要图形验证码 |
            | `GET` | `/orders` | 订单列表 | 支持 `page` / `size` / `status` |
            | `GET` | `/orders/{id}` | 订单详情 | 金额单位为「分」 |
            | `POST` | `/orders/{id}/refund` | 发起退款 | 幂等键放 `Idempotency-Key` 头 |

            ## 示例

            ```bash
            curl -X GET "https://api.example-x.com/v1/orders?status=paid&page=1&size=20" \
              -H "Authorization: Bearer $TOKEN"
            ```

            ```json
            {
              "code": 0,
              "data": { "total": 132, "list": [{ "id": "20261218001", "amount": 19900 }] }
            }
            ```

            ## 踩坑记录

            - 金额单位是「分」，前端展示要除以 100。
            - `status` 枚举只有 `pending | paid | cancelled`，文档里多写了一个 `shipped`。
        """),
    ),
    NoteSpec(
        key="server-deploy",
        title="服务器登录与部署步骤",
        group="工作/外包项目 X",
        note_type="txt",
        tags=["外包", "运维"],
        created=d(17),
        body=md(r"""
            外包项目 X：服务器登录与部署步骤
            ===================================

            1. 连接跳板机
               ssh -i ~/.ssh/x_bastion.pem dev@203.0.113.10

            2. 从跳板机登录应用服务器
               ssh app@10.0.0.21

            3. 进入项目目录并拉取代码
               cd /srv/x-admin
               git pull origin main

            4. 构建与重启
               npm ci
               npm run build
               pm2 reload x-admin

            5. 检查
               pm2 status
               tail -n 100 ~/.pm2/logs/x-admin-error.log

            注意：
            - 生产数据库账号只有只读权限，改数据需要提工单。
            - 每周五 18:00 前不要发版。
        """),
    ),
    NoteSpec(
        key="legacy-naming",
        title="早期命名方案讨论（已废弃）",
        group="工作/Meow Memo",
        tags=["meow-memo"],
        created=d(29),
        edited=d(20),
        trashed=True,
        body=md(r"""
            # 早期命名方案讨论（已废弃）

            > 状态：已废弃（2026-11-30）。最终采用「Meow Memo」，本文仅留档。

            ## 候选

            | 名称 | 含义 | 结论 |
            | --- | --- | --- |
            | PawNote | 爪印 + 笔记 | 与现有产品重名 |
            | Whisker | 胡须 | 不易读 |
            | Meow Memo | 猫叫 + 备忘 | ✅ 采用 |

            ## 结论

            品牌名统一为 **Meow Memo**，仓库目录保持 `meow-memo`（历史拼写，不再改）。
        """),
    ),
]
