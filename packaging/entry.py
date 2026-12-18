"""PyInstaller 入口；客户端与内置 mitmdump 共用同一个可执行文件。"""

from jj_assistant.client import main

if __name__ == "__main__":
    raise SystemExit(main())
