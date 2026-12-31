# Meow Memo 产品与技术设计方案

> 面向人类与 AI Agent 协同使用的多租户笔记与分层记忆系统。

---

## 1. 产品定位与目标

**Meow Memo** 由三大核心模块（另有待办与计划）和一套面向 AI Agent 的 MCP 接口组成：

1. **笔记（Notes）**：面向人类阅读与沉淀的完整文档，支持 Markdown (`.md`) 与纯文本 (`.txt`)，具备多级树形分组、标签、导入导出和回收站保护。
2. **记忆（Memories）**：面向人机共享的高密度原子化上下文条目，分为 **短期 / 中期 / 长期** 三层，支持 TTL 过期管理、来源标记，以及由人类或 AI 触发的提炼升级流转。
3. **知识库（Library）**：收集来的外部资料，只读，用来搜索、引用和查证。与笔记（自己写的）、记忆（提炼出的事实）分工。
4. **MCP 接口（Streamable HTTP）**：提供标准 MCP Tools & Resources，使外部 AI Agent（如 Claude Desktop、Cursor、Windsurf、自定义 Agent）能在细粒度权限与审计保护下安全读写用户的笔记、记忆与知识库。

### 核心架构特性

- **多租户隔离**：账号级多租户（`1 Account = 1 Tenant`），所有业务表严格按 `tenant_id`（即 `user_id`）隔离。
- **双数据库可切换**：通过环境变量 `DATABASE_URL` 自由切换 **SQLite**（默认轻量开箱）与 **PostgreSQL**（生产扩展）。SQLite 由应用启动时自动建表和升级，PostgreSQL 只由 Alembic 迁移，版本不符时应用拒绝启动。
- **渐进式语义检索**：允许每个账户添加 Embedding 模型（OpenRouter、阿里云百炼或自定义的 OpenAI 兼容接口），配置后自动启用语义/混合检索；未配置或外部接口异常时无感降级为纯文本关键词检索。
- **AI 操作安全可控**：多把精细权限 MCP API Key、写操作标注来源、全量 MCP 审计日志、删除一律进入回收站软删除。

### 明确非目标（Non-Goals）

- 不包含团队/组织协作、成员邀请与复杂 RBAC 权限。
- 后端 v1 不内置 LLM 自动定时总结任务（记忆提炼由用户手动或外部 AI Agent 通过 MCP 工具触发）。
- 不做所见即所得块级富文本编辑器（v1 专注高质量 Markdown 编辑/分屏/预览与 TXT 纯文本体验）。
- 不做实时多人协同编辑（CRDT/OT）。

---

## 2. 系统架构总览

```mermaid
flowchart TB
    subgraph Clients["客户端"]
        Web["Web 前端\nReact 19 + Vite 8 + Tailwind v4 + shadcn/ui"]
        Agent["外部 AI Agent\n(Cursor / Claude / 自定义 Agent)"]
    end

    subgraph Backend["Python 后端 (FastAPI, Port 8000)"]
        REST["REST API\n/api/v1/* (JWT 鉴权)"]
        MCP["MCP Server\n/mcp (Streamable HTTP + API Key 鉴权)"]
        Service["核心领域服务层\nAuth / Notes / Memories / Search / Audit"]
        Embed["Embedding 适配器\n(OpenAI-compatible / 自动降级)"]
        ORM["SQLAlchemy 2.0 Async + Alembic"]
    end

    subgraph Storage["可切换数据库"]
        SQLite["SQLite (aiosqlite)\n默认本地开箱"]
        PG["PostgreSQL (asyncpg)\n生产部署"]
    end

    External["用户配置的 Embedding 服务\n(OpenRouter / 百炼 / 自定义)"]

    Web -->|HTTP/JSON| REST
    Agent -->|MCP Streamable HTTP| MCP
    REST --> Service
    MCP --> Service
    Service --> Embed
    Service --> ORM
    Embed -.可选调用.-> External
    ORM --> SQLite
    ORM --> PG
```

---

## 3. 核心模块功能设计

### 3.1 账号与多租户隔离

- 支持邮箱/用户名注册、登录、登出、修改密码。首位用户为超级管理员；此后默认凭邀请码注册，超级管理员可开放注册（无需邀请码）。
- Web 端使用 JWT（Access Token + Refresh Token）认证。
- 后端通过统一的依赖注入获取 `current_tenant_id`，所有 Repository 查询强制附带 `WHERE tenant_id = :tenant_id`，杜绝跨租户越权。

