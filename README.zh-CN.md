<p align="center">
  <img src="public/favicon.svg" alt="Meow Memo" width="96" height="96">
</p>

<h1 align="center">Meow Memo</h1>

<p align="center">面向人类与 AI Agent 协同使用的多租户笔记与分层记忆系统。</p>

<p align="center"><a href="README.md">English</a> | <b>简体中文</b></p>

<p align="center">
  <img src="docs/images/notes-zh-CN.webp" alt="分屏编辑 Markdown 笔记" width="100%">
</p>

- [核心功能](#核心功能)
- [界面截图](#界面截图)
- [快速启动](#快速启动)
- [部署](#部署)
- [接入 MCP 客户端](#接入-mcp-客户端)
- [使用说明](#使用说明)
- [文件存储配置](#文件存储配置)
- [开发](#开发)

## 核心功能

- **笔记**：支持 Markdown（编辑 / 分屏 / 预览）与纯文本 `.txt`，多级分组、标签、置顶、`.md` / `.txt` 批量导入、单篇导出与全量 `.zip` 导出。
- **待办与计划**：在「待办 → 今天」一起查看到期和逾期的待办与计划任务。用「计划」跟进旅行、阅读、学习等多阶段事项，支持看板、列表、月历、协作和归档。
- **分层记忆**：记忆分为**短期 / 中期 / 长期**三层，短期默认 7 天过期。可将一条或多条记忆提炼升级到更高层级并保留来源，也可关联笔记、查看 AI 命中次数。
- **知识库**：收集手册、论文、合同等外部资料，支持上传 PDF、Word（`.docx`）、Markdown、TXT，也可导入网页或粘贴文本。搜索直接给出原文、页码与章节，片段可摘录为笔记或记忆并保留原文链接。扫描版 PDF 需先做文字识别。
- **LLM Wiki**：把笔记和知识库文档编译成互相链接的词条，可以提问、巡检和自动处理。在网页中编译和提问需先在「设置 → AI 配置」添加大模型，也可由外部 Agent 通过 MCP 编写词条。
- **语义检索**：每个账户可添加 Embedding 模型（OpenRouter、阿里云百炼或 OpenAI 兼容接口），密钥加密存储。未配置或接口异常时自动改用关键词检索。
- **好友与协作**：与好友共享笔记、分组、待办清单和计划，并区分只读和编辑权限。笔记还可生成公开链接，并设置密码。
- **MCP 接口**：通过 Streamable HTTP `/mcp` 提供 27 个工具。每个账户可签发多把 API Key，并按模块分别授予读、写权限。AI 的写操作会记入审计日志，删除的内容先进回收站，彻底删除只能在网页端操作。
- **多租户与双数据库**：每个账户的数据相互隔离，数据库可选 **SQLite**（默认）或 **PostgreSQL**。

详细设计见 [产品与技术设计文档](docs/v1-design.md)。

## 界面截图

| 计划 | 待办 |
| :---: | :---: |
| ![计划](docs/images/plans-zh-CN.webp) | ![待办](docs/images/todos-zh-CN.webp) |
| **记忆** | **知识库** |
| ![记忆](docs/images/memories-zh-CN.webp) | ![知识库](docs/images/library-zh-CN.webp) |

## 快速启动

### Docker Compose

需要 Docker Compose 2.20 或更高版本。

```bash
cp .env.example .env    # 必填 APP_SECRET_KEY，可用 openssl rand -hex 32 生成
docker compose up -d --build
```

打开 `http://localhost:8080` 注册账户，第一个注册的账户是超级管理员。数据库、端口等配置见[部署](#部署)。

### 本地开发

需要 Python 3.13、[uv](https://docs.astral.sh/uv/)、Node.js 22.12 或更高版本。

```bash
./scripts/dev.sh
```

脚本会安装缺少的依赖，并使用本地 SQLite（`backend/data/meow_memo.db`）启动前端 `http://127.0.0.1:28418` 和后端 `http://127.0.0.1:28419`。**占用这两个端口的进程会被终止。** 分别启动前后端的方法见[开发](#开发)。

## 部署

### 选择数据库

使用 Docker Compose 时，在根目录的 `.env` 中选择：

| 数据库 | 配置 |
| --- | --- |
| SQLite（默认） | 无需配置 |
| 自带的 PostgreSQL | 设置 `COMPOSE_PROFILES=postgres`、`POSTGRES_PASSWORD`，并启用指向 `postgres:5432` 的 `DATABASE_URL` |
| 已有的（共用的）PostgreSQL | 只需把 `DATABASE_URL` 改为它的地址，请使用单独的数据库 |

切换数据库不会迁移已有数据。

### 更新与备份

- **更新**：拉取代码，再运行 `docker compose up -d --build`。使用 PostgreSQL 时，后端容器每次启动都会先执行数据库迁移。
- **备份**：SQLite 数据库和上传的文件在 `data` 数据卷，自带的 PostgreSQL 在 `postgres` 数据卷。请连同 `.env` 一起备份，更换 `APP_SECRET_KEY` 后，已保存的模型密钥等无法解密。
- `docker compose down -v` 会删除以上数据卷。

### HTTPS 与反向代理

Docker Compose 只提供 HTTP，端口用 `WEB_PORT` 修改。对外提供服务时，请在前面加一层 HTTPS 反向代理：

- 传递 `Host` 和 `X-Forwarded-Proto`。
- 请求体上限和超时要能容纳最大 1024 MB 的上传。
- 避免在日志中记录含签名或分享凭证的查询参数。

### 不使用 Docker

1. 在 `backend/.env` 中设置自己的 `APP_SECRET_KEY`，按[开发](#开发)中的说明准备后端，启动时去掉 `--reload`。后台任务在后端进程内运行，请只启动一个进程。
2. 将 `npm run build` 生成的 `dist/` 发布到 HTTPS 站点根目录，并把 `/api` 和 `/mcp` 代理到后端。
3. 前端路由（如 `/notes/new`、`/tasks`）应回退到 `index.html`。
4. 为 `index.html` 和 `version.json` 设置 `Cache-Control: no-cache`，让浏览器及时发现更新。

## 接入 MCP 客户端

登录后在「设置 → MCP 密钥」签发一把 API Key，然后添加到 MCP 客户端：

```json
{
  "mcpServers": {
    "meow-memo": {
      "url": "http://localhost:8080/mcp",
      "headers": {
        "Authorization": "Bearer mm_live_你的密钥"
      }
    }
  }
}
```

以上是 Docker Compose 的默认地址。使用 `./scripts/dev.sh` 时改为 `http://127.0.0.1:28419/mcp`，对外部署时改为自己的域名。

权限分为 `wiki`、`notes`、`todos`、`tasks`、`knowledge`、`memories`、`friends`、`account`，各有 `:read` 和 `:write`，客户端只会看到 Key 有权使用的工具。工具清单见[设计文档第 6 节](docs/v1-design.md#6-mcp-接口设计mcp-streamable-http)，计划相关的调用示例见 [MCP 计划操作](docs/v1-design.md#611-计划与待办)。

## 使用说明

### 从笔记到计划

1. 在「计划」选择模板或自定义阶段。通用计划从「待开始 → 进行中 → 已完成」起步。旧计划保留原有阶段，代号、任务类型与每个阶段的任务数量上限可在相应的高级设置中查看。
2. 在笔记中选中文字后右键，或点击「从笔记安排事项」，可保存为待办、加入已有计划，或从笔记新建计划。导入 Markdown 清单前可逐项选择，已勾选项自动归入完成阶段。原文保留，之后的进度在「关联的计划与事项」中查看，勾选原文不会再次改动计划。
3. 在无筛选的计划页点击「AI 回顾」，或从笔记选择「AI 拆解」。点击「生成建议」才会把提示中列出的内容发给设置里启用的模型。预览后勾选要添加的任务，已有的同名任务默认不选。
4. 在编辑计划时选择「归档计划」并保存。归档计划可从「已归档」打开或取消归档，任务从今日视图移除。阶段和历史内容保留。

外部 Agent 也可以通过 MCP 读笔记、拆解计划、写入步骤和回顾进度。

### 文件与附件

在笔记中使用「插入图片」、粘贴或拖入图片会生成 Markdown 插图，正文图片不计入附件数。通过「附件」面板上传的图片会保留为附件，插入正文并保存后转为正文图片。拖入其他文件会添加附件并插入下载链接。

公开分享包含已保存的正文图片和所有附件。附件上传和删除立即生效，设有密码的分享需要先解锁。移除正文中的图片并保存后，该图不再随笔记公开分享。未被正文引用的图片仍占用空间，可在「文件管理」中清理。

待办和任务详情支持添加、预览及下载附件。新建时选择的文件会在记录保存后上传。已有记录的附件独立保存。只读协作者可以查看和下载，编辑者可以上传和删除。文件计入资源所有者的存储空间，单文件上限也按所有者等级计算。

| 等级 | Lv.1 | Lv.2 | Lv.3 | Lv.4 | Lv.5 | Lv.6 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 单文件上限 | 20 MB | 50 MB | 100 MB | 200 MB | 500 MB | 1024 MB |

「设置 → 文件管理」可以按模块、类型和文件名查找图片和附件，查看占用或删除。删除的文件先进回收站：原有链接失效，恢复后重新可用；回收站中的内容继续占用配额，彻底删除后才释放空间。彻底删除一条记录时，其附件一并清理。

### 添加到手机主屏幕

<img src="docs/images/mobile-zh-CN.webp" alt="手机上的待办" width="260">

用手机打开 HTTPS 站点，登录后在「我的」或「设置 → 外观与语言」中选择「安装 Meow Memo」或「添加到主屏幕」。如未出现系统安装弹窗，可按页面提示操作。

- iPhone 使用 Safari 的「共享 → 添加到主屏幕」。如有「作为网页 App 打开」选项，请开启它。
- Android 使用 Chrome 菜单中的「安装应用」或「添加到主屏幕」。仅创建网页快捷方式时，打开后可能仍会显示浏览器地址栏。

从应用图标启动默认进入笔记。部分设备支持长按图标，选择「新建笔记」「新建待办」或「我的计划」。新建笔记时，点击保存才会创建记录。应用需要联网，未启用离线缓存。检测到新版本时会提示手动刷新，请先保存正在编辑的内容。

## 文件存储配置

使用 Docker Compose 时在根目录的 `.env` 中配置，否则在 `backend/.env` 中配置。修改后，Docker 部署运行 `docker compose up -d`，其他方式重启后端。

默认使用 `STORAGE_BACKEND=local`，文件保存在后端目录下的 `data/uploads`（Docker 中位于 `data` 数据卷）。不使用 Docker 时，可用 `STORAGE_LOCAL_DIR` 改为其他持久化目录。备份和迁移时要同时保留数据库及实际文件。

使用远程存储时，创建私有桶，按 [backend/.env.example](backend/.env.example) 设置 `S3_BUCKET`、`S3_ACCESS_KEY_ID`、`S3_SECRET_ACCESS_KEY` 和可选的 `S3_PREFIX`。后端需要有权读、写和删除该前缀下的对象。

| 存储 | `STORAGE_BACKEND` | `S3_ENDPOINT_URL` | `S3_REGION` | `S3_FORCE_PATH_STYLE` |
| --- | --- | --- | --- | --- |
| AWS S3 | `s3` | 留空 | 桶所在区域 | `false` |
| MinIO | `s3` | 例如 `http://127.0.0.1:9000` | 服务配置的区域 | `true` |
| [阿里云 OSS](https://www.alibabacloud.com/help/en/oss/developer-reference/use-aws-sdks-to-access-oss) | `oss` | 例如 `https://s3.oss-cn-hangzhou.aliyuncs.com` | `cn-hangzhou` | `false` |
| [Cloudflare R2](https://developers.cloudflare.com/r2/api/s3/api/) | `r2` | `https://<ACCOUNT_ID>.r2.cloudflarestorage.com` | `auto` | `true` |

- 在 Docker 中访问本机的 MinIO 时，主机名使用 `host.docker.internal`。
- 本地与远程之间切换只改变新文件的写入位置。保留原目录和远程配置才能继续访问旧文件。所有远程文件共用一套 S3 配置，更换远程桶、服务商或前缀前，需先按原对象键迁移文件。
- 应用通过后端提供文件，请勿把上传目录公开映射成静态站点。私有预览和下载链接的签名有效期为 15 分钟。

## 开发

技术栈：React 19、Vite 8、FastAPI、SQLAlchemy 2、Alembic。

### 启动后端

```bash
cd backend
cp .env.example .env
uv sync --python 3.13
uv run uvicorn app.main:app --reload --port 8000
```

默认使用 SQLite，启动时自动创建并升级数据库，无需执行迁移。如需使用 PostgreSQL，先建一个空数据库，再编辑 `backend/.env` 中的 `DATABASE_URL`：

```env
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/meow_memo
```

PostgreSQL 的表结构只由 Alembic 管理。首次启动前和每次更新代码后，先执行迁移，否则后端会拒绝启动并提示要运行的命令：

```bash
cd backend
uv run alembic upgrade head
```

如果 PostgreSQL 中的表是旧版后端启动时自动创建的，没有迁移版本记录，请先在建表时的那个版本上执行一次 `uv run alembic stamp head`，再更新代码并迁移。

### 启动前端

```bash
npm install
npm run dev
```

访问 `http://localhost:5173`。Vite 会把 `/api` 与 `/mcp` 代理至 `http://127.0.0.1:8000`。

### 添加测试数据（可选）

为本地账户写入一批演示用的笔记、待办、计划和记忆。请先注册账户：

```bash
cd backend
uv run python scripts/seed_dev_data.py                                  # 写入首个账户（超级管理员）
uv run python scripts/seed_dev_data.py --email you@example.com          # 指定账户
uv run python scripts/seed_dev_data.py --reset                          # 清除已写入的测试数据后重新生成
uv run python scripts/seed_dev_data.py --clean                          # 仅清除测试数据
```

重复执行不会产生重复数据。

### 测试与检查

```bash
# 后端测试
cd backend && uv run pytest -v

# 前端检查与构建（在项目根目录运行）
npm run lint && npm run build
```
