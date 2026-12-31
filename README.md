<p align="center">
  <img src="public/favicon.svg" alt="Meow Memo" width="96" height="96">
</p>

<h1 align="center">Meow Memo</h1>

<p align="center">A multi-tenant notes and tiered memory system, built for people and AI agents to use together.</p>

<p align="center"><b>English</b> | <a href="README.zh-CN.md">简体中文</a></p>

<p align="center">
  <img src="docs/images/notes-en.webp" alt="A Markdown note in split view" width="100%">
</p>

- [Features](#features)
- [Screenshots](#screenshots)
- [Quick start](#quick-start)
- [Deployment](#deployment)
- [Connect an MCP client](#connect-an-mcp-client)
- [User guide](#user-guide)
- [File storage](#file-storage)
- [Development](#development)

## Features

- **Notes**: Write in Markdown (edit, split or preview) or plain `.txt`. Organize with nested groups, tags and pins, import `.md` and `.txt` files in bulk, and export a single note or everything as a `.zip`.
- **Todos and plans**: See due and overdue todos and plan tasks together under **Todos → Today**. Use **Plans** for anything with several stages, such as travel, reading or study, with board, list and calendar views, collaboration and archiving.
- **Tiered memories**: Memories are **short-term, mid-term or long-term**. Short-term ones expire after 7 days by default. Distill one or more memories into a higher tier while keeping track of their sources, link them to notes, and see how often AI has used them.
- **Library**: Collect manuals, papers, contracts and other reference material. Upload PDF, Word (`.docx`), Markdown or TXT files, import web pages, or paste text. Search returns the original passage with its page and section, and you can save passages as notes or memories that link back to the source. Scanned PDFs need OCR first.
- **LLM Wiki**: Compile notes and library documents into interlinked entries, then ask questions, check the Wiki for problems and automate the upkeep. To compile and ask in the web app, first add a chat model under **Settings → AI Settings**. External agents can also write entries over MCP.
- **Semantic search**: Each account can add an embedding model from OpenRouter, Alibaba Cloud Model Studio or any OpenAI-compatible API. Keys are stored encrypted. Search falls back to keywords when no model is set up or the API fails.
- **Friends and collaboration**: Share notes, groups, todo lists and plans with friends, with view-only or edit access. Notes can also have a public link, optionally protected by a password.
- **MCP server**: 27 tools over Streamable HTTP at `/mcp`. Each account can issue several API keys, with separate read and write access for each module. Writes by AI are recorded in the audit log. Deleted content goes to the trash first, and only the web app can delete it permanently.
- **Multi-tenant, two databases**: Each account's data is isolated. Run on **SQLite** (default) or **PostgreSQL**.

For details, see the [product and technical design](docs/v1-design.md) (in Chinese).

## Screenshots

| Plans | Todos |
| :---: | :---: |
| ![Plans](docs/images/plans-en.webp) | ![Todos](docs/images/todos-en.webp) |
| **Memories** | **Library** |
| ![Memories](docs/images/memories-en.webp) | ![Library](docs/images/library-en.webp) |

## Quick start

### Docker Compose

Requires Docker Compose 2.20 or later.

```bash
cp .env.example .env    # APP_SECRET_KEY is required; generate one with: openssl rand -hex 32
docker compose up -d --build
```

Open `http://localhost:8080` and register. The first account becomes the super admin. See [Deployment](#deployment) for the database, port and other settings.

### Local development

Requires Python 3.13, [uv](https://docs.astral.sh/uv/) and Node.js 22.12 or later.

```bash
./scripts/dev.sh
```

The script installs missing dependencies, then starts the frontend at `http://127.0.0.1:28418` and the backend at `http://127.0.0.1:28419` with a local SQLite database (`backend/data/meow_memo.db`). **It stops any process already using either port.** To start the two separately, see [Development](#development).

## Deployment

### Choose a database

With Docker Compose, choose the database in `.env` in the project root:

| Database | Settings |
| --- | --- |
| SQLite (default) | None |
| Bundled PostgreSQL | Set `COMPOSE_PROFILES=postgres` and `POSTGRES_PASSWORD`, and enable the `DATABASE_URL` that points to `postgres:5432` |
| Existing (shared) PostgreSQL | Set `DATABASE_URL` to its address. Use a separate database for Meow Memo |

Switching databases does not move existing data.

### Update and back up

- **Update**: Pull the code and run `docker compose up -d --build` again. With PostgreSQL, the backend container runs database migrations every time it starts.
- **Back up**: The SQLite database and uploaded files are in the `data` volume, and the bundled PostgreSQL is in the `postgres` volume. Back up `.env` with them: if `APP_SECRET_KEY` changes, saved model keys and other encrypted values can no longer be decrypted.
- `docker compose down -v` deletes these volumes.

### HTTPS and reverse proxy

Docker Compose serves plain HTTP. Change the port with `WEB_PORT`. To make the site public, put an HTTPS reverse proxy in front of it:

- Pass on `Host` and `X-Forwarded-Proto`.
- Set the request body limit and timeouts high enough for uploads of up to 1024 MB.
- Keep query parameters that contain signatures or share credentials out of the logs.

### Without Docker

1. Set your own `APP_SECRET_KEY` in `backend/.env`, prepare the backend as described in [Development](#development), and start it without `--reload`. Run only one process, because background jobs run inside it.
2. Run `npm run build`, publish `dist/` at the root of an HTTPS site, and proxy `/api` and `/mcp` to the backend.
3. Make frontend routes such as `/notes/new` and `/tasks` fall back to `index.html`.
4. Send `Cache-Control: no-cache` for `index.html` and `version.json` so that browsers notice updates promptly.

## Connect an MCP client

Sign in, issue an API key under **Settings → MCP API Keys**, and add it to your MCP client:

```json
{
  "mcpServers": {
    "meow-memo": {
      "url": "http://localhost:8080/mcp",
      "headers": {
        "Authorization": "Bearer mm_live_YOUR_KEY"
      }
    }
  }
}
```

This is the default Docker Compose address. With `./scripts/dev.sh`, use `http://127.0.0.1:28419/mcp`. For a public site, use your own domain.

The scopes are `wiki`, `notes`, `todos`, `tasks`, `knowledge`, `memories`, `friends` and `account`, each with `:read` and `:write`. Clients only see the tools their key can use. The design document (in Chinese) has the [list of tools](docs/v1-design.md#6-mcp-接口设计mcp-streamable-http) and [examples for plans](docs/v1-design.md#611-计划与待办).

## User guide

### From notes to plans

1. In **Plans**, choose a template or define your own stages. A general plan starts with **To Do → In Progress → Done**. Older plans keep their stages. Codes, task types and the task limit for each stage are under the relevant advanced settings.
2. Select text in a note and right-click, or choose **Plan from this note**, to save it as a todo, add it to an existing plan or create a new plan. When importing a Markdown checklist, you can pick individual items, and checked items go to the completed stage. The note itself is not changed. Follow progress under **Linked plans and items**; checking items off in the note later does not update the plan.
3. Choose **AI review** on a plan page with no filters, or **AI suggestions** from a note. The content listed in the prompt is sent to the model enabled in Settings only after you choose **Generate suggestions**. Preview the results and select the tasks to add. Tasks whose names already exist are not selected by default.
4. To archive a plan, choose **Archive plan** while editing it, then save. You can open or unarchive it from **Archived**. Its tasks no longer appear in Today, but its stages and history are kept.

External agents can also read notes, break down plans, add steps and review progress over MCP.

### Files and attachments

Use **Insert image**, paste or drag an image into a note to add it as a Markdown image. Inline images do not count as attachments. An image uploaded in the **Attachments** panel stays an attachment until you insert it into the text and save. Dragging in any other file adds an attachment and inserts a download link.

A public share includes the saved inline images and all attachments. Adding or deleting an attachment takes effect immediately, and password-protected shares must be unlocked first. Once you remove an image from the text and save, it is no longer shared. Unreferenced images still use storage, and you can clean them up in **File management**.

You can add, preview and download attachments on todos and tasks. For a new item, the selected files are uploaded after the item is saved. For an existing item, attachments are saved separately from other edits. Collaborators with view-only access can view and download files, and those with edit access can also upload and delete them. Files count toward the owner's storage, and the owner's level sets the size limit for each file.

| Level | Lv.1 | Lv.2 | Lv.3 | Lv.4 | Lv.5 | Lv.6 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Maximum file size | 20 MB | 50 MB | 100 MB | 200 MB | 500 MB | 1024 MB |

Under **Settings → File management**, you can find images and attachments by module, type or name, check their storage use and delete them. Deleted files go to the trash: their links stop working until the files are restored, and they still count toward the quota until they are permanently deleted. Permanently deleting an item also deletes its attachments.

### Add to your phone's home screen

<img src="docs/images/mobile-en.webp" alt="Todos on a phone" width="260">

Open the HTTPS site on your phone and sign in. Under **Me** or **Settings → Appearance & Language**, choose **Install Meow Memo** or **Add to Home Screen**. If no system prompt appears, follow the instructions on the page.

- On iPhone, use **Share → Add to Home Screen** in Safari. Turn on **Open as Web App** if it is available.
- On Android, use **Install app** or **Add to Home screen** in the Chrome menu. If only a browser shortcut is created, the address bar may still be shown.

The app opens on Notes. On some devices, you can long-press the icon to create a note, add a todo or open your plans. A new note is only created when you save it. The app needs an internet connection and has no offline cache. When a new version is available, it asks you to refresh; save your work first.

## File storage

With Docker Compose, configure storage in `.env` in the project root. Otherwise, use `backend/.env`. To apply changes, run `docker compose up -d` for Docker, or restart the backend.

The default is `STORAGE_BACKEND=local`, which keeps files in `data/uploads` inside the backend directory (in the `data` volume with Docker). Without Docker, you can set `STORAGE_LOCAL_DIR` to another persistent directory. Back up or move the database and the files together.

For remote storage, create a private bucket and set `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` and optionally `S3_PREFIX`, as shown in [backend/.env.example](backend/.env.example). The backend needs permission to read, write and delete objects under that prefix.

| Storage | `STORAGE_BACKEND` | `S3_ENDPOINT_URL` | `S3_REGION` | `S3_FORCE_PATH_STYLE` |
| --- | --- | --- | --- | --- |
| AWS S3 | `s3` | Leave empty | The bucket's region | `false` |
| MinIO | `s3` | For example, `http://127.0.0.1:9000` | The region set on the server | `true` |
| [Alibaba Cloud OSS](https://www.alibabacloud.com/help/en/oss/developer-reference/use-aws-sdks-to-access-oss) | `oss` | For example, `https://s3.oss-cn-hangzhou.aliyuncs.com` | `cn-hangzhou` | `false` |
| [Cloudflare R2](https://developers.cloudflare.com/r2/api/s3/api/) | `r2` | `https://<ACCOUNT_ID>.r2.cloudflarestorage.com` | `auto` | `true` |

- To reach MinIO on the host from Docker, use `host.docker.internal` as the host name.
- Switching between local and remote storage only affects new files. Keep the old directory and remote settings so that existing files stay available. All remote files share one S3 configuration, so before changing the bucket, provider or prefix, move the files and keep their object keys.
- Files are served through the backend. Do not expose the upload directory as a static site. Signed links for private previews and downloads are valid for 15 minutes.

## Development

Built with React 19, Vite 8, FastAPI, SQLAlchemy 2 and Alembic.

### Start the backend

```bash
cd backend
cp .env.example .env
uv sync --python 3.13
uv run uvicorn app.main:app --reload --port 8000
```

SQLite is the default. The database is created and upgraded at startup, with no migrations to run. To use PostgreSQL, create an empty database and edit `DATABASE_URL` in `backend/.env`:

```env
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/meow_memo
```

Alembic alone manages the PostgreSQL schema. Run the migrations before the first start and after every code update. Otherwise the backend refuses to start and tells you which command to run:

```bash
cd backend
uv run alembic upgrade head
```

If an older version of the backend created the PostgreSQL tables at startup, they have no migration version. Run `uv run alembic stamp head` once on the version that created them, then update the code and migrate.

### Start the frontend

```bash
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` and `/mcp` to `http://127.0.0.1:8000`.

### Add sample data (optional)

These commands add sample notes, todos, plans and memories (in Chinese) to a local account. Register an account first:

```bash
cd backend
uv run python scripts/seed_dev_data.py                                  # the first account (super admin)
uv run python scripts/seed_dev_data.py --email you@example.com          # a specific account
uv run python scripts/seed_dev_data.py --reset                          # remove the sample data and add it again
uv run python scripts/seed_dev_data.py --clean                          # only remove the sample data
```

Running it again does not create duplicates.

### Tests and checks

```bash
# Backend tests
cd backend && uv run pytest -v

# Frontend checks and build (from the project root)
npm run lint && npm run build
```