### 3.2 笔记模块（Notes）

- **格式支持**：
  - `md`（Markdown）：支持「纯编辑 / 左右分屏 / 纯预览」三种模式切换，支持 GFM（表格、任务列表、代码高亮）。
  - `txt`（纯文本）：纯净等宽/无格式文本编辑体验。
- **组织方式**：
  - **多级树形分组**：支持创建/重命名/移动/删除分组（删除分组时，子分组和其中的笔记一并移入回收站；恢复分组时一并恢复）。
  - **标签系统**：每篇笔记支持多个标签，支持按分组、标签、格式（`.md` / `.txt`）组合筛选。
  - **置顶**：支持常用笔记置顶。
- **导入导出**：
  - 支持上传单个或多个 `.md` / `.txt` 文件导入为笔记（保留文件名作为标题，按扩展名自动识别类型）。
  - 支持单篇导出为 `.md` / `.txt`，以及按分组或全量导出为 `.zip`。
- **软删除与回收站**：
  - 所有内容（笔记、待办、任务、记忆、各类容器，以及附件、子任务、阶段）删除时仅写入 `deleted_at`，进入回收站；支持一键恢复或彻底清除。
  - 分享链接、好友与协作关系、API Key 不是内容，移除后直接失效，不进回收站。

### 3.3 知识库模块（Library）

- **结构**：知识库 → 文档两级，文档可加标签，不设文件夹。删除知识库时其中文档一同进入回收站，恢复时一同恢复。
- **来源**：上传 PDF、`.docx`、Markdown、TXT，导入网页，或粘贴文本。原文只读，可改标题、标签和所属知识库。
- **处理**：文档入库后由后台任务依次解析、切片、计算向量，状态为 `pending` → `parsing` → `indexing` → `ready` / `failed`；进程重启后继续未完成的文档。
  - 解析在独立子进程中进行，有时间、内存和字数上限，损坏或恶意的文件不影响主进程；
  - PDF 保留页码，用目录识别章节，合并被折断的行，去掉页眉页脚；没有文字的扫描件给出明确提示，不做文字识别；
  - 切片方法与笔记相同（见 3.5），每个片段记录页码与章节路径。
- **网页导入**：后台抓取公开网页（或 PDF 等文档链接）的正文并转为 Markdown，只保存文字，不保存图片。
  - 只访问公网地址，每次跳转都重新检查，对超级管理员同样有效；限 30 MB、40 秒、5 次跳转；
  - 需要登录或由脚本加载的网页无法提取，会提示改用粘贴文本；同一知识库中不重复导入同一网址；
  - 开发机上的代理软件若把域名解析为 `198.18.x.x`，需设置 `TRUST_FAKE_IP_DNS=true`，服务器上不要开启。
- **按页跳转**：记录每页在正文中的准确起点，阅读页显示当前页码并可跳转，没有文字的页会标出。
- **摘录**：在阅读页选中文字，或直接用搜索命中的片段，存为新笔记、追加到已有笔记，或存为记忆；附带 `/knowledge/{id}?passage={n}` 形式的来源链接。
- **搜索**：结果是带出处（文档、页码、章节）的原文片段，点开后在阅读页定位并高亮。未启用 Embedding 或向量缺失时按关键词匹配。
- **全局搜索**：范围为「全部」时最多返回 5 篇知识库文档，避免大量资料淹没自己的内容。
- **暂不包含**：文字识别、网页端 AI 问答、整站抓取、共享。

### 3.4 记忆模块（Memories）

每条记忆为一条**原子化短文本条目**，按生命周期分为三层：

| 层级 | 枚举值 | 定位与典型内容 | 默认 TTL / 生命周期 |
| --- | --- | --- | --- |
| **短期记忆** | `short` | 当前对话/近期任务上下文、临时想法、待确认事项 | 默认 7 天过期（可自定义天数或设为不过期），过期后自动归入 `archived` 或待清理区 |
| **中期记忆** | `mid` | 阶段性项目背景、近期决策结论、进行中的工作流约定 | 默认不过期（可选设过期时间），适合按项目/主题周期维护 |
| **长期记忆** | `long` | 个人长期偏好、身份画像、通用原则、长期有效事实 | 永不过期，作为 AI 长期上下文基石 |

