#!/usr/bin/env bash
# 查看探针 CA 与进程状态。
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=probe-common.sh
. "$SCRIPT_DIR/probe-common.sh"

FINGERPRINT="$(probe_saved_fingerprint || probe_cert_sha1 || true)"
if [[ -z "$FINGERPRINT" ]]; then
    echo "证书状态：未生成"
else
    if probe_cert_in_keychain "$FINGERPRINT" "$PROBE_LOGIN_KEYCHAIN"; then
        echo "证书状态：已安装到登录钥匙串"
    elif probe_cert_in_keychain "$FINGERPRINT" "$PROBE_SYSTEM_KEYCHAIN"; then
        echo "证书状态：已安装到系统钥匙串"
    else
        echo "证书状态：已生成或已记录、未安装"
    fi
    echo "证书 SHA-1：$FINGERPRINT"
fi

PIDS="$(pgrep -f 'jj_assistant/mitm_addon.py' 2>/dev/null || true)"
if [[ -n "$PIDS" ]]; then
    echo "探针进程：运行中"
    while IFS= read -r pid; do
        [[ -n "$pid" ]] || continue
        echo "  PID ${pid}：$(ps -p "$pid" -o command= 2>/dev/null || true)"
    done <<<"$PIDS"
else
    echo "探针进程：未运行"
fi

if [[ -d "/Applications/Mitmproxy Redirector.app" ]]; then
    echo "本地重定向器：已安装（/Applications/Mitmproxy Redirector.app）"
else
    echo "本地重定向器：未安装（首次 local capture 时由 mitmproxy 安装）"
fi
