#!/usr/bin/env bash
# 构建自包含的 macOS 应用 .app 和 .dmg 安装镜像。
#
# 产物：
#   dist/JJ象棋助手.app
#   dist/JJXiangqi-<version>-macos-<arch>.dmg
#
# 可选环境变量：
#   CODESIGN_IDENTITY    Developer ID Application: xxx (TEAMID)，不设置时做 ad-hoc 签名
#   SKIP_DMG=1           只构建 .app，不生成 dmg
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
VENV="${PROBE_VENV:-$PROJECT_ROOT/.venv}"
PYTHON="$VENV/bin/python"

[[ -x "$PYTHON" ]] || {
    echo "错误：未找到 $PYTHON，请先运行 bash scripts/setup-macos.sh。" >&2
    exit 1
}

cd "$PROJECT_ROOT"

if [[ ! -f third_party/pikafish/src/pikafish || ! -f third_party/pikafish/src/pikafish.nnue ]]; then
    echo "未找到 Pikafish，先执行编译安装 ..."
    bash scripts/install-pikafish.sh
fi

if [[ ! -f assets/icon.icns || ! -f assets/icon.ico || ! -f assets/logo_64.png ]]; then
    echo "生成图标与 Logo ..."
    "$PYTHON" scripts/make_assets.py
fi

"$PYTHON" -m pip install -q pyinstaller pillow
rm -rf build "dist/JJ象棋助手.app" "dist/JJXiangqi" dist/*.dmg

echo "PyInstaller 打包中 ..."
"$PYTHON" -m PyInstaller packaging/jj_assistant.spec \
    --noconfirm --clean \
    --distpath dist --workpath build

APP="dist/JJ象棋助手.app"
[[ -d "$APP" ]] || { echo "错误：未生成 $APP" >&2; exit 1; }
rm -rf dist/JJXiangqi

if [[ -n "${CODESIGN_IDENTITY:-}" ]]; then
    echo "使用 Developer ID 签名：$CODESIGN_IDENTITY"
    codesign --force --deep --options runtime --timestamp \
        --sign "$CODESIGN_IDENTITY" "$APP"
else
    echo "未设置 CODESIGN_IDENTITY，使用 ad-hoc 签名（仅本机可运行）。"
    codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || true
fi
codesign --verify --deep --strict "$APP" >/dev/null 2>&1 &&
    echo "签名校验通过。" || echo "警告：签名校验未通过。"

if [[ "${SKIP_DMG:-0}" == "1" ]]; then
    echo "已生成：$APP"
    exit 0
fi

VERSION="$("$PYTHON" -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])")"
ARCH="$(uname -m)"
DMG="dist/JJXiangqi-${VERSION}-macos-${ARCH}.dmg"
STAGE="$(mktemp -d)"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "JJ象棋助手" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null
rm -rf "$STAGE"

echo
echo "构建完成："
echo "  $PROJECT_ROOT/$APP"
echo "  $PROJECT_ROOT/$DMG"