#### 记忆条目核心属性
- `content`：记忆正文（原子化短文本）
- `summary`（可选）：一句话标题/摘要，便于列表快速扫读
- `tier`：`short` | `mid` | `long`
- `importance`：重要度 `1 ~ 5`（默认 `3`）
- `tags`：字符串标签列表（如 `preference`、`project:meow-memo`、`coding`）
- `expires_at`：过期时间（短期记忆默认 `now + 7d`，中期/长期默认 `NULL`）
- `status`：`active`（生效中）| `promoted`（已提炼升级）| `archived`（已归档/过期）
- `linked_note_id`（可选）：关联到某篇笔记，打通「记忆 ↔ 文档」
- `promoted_from_ids`（可选）：记录该记忆由哪些低层级记忆提炼合并而来（形成可追溯的演化链路）
- `source_type` / `source_label`：来源标记（`human` 或 `mcp:<key_name>`），在界面清晰区分人工写入与 AI 写入
- `access_count` / `last_accessed_at`：被 AI 检索命中次数与最近命中时间，辅助判断记忆价值

#### 分层流转机制（提炼与升级）
1. **单条直接升级**：用户或 AI 可将一条 `short` 记忆直接升级为 `mid` 或 `long`（自动清除或调整过期时间）。
2. **多条合并提炼（Distill / Promote）**：选中多条 `short`（或 `mid`）记忆，生成一条精炼后的 `mid` / `long` 记忆；新记忆通过 `promoted_from_ids` 记录原条目 ID，原条目自动标记为 `promoted`（保留可追溯，不再干扰默认活跃检索）。
3. **过期处理**：超过 `expires_at` 的短期记忆不再进入默认活跃检索，前端提供「已过期 / 待整理」视图，用户可选择「延期 / 提炼升级 / 归档 / 删除」。

### 3.5 检索系统与可选 Embedding 配置

#### 配置方式（按账户隔离）
设置页「AI 配置」的「语义检索」部分维护一组 Embedding 模型，通过「添加模型」对话框添加，同一时间最多启用一个：
- `provider`：`openrouter`、`bailian`（阿里云百炼，北京 / 新加坡公共地址）、`custom`（其他兼容 OpenAI 的接口，需填 `base_url`，密钥可选）
- `api_key`：后端使用 `APP_SECRET_KEY` 派生密钥通过 Fernet 加密落库，永不回传明文；已保存的密钥只会发往它填写时的地址，更换地址须重新填写
- `model`、`dimensions`（可选）
- 自定义地址由服务器发起请求：普通用户不能指向服务器内网（校验解析后的 IP 并固定连接该 IP），超级管理员不受限，可使用本机 Ollama 等
- 删除模型进入回收站；删除或停用正在使用的模型即关闭语义检索

#### 向量的计算
- 范围：未删除的笔记、活跃记忆与知识库文档；待办和任务只用关键词检索
- 粒度：记忆整条计算一个向量（取摘要、正文前 4000 字和标签）；笔记按语义切片，每片一个向量，以最接近的一片代表整篇，搜索摘要也显示该片
- 笔记切片（`services/chunking.py`）不按段落或固定字数，而是求整篇代价最小的切法：
  1. 先拆成不可再分的单元：句子、列表项、代码块、表格；标题与其后内容相连，过短的相邻单元先合并
  2. 每个单元之间的切口有代价：标题 < 分隔线 < 段落 < 列表项 < 换行 < 句子之间；仅当一句话本身超过上限时才在分句处切，最后才硬切
  3. 每片偏离目标大小（约 400 token，上限约 640）有代价，一片跨过标题也有代价
  4. 用动态规划取总代价最小的方案，因此短段落会并入相邻内容，长段落会在接近中间的句末切开
  5. 每片附带笔记标题、标签、所属标题路径，以及上文（前一句、表头或父级列表项）
- 编辑笔记时按内容哈希复用未变的切片，只重新计算改动部分；超过 20 万字的部分仅按关键词匹配
- 不同模型（或地址、维度）的向量不通用，切换后须全部重新计算；`model_signature` 用于区分，未重新计算的内容仅按关键词匹配
- 重建索引每批 10 条并立即保存，可中断后继续；网页分步调用以显示进度

#### 检索与降级策略
- **未配置 / 已关闭 / 外部接口调用失败**：自动无感降级为**纯文本关键词检索**（匹配标题、正文、摘要、标签，兼容 SQLite 与 PostgreSQL，并在响应中返回 `search_mode: "keyword"`）。
- **已启用且 Embedding 可用**：
  - 写入/更新笔记或记忆时，异步（或快速内联+失败容错）计算并缓存文本向量；
  - 检索时将 Query 向量化，与当前租户缓存向量计算余弦相似度，并与关键词匹配得分进行**混合融合排序（Hybrid Ranking）**，返回 `search_mode: "hybrid"`；
  - 若当次 Query 向量化超时或报错，立即回退到关键词检索，保证搜索永不中断。
