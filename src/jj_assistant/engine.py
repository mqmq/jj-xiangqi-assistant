from __future__ import annotations

import queue
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path


class EngineError(RuntimeError):
    """Pikafish 进程或 UCI 通信失败。"""


@dataclass(slots=True)
class EngineLine:
    multipv: int = 1
    depth: int = 0
    score_cp: int | None = None
    mate: int | None = None
    pv: list[str] = field(default_factory=list)

    @property
    def score_text(self) -> str:
        if self.mate is not None:
            return f"M{self.mate}" if self.mate > 0 else f"-M{abs(self.mate)}"
        if self.score_cp is not None:
            return f"{self.score_cp / 100:+.2f}"
        return "—"


@dataclass(slots=True)
class EngineAnalysis:
    best_move: str
    lines: list[EngineLine]

    @property
    def primary(self) -> EngineLine | None:
        return self.lines[0] if self.lines else None


def _parse_info_line(line: str) -> EngineLine | None:
    tokens = line.split()
    multipv = 1
    depth = 0
    score_cp: int | None = None
    mate: int | None = None
    pv: list[str] = []
    index = 0
    try:
        while index < len(tokens):
            token = tokens[index]
            if token == "multipv" and index + 1 < len(tokens):
                multipv = int(tokens[index + 1])
                index += 2
            elif token == "depth" and index + 1 < len(tokens):
                depth = int(tokens[index + 1])
                index += 2
            elif token == "score" and index + 2 < len(tokens):
                kind = tokens[index + 1]
                value = int(tokens[index + 2])
                if kind == "cp":
                    score_cp = value
                elif kind == "mate":
                    mate = value
                index += 3
            elif token == "pv":
                pv = tokens[index + 1 :]
                break
            else:
                index += 1
    except ValueError:
        return None
    if not pv:
        return None
    return EngineLine(
        multipv=multipv,
        depth=depth,
        score_cp=score_cp,
        mate=mate,
        pv=pv,
    )


class PikafishEngine:
    """Pikafish 的最小 UCI 客户端。"""

    def __init__(
        self,
        command: str | Path | Sequence[str],
        *,
        startup_timeout: float = 8.0,
    ) -> None:
        self.command = self._normalize_command(command)
        self.startup_timeout = startup_timeout
        self._process: subprocess.Popen[str] | None = None
        self._lines: queue.Queue[str] = queue.Queue()
        self._reader: threading.Thread | None = None
        self._lock = threading.Lock()

    @staticmethod
    def _normalize_command(command: str | Path | Sequence[str]) -> list[str]:
        if isinstance(command, (str, Path)):
            return [str(command)]
        values = [str(value) for value in command]
        if not values:
            raise ValueError("Pikafish 命令不能为空")
        return values

    def start(self) -> None:
        if self._process is not None and self._process.poll() is None:
            return
        # 上一个进程可能在搜索中被终止，丢弃它留下的 UCI 输出。
        self._lines = queue.Queue()
        popen_kwargs: dict[str, object] = {}
        if sys.platform == "win32":
            popen_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            self._process = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **popen_kwargs,
            )
        except OSError as exc:
            raise EngineError(f"无法启动 Pikafish：{exc}") from exc

        assert self._process.stdout is not None
        output_queue = self._lines
        self._reader = threading.Thread(
            target=self._read_output, args=(output_queue,), daemon=True
        )
        self._reader.start()
        try:
            self._send("uci")
            self._wait_for("uciok", self.startup_timeout)
            self._send("isready")
            self._wait_for("readyok", self.startup_timeout)
        except Exception:
            self.close()
            raise

    def best_move(self, fen: str, *, movetime_ms: int = 1000) -> str:
        return self.analyze(fen, movetime_ms=movetime_ms, multipv=1).best_move

    def analyze(
        self,
        fen: str,
        *,
        movetime_ms: int = 1500,
        multipv: int = 1,
    ) -> EngineAnalysis:
        if movetime_ms <= 0:
            raise ValueError("分析时间必须大于 0 毫秒")
        multipv = max(1, min(int(multipv), 5))
        with self._lock:
            self.start()
            self._send(f"setoption name MultiPV value {multipv}")
            self._send("isready")
            self._wait_for("readyok", self.startup_timeout)
            self._send(f"position fen {fen}")
            self._send(f"go movetime {movetime_ms}")
            timeout = max(self.startup_timeout, movetime_ms / 1000 + 5)
            try:
                latest, best = self._read_analysis(timeout)
            except EngineError:
                # 超时后不要复用可能仍在搜索的进程，下一次分析会重新握手。
                self.close()
                raise
        if not best or best == "(none)":
            raise EngineError("Pikafish 没有返回可行走法")
        if not latest:
            latest[1] = EngineLine(multipv=1, pv=[best])
        elif not latest[1].pv:
            latest[1].pv = [best]
        return EngineAnalysis(
            best_move=best,
            lines=[latest[key] for key in sorted(latest)],
        )

    def _read_analysis(self, timeout: float) -> tuple[dict[int, EngineLine], str]:
        deadline = time.monotonic() + timeout
        latest: dict[int, EngineLine] = {}
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise EngineError("等待 Pikafish 返回 bestmove 超时")
            try:
                line = self._lines.get(timeout=min(remaining, 0.1))
            except queue.Empty as exc:
                process = self._process
                if process is not None and process.poll() is not None:
                    raise EngineError(
                        f"Pikafish 进程提前退出（代码 {process.returncode}）"
                    ) from exc
                continue
            if "CRITICAL ERROR" in line:
                raise EngineError(f"Pikafish 拒绝局面：{line}")
            if line.startswith("bestmove"):
                parts = line.split()
                return latest, parts[1] if len(parts) > 1 else ""
            if line.startswith("info "):
                parsed = _parse_info_line(line)
                if parsed is not None:
                    latest[parsed.multipv] = parsed

    def close(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        try:
            if process.poll() is None and process.stdin is not None:
                process.stdin.write("quit\n")
                process.stdin.flush()
            process.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
            process.wait(timeout=2)
        finally:
            self._lines = queue.Queue()

    def __enter__(self) -> PikafishEngine:
        self.start()
        return self

    def __exit__(self, _exc_type: object, _exc_value: object, _traceback: object) -> None:
        self.close()

    def _send(self, command: str) -> None:
        process = self._process
        if process is None or process.stdin is None or process.poll() is not None:
            raise EngineError("Pikafish 进程未运行")
        try:
            process.stdin.write(command + "\n")
            process.stdin.flush()
        except OSError as exc:
            raise EngineError(f"写入 Pikafish 失败：{exc}") from exc

    def _wait_for(self, prefix: str, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise EngineError(f"等待 Pikafish 返回 {prefix} 超时")
            try:
                line = self._lines.get(timeout=min(remaining, 0.1))
            except queue.Empty as exc:
                process = self._process
                if process is not None and process.poll() is not None:
                    raise EngineError(
                        f"Pikafish 进程提前退出（代码 {process.returncode}）"
                    ) from exc
                continue
            if "CRITICAL ERROR" in line:
                raise EngineError(f"Pikafish 拒绝局面：{line}")
            if line.startswith(prefix):
                return line

    def _read_output(self, output_queue: queue.Queue[str]) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        for line in process.stdout:
            output_queue.put(line.strip())
