# Meow Memo (v1)

面向人类与 AI Agent 协同使用的多租户笔记与分层记忆系统。

## 核心功能

- **多租户与双数据库切换**：账号级数据隔离（`1 账号 = 1 独立租户`），通过 `DATABASE_URL` 自由切换 **SQLite**（默认开箱）与 **PostgreSQL**。
- **笔记模块（Notes）**：支持 Markdown（编辑 / 分屏 / 预览）与纯文本 `.txt`，多级树形分组、标签、置顶、`.md`/`.txt` 批量导入、单篇导出与全量 `.zip` 导出、软删除回收站。
- **待办与计划**：在「待办 → 今天」一起查看到期和逾期的待办与计划任务。用「计划」跟进旅行、阅读、学习等多阶段事项，支持看板、列表、月历、协作和归档。
- **分层记忆模块（Memories）**：原子化记忆分为 **短期 / 中期 / 长期** 三层，短期默认 7 天 TTL 过期管理；支持单条或多条合并**提炼升级**并保留溯源链路，支持关联笔记与 AI 命中计数。
- **知识库模块（Library）**：收集手册、论文、合同等外部资料，支持 PDF、Word（`.docx`）、Markdown、TXT 上传，网页导入和文本粘贴；后台解析并按语义切成片段，搜索直接给出原文、页码与章节。文档只读；扫描版 PDF 需先做文字识别。阅读时可按页跳转，也可把片段摘录为笔记或记忆，并保留指向原文的链接。
- **渐进式语义检索**：每账户可在设置页添加 Embedding 模型（OpenRouter、阿里云百炼或自定义的 OpenAI 兼容接口，密钥加密存储）开启混合语义检索；未配置或接口异常时自动无感降级为纯文本关键词检索。
- **MCP 接口（Streamable HTTP `/mcp`）**：支持每账户签发多把精细权限 API Key（`wiki` / `notes` / `todos` / `tasks` / `knowledge` / `memories` / `friends` / `account` 各分 `:read` 与 `:write`），27 个工具覆盖内容、Wiki 编纂、协作、账户与平台管理，并按 Key 权限动态显示，AI 写操作写入审计日志。所有内容（含附件、子任务、阶段）的删除一律先进回收站，彻底删除与清空回收站只能在网页端操作。工具清单见 [设计文档第 6 节](docs/v1-design.md)。

详细产品与技术设计见 [docs/v1-design.md](docs/v1-design.md)。

## 从笔记到计划

1. 在「计划」选择模板或自定义阶段。通用计划从「待开始 → 进行中 → 已完成」起步。旧计划保留原有阶段，代号、任务类型与每个阶段的任务数量上限可在相应的高级设置中查看。
2. 在笔记中选中文字后右键，或点击「从笔记安排事项」，可保存为待办、加入已有计划，或从笔记新建计划。导入 Markdown 清单前可逐项选择，已勾选项自动归入完成阶段。原文保留，之后的进度在「关联的计划与事项」中查看，勾选原文不会再次改动计划。
3. 在无筛选的计划页点击「AI 回顾」，或从笔记选择「AI 拆解」。点击「生成建议」才会把提示中列出的内容发给设置里启用的模型。预览后勾选要添加的任务，已有的同名任务默认不选。
4. 在编辑计划时选择「归档计划」并保存。归档计划可从「已归档」打开或取消归档，任务从今日视图移除。阶段和历史内容保留。

