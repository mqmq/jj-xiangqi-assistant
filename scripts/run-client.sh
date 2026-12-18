#!/usr/bin/env bash
# 启动桌面客户端（开发模式）。
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=probe-common.sh
. "$SCRIPT_DIR/probe-common.sh"

[[ -x "$PROBE_PYTHON" ]] ||
    probe_die "未找到 ${PROBE_PYTHON}，请先运行 scripts/setup-macos.sh。"

export JJ_PROJECT_ROOT="$PROBE_PROJECT_ROOT"
exec "$PROBE_PYTHON" -m jj_assistant.client "$@"