- **双库向量兼容设计**：
  - v1 使用通用 `embedding_chunks` 表（以紧凑 `float32` 二进制或 JSON 存储向量，并记录 `model_signature` 与 `content_hash` 避免重复计算），按租户加载计算余弦相似度；
  - SQLite 与 PostgreSQL 行为 100% 一致，无需强装数据库原生扩展；同时将向量存储与检索封装为独立 `VectorStore` 接口，后续可为 PostgreSQL 无缝切换 `pgvector` 实现。

### 3.6 MCP 接口与安全审计

- **传输协议**：标准 **Streamable HTTP**，挂载在 FastAPI 路径 `/mcp`。
- **认证方式**：`Authorization: Bearer mm_live_xxxxxxxx`。
- **API Key 管理**：
  - 每个账户可创建多把 API Key（如 `Cursor-主力`、`只读助手`、`总结 Agent`）。
  - 创建时仅展示一次完整明文 Key；数据库只保存 `key_prefix`（用于识别）与 `SHA-256` 哈希。
  - 支持随时吊销（Revoke）与设置过期时间。
- **精细权限 Scope**：
  - `wiki:read`：读取、搜索 Wiki 目录内的词条，查看编纂规范与巡检结果
  - `wiki:write`：创建/编辑/归类/软删除词条与主题，修改 Wiki 设置
  - `notes:read`：读取、搜索 Wiki 目录以外的分组与笔记
  - `notes:write`：创建/编辑/移动/软删除 Wiki 目录以外的笔记与分组
  - `knowledge:read`：搜索与阅读知识库文档
  - `knowledge:write`：创建/编辑/软删除知识库，添加/修改/软删除文档
  - `memories:read`：读取与搜索各层级记忆、获取上下文聚合包
  - `memories:write`：新增/更新/提炼升级/归档/软删除记忆
- **防误操作与可审计**：
  - MCP 删除操作全部走**软删除**，不暴露彻底删除与清空回收站；
  - 所有 MCP 写操作写入 `audit_logs`（记录时间、使用的 API Key 名称、动作、目标资源 ID 与变更摘要），前端设置页可直接查看 AI 操作历史。

---

## 4. 数据库 Schema 设计（SQLite & PostgreSQL 通用）

所有主键采用 `UUID`（字符串 36 位存储以兼容双库），时间统一使用 UTC `TIMESTAMP`。

| 表名 | 核心字段 | 说明 |
| --- | --- | --- |
| `users` | `id`, `uuid`, `public_id`, `username`, `nickname`, `avatar`, `email`, `password_hash`, `created_at`, `updated_at` | `id` 用于租户隔离，保留稳定的 `uuid`，`public_id` 为系统分配的唯一、只读 8 位数字用户 ID，供分享和好友查找使用 |
| `note_groups` | `id`, `tenant_id`, `parent_id`, `name`, `sort_order`, `created_at`, `updated_at`, `deleted_at` | 多级树形分组（自引用 `parent_id`） |
| `notes` | `id`, `tenant_id`, `group_id`, `title`, `note_type` (`md`/`txt`), `content`, `tags` (JSON), `is_pinned`, `source_type`, `source_key_id`, `created_at`, `updated_at`, `deleted_at` | 笔记主表 |
| `knowledge_bases` | `id`, `tenant_id`, `name`, `description`, `created_at`, `updated_at`, `deleted_at` | 知识库 |
| `knowledge_documents` | `id`, `tenant_id`, `base_id`, `title`, `kind` (`file`/`text`/`web`), `source_url`, `tags` (JSON), `status`, `claimed_at`, `error`, `index_error`, `char_count`, `page_count`, `page_starts` (JSON), `passage_count`, `created_at`, `updated_at`, `deleted_at` | 知识库文档，`claimed_at` 防止重复处理 |
| `knowledge_chunks` | `id`, `tenant_id`, `document_id`, `chunk_index`, `start_offset`, `end_offset`, `page`, `headings`, `lead`, `text`, `model_signature`, `dimensions`, `vector_bytes` | 文档片段的原文、出处与向量 |
| `memories` | `id`, `tenant_id`, `tier` (`short`/`mid`/`long`), `summary`, `content`, `importance`, `tags` (JSON), `status` (`active`/`promoted`/`archived`), `expires_at`, `linked_note_id`, `promoted_from_ids` (JSON), `source_type`, `source_key_id`, `access_count`, `last_accessed_at`, `created_at`, `updated_at`, `deleted_at` | 原子化分层记忆表 |
| `embedding_models` | `id`, `tenant_id`, `provider`, `base_url`, `api_key_encrypted`, `model`, `dimensions`, `is_active`（每租户至多一个）, `last_indexed_at`, `deleted_at` | 每租户的 Embedding 模型 |
| `embedding_chunks` | `id`, `tenant_id`, `target_type` (`note`/`memory`), `target_id`, `chunk_index`, `start_offset`, `end_offset`, `model_signature`, `content_hash`（本片）, `source_hash`（整篇，空表示过期）, `vector_bytes`, `dimensions`, `updated_at` | 向量缓存表，笔记每片一行，记忆一行 |
| `mcp_api_keys` | `id`, `tenant_id`, `name`, `key_prefix`, `key_hash`, `scopes` (JSON), `last_used_at`, `expires_at`, `revoked_at`, `created_at` | 多把精细权限 MCP Key |
| `audit_logs` | `id`, `tenant_id`, `actor_type` (`user`/`mcp`), `api_key_id`, `api_key_name`, `action`, `resource_type`, `resource_id`, `summary`, `created_at` | 操作审计日志 |

