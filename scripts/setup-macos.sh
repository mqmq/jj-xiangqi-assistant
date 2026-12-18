#!/usr/bin/env bash
# 在 macOS 上创建虚拟环境并安装探针依赖。
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
VENV="${PROBE_VENV:-$PROJECT_ROOT/.venv}"

find_python() {
    if [[ -n "${PYTHON_BIN:-}" ]]; then
        printf '%s' "$PYTHON_BIN"
        return 0
    fi
    local candidate
    for candidate in python3.13 python3.12 python3.11 python3.10; do
        if command -v "$candidate" >/dev/null 2>&1; then
            command -v "$candidate"
            return 0
        fi
    done
    return 1
}

PYTHON="$(find_python || true)"
if [[ -z "$PYTHON" ]]; then
    cat >&2 <<'EOF'
错误：没有找到 Python 3.10 或更高版本。

推荐用 Homebrew 安装 Python 3.12 和 Tk 支持（悬浮窗需要）：

    brew install python@3.12 python-tk@3.12

然后重新运行：

    bash scripts/setup-macos.sh
EOF
    exit 1
fi

if ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
    echo "错误：$PYTHON 版本低于 3.10。" >&2
    exit 1
fi

echo "使用 Python：$PYTHON"
"$PYTHON" -m venv "$VENV"
"$VENV/bin/python" -m pip install --upgrade pip
"$VENV/bin/python" -m pip install -e "$PROJECT_ROOT[dev,probe]"

if ! "$VENV/bin/python" -c 'import tkinter' >/dev/null 2>&1; then
    cat >&2 <<'EOF'
警告：当前 Python 缺少 tkinter，overlay 悬浮窗无法启动。

Homebrew Python 需要额外安装：

    brew install python-tk@3.12

装好后删除 .venv 并重新运行本脚本。
EOF
fi

echo
echo "运行离线自检："
"$VENV/bin/python" -m jj_assistant self-check
echo
echo "安装完成。下一步："
echo "  1. bash scripts/install-probe-ca.sh"
echo "  2. bash scripts/run-client.sh"
echo "  或构建自包含安装包：bash scripts/build-macos.sh"
