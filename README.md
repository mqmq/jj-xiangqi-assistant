# JJ 象棋助手

面向 Mac / Windows 桌面微信 `JJ象棋` 小程序的本地辅助工具：内置网络协议探针、10×9 棋盘、着法记录和 **Pikafish 本地引擎**分析。所有分析都在本机完成，不连接云端，也不会向游戏窗口发送点击或键盘输入。

## 安装（自包含安装包）

安装包已包含 Python 运行时、mitmproxy 和 Pikafish 引擎，目标电脑无需安装 Python。

- **macOS（Apple Silicon）**：打开 `dist/JJXiangqi-0.3.0-macos-arm64.dmg`，把 `JJ象棋助手.app` 拖进“应用程序”。需要 macOS 13+。未签名版本首次打开需右键 → “打开”。
- **Windows（x64）**：运行 `dist/JJXiangqi-Setup-0.3.0.exe`，或在 Windows 上构建后使用 `dist/JJXiangqi-0.3.0-windows-x64.zip` 解压运行 `JJXiangqi.exe`。

详细使用说明见 **[docs/client-guide.md](docs/client-guide.md)**。


## 直接下载

- macOS 安装包（放在仓库内）：[downloads/JJXiangqi-0.3.0-macos-arm64.dmg](downloads/JJXiangqi-0.3.0-macos-arm64.dmg)
- Windows 安装包：`downloads/JJXiangqi-Setup-0.3.0.exe`（也可从 Releases 下载）
- 使用说明：[PDF](downloads/JJXiangqi-User-Guide-0.3.0.pdf) · [Markdown](downloads/JJXiangqi-User-Guide-0.3.0.md)
- 也可以从 [Releases](https://github.com/mqmq/jj-xiangqi-assistant/releases/tag/v0.3.0) 下载

## 功能

- 一键启停 mitmproxy 探针，按进程捕获微信小程序流量，不修改系统代理。
- 实时棋盘：上一步绿圈标记、引擎建议蓝色箭头、执黑自动翻转 180°。
- 本地 Pikafish 引擎：评分、深度、最多 3 个备选着法、主线；思考时间和路数可调。
- 起手式选择：中炮、飞相局、仙人指路、敢死炮、御驾亲征、巡河炮、过宫炮、士角炮、起马局、上仕局、边兵局（红方）/ 屏风马、顺炮、列炮（黑方），只在我方第一步生效。
- 证书管理、运行日志、回放已有 JSONL 日志。

## 构建安装包

macOS（本机构建）：

```bash
bash scripts/setup-macos.sh
bash scripts/install-pikafish.sh
bash scripts/build-macos.sh
# 产物：dist/JJ象棋助手.app 和 dist/JJXiangqi-0.3.0-macos-arm64.dmg
```

Windows（需在 Windows 机器或 CI 上执行）：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,probe,build]"
powershell -ExecutionPolicy Bypass -File scripts\install-pikafish-windows.ps1
powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1
# 产物：dist\JJXiangqi\JJXiangqi.exe，以及 Setup.exe 或 windows-x64.zip
```

GitHub Actions 工作流模板位于 `packaging/github-workflow-build-installers.yml`（复制到 `.github/workflows/build-installers.yml` 后生效），可在推送 tag 或手动触发时同时构建 macOS 与 Windows 安装包。详见 **[docs/packaging.md](docs/packaging.md)**。

## 开发环境（macOS）

```bash
brew install python@3.12 python-tk@3.12
bash scripts/setup-macos.sh
```

手动安装：

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev,probe,build]"
```

离线验证：

```bash
.venv/bin/python -m pytest
.venv/bin/python -m jj_assistant self-check
.venv/bin/python -m jj_assistant.client --check
```

直接运行客户端：

```bash
bash scripts/run-client.sh
```

## 探针使用要点

1. 先启动客户端并点“开始监听”；
2. **再**打开微信里的 JJ 象棋小程序并开局（local capture 只接管新建立的连接）；
3. 如开着 Clash / iKuuu / Surge 等系统代理，把 `*jjmatch.cn` 加入代理绕过列表后重开小程序：

```bash
networksetup -setproxybypassdomains "Wi-Fi" \
  "$(networksetup -getproxybypassdomains "Wi-Fi"),*jjmatch.cn"
```

采集日志默认位于：
- macOS：`~/Library/Application Support/JJ-Xiangqi-Assistant/events.jsonl`
- Windows：`%APPDATA%\JJ-Xiangqi-Assistant\events.jsonl`

命令行工具仍可使用：

```bash
.venv/bin/python -m jj_assistant summarize data/jj-events.jsonl
.venv/bin/python -m jj_assistant overlay data/jj-events.jsonl
```

## 文档

- [客户端使用说明](docs/client-guide.md)
- [打包与分发说明](docs/packaging.md)
- [探针验证手册](docs/probe-runbook.md)
- [开源项目调研](docs/similar-projects-research.md)

## 边界声明

探针只处理 `wxminigame.srv.jjmatch.cn` 的 WebSocket 帧和残局接口 `/api/v1/chess/move`，默认不保存未知负载。分析完全在本机完成。请只在个人学习和测试场景使用，并遵守游戏服务条款。

## 请作者喝杯咖啡

如果「JJ 象棋助手」对你有帮助，欢迎请作者喝杯咖啡 ☕ 你的一份心意，就是持续更新和维护的动力，非常感谢！

<img src="docs/images/donate-alipay.jpg" alt="请作者喝杯咖啡" width="480">

打开支付宝「扫一扫」，或保存图片后在支付宝中识别即可。
