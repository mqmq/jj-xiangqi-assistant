#!/usr/bin/env bash
# 启动 macOS 协议探针。
#
# Local 模式使用 mitmproxy 的 macOS local capture，只捕获名称包含
# JJ_PROCESS（默认 WeChatAppEx）的进程，不修改系统代理。
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=probe-common.sh
. "$SCRIPT_DIR/probe-common.sh"

MODE="local"
PORT="8080"
OUTPUT="data/jj-events.jsonl"
CAPTURE_UNKNOWN=0
PROCESS="${JJ_PROCESS:-WeChatAppEx}"

usage() {
    cat <<EOF
用法：bash scripts/start-probe.sh [选项]

  -m, --mode local|regular   捕获模式，默认 local（按进程捕获，不修改系统代理）
  -p, --port PORT            regular 模式的监听端口，默认 8080
  -o, --output PATH          事件输出路径，默认 data/jj-events.jsonl
      --process NAME         local 模式匹配的进程名（子串），默认 WeChatAppEx
      --capture-unknown      额外保存未知 JSON 负载
  -h, --help                 显示帮助

环境变量：
  JJ_PROCESS                 同 --process
  PROBE_VENV                 自定义虚拟环境路径
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -m|--mode)
            [[ $# -ge 2 ]] || probe_die "--mode 需要参数"
            MODE="$2"
            shift 2
            ;;
        -p|--port)
            [[ $# -ge 2 ]] || probe_die "--port 需要参数"
            PORT="$2"
            shift 2
            ;;
        -o|--output)
            [[ $# -ge 2 ]] || probe_die "--output 需要参数"
            OUTPUT="$2"
            shift 2
            ;;
        --process)
            [[ $# -ge 2 ]] || probe_die "--process 需要参数"
            PROCESS="$2"
            shift 2
            ;;
        --capture-unknown)
            CAPTURE_UNKNOWN=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            usage >&2
            probe_die "未知参数：$1"
            ;;
    esac
done

case "$MODE" in
    local|regular) ;;
    *) probe_die "模式必须是 local 或 regular。" ;;
esac

probe_require_venv

if [[ "$OUTPUT" = /* ]]; then
    OUTPUT_PATH="$OUTPUT"
else
    OUTPUT_PATH="$PROBE_PROJECT_ROOT/$OUTPUT"
fi

ADDON="$PROBE_PROJECT_ROOT/src/jj_assistant/mitm_addon.py"
ARGS=(
    -s "$ADDON"
    --set "jj_output=$OUTPUT_PATH"
    --set "confdir=$PROBE_CONF_DIR"
    --set "flow_detail=0"
)

if [[ "$MODE" == "local" ]]; then
    ARGS+=(--mode "local:$PROCESS")
    DESCRIPTION="按进程捕获：$PROCESS"
else
    ARGS+=(--mode regular --listen-host 127.0.0.1 --listen-port "$PORT")
    DESCRIPTION="监听 127.0.0.1:$PORT"
fi

if [[ "$CAPTURE_UNKNOWN" -eq 1 ]]; then
    ARGS+=(--set jj_capture_unknown=true)
fi

echo "JJ 协议探针 · $DESCRIPTION"
echo "事件输出：$OUTPUT_PATH"
if [[ "$MODE" == "local" ]]; then
    echo "首次运行 local capture 时，mitmproxy 会安装 /Applications/Mitmproxy Redirector.app"
    echo "并请求 macOS 授权；请在“系统设置 → 隐私与安全性”中允许。"
    echo "本脚本不会修改系统代理，也不会自动安装证书。按 Ctrl+C 停止。"
else
    echo "常规代理模式不会自动修改系统代理；请让微信或系统代理指向 127.0.0.1:${PORT}。"
    echo "按 Ctrl+C 停止。"
fi

exec "$PROBE_MITMDUMP" "${ARGS[@]}"
