#!/usr/bin/env bash
set -euo pipefail

PORT=8765
NO_BROWSER=0
REBUILD=0

usage() {
  cat <<'EOF'
Usage: ./start.sh [--port PORT] [--no-browser] [--rebuild] [-h|--help]

Options:
  --port PORT    Local HTTP port to bind (default: 8765)
  --no-browser   Do not automatically open the browser
  --rebuild      Force rebuilding frontend/dist before startup
  -h, --help     Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port)
      if [[ $# -lt 2 ]]; then
        echo "[LookBusyReader] --port requires a port number" >&2
        exit 1
      fi
      PORT="$2"
      shift 2
      ;;
    --port=*)
      PORT="${1#*=}"
      shift
      ;;
    --no-browser)
      NO_BROWSER=1
      shift
      ;;
    --rebuild)
      REBUILD=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "[LookBusyReader] Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="$ROOT/.venv/bin/python"
FRONTEND_DIR="$ROOT/frontend"
DIST_INDEX="$FRONTEND_DIR/dist/index.html"
BASE_URL="http://127.0.0.1:$PORT"

if [[ ! -x "$PYTHON" ]]; then
  echo "[LookBusyReader] 未找到虚拟环境: $PYTHON" >&2
  echo "请先在项目根目录运行: uv sync" >&2
  exit 1
fi

if [[ "$REBUILD" -eq 1 || ! -f "$DIST_INDEX" ]]; then
  if ! command -v npm >/dev/null 2>&1; then
    echo "[LookBusyReader] 未找到 npm，请先安装 Node.js 20+。" >&2
    exit 1
  fi
  echo "[LookBusyReader] 正在构建本地前端资源 (frontend/dist)..."
  (cd "$FRONTEND_DIR" && npm run build)
fi

check_health() {
  if command -v curl >/dev/null 2>&1; then
    curl -fsS --max-time 2 "$BASE_URL/api/health" >/dev/null 2>&1
  else
    "$PYTHON" -c "import urllib.request; urllib.request.urlopen('$BASE_URL/api/health', timeout=2).read()" >/dev/null 2>&1
  fi
}

open_browser() {
  case "$(uname -s)" in
    Darwin)
      if command -v open >/dev/null 2>&1; then
        open "$BASE_URL" >/dev/null 2>&1 || true
      fi
      ;;
    Linux)
      if command -v xdg-open >/dev/null 2>&1; then
        xdg-open "$BASE_URL" >/dev/null 2>&1 || true
      fi
      ;;
  esac
}

if check_health; then
  echo "[LookBusyReader] 服务已在运行: $BASE_URL"
  if [[ "$NO_BROWSER" -eq 0 ]]; then
    open_browser
  fi
  exit 0
fi

echo "[LookBusyReader] 启动本地服务: $BASE_URL (按 Ctrl+C 停止)"

if [[ "$NO_BROWSER" -eq 0 ]]; then
  (
    for _ in $(seq 1 30); do
      sleep 0.3
      if check_health; then
        open_browser
        break
      fi
    done
  ) &
fi

cd "$ROOT"
exec "$PYTHON" -m uvicorn backend.main:app --host 127.0.0.1 --port "$PORT"