> 注：所有业务表建立 `(tenant_id, deleted_at)` 及高频筛选字段复合索引（如 `memories(tenant_id, tier, status, deleted_at)`、`notes(tenant_id, group_id, deleted_at)`）。

---

## 5. REST API 规划（`/api/v1`）

- **认证 `/auth`**：`POST /register`、`POST /login`、`POST /refresh`、`GET /me`、`PUT /password`
- **笔记分组 `/note-groups`**：`GET /`（返回树）、`POST /`、`PATCH /{id}`、`DELETE /{id}`
- **笔记 `/notes`**：`GET /`（分组/标签/类型/关键词筛选）、`GET /tree`（目录树及全部可关联笔记的 ID、标题和分组 ID）、`POST /`、`GET /{id}`、`PATCH /{id}`、`DELETE /{id}`（软删除）、`POST /import`、`GET /{id}/export`、`GET /export-all`
- **知识库 `/knowledge`**：`GET|POST /bases`、`PATCH|DELETE /bases/{id}`、`GET /search`（返回带出处的片段）、`GET /documents`、`POST /documents/text`、`POST /documents/url`、`POST /documents/upload`、`POST /documents/upload-by-ticket`、`GET|PATCH|DELETE /documents/{id}`、`GET /documents/{id}/passages`、`POST /documents/{id}/retry`
- **记忆 `/memories`**：`GET /`（层级/状态/标签/过期筛选）、`POST /`、`GET /{id}`、`PATCH /{id}`、`DELETE /{id}`、`POST /promote`（单条升级或多条合并提炼）、`POST /{id}/archive`
- **计划与任务**：`GET /task-projects/templates`、`GET|POST /task-projects`、`PATCH|DELETE /task-projects/{id}`、`GET /task-projects/{id}/board`、`GET|POST /tasks`。按 `linked_note_id` 筛选 `GET /tasks` 或 `GET /todos`。今日视图合并 `GET /tasks?today_only=true` 与 `GET /todos?view=today`，均传本地日期 `today`。网页端 `POST /task-projects/suggestions` 使用当前账户配置的模型，仅返回建议。
- **检索 `/search`**：`POST /`（支持范围 `all`/`notes`/`todos`/`tasks`/`knowledge`/`memories`，返回 `search_mode: "hybrid" | "keyword"` 与相关性分数）
- **回收站 `/trash`**：`GET /`、`POST /{resource_type}/{id}/restore`、`DELETE /{resource_type}/{id}`（永久删除）、`DELETE /empty`
- **设置与 Embedding `/settings/embedding`**：`GET /`、`POST /models`、`PUT /models/{id}`、`DELETE /models/{id}`、`PUT /active`、`POST /test`、`POST /catch-up`（后台补齐缺失的向量）、`POST /reindex`
- **MCP Key 与审计 `/mcp-keys` & `/audit-logs`**：`GET /mcp-keys`、`POST /mcp-keys`、`DELETE /mcp-keys/{id}`、`GET /audit-logs`

---

## 6. MCP 接口设计（`/mcp` Streamable HTTP）

### 6.1 MCP Tools

