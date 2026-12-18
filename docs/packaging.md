# 打包与分发说明

本文说明如何构建 macOS 与 Windows 的自包含安装包，以及在其他电脑上运行的注意事项。

## 打包内容

安装包自带，不依赖目标机器上的 Python 或仓库：

- Python 3.12 运行时与标准库
- Tkinter / Tcl / Tk
- 客户端代码 `jj_assistant`
- mitmproxy 及原生扩展（内置 `JJXiangqi --mitmdump`，冻结后用同一可执行文件启动探针）
- Pikafish 引擎二进制与 `pikafish.nnue`
- `assets/`（Logo、`.icns`、`.ico`、标题栏图片）和 `docs/client-guide.md`

运行时资源通过 `sys._MEIPASS` 定位；日志、证书和配置放在用户数据目录，不写安装目录。

## macOS 构建

要求 macOS 13+、Xcode Command Line Tools（编译 Pikafish）和项目 `.venv`：

```bash
bash scripts/setup-macos.sh
bash scripts/install-pikafish.sh        # 已编译过会跳过
bash scripts/build-macos.sh
```

产物：

```text
dist/JJ象棋助手.app
dist/JJXiangqi-0.3.0-macos-arm64.dmg
```

说明：

- `.app` 包含全部依赖；执行 `Contents/MacOS/JJXiangqi --check` 可做冒烟检查。
- 构建机是 arm64 时产物只支持 Apple Silicon。Intel Mac 请在 Intel 机器上执行相同步骤，或增加 `macos-13` CI 任务。
- 未设置 `CODESIGN_IDENTITY` 时使用 ad-hoc 签名，只适合本机/测试。分发前建议用 Developer ID 签名并公证：

```bash
export CODESIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)"
bash scripts/build-macos.sh
xcrun notarytool submit dist/JJXiangqi-0.3.0-macos-arm64.dmg \
  --keychain-profile "notary-profile" --wait
xcrun stapler staple dist/JJXiangqi-0.3.0-macos-arm64.dmg
```

未签名/未公证的 dmg 在另一台 Mac 上首次打开需要右键 → 打开，或执行
`xattr -dr com.apple.quarantine /Applications/JJ象棋助手.app`。

## Windows 构建

PyInstaller 不支持跨平台交叉编译，Windows 包必须在 Windows 机器（或 CI 的 windows-latest）上构建：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,probe,build]"
powershell -ExecutionPolicy Bypass -File scripts\install-pikafish-windows.ps1
powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1
```

产物：

```text
dist\JJXiangqi\JJXiangqi.exe                      # 免安装目录
dist\JJXiangqi-Setup-0.3.0.exe                    # 已安装 Inno Setup 6 时生成
dist\JJXiangqi-0.3.0-windows-x64.zip              # 未安装 Inno Setup 时的回退
```

说明：

- `scripts/install-pikafish-windows.ps1` 从官方 GitHub Releases 下载 Windows 版 Pikafish（需要网络；如失败可手动把 `pikafish.exe` 和 `pikafish.nnue` 放到 `third_party\pikafish-win\`）。
- `packaging/installer.iss` 是 Inno Setup 6 脚本，默认按用户安装（不强制管理员），支持创建桌面快捷方式。
- Windows 版探针使用 mitmproxy local capture 捕获 `WeChatAppEx.exe`，CA 通过 `certutil -user` 安装到当前用户受信任根证书库。
- 当前 Windows 构建脚本与路径逻辑已写好，但本次只在 macOS 上完成了构建与实测；Windows 安装包需要 Windows 机器/CI 实际跑一次验证。

## GitHub Actions 自动构建

`packaging/github-workflow-build-installers.yml` 在 push tag `v*` 或手动触发时构建：

- `macos-14`：编译 Pikafish、打包 `.app`、生成 `.dmg`；
- `windows-latest`：下载 Pikafish、安装 Inno Setup、生成 `Setup.exe`；
- 产物上传为 workflow artifacts：`JJXiangqi-macos-arm64`、`JJXiangqi-windows-x64`。

可选的签名配置：在仓库 Secrets 增加 `CODESIGN_IDENTITY`（以及如需公证的证书/口令相关配置）后，macOS 任务会自动签名。

## 在其他电脑上运行

**可以正常运行的前提**：

1. 目标电脑复制的是完整的安装产物（macOS 的 `.app` 或 `.dmg`、Windows 的 `JJXiangqi` 目录或 `Setup.exe`），不要只拷单个 exe；
2. macOS 目标版本 ≥ 13 且架构匹配（arm64 构建不能跑在 Intel Mac 上）；Windows 为 x64；
3. 系统没有删除包内文件（`engine/`、`_internal/` 等）；
5. macOS 未签名版本首次打开需要右键“打开”或放行；正式分发建议 Developer ID 签名 + 公证。

**已实测**（本项目构建机，macOS 27 / arm64）：

- 把 `JJ象棋助手.app` 复制到 `/tmp/JJStandalone/`，清空环境变量并切换工作目录后，`--check` 正常，内置引擎路径、mitmproxy、插件均指向 bundle 内部；
- 从独立位置启动应用，Pikafish 引擎进程从 `Contents/Frameworks/engine/pikafish` 启动并返回 `炮二平五`（深度 22）等建议；
- 独立位置运行内置 `--mitmdump` 常规代理模式，curl 经代理返回 HTTP 200，插件正常加载并解析事件。

**未实测**：Windows 安装包运行、另一台真实 Mac（别的硬件/系统版本）、公证后的 Gatekeeper 放行流程。
