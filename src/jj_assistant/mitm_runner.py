from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    """把参数转交给 mitmproxy 的 mitmdump 入口。"""

    args = list(sys.argv[1:] if argv is None else argv)
    sys.argv = ["mitmdump", *args]
    from mitmproxy.tools.main import mitmdump

    try:
        mitmdump()
    except SystemExit as exc:  # click 正常退出
        code = exc.code
        if code is None:
            return 0
        if isinstance(code, int):
            return code
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