`tools/list` 只返回当前 Key 有权使用的工具，参数说明见各工具的 schema。

| 模块 | 读取 | 写入（`action`） |
| --- | --- | --- |
| 全局 | `unified_search` | |
| 笔记 `notes:*` / 词条 `wiki:*` | `list_notes`、`get_note` | `manage_note`（create / update / patch / restore_revision / delete / restore / share / unshare）、`manage_note_group` |
| Wiki `wiki:*` | `query_wiki`（config / lint / automation） | `manage_wiki`（create_entry / mark_compiled / update_config） |
| 待办 `todos:*` | `list_todos` | `manage_todo`、`manage_todo_list` |
| 计划 `tasks:*` | `query_tasks`（templates / projects / board / list / today / detail） | `manage_task`（含 move）、`manage_task_project`（含阶段增删改、恢复与重排） |
| 子任务 | 随父项返回 | `manage_subtask`（待办与任务通用） |
| 知识库 `knowledge:*` | `query_knowledge`（search / bases / documents / read / text / citations） | `manage_knowledge`（知识库与文档的增删改、恢复，add_text / add_url / upload / create_upload_url / retry_document） |
| 记忆 `memories:*` | `get_memory_context`、`list_memories` | `manage_memory`（含 promote 提炼升级） |
| 附件 | `list_files` | `manage_file`（upload / create_upload_url / delete / restore） |
| 回收站 | `list_trash` | 各 `manage_*` 的 `restore` |
| 好友协作 `friends:*` | `list_people` | `manage_friend`、`manage_collaborator` |
| 账户与平台 `account:*` | `query_account`（用户信息 / 审计日志 / Embedding / 大模型 / 联网搜索 / API Key / 平台用户 / 邀请码） | `manage_account`（含 Embedding、大模型与联网搜索配置，邀请码批量创建、修改、删除与恢复，开放或关闭注册） |

- 词条就是 Wiki 目录中的笔记，用同一组笔记工具读写，但权限分开：`wiki:*` 只管 Wiki 目录及其子分组，`notes:*` 只管目录之外（含好友共享的笔记），两者都有即为全部。范围检查集中在 `backend/app/services/note_ranges.py`：读取在会话级过滤 `Note` / `NoteGroup` / `FileAsset`，写入逐一检查目标。新增会读写笔记的工具时，需同时加入 `backend/tests/test_mcp_wiki_scopes.py`。
- 跨界移动笔记或分组、移动 / 删除 / 共享包含 Wiki 的上级分组，需要两种写权限。更换 Wiki 目录还需要 `notes:read` 与 `notes:write`；开启自动编译需要 `notes:read` 与 `knowledge:read`，因为词条会写入这些内容。
- 指向范围外笔记的双链仍显示为有效，但不返回目标的 id 与标题，反向链接则不列出。审计日志（`account:read`）包含所有模块的操作摘要，不受此限制。
- `wiki:*` 推出前签发的 Key，若有 `notes:*` 会自动补上对应的 `wiki:*`，仅执行一次。
- 附件与回收站没有独立 Scope，按所属对象的模块校验：只有 `notes:read` 的 Key 只能看到笔记的附件和已删除笔记。
- `manage_collaborator` 需要 `friends:write` 加上对应模块的写权限；`list_people` 查看某对象的成员只需该模块的读权限。
- Wiki 构建面向全部笔记和知识库文档，不逐篇挑选：「构建一次」在后台处理当时尚未构建的内容，完成即止；`auto_wiki_compile` 开启后则持续处理，之后的新增和修改自动加入。自动向量化与自动构建默认都关闭，配置模型不会自动开启。
- 删除笔记、分组、知识库或文档时，只由它们生成的词条一并移入回收站，恢复时一并恢复；还有其他来源的词条和用户自己写的词条保留。
- Wiki 的问答、编译与语义巡检会调用内置大模型，只在网页端提供：外部 Agent 本身就是大模型，应自行阅读资料、撰写词条。词条用 `[[kb:文档id|标题]]` 引用文档后，该文档即视为已编译；处于搁置或分段编译中的文档还需 `mark_compiled`。
- 没有 `knowledge:read` 的 Key 看不到知识库文档的标题，包括笔记引用、Wiki 巡检与自动化状态中的标题。
- 长笔记按 `max_chars`（默认 20000 字符）分段返回，用 `content_range.next_start` 继续读取。
- 除彻底删除、清空回收站和上述内置大模型功能外，MCP 与账户所有者权限对等。另外不提供登录注册和整库 ZIP 导出（笔记可逐篇读取）。
- `account:*` 在网页端创建 Key 时默认不勾选，已有 Key 不会自动获得。平台管理操作还要求 Key 的所有者是超级管理员。
- `create_mcp_key` 只能签发权限和有效期都不超过自身的 Key；`query_account` 不返回已有 Key 的明文；改密码需要当前密码；更换 Embedding 地址需要重新提供密钥。
- 上传：`upload` 把内容放在工具参数里，受 MCP SDK 默认 4 MB 请求体限制，Base64 后约合 3 MB 原文件。更大的文件用 `create_upload_url` 取得 15 分钟有效的直传链接（`POST /files/upload-by-ticket`），上限与网页端相同；Key 被删除或过期后链接立即失效。
- 新增 REST 接口时，需在 `backend/tests/test_mcp_alignment.py` 中登记对应工具或不开放的原因，否则测试失败。

