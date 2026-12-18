#!/usr/bin/env bash
# macOS 探针公共配置，被 scripts/*.sh source。
set -euo pipefail

PROBE_SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROBE_PROJECT_ROOT="$(cd -- "$PROBE_SCRIPT_DIR/.." && pwd)"
PROBE_VENV="${PROBE_VENV:-$PROBE_PROJECT_ROOT/.venv}"
PROBE_MITMDUMP="$PROBE_VENV/bin/mitmdump"
PROBE_PYTHON="$PROBE_VENV/bin/python"
PROBE_CONF_DIR="${PROBE_CONF_DIR:-$PROBE_PROJECT_ROOT/data/mitmproxy}"
PROBE_CERT_PATH="$PROBE_CONF_DIR/mitmproxy-ca-cert.pem"
PROBE_FINGERPRINT_PATH="$PROBE_PROJECT_ROOT/.probe-ca-sha1"
PROBE_LOGIN_KEYCHAIN="$HOME/Library/Keychains/login.keychain-db"
PROBE_SYSTEM_KEYCHAIN="/Library/Keychains/System.keychain"
PROBE_CA_CN="${PROBE_CA_CN:-mitmproxy}"

probe_die() {
    printf '错误：%s\n' "$*" >&2
    exit 1
}

probe_require_venv() {
    [[ -x "$PROBE_MITMDUMP" ]] ||
        probe_die "未找到 ${PROBE_MITMDUMP}，请先运行 scripts/setup-macos.sh。"
}

# mitmproxy CA 的 SHA-1 指纹（大写、无冒号），用于精确匹配钥匙串证书。
probe_cert_sha1() {
    [[ -f "$PROBE_CERT_PATH" ]] || return 1
    openssl x509 -in "$PROBE_CERT_PATH" -noout -fingerprint -sha1 2>/dev/null |
        sed 's/^.*=//' | tr -d ':' | tr '[:lower:]' '[:upper:]'
}

probe_saved_fingerprint() {
    [[ -f "$PROBE_FINGERPRINT_PATH" ]] || return 1
    tr -d '[:space:]' <"$PROBE_FINGERPRINT_PATH"
}

probe_cert_in_keychain() {
    local fingerprint="$1"
    local keychain="$2"
    [[ -n "$fingerprint" && -f "$keychain" ]] || return 1
    security find-certificate -Z -a -c "$PROBE_CA_CN" "$keychain" 2>/dev/null |
        grep -oE '[0-9A-Fa-f]{40}' | tr '[:lower:]' '[:upper:]' |
        grep -qx "$fingerprint"
}

# 若 data/mitmproxy 中还没有 CA，就启动一个临时 mitmdump 生成。
probe_generate_cert() {
    if [[ -f "$PROBE_CERT_PATH" ]]; then
        return 0
    fi
    probe_require_venv
    mkdir -p "$PROBE_CONF_DIR"

    "$PROBE_MITMDUMP" \
        --mode regular \
        --listen-host 127.0.0.1 \
        --listen-port 0 \
        --set confdir="$PROBE_CONF_DIR" >/dev/null 2>&1 &
    local pid=$!
    for _ in $(seq 1 50); do
        [[ -f "$PROBE_CERT_PATH" ]] && break
        sleep 0.1
    done
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true

    [[ -f "$PROBE_CERT_PATH" ]] ||
        probe_die "mitmproxy 未能在 5 秒内生成本机 CA，请查看 mitmdump 是否可正常运行。"
}

probe_keychain_label() {
    case "$1" in
        "$PROBE_LOGIN_KEYCHAIN") printf '登录钥匙串（当前用户）' ;;
        "$PROBE_SYSTEM_KEYCHAIN") printf '系统钥匙串（所有用户）' ;;
        *) printf '%s' "$1" ;;
    esac
}
