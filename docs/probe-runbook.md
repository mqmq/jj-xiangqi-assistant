# JJ WebSocket 探针现场验证手册（macOS）

## 目的

确认当前 macOS 微信、WMPF 运行时和 JJ 象棋版本是否仍发送可解析的结构化走棋消息。验证阶段只采集 JJ 小程序进程流量，不修改系统代理，不自动点击棋盘。

也可以直接使用桌面客户端完成证书管理、监听、看棋盘和引擎建议：使用安装包 `dist/JJ象棋助手.app`（构建方式见 [packaging.md](packaging.md)），开发环境可运行 `bash scripts/run-client.sh`。完整说明见 [client-guide.md](client-guide.md)。

## 当前已确认的信息

- 微信 4.x 的小程序宿主进程为 `WeChatAppEx`，其网络请求由 `WeChatAppEx Helper`（network service）发出。
- macOS 上 mitmproxy 的 local capture 可以按进程名子串过滤；`WeChatAppEx` 同时匹配主进程和 Helper。
- mitmproxy 在 macOS 首次运行 local capture 时会把 `Mitmproxy Redirector.app` 安装到 `/Applications`，并启动系统扩展；需要用户在“系统设置 → 隐私与安全性”中允许。
- 运行探针的用户需要对 `/Applications` 有写权限（默认管理员用户属于 `admin` 组，可直接写入）。
- 未安装探针 CA 时，JJ 通常会拒绝 TLS 握手；停止探针后连接恢复。

以上为设计假设，实际协议字段需按下面的步骤现场确认。

## 验证步骤

1. 执行 `bash scripts/probe-status.sh`，确认没有遗留探针进程。
2. 经用户确认后执行 `bash scripts/install-probe-ca.sh`。证书不存在时脚本先在临时 mitmdump 进程中生成项目专用 `data/mitmproxy` CA，然后只把该证书导入登录钥匙串并设为受信任根证书，同时在项目根目录保存精确 SHA-1 指纹供卸载使用。
   - 如需写入系统钥匙串：先执行一次普通安装生成 CA，再运行 `sudo bash scripts/install-probe-ca.sh --system`。
3. 执行 `bash scripts/start-probe.sh`。默认仅捕获名称包含 `WeChatAppEx` 的进程。
   - 首次运行如果提示安装 `Mitmproxy Redirector.app` 或需要授权，按系统提示允许后重新运行。
4. 先做一次 local capture 连通性检查（可选）：另开终端运行 `bash scripts/start-probe.sh --process curl`，再执行 `curl -s https://example.com >/dev/null`，探针终端应出现连接日志。确认后按 `Ctrl+C` 停止。
5. 打开微信并进入 `JJ象棋` 小程序对局，至少完成十步，期间观察终端是否出现 `JJ MOVE`。
6. 按 `Ctrl+C` 停止探针。
7. 执行 `.venv/bin/python -m jj_assistant summarize data/jj-events.jsonl`。
8. 执行 `bash scripts/uninstall-probe-ca.sh` 移除 CA。

## 成功标准

- 日志出现消息类型 `0x03F3`，每步包含 `game_state.fen`。
- 第 2 关等残局模式出现 `http_request`/`http_response`，请求中的 `challenge_state.initial_fen` 和响应中的 `suggestion.uci` 均可读取。
- 至少十步的起终点坐标与画面全部一致。
- 重新开局后能区分新的 `match_id`，没有重复或漏步。
- 能确定每一步的 `seat` 和当前行棋方。

## 故障排查

- **local capture 启动失败 / 没有流量**：先确认探针是在小程序建立连接之前启动的。local capture 只接管新 TCP 连接；开始监听后必须关闭并重新打开小程序（或退出重开微信）再开局。如果系统开着 Clash/iKuuu/Surge 等代理，把 `*jjmatch.cn` 加入代理绕过列表，让微信直连 JJ 服务器：

  ```bash
  networksetup -setproxybypassdomains "Wi-Fi" \
    "$(networksetup -getproxybypassdomains "Wi-Fi"),*jjmatch.cn"
  ```

  然后确认微信进程名：

  ```bash
  pgrep -fl WeChatAppEx
  ```

  如果只看到 `WeChatAppEx Helper`，使用 `bash scripts/start-probe.sh --process "WeChatAppEx Helper"`；也可以先用 `--process curl` 按第 4 步验证 local capture 本身是否工作。
- **首次运行无法写入 `/Applications`**：确认当前用户属于 `admin` 组（`id -Gn`）。不是管理员时，可临时用 `sudo` 完成一次 Redirector 安装，之后再用普通用户运行；注意不要用 `sudo` 长期运行探针，否则 `data/` 下的日志会变成 root 所有。
- **证书已安装但微信仍报 certificate unknown**：确认安装的是 `data/mitmproxy/mitmproxy-ca-cert.pem` 对应的证书，并用 `bash scripts/probe-status.sh` 检查 SHA-1；必要时删除后重新安装。
- **只有二进制帧但无法按 8 字节头解析**：使用 `--capture-unknown` 只会额外保存已经成功解码的未知 JSON；原始二进制仍不落盘。若 TLS 成功但完全没有 WebSocket 帧，则转用 WMPFDebugger/CDP 探测运行时网络处理函数（见 `docs/similar-projects-research.md`）。

## 清理与恢复

`Ctrl+C` 会停止 local capture。脚本从不修改系统代理。证书卸载脚本根据 SHA-1 指纹精确删除登录钥匙串或系统钥匙串中的对应证书，不使用主题名模糊匹配。

Windows 仍可使用原来的 PowerShell 流程：`scripts/probe-status.ps1`、`scripts/install-probe-ca.ps1`、`scripts/start-probe.ps1`、`scripts/uninstall-probe-ca.ps1`。