#### 6.1.1 计划与待办

- 独立事项用 `manage_todo`。旅行、学习等多阶段目标用 `manage_task_project` 创建计划。先用 `query_tasks(mode="projects", archived=false)` 查看已有计划，避免重复创建。
- `query_tasks(mode="templates")` 列出 general、travel、reading、study、home、writing、shopping、software 八个模板。新建时传 `template` 和可选的 `locale`（zh-CN 或 en）。显式设置的非空 `columns` 优先。已保存的阶段名称不会随界面语言改变。
- 计划可设置 `icon`、`color`、`cover`（sky / forest / sunset / lavender）和 `linked_note_id`。计划、任务、待办各自独立关联笔记。查询或设置关联时需具备对应笔记的访问权限及 `notes:read` 或 `wiki:read`，共享计划不会自动共享笔记。
- `query_tasks(mode="board", project_id=…)` 读取看板。整体完成数为 `project.total_count - project.open_count`，按阶段的 `category="done"` 统计。用 `manage_task(action="move", task_id=…, column_id=…)` 移动任务。`mode="list"` 支持 `due_from`、`due_to`、`linked_note_id` 和 `archived`。
- 查询今天时，按权限分别调用 `list_todos(view="today", today="2026-12-31")` 和 `query_tasks(mode="today", today="2026-12-31")`。按用户本地日期替换示例，分别翻页后按到期日汇总。后者仅返回未归档计划中今日到期和逾期的未完成任务。
- 所有者通过 `manage_task_project(action="update", project_id=…, archived=true)` 归档，传 `false` 取消归档。默认的 projects 和 list 查询也包含已归档计划。回收站的 restore 仅用于恢复被删除的内容。
- 外部 Agent 自行提炼和回顾。先用 `get_note` 阅读用户指定的笔记，再提出计划、任务和步骤。以下为两个独立的 `tools/call` 参数示例，第二次使用第一次返回的计划 ID。若来自笔记，两次均可传相同的 `linked_note_id`。

```json
{"name":"manage_task_project","arguments":{"action":"create","name":"春日旅行","template":"travel","cover":"sky"}}
```

```json
{"name":"manage_task","arguments":{"action":"create","project_id":"<计划 ID>","title":"预订酒店","subtasks":["比较交通和价格","确认退订规则"]}}
```

### 6.2 MCP Resources

- `meow://notes/tree`（需 `notes:read` 或 `wiki:read`）：当前租户的分组与笔记目录树摘要
- `meow://wiki/schema`（需 `wiki:read`）：Wiki 目录与编纂规范
- `meow://todos/today`（需 `todos:read`）：今日到期与逾期未完成待办
- `meow://tasks/board`（需 `tasks:read`）：全部计划及首个未归档计划的看板
- `meow://memories/long`（需 `memories:read`）：所有活跃长期记忆列表
- `meow://memories/active`（需 `memories:read`）：近期活跃记忆概览（长期 + 中期 + 未过期短期）

---

## 7. 前端页面与交互规划

沿用仓库已有的 React 19 + Tailwind v4 + shadcn/ui + Lucide Icons 体系：

1. **登录 / 注册页（`/login`, `/register`）**：简洁卡片式鉴权入口。
2. **主工作台布局**：左侧窄主导航栏（笔记 / 待办 / 计划 / 知识库 / 记忆 / 全局搜索 / 回收站 / 设置 + 账户切换退出）。
3. **笔记页（`/notes`）**：经典三栏可调宽度布局（复用已安装的 `react-resizable-panels`）：
   - 左栏：多级树形分组目录 + 标签筛选 + 新建/导入入口；
   - 中栏：笔记列表（类型角标 `MD`/`TXT`、置顶标识、更新时间和 AI 来源角标）；
   - 右栏：标题、分组与标签编辑栏 + Markdown（编辑 / 分屏 / 预览）或 TXT 纯文本编辑器 + 导出/删除操作。
