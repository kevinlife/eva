#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

HOST="${EVA_HOST:-0.0.0.0}"
PORT="${EVA_PORT:-8787}"

exec python3 -m eva.web.server --host "$HOST" --port "$PORT" "$@"
