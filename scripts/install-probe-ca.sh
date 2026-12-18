#!/usr/bin/env bash
# 把项目专用 mitmproxy CA 加入 macOS 钥匙串并设为受信任根证书。
# 默认写入当前用户的登录钥匙串；使用 --system 时写入系统钥匙串（需要 sudo）。
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=probe-common.sh
. "$SCRIPT_DIR/probe-common.sh"

TARGET="login"
for argument in "$@"; do
    case "$argument" in
        --system) TARGET="system" ;;
        -h|--help)
            echo "用法：bash scripts/install-probe-ca.sh [--system]"
            echo
            echo "  --system  写入系统钥匙串，需要 sudo。默认写入登录钥匙串。"
            exit 0
            ;;
        *) probe_die "未知参数：$argument" ;;
    esac
done

if [[ "$TARGET" == "system" ]]; then
    [[ $EUID -eq 0 ]] ||
        probe_die "写入系统钥匙串需要管理员权限，请运行：sudo bash scripts/install-probe-ca.sh --system"
    # 以 root 生成 CA 会让 data/mitmproxy 变成 root 所有，之后的探针无法写入。
    [[ -f "$PROBE_CERT_PATH" ]] ||
        probe_die "请先用普通用户运行 bash scripts/install-probe-ca.sh 生成并安装 CA，再执行 sudo ... --system。"
    KEYCHAIN="$PROBE_SYSTEM_KEYCHAIN"
else
    [[ $EUID -ne 0 ]] ||
        probe_die "不需要 sudo 即可写入登录钥匙串，请去掉 sudo 后重新运行。"
    KEYCHAIN="$PROBE_LOGIN_KEYCHAIN"
fi

probe_generate_cert
FINGERPRINT="$(probe_cert_sha1)" || probe_die "无法读取 $PROBE_CERT_PATH 的指纹。"

if probe_cert_in_keychain "$FINGERPRINT" "$KEYCHAIN"; then
    printf '%s\n' "$FINGERPRINT" >"$PROBE_FINGERPRINT_PATH"
    echo "探针 CA 已在$(probe_keychain_label "$KEYCHAIN")中。"
    echo "SHA-1：$FINGERPRINT"
    exit 0
fi

echo "即将把探针 CA 加入$(probe_keychain_label "$KEYCHAIN")。"
if [[ "$TARGET" == "login" ]]; then
    echo "macOS 可能弹出钥匙串授权窗口，请输入登录密码并选择“始终允许”。"
fi

SECURITY_ARGS=(-r trustRoot -k "$KEYCHAIN")
if [[ "$TARGET" == "system" ]]; then
    # -d 表示写入管理员（系统）信任设置。
    SECURITY_ARGS+=(-d)
fi

security add-trusted-cert "${SECURITY_ARGS[@]}" "$PROBE_CERT_PATH"

if ! probe_cert_in_keychain "$FINGERPRINT" "$KEYCHAIN"; then
    probe_die "证书导入后未在$(probe_keychain_label "$KEYCHAIN")中找到，请检查钥匙串访问权限。"
fi

printf '%s\n' "$FINGERPRINT" >"$PROBE_FINGERPRINT_PATH"
echo "已安装探针 CA。"
echo "SHA-1：$FINGERPRINT"
