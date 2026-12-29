# Meow Memo (v1)

面向人类与 AI Agent 协同使用的多租户笔记与分层记忆系统。

## 核心功能

- **多租户与双数据库切换**：账号级数据隔离（`1 账号 = 1 独立租户`），通过 `DATABASE_URL` 自由切换 **SQLite**（默认开箱）与 **PostgreSQL**。
- **笔记模块（Notes）**：支持 Markdown（编辑 / 分屏 / 预览）与纯文本 `.txt`，多级树形分组、标签、置顶、`.md`/`.txt` 批量导入、单篇导出与全量 `.zip` 导出、软删除回收站。
- **分层记忆模块（Memories）**：原子化记忆分为 **短期 / 中期 / 长期** 三层，短期默认 7 天 TTL 过期管理；支持单条或多条合并**提炼升级**并保留溯源链路，支持关联笔记与 AI 命中计数。
- **渐进式语义检索**：每账户可在设置页自行配置 OpenAI-compatible Embedding 模型（如 OpenRouter / OpenAI / Ollama，密钥加密存储）开启混合语义检索；未配置或接口异常时自动无感降级为纯文本关键词检索。
- **MCP 接口（Streamable HTTP `/mcp`）**：支持每账户签发多把精细权限 API Key（`notes:read`、`notes:write`、`memories:read`、`memories:write`），内置全套 Notes/Memories Tools（含 Agent 开场上下文 `get_memory_context` 与 `promote_memory`）与 Resources，所有 AI 写操作标注来源并写入审计日志，删除统一走回收站软删除。

详细产品与技术设计见 [docs/v1-design.md](docs/v1-design.md)。

## 快速启动

### 一键启动（本地默认 SQLite）

```bash
./scripts/dev.sh
```

脚本固定使用高位端口（前端 `28418`，后端 `28419`），启动前会自动检查端口占用并终止冲突进程，默认连接本地 SQLite（`backend/data/meow_memo.db`）。

### 添加测试数据（可选）

为本地账户写入一批演示用的分组、笔记（Markdown / TXT、置顶、Frontmatter、AI 来源、回收站）与三层记忆（TTL 过期、提炼升级溯源、归档、回收站）：

```bash
cd backend
uv run python scripts/seed_dev_data.py                                  # 写入首个账户（超级管理员）
uv run python scripts/seed_dev_data.py --email you@example.com          # 指定账户
uv run python scripts/seed_dev_data.py --reset                          # 清除已写入的测试数据后重新生成
uv run python scripts/seed_dev_data.py --clean                          # 仅清除测试数据
```

数据通过正常的 service 层写入（带审计日志），所有条目都带 `测试数据` 标签，重复执行不会产生重复数据。

### 手动分别启动

#### 1. 启动后端（Python 3.13 + uv + FastAPI）

```bash
cd backend
cp .env.example .env
uv sync --python 3.13
uv run uvicorn app.main:app --reload --port 8000
```

默认使用 SQLite（自动创建 `backend/data/meow_memo.db`）。如需切换 PostgreSQL，编辑 `backend/.env` 中的 `DATABASE_URL`：

```env
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/meow_memo
```

数据库迁移（Alembic）：

```bash
cd backend
uv run alembic upgrade head
```

### 2. 启动前端（React 19 + Vite 8）

```bash
npm install
npm run dev
```

访问 `http://localhost:5173` 注册账户即可开始使用（Vite 已配置 `/api` 与 `/mcp` 代理至 `http://127.0.0.1:8000`）。

### 3. 接入 MCP 客户端

登录 Web 后进入「设置 → MCP 接入与 API Keys」签发一把 API Key，然后复制到你的 MCP 客户端（如 Cursor / Claude Desktop）：

```json
{
  "mcpServers": {
    "meow-memo": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer mm_live_你的密钥"
      }
    }
  }
}
```

## 测试与检查

```bash
# 后端集成测试（覆盖多租户隔离、双库配置、笔记/回收站、记忆流转、Embedding 降级、MCP 权限与审计）
cd backend && uv run pytest -v

# 前端检查与构建
npm run lint && npm run build
```
