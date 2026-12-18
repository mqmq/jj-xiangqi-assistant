#!/usr/bin/env bash
# 在 macOS 上克隆并编译 Pikafish（可选）。
# 需要 Xcode Command Line Tools（xcode-select --install）。
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
DEST="${PIKAFISH_DIR:-$PROJECT_ROOT/third_party/pikafish}"

# Pikafish 的 net.sh 用 curl/wget 下载 NNUE。常见本地代理开启时，
# 自动让下载走 127.0.0.1:7890，避免 GitHub 直连失败。
if [[ -z "${HTTPS_PROXY:-}" && -z "${https_proxy:-}" ]]; then
    if /usr/bin/nc -z 127.0.0.1 7890 2>/dev/null; then
        export HTTPS_PROXY="http://127.0.0.1:7890"
        export https_proxy="$HTTPS_PROXY"
        echo "检测到本地代理 127.0.0.1:7890，下载 NNUE 时使用它。"
    fi
fi

command -v git >/dev/null 2>&1 || { echo "错误：需要 git。" >&2; exit 1; }
command -v make >/dev/null 2>&1 || { echo "错误：需要 make（xcode-select --install）。" >&2; exit 1; }

case "$(uname -m)" in
    arm64) ARCH="apple-silicon" ;;
    x86_64) ARCH="x86-64" ;;
    *) echo "不支持的 CPU 架构：$(uname -m)" >&2; exit 1 ;;
esac

if [[ ! -d "$DEST/.git" ]]; then
    echo "克隆 Pikafish 到 $DEST ..."
    mkdir -p "$(dirname -- "$DEST")"
    git clone --depth 1 https://github.com/official-pikafish/Pikafish.git "$DEST"
fi

echo "编译 Pikafish（ARCH=${ARCH}），需要几分钟 ..."
make -C "$DEST/src" -j"$(sysctl -n hw.ncpu)" build ARCH="$ARCH"

ENGINE="$DEST/src/pikafish"
[[ -x "$ENGINE" ]] || { echo "错误：编译完成但未找到 ${ENGINE}。" >&2; exit 1; }

echo
echo "Pikafish 已编译：$ENGINE"
echo "检查 UCI 接口："
echo "  .venv/bin/python -m jj_assistant engine-check \"$ENGINE\""