外部 Agent 可以直接用 MCP 读笔记、拆解计划、写入步骤和回顾进度。工具名不变，权限沿用 `tasks:read`、`tasks:write`，调用示例见 [MCP 计划操作](docs/v1-design.md#611-计划与待办)。

## 添加到手机主屏幕

用手机打开 HTTPS 站点，登录后在「我的」或「设置 → 外观与语言」中选择「安装 Meow Memo」或「添加到主屏幕」。如未出现系统安装弹窗，可按页面提示操作。

- iPhone 使用 Safari 的「共享 → 添加到主屏幕」。如有「作为网页 App 打开」选项，请开启它。
- Android 使用 Chrome 菜单中的「安装应用」或「添加到主屏幕」。仅创建网页快捷方式时，打开后可能仍会显示浏览器地址栏。

从应用图标启动默认进入笔记。部分设备支持长按图标，选择「新建笔记」「新建待办」或「我的计划」。新建笔记时，点击保存才会创建记录。应用需要联网，未启用离线缓存。生产版本检测到更新时会提示手动刷新，请先保存正在编辑的内容。

部署时将 `npm run build` 生成的 `dist/` 发布到 HTTPS 站点根目录，保留 `/api` 和 `/mcp` 的后端代理。静态文件应按原路径提供，前端路由（包括 `/notes/new`、`/todos/new` 和 `/tasks`）应回退到 `index.html`。建议为 `index.html` 和 `version.json` 设置 `Cache-Control: no-cache`，让浏览器及时检查更新。

## 文件与附件

在笔记中使用「插入图片」、粘贴或拖入图片会生成 Markdown 插图，正文图片不计入附件数。通过「附件」面板上传的图片会保留为附件，插入正文并保存后转为正文图片。拖入其他文件会添加附件并插入下载链接。

公开分享包含已保存的正文图片和所有附件。附件上传和删除立即生效，设有密码的分享需要先解锁。移除正文中的图片并保存后，该图不再随笔记公开分享。未被正文引用的图片仍占用空间，可在「文件管理」中清理。

待办和任务详情支持添加、预览及下载附件。新建时选择的文件会在记录保存后上传。已有记录的附件独立保存。只读协作者可以查看和下载，编辑者可以上传和删除。文件计入资源所有者的存储空间，单文件上限也按所有者等级计算。

| 等级 | Lv.1 | Lv.2 | Lv.3 | Lv.4 | Lv.5 | Lv.6 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 单文件上限 | 20 MB | 50 MB | 100 MB | 200 MB | 500 MB | 1024 MB |

「设置 → 文件管理」可以按模块、类型和文件名查找图片和附件，查看占用或删除。删除的文件先进回收站：原有链接失效，恢复后重新可用；回收站中的内容继续占用配额，彻底删除后才释放空间。彻底删除一条记录时，其附件一并清理。

### 配置存储

在 `backend/.env` 中配置，修改后重启后端。默认使用 `STORAGE_BACKEND=local`，从 `backend` 启动时，文件保存在 `backend/data/uploads`。可用 `STORAGE_LOCAL_DIR` 指向持久化目录。备份和迁移时要同时保留数据库及实际文件。

使用远程存储时，创建私有桶，按 [backend/.env.example](backend/.env.example) 设置 `S3_BUCKET`、`S3_ACCESS_KEY_ID`、`S3_SECRET_ACCESS_KEY` 和可选的 `S3_PREFIX`。后端需要有权读、写和删除该前缀下的对象。

| 存储 | `STORAGE_BACKEND` | `S3_ENDPOINT_URL` | `S3_REGION` | `S3_FORCE_PATH_STYLE` |
| --- | --- | --- | --- | --- |
| AWS S3 | `s3` | 留空 | 桶所在区域 | `false` |
| MinIO | `s3` | 例如 `http://127.0.0.1:9000` | 服务配置的区域 | `true` |
| [阿里云 OSS](https://www.alibabacloud.com/help/en/oss/developer-reference/use-aws-sdks-to-access-oss) | `oss` | 例如 `https://s3.oss-cn-hangzhou.aliyuncs.com` | `cn-hangzhou` | `false` |
| [Cloudflare R2](https://developers.cloudflare.com/r2/api/s3/api/) | `r2` | `https://<ACCOUNT_ID>.r2.cloudflarestorage.com` | `auto` | `true` |

- 本地与远程之间切换只改变新文件的写入位置。保留原目录和远程配置才能继续访问旧文件。所有远程文件共用一套 S3 配置，更换远程桶、服务商或前缀前，需先按原对象键迁移文件。
- 生产环境请更换默认 `APP_SECRET_KEY`，使用 HTTPS，并为反向代理设置足够的请求体上限和上传超时。应用通过后端提供文件，请勿把上传目录公开映射成静态站点。私有预览和下载链接签名有效期为 15 分钟，避免记录含签名或分享凭证的查询参数。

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

### Docker Compose 部署

需要 Docker Compose 2.20 或更高版本。

```bash
cp .env.example .env    # 必填 APP_SECRET_KEY，可用 openssl rand -hex 32 生成
docker compose up -d --build
```

打开 `http://localhost:8080`，第一个注册的账户是超级管理员。MCP 地址为 `http://localhost:8080/mcp`。端口用 `WEB_PORT` 修改。

数据库在根目录的 `.env` 中选择：

| 数据库 | 配置 |
| --- | --- |
| SQLite（默认） | 无需配置 |
| 自带的 PostgreSQL | 设置 `COMPOSE_PROFILES=postgres`、`POSTGRES_PASSWORD`，并启用指向 `postgres:5432` 的 `DATABASE_URL` |
| 已有的（共用的）PostgreSQL | 只需把 `DATABASE_URL` 改为它的地址，请使用单独的数据库 |

- 使用 PostgreSQL 时，后端容器每次启动都会先执行数据库迁移。更新版本只需拉取代码，再运行 `docker compose up -d --build`。
- 切换数据库不会迁移已有数据。
- SQLite 数据库和上传的文件在 `data` 数据卷，自带的 PostgreSQL 在 `postgres` 数据卷。备份时连同 `.env` 一起保存。`docker compose down -v` 会删除这些数据。
- 对外提供服务时，请在前面加一层 HTTPS 反向代理，并传递 `Host` 和 `X-Forwarded-Proto`，请求体上限和超时要能容纳最大 1024 MB 的上传。

### 手动分别启动

#### 1. 启动后端（Python 3.13 + uv + FastAPI）

```bash
cd backend
cp .env.example .env
uv sync --python 3.13
uv run uvicorn app.main:app --reload --port 8000
```

默认使用 SQLite，启动时自动创建并升级 `backend/data/meow_memo.db`，无需执行迁移。如需使用 PostgreSQL，先建一个空数据库，再编辑 `backend/.env` 中的 `DATABASE_URL`：

```env
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/meow_memo
```

PostgreSQL 的表结构只由 Alembic 管理。首次启动前和每次更新代码后，先执行迁移，否则后端会拒绝启动并提示要运行的命令：

```bash
cd backend
uv run alembic upgrade head
```

如果 PostgreSQL 中的表是旧版后端启动时自动创建的，没有迁移版本记录，请先在建表时的那个版本上执行一次 `uv run alembic stamp head`，再更新代码并迁移。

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