4. **知识库页（`/knowledge`、`/knowledge/{id}`）**：侧栏为知识库列表，主区为搜索框与文档列表；阅读页分段加载长文档，并定位到搜索命中的片段。
5. **记忆页（`/memories`）**：
   - 顶部三层切换（短期 / 中期 / 长期）+ 「已过期待整理」筛选 + 重要度/标签过滤；
   - 卡片流展示原子记忆（标注来源 `人工` / `AI · Key名`、剩余有效期、重要度、命中次数、溯源折叠展开）；
   - 支持勾选多条记忆点击「提炼升级」，弹出提炼弹窗生成中期/长期记忆。
6. **全局搜索（Command Palette `Cmd/Ctrl + K` + 搜索页）**：复用已安装的 `cmdk`，展示当前检索模式角标（`混合语义检索` / `纯文本检索`），同时呈现笔记与记忆结果。
7. **回收站（`/trash`）**：按笔记与记忆分类展示软删除项目，支持一键恢复或永久清理。
8. **设置页（`/settings`）**：
   - **Embedding 模型配置**：添加 / 切换 / 删除模型、测试连接、一键重建索引；
   - **MCP 接入与 API Keys**：创建/吊销 Key、勾选权限 Scope、直接生成可复制的 MCP 客户端 JSON 配置片段（含当前服务 `/mcp` 地址）；
   - **AI 操作审计日志**：按时间轴查看每次 MCP 读写与变更记录。

---

## 8. 目录结构规划

```text
meow-memo/
├── backend/
│   ├── pyproject.toml           # Python 依赖与工具配置 (uv / pip)
│   ├── alembic.ini              # 数据库迁移配置
│   ├── alembic/                 # 迁移脚本（兼容 SQLite & PostgreSQL）
│   ├── .env.example             # DATABASE_URL / APP_SECRET_KEY 示例
│   ├── app/
│   │   ├── main.py              # FastAPI 入口，挂载 /api/v1 与 /mcp
│   │   ├── core/                # config, database, security (JWT/Fernet/API Key)
│   │   ├── models/              # SQLAlchemy 2.0 模型定义
│   │   ├── schemas/             # Pydantic 请求/响应模型
│   │   ├── services/            # auth, notes, memories, search, embedding, audit
│   │   ├── api/v1/              # REST 路由
│   │   └── mcp/                 # MCP Server (Streamable HTTP)、Tools & Resources
│   └── tests/                   # pytest 集成测试（覆盖多租户隔离、双库、MCP、检索降级）
├── src/                         # 前端 React 应用
│   ├── lib/                     # api.ts (JWT 拦截器), auth.ts
│   ├── components/              # 布局、分组树、MD/TXT 编辑器、记忆卡片、提炼弹窗
│   ├── pages/                   # Login, Notes, Memories, Trash, Settings
│   └── router/                  # 受保护路由与页面注册
└── docs/
    └── design.md                # 本文档
```

---

## 9. 分阶段实施计划

- **M1：后端基础设施与多租户鉴权**
  搭建 `backend/` FastAPI + SQLAlchemy 2.0 Async + Alembic，验证 SQLite 与 PostgreSQL 配置切换，完成注册/登录/JWT 鉴权与租户隔离底座。
- **M2：笔记与记忆核心 API**
  实现多级分组、笔记 CRUD、`.md`/`.txt` 导入导出、软删除回收站，以及短期/中期/长期记忆 CRUD、TTL 过期处理与提炼升级链路。
- **M3：检索引擎与可选 Embedding 配置**
  实现纯文本关键词检索、租户级 OpenAI-compatible Embedding 配置（加密存储）、向量缓存与混合排序、自动降级与索引重建。
- **M4：MCP Streamable HTTP 服务与安全审计**
  实现 API Key 精细权限管理、`/mcp` Streamable HTTP 挂载、全套 Notes/Memories Tools & Resources 及审计日志。
- **M5：前端完整界面联调与端到端测试**
  落地登录、笔记三栏工作台（MD/TXT 编辑器）、记忆分层与提炼界面、全局搜索、回收站、设置页（Embedding + MCP Keys + 审计日志），并补全自动化测试。
