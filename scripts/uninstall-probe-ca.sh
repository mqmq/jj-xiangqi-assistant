#!/usr/bin/env bash
# 从 macOS 钥匙串中精确移除本项目生成的 mitmproxy CA。
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=probe-common.sh
. "$SCRIPT_DIR/probe-common.sh"

FINGERPRINT="$(probe_saved_fingerprint || probe_cert_sha1 || true)"
if [[ -z "$FINGERPRINT" ]]; then
    probe_die "没有已保存的证书指纹，也找不到 ${PROBE_CERT_PATH}。"
fi

REMOVED=0
PENDING_SYSTEM=0
for KEYCHAIN in "$PROBE_LOGIN_KEYCHAIN" "$PROBE_SYSTEM_KEYCHAIN"; do
    probe_cert_in_keychain "$FINGERPRINT" "$KEYCHAIN" || continue

    if [[ "$KEYCHAIN" == "$PROBE_SYSTEM_KEYCHAIN" && $EUID -ne 0 ]]; then
        PENDING_SYSTEM=1
        continue
    fi

    security delete-certificate -Z "$FINGERPRINT" "$KEYCHAIN"
    if probe_cert_in_keychain "$FINGERPRINT" "$KEYCHAIN"; then
        probe_die "证书仍然存在于$(probe_keychain_label "$KEYCHAIN")，移除失败。"
    fi
    echo "已从$(probe_keychain_label "$KEYCHAIN")移除探针 CA。"
    REMOVED=1
done

if [[ "$PENDING_SYSTEM" -eq 1 ]]; then
    echo "系统钥匙串中仍有该证书，请运行：" >&2
    echo "  sudo bash scripts/uninstall-probe-ca.sh" >&2
fi

if [[ "$REMOVED" -eq 0 && "$PENDING_SYSTEM" -eq 0 ]]; then
    echo "钥匙串中没有找到该探针 CA。"
fi

rm -f "$PROBE_FINGERPRINT_PATH"
echo "SHA-1：$FINGERPRINT"
