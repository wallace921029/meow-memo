#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"

# Fixed high ports for local development
FRONTEND_PORT="${FRONTEND_PORT:-28418}"
BACKEND_PORT="${BACKEND_PORT:-28419}"

# Default to local SQLite for dev
DEV_DATABASE_URL="${DATABASE_URL:-sqlite+aiosqlite:///./data/meow_memo.db}"

find_pids_by_port() {
  local port="$1"
  if command -v lsof >/dev/null 2>&1; then
    lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true
  elif command -v fuser >/dev/null 2>&1; then
    fuser -n tcp "$port" 2>/dev/null | tr ' ' '\n' | grep -E '^[0-9]+$' || true
  elif command -v ss >/dev/null 2>&1; then
    ss -tlnp "sport = :$port" 2>/dev/null | grep -oE 'pid=[0-9]+' | cut -d= -f2 | sort -u || true
  fi
}

kill_port_if_occupied() {
  local port="$1"
  local name="$2"
  local pids
  pids="$(find_pids_by_port "$port")"
  if [ -n "$pids" ]; then
    echo "[dev] Port $port ($name) is occupied by PID(s): $(echo "$pids" | tr '\n' ' '). Stopping..."
    for pid in $pids; do
      kill -TERM "$pid" 2>/dev/null || true
    done
    sleep 0.6
    local remaining
    remaining="$(find_pids_by_port "$port")"
    if [ -n "$remaining" ]; then
      echo "[dev] Force killing remaining PID(s) on port $port: $(echo "$remaining" | tr '\n' ' ')"
      for pid in $remaining; do
        kill -KILL "$pid" 2>/dev/null || true
      done
      sleep 0.3
    fi
  fi
}

echo "[dev] Checking ports (Frontend: $FRONTEND_PORT, Backend: $BACKEND_PORT)..."
kill_port_if_occupied "$BACKEND_PORT" "backend"
kill_port_if_occupied "$FRONTEND_PORT" "frontend"

# Ensure backend .env exists for local SQLite dev
if [ ! -f "$BACKEND_DIR/.env" ] && [ -f "$BACKEND_DIR/.env.example" ]; then
  cp "$BACKEND_DIR/.env.example" "$BACKEND_DIR/.env"
  echo "[dev] Created backend/.env from backend/.env.example"
fi

# Ensure dependencies are synced if venv or node_modules missing
if [ ! -d "$BACKEND_DIR/.venv" ]; then
  echo "[dev] Syncing Python backend dependencies..."
  (cd "$BACKEND_DIR" && uv sync --python 3.13)
fi

if [ ! -d "$ROOT_DIR/node_modules" ]; then
  echo "[dev] Installing frontend dependencies..."
  (cd "$ROOT_DIR" && npm install)
fi

BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  trap - EXIT INT TERM
  echo ""
  echo "[dev] Shutting down Meow Memo dev servers..."
  if [ -n "$FRONTEND_PID" ]; then
    kill -TERM "$FRONTEND_PID" 2>/dev/null || true
  fi
  if [ -n "$BACKEND_PID" ]; then
    kill -TERM "$BACKEND_PID" 2>/dev/null || true
  fi
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[dev] Starting Backend (SQLite) on http://127.0.0.1:${BACKEND_PORT} ..."
(
  cd "$BACKEND_DIR"
  export DATABASE_URL="$DEV_DATABASE_URL"
  export CORS_ORIGINS="http://localhost:${FRONTEND_PORT},http://127.0.0.1:${FRONTEND_PORT}"
  exec uv run uvicorn app.main:app --reload --host 127.0.0.1 --port "$BACKEND_PORT"
) &
BACKEND_PID=$!

# Wait briefly for backend health check
for _ in $(seq 1 30); do
  if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
    echo "[dev] Backend exited unexpectedly."
    exit 1
  fi
  if curl -sf "http://127.0.0.1:${BACKEND_PORT}/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.25
done

echo "[dev] Starting Frontend on http://127.0.0.1:${FRONTEND_PORT} ..."
(
  cd "$ROOT_DIR"
  export VITE_PORT="$FRONTEND_PORT"
  export VITE_API_TARGET="http://127.0.0.1:${BACKEND_PORT}"
  exec npm run dev -- --host 127.0.0.1 --port "$FRONTEND_PORT" --strictPort
) &
FRONTEND_PID=$!

echo ""
echo "=================================================="
echo "  Meow Memo Dev Environment Ready (SQLite)"
echo "  Frontend : http://127.0.0.1:${FRONTEND_PORT}"
echo "  Backend  : http://127.0.0.1:${BACKEND_PORT}"
echo "  MCP URL  : http://127.0.0.1:${BACKEND_PORT}/mcp"
echo "  Press Ctrl+C to stop both services"
echo "=================================================="
echo ""

# Run until either server exits. macOS ships bash 3.2, which has no `wait -n`.
while kill -0 "$BACKEND_PID" 2>/dev/null && kill -0 "$FRONTEND_PID" 2>/dev/null; do
  sleep 1
done
echo "[dev] A dev server exited."
exit 1
