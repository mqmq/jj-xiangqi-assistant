# JJ 象棋助手客户端使用说明

客户端是一个本地桌面工具：内置微信小程序协议探针、棋盘、着法记录和 Pikafish 本地引擎分析。所有分析都在本机完成，不连接云端服务，也不会向游戏窗口发送点击或键盘输入。

## 1. 安装

### macOS

下载 `JJXiangqi-<版本>-macos-arm64.dmg`，打开后把 `JJ象棋助手.app` 拖入“应用程序”。

- 需要 macOS 13 或更高版本。
- 当前 dmg 为 Apple Silicon（arm64）构建；Intel Mac 需要使用源码在 Intel 机器上重新构建。
- 未使用 Developer ID 签名/公证时，首次打开需要右键应用 → “打开”，或在终端执行一次：

```bash
xattr -dr com.apple.quarantine /Applications/JJ象棋助手.app
```

### Windows

运行 `JJXiangqi-Setup-<版本>.exe` 安装，或解压 `JJXiangqi-<版本>-windows-x64.zip` 后直接运行 `JJXiangqi.exe`。

- 需要 Windows 10/11 x64。
- 首次运行可能弹出 Windows Defender 提示，选择“更多信息 → 仍要运行”。

安装包已经自带 Python 运行环境、mitmproxy 和 Pikafish 引擎，不需要另外安装 Python 或依赖。

## 2. 界面说明

窗口分为几个区域：

- **顶部标题栏**：Logo、产品名。
- **工具栏**：
  - **开始监听 / 停止**：启动或停止 mitmproxy 探针。
  - **安装 CA / 移除 CA**：管理探针根证书。
  - **设置**：配置引擎路径、思考时间、备选路数、探针模式和进程名。
  - **我方阵营**：自动 / 红方 / 黑方。执黑时棋盘自动旋转 180°，黑方在下方。
  - **起手式**：见下文。
  - **自动分析**：轮到我方时自动调用引擎。
- **棋盘**：绿圈标记上一步的起点和终点，蓝色虚线箭头是引擎建议的着法。
- **引擎建议卡片**：大号中文记谱，下面显示评分、搜索深度、备选着法和主线。
- **分析当前局面 / 复制着法**：手动触发分析，或复制中文记谱。
- **着法记录**：本局已经解析的走法。
- **运行日志**：探针与客户端输出，排错时看这里。
- **底部状态栏**：CA 状态、引擎状态、日志文件路径。

## 3. 起手式

工具栏“起手式”下拉框可以选择第一手的开局风格：

- 红方：中炮、飞相局、仙人指路、敢死炮、御驾亲征、巡河炮、过宫炮、士角炮、起马局、上仕局、边兵局。
- 黑方：屏风马、顺炮、列炮。

规则：

- 起手式只在我方**第一步**生效，走完第一步后自动交给 Pikafish。
- 选择“自动”时完全由 Pikafish 决定第一手。
- 已经过了第一步再选择，只会提示“起手式只在我方第一步生效”，不会硬套。
- 起手式只是建议，仍然需要你手动落子。

## 4. 本地引擎分析

客户端只使用本地 Pikafish 引擎：

- 安装包已内置引擎与 NNUE 网络文件。
- 在“设置 → 本地引擎”可以修改：
  - **Pikafish 路径**：默认使用内置引擎；
  - **每步毫秒**：默认 1500，越大越强但越慢（200～10000）；
  - **备选路数**：默认 3（1～5）。
- 建议卡片显示：中文记谱、评分、搜索深度、备选着法（最多 3 个）、主线。
- 当前局面没有合法着法时显示“对局结束”，不会调用引擎。

## 5. 一局棋的完整流程

1. 打开客户端。
2. 首次使用先点“安装 CA”，按系统提示授权。
3. 点“开始监听”。
4. **再**打开微信里的 `JJ象棋` 小程序并开始对局。
5. 客户端检测到新局后自动重置棋盘；轮到我方时自动分析（或手动点“分析当前局面”）。
6. 根据建议手动走棋。客户端不会代走。
7. 结束后点“停止”，关闭客户端。
8. 不再使用软件时，在客户端点“移除 CA”。

> 探针必须在微信小程序建立连接**之前**启动。local capture 只接管新建立的连接，已经打开的 WebSocket 不会被捕获。顺序反了就把小程序彻底关闭重开（或退出微信重开）。

如果 Mac 开着 Clash、iKuuu、Surge 等系统代理（如 `127.0.0.1:7890`），微信流量会由代理进程发出，监听 `WeChatAppEx` 看不到。把 JJ 域名加入代理绕过列表后重开小程序：

```bash
networksetup -setproxybypassdomains "Wi-Fi" \
  "$(networksetup -getproxybypassdomains "Wi-Fi"),*jjmatch.cn"
```

## 6. 常见问题

**看不到任何事件**

1. 确认探针先于小程序启动；
2. 用 `pgrep -fl WeChatAppEx`（macOS）确认进程名；如果只看到 `WeChatAppEx Helper`，在“设置 → 探针 → 进程名”里修改；
3. 先用 `curl` 验证 local capture：

```bash
bash scripts/start-probe.sh --process curl
curl -s https://example.com >/dev/null
```

**微信提示 certificate unknown**

CA 未安装或未受信任。点击“安装 CA”，或用 `scripts/probe-status.sh` 检查指纹与钥匙串状态。安装后重启微信小程序。

**显示“未找到引擎”**

安装版正常不应出现；请确认应用目录完整（`Contents/Frameworks/engine` 下有 `pikafish` 和 `pikafish.nnue`，Windows 在 `_internal/engine` 下）。开发环境运行：

```bash
bash scripts/install-pikafish.sh
```

**棋盘失步**

漏帧或非标准初始局面会导致 `desynced`。重新开一局，或通过“文件 → 打开日志”回放已有日志确认数据。残局关卡依赖开局消息里的初始局面。

**我方阵营识别错误**

在工具栏手动选择“红方”或“黑方”，棋盘会立即翻转。

**日志在哪里**

- macOS：`~/Library/Application Support/JJ-Xiangqi-Assistant/events.jsonl`
- Windows：`%APPDATA%\JJ-Xiangqi-Assistant\events.jsonl`

菜单“文件 → 打开日志目录”可以直接打开。

## 7. 卸载与清理

1. 在客户端点“移除 CA”；
2. 退出客户端；
3. macOS 删除 `JJ象棋助手.app`；Windows 在“设置 → 应用”中卸载；
4. 如需彻底清理数据，删除对应的 `JJ-Xiangqi-Assistant` 数据目录，并删除钥匙串里的探针证书。

## 8. 边界声明

探针只处理 `wxminigame.srv.jjmatch.cn` 的 WebSocket 帧和残局接口 `/api/v1/chess/move`，默认不保存未知负载。分析完全在本机完成。请只在个人学习和测试场景使用，并遵守游戏服务条款。

## 9. 请作者喝杯咖啡

如果「JJ 象棋助手」帮你省下了翻谱找棋的时间，也让每一局下得更明白，欢迎请作者喝杯咖啡 ☕

你的一份心意，就是这个小工具持续更新、不断打磨的动力，非常感谢！

<img src="docs/images/donate-alipay.jpg" alt="请作者喝杯咖啡" width="480">

打开支付宝「扫一扫」，或保存图片后在支付宝中识别即可。
