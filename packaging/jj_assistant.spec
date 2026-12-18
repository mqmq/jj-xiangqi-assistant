# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 配置：打包 macOS .app 与 Windows onedir 程序。"""

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parent  # noqa: F821 - PyInstaller 注入
SRC = ROOT / "src"
APP_NAME = "JJXiangqi"
APP_TITLE = "JJ象棋助手"

datas = [
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "docs" / "client-guide.md"), "docs"),
    (str(SRC / "jj_assistant" / "mitm_addon.py"), "."),
]
binaries = []
hiddenimports = [
    "jj_assistant.mitm_runner",
    "jj_assistant.mitm_addon",
    "mitmproxy.tools.main",
    "tkinter",
    "tkinter.ttk",
    "tkinter.filedialog",
    "tkinter.messagebox",
]

# mitmproxy 运行时（内置 mitmdump 子命令）
for package in ("mitmproxy", "mitmproxy_rs", "certifi"):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
        datas += pkg_datas
        binaries += pkg_binaries
        hiddenimports += pkg_hidden
    except Exception as exc:  # pragma: no cover - 依赖缺失时给出提示
        print(f"WARNING: collect_all({package}) failed: {exc}")

if sys.platform == "darwin":
    for package in ("mitmproxy_macos",):
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
        datas += pkg_datas
        binaries += pkg_binaries
        hiddenimports += pkg_hidden
elif sys.platform == "win32":
    for package in ("mitmproxy_windows",):
        try:
            pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
            datas += pkg_datas
            binaries += pkg_binaries
            hiddenimports += pkg_hidden
        except Exception as exc:
            print(f"WARNING: collect_all({package}) failed: {exc}")

# 本地象棋引擎
if sys.platform == "win32":
    candidates = [
        ROOT / "third_party" / "pikafish-win" / "pikafish.exe",
        ROOT / "third_party" / "pikafish" / "src" / "pikafish.exe",
    ]
else:
    candidates = [ROOT / "third_party" / "pikafish" / "src" / "pikafish"]
engine = next((path for path in candidates if path.is_file()), None)
if engine is None:
    raise SystemExit(
        "未找到 Pikafish 引擎。macOS 请运行 scripts/install-pikafish.sh；"
        "Windows 请运行 scripts/install-pikafish-windows.ps1。"
    )
binaries.append((str(engine), "engine"))
nnue_file = engine.parent / "pikafish.nnue"
if not nnue_file.is_file():
    raise SystemExit(f"未找到 NNUE 网络文件：{nnue_file}")
datas.append((str(nnue_file), "engine"))

excludes = ["pytest", "ruff", "PIL", "numpy", "matplotlib", "IPython", "notebook"]

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

if sys.platform == "darwin":
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name=APP_NAME,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=os.environ.get("CODESIGN_IDENTITY") or None,
        entitlements_file=None,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name=APP_NAME,
    )
    app = BUNDLE(
        coll,
        name=f"{APP_TITLE}.app",
        icon=str(ROOT / "assets" / "icon.icns"),
        bundle_identifier="com.jjxiangqi.assistant",
        info_plist={
            "CFBundleDisplayName": APP_TITLE,
            "CFBundleName": APP_TITLE,
            "CFBundleShortVersionString": "0.3.0",
            "CFBundleVersion": "0.3.0",
            "LSMinimumSystemVersion": "13.0",
            "NSHighResolutionCapable": True,
            "LSUIElement": False,
            "NSRequiresAquaSystemAppearance": False,
        },
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name=APP_NAME,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        icon=str(ROOT / "assets" / "icon.ico"),
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name=APP_NAME,
    )
