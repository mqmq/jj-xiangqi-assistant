from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from .app_settings import load_settings, save_settings
from .board import XiangqiBoard
from .engine import EngineAnalysis, EngineError, PikafishEngine
from .models import JJMove
from .notation import format_chinese_move
from .openings import (
    AUTO_OPENING,
    BY_NAME,
    get_opening,
    opening_names_for_side,
)
from .probe import (
    ASSETS_DIR,
    DEFAULT_ENGINE_PATH,
    DEFAULT_EVENT_PATH,
    ProbeProcess,
    ca_status,
    external_probe_pids,
    install_ca,
    pid_running,
    remove_ca,
    stop_external_probe,
)
from .protocol import parse_uci_move
from .rules import legal_moves, move_to_uci

PIECE_LABELS = {
    "K": "帅",
    "A": "仕",
    "B": "相",
    "N": "马",
    "R": "车",
    "C": "炮",
    "P": "兵",
    "k": "将",
    "a": "士",
    "b": "象",
    "n": "马",
    "r": "车",
    "c": "炮",
    "p": "卒",
}

MY_SIDE_LABELS = {"auto": "自动", "red": "红方", "black": "黑方"}
MY_SIDE_CODES = {label: code for code, label in MY_SIDE_LABELS.items()}
MODE_LABELS = {"local": "按进程捕获（local）", "regular": "HTTP 代理（regular）"}
MODE_CODES = {label: code for code, label in MODE_LABELS.items()}

# 配色
BG = "#f4efe4"
HEADER_BG = "#1f2937"
HEADER_SUB = "#94a3b8"
PANEL = "#fffaf0"
INK = "#1f2937"
MUTED = "#6b7280"
BORDER = "#dfd3bd"
ACCENT = "#b91c1c"
ACCENT_DARK = "#991b1b"
GOLD = "#fbbf24"
OK_GREEN = "#059669"
BOARD_BG = "#f2e2c4"
BOARD_LINE = "#7a5b3a"
CARD_BG = "#1f2937"
CARD_FG = "#f9fafb"
CARD_ACCENT = "#fbbf24"
CARD_MUTED = "#9ca3af"

CELL = 56
MARGIN = 46
BOARD_OFFSET = 10
BOARD_WIDTH = MARGIN * 2 + 8 * CELL
BOARD_HEIGHT = MARGIN * 2 + 9 * CELL
CANVAS_WIDTH = BOARD_WIDTH + 20
CANVAS_HEIGHT = BOARD_HEIGHT + 20


def ui_font(size: int, bold: bool = False) -> tuple[str, int, str] | tuple[str, int]:
    family = "PingFang SC" if sys.platform == "darwin" else "Microsoft YaHei UI"
    return (family, size, "bold") if bold else (family, size)


def mono_font(size: int) -> tuple[str, int]:
    return ("Menlo", size) if sys.platform == "darwin" else ("Consolas", size)


@dataclass(slots=True)
class Suggestion:
    move: JJMove
    uci: str
    chinese: str
    reason: str
    source: str


def _board_from_request(event: dict[str, Any]) -> XiangqiBoard | None:
    state = event.get("challenge_state")
    if not isinstance(state, dict):
        return None
    fen = state.get("initial_fen")
    history = state.get("history_uci")
    if not isinstance(fen, str) or not isinstance(history, list):
        return None
    try:
        board = XiangqiBoard.from_fen(fen)
        for uci in history:
            move = parse_uci_move(uci)
            if move is None:
                return None
            board.apply(move)
        return board
    except (TypeError, ValueError):
        return None


class JJClient:
    POLL_MS = 200

    def __init__(
        self,
        root: tk.Tk,
        event_path: Path | None = None,
    ) -> None:
        self.root = root
        self.settings = load_settings()
        self.engine: PikafishEngine | None = None
        self.engine_lock = threading.Lock()
        self.engine_path = self._configured_engine_path()
        self.board = XiangqiBoard.initial()
        self.board_known = False
        self._flip = False
        self.current_fen: str | None = None
        self.player_side: str | None = None
        self.last_move: JJMove | None = None
        self.suggestion: Suggestion | None = None
        self.suggestion_fen: str | None = None
        self.history_ucis: list[str] = []
        self.history_rows: list[str] = []
        self.challenge_board: XiangqiBoard | None = None
        self.analysis_token = 0
        self.analyzing_fen: str | None = None
        self._analysis_after: str | None = None
        self._suppress_analysis = True
        self._partial = b""
        self._poll_tick = 0
        self._ca_cache: dict[str, Any] = {}
        self._ca_busy = False
        self._stopping_probe = False
        self.external_pids = external_probe_pids()
        self._log_lines = 0

        default_path = self.settings.get("event_path") or str(DEFAULT_EVENT_PATH)
        self.event_path = Path(event_path or default_path).expanduser()
        self.offset = 0

        self.probe_lines: queue.Queue[str] = queue.Queue()
        self.probe_exit: queue.Queue[int | None] = queue.Queue()
        self.analysis_results: queue.Queue[
            tuple[int, str, Suggestion | None, str | None]
        ] = queue.Queue()
        self.ca_results: queue.Queue[tuple[str, bool, str]] = queue.Queue()
        self.probe = ProbeProcess(self.probe_lines.put, self.probe_exit.put)

        self._build_ui()
        self._center_window()
        self._refresh_ca_status()
        self._replay_recent()
        self._update_probe_buttons()
        if self.external_pids:
            self._append_log(f"已连接外部探针：PID {', '.join(map(str, self.external_pids))}")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(self.POLL_MS, self._poll)

    # ------------------------------------------------------------------ setup

    def _configured_engine_path(self) -> Path:
        raw = str(self.settings.get("engine_path") or "").strip()
        path = Path(raw).expanduser() if raw else DEFAULT_ENGINE_PATH
        if path.is_dir():
            path = path / ("pikafish.exe" if sys.platform == "win32" else "pikafish")
        return path

    def _engine_ready(self) -> bool:
        return self.engine_path.is_file() and os.access(self.engine_path, os.X_OK)

    def _engine_label_text(self) -> str:
        if self._engine_ready():
            movetime = int(self.settings.get("engine_movetime_ms", 1500))
            multipv = int(self.settings.get("engine_multipv", 3))
            return f"Pikafish · {movetime}ms · {multipv} 路"
        return "未找到 Pikafish 引擎，请在“设置”中指定"

    def _update_engine_label(self) -> None:
        self.engine_label.configure(text=self._engine_label_text())

    def _style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=BG, foreground=INK, font=ui_font(10))
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=INK)
        style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=ui_font(9))
        style.configure("Status.TLabel", background=BG, foreground=INK, font=ui_font(10, True))
        style.configure(
            "Primary.TButton",
            background=ACCENT,
            foreground="#ffffff",
            bordercolor=ACCENT,
            focuscolor=ACCENT,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            padding=(16, 7),
            font=ui_font(10, True),
        )
        style.map(
            "Primary.TButton",
            background=[("disabled", "#d8b4b4"), ("active", ACCENT_DARK)],
            foreground=[("disabled", "#f6e7e7")],
        )
        style.configure(
            "Secondary.TButton",
            background="#ffffff",
            foreground=INK,
            bordercolor=BORDER,
            focuscolor=BORDER,
            lightcolor="#ffffff",
            darkcolor="#ffffff",
            padding=(13, 7),
            font=ui_font(10),
        )
        style.map(
            "Secondary.TButton",
            background=[("disabled", "#efe9dc"), ("active", "#f8f2e7")],
            foreground=[("disabled", "#a8a29e")],
        )
        style.configure("TCheckbutton", background=BG, foreground=INK, font=ui_font(10))
        style.map("TCheckbutton", background=[("active", BG)])
        style.configure(
            "TCombobox",
            fieldbackground="#ffffff",
            background="#ffffff",
            foreground=INK,
            arrowcolor=INK,
            bordercolor=BORDER,
            lightcolor="#ffffff",
            darkcolor="#ffffff",
            padding=(8, 3),
        )
        style.map("TCombobox", fieldbackground=[("readonly", "#ffffff")])
        style.configure("TEntry", fieldbackground="#ffffff", foreground=INK, padding=(6, 4))
        style.configure("TSeparator", background="#e4dac7")

    def _build_ui(self) -> None:
        self.root.title("JJ 象棋助手")
        self.root.configure(bg=BG)
        self.root.geometry(str(self.settings.get("window_geometry") or "1180x840"))
        self.root.minsize(1100, 780)
        self._style()
        self._build_menu()
        self._build_header()

        toolbar = tk.Frame(self.root, bg=BG)
        toolbar.pack(fill="x", padx=18, pady=(12, 8))
        self.start_button = ttk.Button(
            toolbar, text="开始监听", style="Primary.TButton", command=self.toggle_probe
        )
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(
            toolbar,
            text="停止",
            style="Secondary.TButton",
            command=self.stop_probe,
            state="disabled",
        )
        self.stop_button.pack(side="left", padx=(8, 0))
        self.ca_button = ttk.Button(
            toolbar, text="安装 CA", style="Secondary.TButton", command=self.toggle_ca
        )
        self.ca_button.pack(side="left", padx=(8, 0))
        ttk.Button(
            toolbar, text="设置", style="Secondary.TButton", command=self._open_settings
        ).pack(side="left", padx=(8, 0))

        self.status_dot = tk.Label(toolbar, text="●", font=ui_font(13), fg="#9ca3af", bg=BG)
        self.status_dot.pack(side="left", padx=(16, 0))
        self.probe_status_label = ttk.Label(toolbar, text="未监听", style="Status.TLabel")
        self.probe_status_label.pack(side="left", padx=(4, 0))

        self.auto_analyze_var = tk.BooleanVar(
            value=bool(self.settings.get("auto_analyze", True))
        )
        ttk.Checkbutton(
            toolbar,
            text="自动分析",
            variable=self.auto_analyze_var,
            command=self._save_toggles,
        ).pack(side="right")
        self.opening_var = tk.StringVar()
        self.opening_box = ttk.Combobox(
            toolbar,
            textvariable=self.opening_var,
            values=opening_names_for_side("red"),
            width=10,
            state="readonly",
        )
        self.opening_box.pack(side="right", padx=(6, 14))
        self.opening_box.bind("<<ComboboxSelected>>", lambda _event: self._on_opening_change())
        ttk.Label(toolbar, text="起手式").pack(side="right", padx=(0, 6))
        self.my_side_var = tk.StringVar(
            value=MY_SIDE_LABELS.get(str(self.settings.get("my_side", "auto")), "自动")
        )
        side_box = ttk.Combobox(
            toolbar,
            textvariable=self.my_side_var,
            values=list(MY_SIDE_LABELS.values()),
            width=6,
            state="readonly",
        )
        side_box.pack(side="right", padx=(0, 14))
        side_box.bind("<<ComboboxSelected>>", lambda _event: self._save_toggles())
        ttk.Label(toolbar, text="我方阵营").pack(side="right", padx=(0, 6))

        saved_opening = get_opening(str(self.settings.get("opening", "auto")))
        self.opening_var.set(saved_opening.name if saved_opening is not None else "自动")
        self._refresh_opening_values()

        main = tk.Frame(self.root, bg=BG)
        main.pack(fill="both", expand=True, padx=18, pady=(0, 8))

        board_card = tk.Frame(
            main, bg=BOARD_BG, highlightbackground=BORDER, highlightthickness=1
        )
        board_card.pack(side="left", fill="y")
        self.canvas = tk.Canvas(
            board_card,
            width=CANVAS_WIDTH,
            height=CANVAS_HEIGHT,
            bg=BOARD_BG,
            highlightthickness=0,
        )
        self.canvas.pack(padx=2, pady=2)

        right = tk.Frame(main, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(18, 0))

        info = tk.Frame(right, bg=BG)
        info.pack(fill="x")
        self.turn_var = tk.StringVar(value="轮到：—")
        tk.Label(
            info, textvariable=self.turn_var, font=ui_font(12, True), bg=BG, fg=INK
        ).pack(side="left")
        self.engine_label = tk.Label(info, text="", font=ui_font(9), bg=BG, fg=MUTED)
        self.engine_label.pack(side="right")

        card = tk.Frame(right, bg=CARD_BG, padx=18, pady=14)
        card.pack(fill="x", pady=(10, 10))
        card_head = tk.Frame(card, bg=CARD_BG)
        card_head.pack(fill="x")
        tk.Label(
            card_head, text="引擎建议", font=ui_font(10, True), bg=CARD_BG, fg=CARD_MUTED
        ).pack(side="left")
        self.source_label = tk.Label(
            card_head, text="", font=ui_font(9), bg=CARD_BG, fg=CARD_ACCENT
        )
        self.source_label.pack(side="right")
        self.move_label = tk.Label(
            card,
            text="等待棋局消息…",
            font=ui_font(28, True),
            bg=CARD_BG,
            fg=CARD_ACCENT,
            anchor="w",
        )
        self.move_label.pack(fill="x", pady=(6, 2))
        self.reason_label = tk.Label(
            card,
            text="",
            font=ui_font(10),
            bg=CARD_BG,
            fg="#e5e7eb",
            wraplength=470,
            justify="left",
            anchor="w",
        )
        self.reason_label.pack(fill="x")
        self.raw_label = tk.Label(
            card, text="", font=ui_font(9), bg=CARD_BG, fg=CARD_MUTED, anchor="w"
        )
        self.raw_label.pack(fill="x", pady=(6, 0))

        actions = tk.Frame(right, bg=BG)
        actions.pack(fill="x", pady=(0, 10))
        ttk.Button(
            actions, text="分析当前局面", style="Primary.TButton", command=self.analyze_now
        ).pack(side="left")
        ttk.Button(
            actions, text="复制着法", style="Secondary.TButton", command=self.copy_move
        ).pack(side="left", padx=(8, 0))

        tk.Label(
            right, text="着法记录", font=ui_font(10, True), bg=BG, fg=INK
        ).pack(anchor="w")
        history_frame = tk.Frame(right, bg=BG)
        history_frame.pack(fill="both", expand=True, pady=(4, 10))
        self.history_list = tk.Listbox(
            history_frame,
            height=7,
            font=ui_font(11),
            activestyle="none",
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=BORDER,
            bg=PANEL,
            fg=INK,
            selectbackground="#f1dfb5",
            selectforeground=INK,
            relief="flat",
            bd=0,
        )
        scroll = ttk.Scrollbar(history_frame, orient="vertical", command=self.history_list.yview)
        self.history_list.configure(yscrollcommand=scroll.set)
        self.history_list.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        tk.Label(
            right, text="运行日志", font=ui_font(10, True), bg=BG, fg=INK
        ).pack(anchor="w")
        log_frame = tk.Frame(right, bg=CARD_BG)
        log_frame.pack(fill="x", pady=(4, 0))
        self.log_text = tk.Text(
            log_frame,
            height=6,
            wrap="word",
            font=mono_font(9),
            state="disabled",
            highlightthickness=0,
            bg=CARD_BG,
            fg="#d1d5db",
            insertbackground="#d1d5db",
            padx=8,
            pady=6,
        )
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

        bottom = tk.Frame(self.root, bg="#e9e0cf")
        bottom.pack(fill="x")
        self.bottom_var = tk.StringVar()
        tk.Label(
            bottom,
            textvariable=self.bottom_var,
            font=ui_font(9),
            bg="#e9e0cf",
            fg="#57534e",
            anchor="w",
            padx=18,
            pady=5,
        ).pack(fill="x")

        self._update_engine_label()
        self._draw_board()

    def _build_header(self) -> None:
        header = tk.Frame(self.root, bg=HEADER_BG)
        header.pack(fill="x")
        inner = tk.Frame(header, bg=HEADER_BG)
        inner.pack(fill="x", padx=18, pady=10)
        self._logo_image: tk.PhotoImage | None = None
        logo_path = ASSETS_DIR / "logo_64.png"
        if logo_path.is_file():
            try:
                self._logo_image = tk.PhotoImage(file=str(logo_path))
            except tk.TclError:
                self._logo_image = None
        if self._logo_image is not None:
            tk.Label(inner, image=self._logo_image, bg=HEADER_BG).pack(side="left", padx=(0, 10))
        titles = tk.Frame(inner, bg=HEADER_BG)
        titles.pack(side="left")
        tk.Label(
            titles, text="JJ 象棋助手", font=ui_font(17, True), bg=HEADER_BG, fg="#ffffff"
        ).pack(anchor="w")
        tk.Label(
            titles,
            text="本地 Pikafish 引擎 · 微信小程序对局分析",
            font=ui_font(9),
            bg=HEADER_BG,
            fg=HEADER_SUB,
        ).pack(anchor="w")

    def _center_window(self) -> None:
        geometry = str(self.settings.get("window_geometry") or "")
        if "+" in geometry:
            return
        try:
            width, height = (int(part) for part in geometry.lower().split("x", 1))
        except ValueError:
            width, height = 1180, 840
        self.root.update_idletasks()
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        left = max(0, (screen_width - width) // 2)
        top = max(0, (screen_height - height) // 3)
        self.root.geometry(f"{width}x{height}+{left}+{top}")

    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="打开日志…", command=self.open_log)
        file_menu.add_command(label="打开日志目录", command=self.open_log_folder)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self.close)
        menubar.add_cascade(label="文件", menu=file_menu)

        probe_menu = tk.Menu(menubar, tearoff=0)
        probe_menu.add_command(label="开始监听", command=self.start_probe)
        probe_menu.add_command(label="停止监听", command=self.stop_probe)
        probe_menu.add_separator()
        probe_menu.add_command(label="安装 CA", command=self.install_ca_async)
        probe_menu.add_command(label="移除 CA", command=self.remove_ca_async)
        menubar.add_cascade(label="探针", menu=probe_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="使用说明", command=self.open_help)
        help_menu.add_command(label="关于", command=self.show_about)
        menubar.add_cascade(label="帮助", menu=help_menu)
        self.root.configure(menu=menubar)

    # --------------------------------------------------------------- drawing

    def _px(self, x: int) -> int:
        if self._flip:
            x = 8 - x
        return MARGIN + BOARD_OFFSET + x * CELL

    def _py(self, y: int) -> int:
        if self._flip:
            return MARGIN + BOARD_OFFSET + y * CELL
        return MARGIN + BOARD_OFFSET + (9 - y) * CELL

    def _draw_board(self) -> None:
        self._flip = self._my_side() == "black"
        canvas = self.canvas
        canvas.delete("all")
        line_color = BOARD_LINE
        # 棋盘底纹内框
        canvas.create_rectangle(
            self._px(0) - 18,
            self._py(9) - 18,
            self._px(8) + 18,
            self._py(0) + 18,
            outline="#d8c3a0",
            width=1,
        )
        for y in range(10):
            canvas.create_line(
                self._px(0), self._py(y), self._px(8), self._py(y), fill=line_color, width=2
            )
        for x in range(9):
            if x in (0, 8):
                canvas.create_line(
                    self._px(x), self._py(0), self._px(x), self._py(9), fill=line_color, width=2
                )
            else:
                canvas.create_line(
                    self._px(x), self._py(0), self._px(x), self._py(4), fill=line_color, width=2
                )
                canvas.create_line(
                    self._px(x), self._py(5), self._px(x), self._py(9), fill=line_color, width=2
                )
        for x1, y1, x2, y2 in (
            (3, 0, 5, 2),
            (5, 0, 3, 2),
            (3, 9, 5, 7),
            (5, 9, 3, 7),
        ):
            canvas.create_line(
                self._px(x1), self._py(y1), self._px(x2), self._py(y2), fill=line_color, width=2
            )
        canvas.create_rectangle(
            self._px(0) - 5,
            self._py(9) - 5,
            self._px(8) + 5,
            self._py(0) + 5,
            outline=line_color,
            width=3,
        )
        river_y = (self._py(4) + self._py(5)) / 2
        canvas.create_text(
            self._px(2), river_y, text="楚 河", font=ui_font(15), fill="#9a744c"
        )
        canvas.create_text(
            self._px(6), river_y, text="汉 界", font=ui_font(15), fill="#9a744c"
        )

        if not self.board_known:
            canvas.create_text(
                CANVAS_WIDTH / 2,
                CANVAS_HEIGHT - 16,
                text="等待棋局同步…",
                font=ui_font(10),
                fill="#9a8462",
            )

        if self.last_move is not None:
            for x, y in (
                (self.last_move.from_x, self.last_move.from_y),
                (self.last_move.to_x, self.last_move.to_y),
            ):
                canvas.create_oval(
                    self._px(x) - 25,
                    self._py(y) - 25,
                    self._px(x) + 25,
                    self._py(y) + 25,
                    outline=OK_GREEN,
                    width=3,
                )

        for y in range(10):
            for x in range(9):
                piece = self.board.piece_at(x, y)
                if piece is not None:
                    self._draw_piece(x, y, piece)

        if self.suggestion is not None and self.suggestion_fen == self.current_fen:
            move = self.suggestion.move
            canvas.create_line(
                self._px(move.from_x),
                self._py(move.from_y),
                self._px(move.to_x),
                self._py(move.to_y),
                fill="#2563eb",
                width=5,
                arrow=tk.LAST,
                arrowshape=(14, 16, 6),
                dash=(8, 4),
            )

    def _draw_piece(self, x: int, y: int, piece: str) -> None:
        color = "#b91c1c" if piece.isupper() else "#1f2937"
        cx, cy = self._px(x), self._py(y)
        radius = 23
        self.canvas.create_oval(
            cx - radius + 2,
            cy - radius + 3,
            cx + radius + 2,
            cy + radius + 3,
            fill="#d8c5a2",
            outline="",
        )
        self.canvas.create_oval(
            cx - radius,
            cy - radius,
            cx + radius,
            cy + radius,
            fill="#fffdf5",
            outline=color,
            width=2,
        )
        self.canvas.create_oval(
            cx - radius + 5,
            cy - radius + 5,
            cx + radius - 5,
            cy + radius - 5,
            outline=color,
            width=1,
        )
        self.canvas.create_text(
            cx,
            cy,
            text=PIECE_LABELS.get(piece, piece),
            font=ui_font(19, True),
            fill=color,
        )

    # --------------------------------------------------------------- events

    def _replay_recent(self, limit: int = 256 * 1024) -> None:
        self._suppress_analysis = True
        try:
            if not self.event_path.is_file():
                self._append_log(f"日志文件尚不存在：{self.event_path}")
                return
            size = self.event_path.stat().st_size
            start = max(0, size - limit)
            with self.event_path.open("rb") as stream:
                if start:
                    stream.seek(start)
                    stream.readline()
                chunk = stream.read()
                self.offset = stream.tell()
            self._partial = b""
            for raw in chunk.split(b"\n"):
                if raw.strip():
                    self._handle_raw_line(raw)
        finally:
            self._suppress_analysis = False
        self._maybe_auto_analyze_current()

    def _poll(self) -> None:
        self._poll_tick += 1
        self._pump_events()
        self._pump_probe_log()
        self._pump_analysis_results()
        self._pump_ca_results()
        if self._poll_tick % 25 == 0:
            self._refresh_ca_status()
            if self.external_pids and not self._external_running():
                self._append_log("外部探针已退出。")
                self._update_probe_buttons()
        self.root.after(self.POLL_MS, self._poll)

    def _pump_events(self) -> None:
        try:
            size = self.event_path.stat().st_size
        except OSError:
            return
        if size < self.offset:
            self.offset = 0
            self._partial = b""
            self._append_log("日志文件被截断，从头读取。")
        if size == self.offset:
            return
        try:
            with self.event_path.open("rb") as stream:
                stream.seek(self.offset)
                chunk = stream.read(2 * 1024 * 1024)
                self.offset = stream.tell()
        except OSError as exc:
            self._append_log(f"读取日志失败：{exc}")
            return
        data = self._partial + chunk
        parts = data.split(b"\n")
        self._partial = parts.pop()
        for raw in parts:
            if raw.strip():
                self._handle_raw_line(raw)

    def _handle_raw_line(self, raw: bytes) -> None:
        try:
            event = json.loads(raw.decode("utf-8", "replace"))
        except json.JSONDecodeError:
            return
        if isinstance(event, dict):
            self._handle_event(event)

    def _handle_event(self, event: dict[str, Any]) -> None:
        player_side = event.get("player_side")
        if player_side in {"red", "black"}:
            changed = player_side != self.player_side
            self.player_side = player_side
            if changed and MY_SIDE_CODES.get(self.my_side_var.get(), "auto") == "auto":
                self._refresh_opening_values()
                self._draw_board()

        if event.get("game_start") is not None:
            self._handle_game_start(player_side)
            return

        kind = event.get("kind")
        if kind == "move":
            self._handle_move(event)
        elif kind == "http_request":
            self._handle_challenge_request(event)
        elif kind == "http_response":
            self._handle_challenge_response(event)
        if player_side in {"red", "black"}:
            self._maybe_auto_analyze_current()

    def _handle_game_start(self, player_side: str | None = None) -> None:
        self.player_side = player_side if player_side in {"red", "black"} else None
        self.history_ucis.clear()
        self.history_rows.clear()
        self.history_list.delete(0, tk.END)
        self.challenge_board = None
        self._append_log("检测到新棋局，棋盘已重置。")
        self._set_board(XiangqiBoard.initial(), last_move=None)
        self._refresh_opening_values()
        self._set_idle_labels()
        self._maybe_auto_analyze_current()

    def _handle_move(self, event: dict[str, Any]) -> None:
        state = event.get("game_state")
        move_data = event.get("move")
        if not isinstance(state, dict) or not isinstance(move_data, dict):
            return
        status = state.get("status")
        if status == "duplicate":
            return
        fen = state.get("fen")
        if not isinstance(fen, str):
            return
        try:
            board_after = XiangqiBoard.from_fen(fen)
            move = JJMove(
                from_x=int(move_data["from_x"]),
                from_y=int(move_data["from_y"]),
                to_x=int(move_data["to_x"]),
                to_y=int(move_data["to_y"]),
                seat=move_data.get("seat"),
                round_time=move_data.get("round_time"),
                is_local=move_data.get("is_local"),
                match_id=move_data.get("match_id"),
            )
        except (KeyError, TypeError, ValueError):
            return

        before = self._board_before_move(board_after, move)
        chinese = format_chinese_move(before or board_after, move)
        uci = move_to_uci(move)
        self._set_board(board_after, last_move=move)

        if status == "desynced":
            detail = state.get("error") or "检测到漏帧或局面错误"
            self._append_log(f"棋盘失步：{detail}")
            self._set_labels("棋盘待同步…", detail, "", "")
            return

        self.history_ucis.append(uci)
        self.history_rows.append(f"{len(self.history_rows) + 1:>3}. {chinese}")
        self._refresh_history()

        side = "red" if board_after.red_to_move else "black"
        if self._my_side() == side:
            if self.auto_analyze_var.get():
                self._request_analysis(board_after)
            else:
                self._set_labels("轮到我方", "点击“分析当前局面”获取建议。", "", "")
        else:
            self._set_labels("等待对方走子…", f"上一步：{chinese}", "", "")
        self._update_turn()

    def _handle_challenge_request(self, event: dict[str, Any]) -> None:
        board = _board_from_request(event)
        if board is None:
            return
        self.challenge_board = board
        self._set_board(board, last_move=None)
        self._append_log("残局局面已同步。")
        self._set_labels("残局局面已同步", "等待服务器建议…", "", "")
        self._update_turn()

    def _handle_challenge_response(self, event: dict[str, Any]) -> None:
        suggestion = event.get("suggestion")
        if not isinstance(suggestion, dict):
            return
        uci = suggestion.get("uci")
        move = parse_uci_move(uci)
        if move is None:
            return
        board = self.challenge_board
        if board is None and self.current_fen:
            try:
                board = XiangqiBoard.from_fen(self.current_fen)
            except ValueError:
                return
        if board is None:
            return

        side_before = "red" if board.red_to_move else "black"
        if self._my_side() is None:
            inferred = "black" if side_before == "red" else "red"
            self.player_side = inferred
            self._append_log(f"按服务器走法推断我方为{'红方' if inferred == 'red' else '黑方'}。")
            self._refresh_opening_values()
            self._draw_board()

        chinese = format_chinese_move(board, move)
        self._set_labels(chinese, f"服务器建议 · {uci}", "", "服务器")

        if side_before == self._my_side():
            if self.auto_analyze_var.get():
                self._request_analysis(board)
            else:
                self._set_labels("轮到我方", "点击“分析当前局面”获取建议。", "", "")
            return

        try:
            board.apply(move)
        except ValueError as exc:
            self._append_log(f"无法应用服务器走法：{exc}")
            return

        self.challenge_board = board
        self._set_board(board, last_move=move)
        self.history_ucis.append(uci)
        self.history_rows.append(f"    {chinese}（服务器）")
        self._refresh_history()

        if self._my_side() == ("red" if board.red_to_move else "black"):
            if self.auto_analyze_var.get():
                self._request_analysis(board)
        else:
            self._set_labels("等待对方走子…", f"服务器走法：{chinese}", "", "")
        self._update_turn()

    @staticmethod
    def _board_before_move(board_after: XiangqiBoard, move: JJMove) -> XiangqiBoard | None:
        try:
            before = XiangqiBoard.from_fen(board_after.to_fen())
            piece = before.piece_at(move.to_x, move.to_y)
            if piece is None:
                return None
            before.rows[9 - move.to_y][move.to_x] = None
            before.rows[9 - move.from_y][move.from_x] = piece
            before.red_to_move = not board_after.red_to_move
            return before
        except ValueError:
            return None

    def _set_board(self, board: XiangqiBoard, *, last_move: JJMove | None) -> None:
        self.board = board
        self.board_known = True
        self.current_fen = board.to_fen()
        self.last_move = last_move
        self.suggestion = None
        self.suggestion_fen = None
        self._invalidate_analysis()
        self._draw_board()
        self._update_turn()

    def _refresh_history(self) -> None:
        self.history_list.delete(0, tk.END)
        for row in self.history_rows[-200:]:
            self.history_list.insert(tk.END, row)
        if self.history_rows:
            self.history_list.see(tk.END)

    # ------------------------------------------------------------- analysis

    def _my_side(self) -> str | None:
        code = MY_SIDE_CODES.get(self.my_side_var.get(), "auto")
        if code == "auto":
            return self.player_side
        return code

    def _side_to_move(self) -> str:
        return "red" if self.board.red_to_move else "black"

    def _maybe_auto_analyze_current(self) -> None:
        if not self.auto_analyze_var.get() or not self.current_fen:
            return
        my_side = self._my_side()
        if my_side is not None and my_side == self._side_to_move():
            self._request_analysis(self.board)

    def _request_analysis(self, board: XiangqiBoard, *, force: bool = False) -> None:
        if self._suppress_analysis:
            return
        if not force and not self.auto_analyze_var.get():
            return
        fen = board.to_fen()
        if self.analyzing_fen == fen:
            return
        if self._analysis_after is not None:
            self.root.after_cancel(self._analysis_after)
        snapshot = XiangqiBoard.from_fen(fen)
        self._analysis_after = self.root.after(
            250, lambda: self._start_analysis(snapshot)
        )

    def _start_analysis(self, board: XiangqiBoard) -> None:
        self._analysis_after = None
        fen = board.to_fen()
        if self.current_fen != fen:
            return
        try:
            if not legal_moves(board):
                self._set_labels("对局结束", "当前局面没有合法着法，可能已经被将死。", "", "")
                return
        except ValueError:
            pass
        opening = self._opening_suggestion(board)
        if opening is not None:
            self.analysis_token += 1
            self.analyzing_fen = None
            self.suggestion = opening
            self.suggestion_fen = fen
            self._set_labels(opening.chinese, opening.reason, f"{opening.uci} · 起手式", "起手式")
            self._draw_board()
            return
        if not self._engine_ready():
            self._set_labels(
                "未找到引擎",
                f"找不到 Pikafish：{self.engine_path}\n请在“设置”中指定引擎路径。",
                "",
                "",
            )
            return
        self.analysis_token += 1
        token = self.analysis_token
        self.analyzing_fen = fen
        movetime = int(self.settings.get("engine_movetime_ms", 1500))
        multipv = int(self.settings.get("engine_multipv", 3))
        self._set_labels(
            "引擎分析中…",
            f"Pikafish 正在计算 · {movetime}ms · {multipv} 路",
            "Pikafish · 本地引擎",
            "Pikafish",
        )
        thread = threading.Thread(
            target=self._analysis_worker,
            args=(token, fen),
            daemon=True,
        )
        thread.start()

    def _run_engine(self, fen: str) -> EngineAnalysis:
        with self.engine_lock:
            if self.engine is None:
                self.engine = PikafishEngine(self.engine_path)
            movetime = max(200, int(self.settings.get("engine_movetime_ms", 1500)))
            multipv = max(1, int(self.settings.get("engine_multipv", 3)))
            return self.engine.analyze(fen, movetime_ms=movetime, multipv=multipv)

    @staticmethod
    def _engine_suggestion(analysis: EngineAnalysis, board: XiangqiBoard) -> Suggestion:
        move = parse_uci_move(analysis.best_move)
        if move is None:
            raise EngineError(f"引擎返回了无效着法：{analysis.best_move}")
        chinese = format_chinese_move(board, move)
        primary = analysis.primary
        details: list[str] = []
        if primary is not None:
            details.append(f"评分 {primary.score_text} · 深度 {primary.depth}")
        alternatives: list[str] = []
        for line in analysis.lines[1:4]:
            if not line.pv:
                continue
            alternative = parse_uci_move(line.pv[0])
            if alternative is None:
                continue
            alternatives.append(
                f"{format_chinese_move(board, alternative)}({line.score_text})"
            )
        if alternatives:
            details.append("备选：" + "、".join(alternatives))
        if primary is not None and len(primary.pv) > 1:
            details.append("主线：" + " ".join(primary.pv[:6]))
        return Suggestion(
            move=move,
            uci=analysis.best_move,
            chinese=chinese,
            reason=" · ".join(details) or "本地引擎建议",
            source="Pikafish",
        )

    def _analysis_worker(self, token: int, fen: str) -> None:
        try:
            board = XiangqiBoard.from_fen(fen)
            analysis = self._run_engine(fen)
            suggestion = self._engine_suggestion(analysis, board)
            self.analysis_results.put((token, fen, suggestion, None))
        except (EngineError, ValueError) as exc:
            self.analysis_results.put((token, fen, None, str(exc)))
        except Exception as exc:  # noqa: BLE001 - 后台线程不能把异常抛到 UI
            self.analysis_results.put((token, fen, None, f"{type(exc).__name__}: {exc}"))

    def _pump_analysis_results(self) -> None:
        while True:
            try:
                token, fen, suggestion, error = self.analysis_results.get_nowait()
            except queue.Empty:
                return
            if token != self.analysis_token or fen != self.current_fen:
                continue
            self.analyzing_fen = None
            if error is not None:
                self._set_labels("分析失败", error, "", "")
                self._append_log(f"分析失败：{error}")
                continue
            if suggestion is None:
                continue
            self.suggestion = suggestion
            self.suggestion_fen = fen
            self._set_labels(
                suggestion.chinese,
                suggestion.reason,
                f"{suggestion.uci} · {suggestion.source}",
                suggestion.source,
            )
            self._draw_board()

    def _invalidate_analysis(self) -> None:
        self.analysis_token += 1
        self.analyzing_fen = None
        if self._analysis_after is not None:
            try:
                self.root.after_cancel(self._analysis_after)
            except tk.TclError:
                pass
            self._analysis_after = None

    def analyze_now(self) -> None:
        if self.current_fen is None:
            messagebox.showinfo("等待棋局", "还没有可分析的棋局。")
            return
        if not self._engine_ready():
            messagebox.showerror(
                "未找到引擎",
                f"找不到 Pikafish 引擎：\n{self.engine_path}\n\n"
                "开发环境请运行 bash scripts/install-pikafish.sh；"
                "安装版请检查安装目录是否完整。",
            )
            return
        self._request_analysis(self.board, force=True)

    def copy_move(self) -> None:
        if self.suggestion is None:
            return
        self._copy_text(self.suggestion.chinese, f"已复制：{self.suggestion.chinese}")

    # --------------------------------------------------------------- opening

    def _opening_key(self) -> str:
        opening = BY_NAME.get(self.opening_var.get())
        return opening.key if opening is not None else AUTO_OPENING

    def _refresh_opening_values(self) -> None:
        names = opening_names_for_side(self._my_side())
        self.opening_box.configure(values=names)
        if self.opening_var.get() not in names:
            self.opening_var.set("自动")

    def _at_opening_ply(self) -> bool:
        side = self._my_side()
        if side == "red":
            return len(self.history_ucis) == 0
        if side == "black":
            return len(self.history_ucis) == 1
        return False

    def _on_opening_change(self) -> None:
        self.settings["opening"] = self._opening_key()
        save_settings(self.settings)
        if self._opening_key() != AUTO_OPENING and not self._at_opening_ply():
            self._append_log("起手式只在我方第一步生效，当前已过开局。")
        self._invalidate_analysis()
        self._maybe_auto_analyze_current()

    def _opening_suggestion(self, board: XiangqiBoard) -> Suggestion | None:
        key = self._opening_key()
        if key == AUTO_OPENING:
            return None
        opening = get_opening(key)
        my_side = self._my_side()
        if opening is None or my_side != opening.side:
            return None
        if my_side != ("red" if board.red_to_move else "black"):
            return None
        expected_ply = 0 if opening.side == "red" else 1
        if len(self.history_ucis) != expected_ply:
            return None
        move = parse_uci_move(opening.uci)
        if move is None or move not in legal_moves(board):
            return None
        return Suggestion(
            move=move,
            uci=opening.uci,
            chinese=format_chinese_move(board, move),
            reason=f"起手式：{opening.name}。{opening.description}",
            source="起手式",
        )

    # ----------------------------------------------------------------- probe

    def toggle_probe(self) -> None:
        if self.probe.is_running or self._external_running():
            self.stop_probe()
        else:
            self.start_probe()

    def _external_running(self) -> bool:
        self.external_pids = [pid for pid in self.external_pids if pid_running(pid)]
        return bool(self.external_pids)

    def start_probe(self) -> None:
        if self.probe.is_running:
            return
        if self._external_running():
            messagebox.showinfo(
                "探针已在运行",
                "检测到另一个客户端或脚本启动的探针，当前窗口会接管它的日志显示。",
            )
            self._update_probe_buttons()
            return
        status = ca_status()
        self._ca_cache = status
        if not status["installed"]:
            if messagebox.askyesno(
                "未安装探针 CA",
                "检测到探针 CA 尚未安装到系统受信任证书库。\n\n"
                "未安装时微信通常会拒绝 TLS 握手。是否现在安装？",
            ):
                self.install_ca_async()
                return
            if not messagebox.askyesno("继续启动", "未安装 CA，仍要启动探针吗？"):
                return

        mode = str(self.settings.get("probe_mode", "local"))
        if mode == "local" and not status["redirector"]:
            messagebox.showinfo(
                "首次启动 local capture",
                "mitmproxy 首次使用 local capture 时会把 “Mitmproxy Redirector.app” "
                "安装到 /Applications，并在系统设置中请求授权。\n\n"
                "请在 macOS 弹窗或“系统设置 → 隐私与安全性”中允许后，再开始对局。",
            )

        if self.event_path != DEFAULT_EVENT_PATH:
            self._switch_event_path(DEFAULT_EVENT_PATH)
        ok, message = self.probe.start(
            mode=mode,
            process_name=str(self.settings.get("probe_process", "WeChatAppEx")),
            port=int(self.settings.get("probe_port", 8080)),
            output_path=self.event_path,
        )
        if not ok:
            messagebox.showerror("启动失败", message)
            return
        self._stopping_probe = False
        self._append_log(message)
        self._set_probe_status("启动中…", "#f59e0b")
        self._update_probe_buttons()

    def stop_probe(self) -> None:
        if self._external_running():
            pids = list(self.external_pids)
            stop_external_probe(pids)
            self.external_pids = []
            self._set_probe_status("已停止", "#9ca3af")
            self._append_log(f"已停止外部探针：PID {', '.join(map(str, pids))}")
            self._update_probe_buttons()
            return
        if not self.probe.is_running:
            return
        self._stopping_probe = True
        self.probe.stop()
        self._set_probe_status("已停止", "#9ca3af")
        self._append_log("已停止探针。")
        self._update_probe_buttons()

    def _pump_probe_log(self) -> None:
        while True:
            try:
                line = self.probe_lines.get_nowait()
            except queue.Empty:
                break
            self._append_log(line)
        while True:
            try:
                code = self.probe_exit.get_nowait()
            except queue.Empty:
                break
            if not self._stopping_probe:
                self._append_log(f"探针进程已退出（代码 {code}）。")
            self._set_probe_status("未监听", "#9ca3af")
            self._update_probe_buttons()

    def _set_probe_status(self, text: str, color: str) -> None:
        self.probe_status_label.configure(text=text)
        self.status_dot.configure(fg=color)

    def _update_probe_buttons(self) -> None:
        external = self._external_running()
        running = self.probe.is_running or external
        self.start_button.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")
        if external and not self.probe.is_running:
            self.probe_status_label.configure(text="监听中（外部）")
            self.status_dot.configure(fg=OK_GREEN)
        elif running:
            self.probe_status_label.configure(text="监听中")
            self.status_dot.configure(fg=OK_GREEN)

    # ------------------------------------------------------------------- CA

    def toggle_ca(self) -> None:
        status = ca_status()
        self._ca_cache = status
        if status["installed"]:
            self.remove_ca_async()
        else:
            self.install_ca_async()

    def install_ca_async(self) -> None:
        if not messagebox.askyesno(
            "安装探针 CA",
            "将把项目专用 CA 加入当前用户的受信任根证书库。\n\n"
            + (
                "macOS 可能弹出钥匙串授权窗口（登录密码）。"
                if sys.platform == "darwin"
                else "Windows 会请求确认导入证书。"
            )
            + "\n继续吗？",
        ):
            return
        self.ca_button.configure(state="disabled", text="安装中…")
        self._ca_busy = True
        threading.Thread(target=self._run_ca_action, args=("install",), daemon=True).start()

    def remove_ca_async(self) -> None:
        if not messagebox.askyesno(
            "移除探针 CA",
            "将从受信任根证书库中按 SHA-1 指纹精确移除本项目证书。\n\n继续吗？",
        ):
            return
        self.ca_button.configure(state="disabled", text="移除中…")
        self._ca_busy = True
        threading.Thread(target=self._run_ca_action, args=("remove",), daemon=True).start()

    def _run_ca_action(self, action: str) -> None:
        try:
            ok, output = install_ca() if action == "install" else remove_ca()
        except Exception as exc:  # noqa: BLE001 - 证书脚本错误不能卡住按钮
            ok, output = False, f"{type(exc).__name__}: {exc}"
        self.ca_results.put((action, ok, output))

    def _pump_ca_results(self) -> None:
        while True:
            try:
                action, ok, output = self.ca_results.get_nowait()
            except queue.Empty:
                return
            self._ca_busy = False
            self._refresh_ca_status()
            title = "完成" if ok else "操作失败"
            if output:
                self._append_log(output.splitlines()[0])
            if ok:
                messagebox.showinfo(title, output or "操作完成。")
            else:
                messagebox.showerror(title, output or "操作失败。")

    def _refresh_ca_status(self) -> None:
        try:
            self._ca_cache = ca_status()
        except Exception as exc:  # noqa: BLE001 - 状态读取不应影响 UI
            self._ca_cache = {"installed": False, "keychain": "", "redirector": False}
            self._append_log(f"读取 CA 状态失败：{exc}")
        installed = bool(self._ca_cache.get("installed"))
        if not self._ca_busy:
            self.ca_button.configure(text="移除 CA" if installed else "安装 CA", state="normal")
        self._update_bottom()

    # --------------------------------------------------------------- settings

    def _update_bottom(self) -> None:
        if self._ca_cache.get("installed"):
            ca_text = f"CA 已安装（{self._ca_cache.get('keychain') or '证书库'}）"
        elif self._ca_cache.get("generated"):
            ca_text = "CA 已生成、未安装"
        else:
            ca_text = "CA 未生成"
        engine_text = "Pikafish 就绪" if self._engine_ready() else "缺少引擎"
        self.bottom_var.set(f"{ca_text} · {engine_text} · 日志：{self.event_path}")

    def _save_toggles(self) -> None:
        self.settings["auto_analyze"] = bool(self.auto_analyze_var.get())
        self.settings["my_side"] = MY_SIDE_CODES.get(self.my_side_var.get(), "auto")
        self._refresh_opening_values()
        self.settings["opening"] = self._opening_key()
        save_settings(self.settings)
        self._invalidate_analysis()
        self._draw_board()
        self._maybe_auto_analyze_current()

    def _open_settings(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("设置")
        win.configure(bg=BG)
        win.transient(self.root)
        win.resizable(False, False)
        win.geometry("600x640")

        frame = ttk.Frame(win, padding=20)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="本地引擎（Pikafish）", font=ui_font(13, True)).pack(anchor="w")
        engine_form = ttk.Frame(frame)
        engine_form.pack(fill="x", pady=(8, 0))
        engine_var = tk.StringVar(
            value=str(
                self.settings.get("engine_path")
                or (str(DEFAULT_ENGINE_PATH) if DEFAULT_ENGINE_PATH.is_file() else "")
            )
        )
        movetime_var = tk.StringVar(value=str(self.settings.get("engine_movetime_ms", 1500)))
        multipv_var = tk.StringVar(value=str(self.settings.get("engine_multipv", 3)))

        ttk.Label(engine_form, text="Pikafish 路径").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(engine_form, textvariable=engine_var, width=46).grid(
            row=0, column=1, sticky="ew", pady=4
        )

        def browse_engine() -> None:
            selected = filedialog.askopenfilename(
                parent=win,
                title="选择 Pikafish 可执行文件",
                initialdir=str(
                    DEFAULT_ENGINE_PATH.parent
                    if DEFAULT_ENGINE_PATH.parent.exists()
                    else Path.home()
                ),
            )
            if selected:
                engine_var.set(selected)

        ttk.Button(engine_form, text="浏览", command=browse_engine).grid(
            row=0, column=2, padx=(8, 0)
        )
        ttk.Label(engine_form, text="每步毫秒").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(engine_form, textvariable=movetime_var, width=10).grid(
            row=1, column=1, sticky="w", pady=4
        )
        ttk.Label(engine_form, text="备选路数").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(engine_form, textvariable=multipv_var, width=10).grid(
            row=2, column=1, sticky="w", pady=4
        )
        engine_form.columnconfigure(1, weight=1)
        ttk.Label(
            frame,
            text="思考时间越大棋力越强，1500ms 通常已足够；备选路数取值 1～5。",
            style="Muted.TLabel",
            wraplength=560,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))

        ttk.Separator(frame).pack(fill="x", pady=14)
        ttk.Label(frame, text="探针", font=ui_font(13, True)).pack(anchor="w")
        probe_form = ttk.Frame(frame)
        probe_form.pack(fill="x", pady=(8, 0))
        mode_var = tk.StringVar(
            value=MODE_LABELS.get(
                str(self.settings.get("probe_mode", "local")), MODE_LABELS["local"]
            )
        )
        process_var = tk.StringVar(value=str(self.settings.get("probe_process", "WeChatAppEx")))
        port_var = tk.StringVar(value=str(self.settings.get("probe_port", 8080)))
        ttk.Label(probe_form, text="模式").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Combobox(
            probe_form,
            textvariable=mode_var,
            values=list(MODE_LABELS.values()),
            state="readonly",
            width=26,
        ).grid(row=0, column=1, sticky="w", pady=4)
        ttk.Label(probe_form, text="进程名").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(probe_form, textvariable=process_var, width=28).grid(
            row=1, column=1, sticky="w", pady=4
        )
        ttk.Label(probe_form, text="端口").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(probe_form, textvariable=port_var, width=10).grid(
            row=2, column=1, sticky="w", pady=4
        )
        ttk.Label(
            frame,
            text="默认按进程捕获微信小程序流量（WeChatAppEx），不会修改系统代理。"
            "修改探针设置后需重启监听生效。",
            style="Muted.TLabel",
            wraplength=560,
            justify="left",
        ).pack(anchor="w", pady=(10, 0))

        def save() -> None:
            self.settings["engine_path"] = engine_var.get().strip()
            try:
                movetime = int(movetime_var.get().strip() or "1500")
            except ValueError:
                movetime = 1500
            self.settings["engine_movetime_ms"] = max(200, min(movetime, 10000))
            try:
                multipv = int(multipv_var.get().strip() or "3")
            except ValueError:
                multipv = 3
            self.settings["engine_multipv"] = max(1, min(multipv, 5))
            self.settings["probe_mode"] = MODE_CODES.get(mode_var.get(), "local")
            self.settings["probe_process"] = process_var.get().strip() or "WeChatAppEx"
            try:
                self.settings["probe_port"] = int(port_var.get().strip() or "8080")
            except ValueError:
                self.settings["probe_port"] = 8080
            self.engine_path = self._configured_engine_path()
            if self.engine is not None:
                self.engine.close()
                self.engine = None
            save_settings(self.settings)
            self._update_engine_label()
            self._update_bottom()
            self._append_log("设置已保存。")
            win.destroy()

        footer = ttk.Frame(frame)
        footer.pack(fill="x", pady=(18, 0))
        ttk.Button(footer, text="保存", style="Primary.TButton", command=save).pack(side="right")
        ttk.Button(footer, text="取消", style="Secondary.TButton", command=win.destroy).pack(
            side="right", padx=(0, 8)
        )

    # ------------------------------------------------------------------ misc

    def _set_labels(self, title: str, detail: str, raw: str, source: str) -> None:
        self.move_label.configure(text=title)
        self.reason_label.configure(text=detail)
        self.raw_label.configure(text=raw)
        self.source_label.configure(text=source)

    def _set_idle_labels(self) -> None:
        side = self._my_side()
        if side is None:
            self._set_labels("等待识别我方…", "从对局消息中读取阵营，或在顶部手动选择。", "", "")
        elif side == self._side_to_move():
            self._set_labels("轮到我方", "点击“分析当前局面”或开启自动分析。", "", "")
        else:
            self._set_labels("等待对方走子…", "", "", "")

    def _update_turn(self) -> None:
        side = self._side_to_move()
        self.turn_var.set(f"轮到：{'红方' if side == 'red' else '黑方'}")

    def _append_log(self, text: str) -> None:
        line = text.rstrip()
        if not line:
            return
        if not line.startswith("["):
            line = f"[{time.strftime('%H:%M:%S')}] {line}"
        self.log_text.configure(state="normal")
        self.log_text.insert(tk.END, line + "\n")
        self._log_lines += 1
        if self._log_lines > 600:
            self.log_text.delete("1.0", "100.0")
            self._log_lines -= 99
        self.log_text.configure(state="disabled")
        self.log_text.see(tk.END)

    def open_log(self) -> None:
        path = filedialog.askopenfilename(
            title="打开事件日志",
            initialdir=str(DEFAULT_EVENT_PATH.parent),
            filetypes=[("JSONL 日志", "*.jsonl"), ("所有文件", "*.*")],
        )
        if not path:
            return
        self._switch_event_path(Path(path))

    def _switch_event_path(self, path: Path) -> None:
        self.event_path = path
        self.offset = 0
        self._partial = b""
        self._reset_state()
        self._append_log(f"切换到日志：{path}")
        self._replay_recent()
        self._update_bottom()

    def _reset_state(self) -> None:
        self.board = XiangqiBoard.initial()
        self.board_known = False
        self.current_fen = None
        self.player_side = None
        self.last_move = None
        self.challenge_board = None
        self.history_ucis.clear()
        self.history_rows.clear()
        self.history_list.delete(0, tk.END)
        self._invalidate_analysis()
        self.suggestion = None
        self.suggestion_fen = None
        self._set_labels("等待棋局消息…", "", "", "")
        self._draw_board()
        self._update_turn()

    def open_log_folder(self) -> None:
        folder = DEFAULT_EVENT_PATH.parent
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(folder)], stdout=subprocess.DEVNULL)
        elif sys.platform == "win32":
            os.startfile(str(folder))  # type: ignore[attr-defined]

    def open_help(self) -> None:
        guide = Path(getattr(sys, "_MEIPASS", "")) / "docs" / "client-guide.md"
        candidates = [
            guide,
            Path(sys.executable).resolve().parent / "docs" / "client-guide.md",
            Path(__file__).resolve().parents[2] / "docs" / "client-guide.md",
        ]
        target = next((path for path in candidates if path.is_file()), None)
        if target is None:
            messagebox.showinfo("使用说明", "请查看 docs/client-guide.md。")
            return
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(target)], stdout=subprocess.DEVNULL)
        elif sys.platform == "win32":
            os.startfile(str(target))  # type: ignore[attr-defined]

    def show_about(self) -> None:
        messagebox.showinfo(
            "关于",
            "JJ 象棋助手\n\n"
            "本地微信小程序协议探针 + Pikafish 引擎分析。\n"
            "分析完全在本机完成，不连接云端服务。\n"
            "工具只显示建议，不会向游戏窗口发送输入。",
        )

    def close(self) -> None:
        try:
            self.settings["window_geometry"] = self.root.geometry()
            self.settings["event_path"] = (
                str(self.event_path) if self.event_path != DEFAULT_EVENT_PATH else ""
            )
            save_settings(self.settings)
        except Exception:  # noqa: BLE001 - 退出时忽略保存错误
            pass
        if self._external_running():
            stop_external_probe(self.external_pids)
            self.external_pids = []
        self.probe.stop()
        if self.engine is not None:
            self.engine.close()
            self.engine = None
        self.root.destroy()


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if "--mitmdump" in raw_args:
        index = raw_args.index("--mitmdump")
        from .mitm_runner import main as mitm_main

        return mitm_main(raw_args[index + 1 :])

    parser = argparse.ArgumentParser(description="JJ 象棋助手桌面客户端")
    parser.add_argument("--log-file", type=Path, help="要监听的事件日志")
    parser.add_argument(
        "--auto-start",
        action="store_true",
        help="窗口打开后自动开始监听",
    )
    parser.add_argument(
        "--my-side",
        choices=("auto", "red", "black"),
        help="覆盖我方阵营（自动/红方/黑方）",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="只检查引擎和探针依赖，不打开窗口",
    )
    args = parser.parse_args(raw_args)

    if args.check:
        from .probe import ADDON_PATH, mitmdump_command

        engine_state = "存在" if DEFAULT_ENGINE_PATH.is_file() else "缺失"
        print(f"引擎：{DEFAULT_ENGINE_PATH} ({engine_state})")
        print(f"mitmproxy：{' '.join(mitmdump_command())}")
        print(f"插件：{ADDON_PATH} ({'存在' if ADDON_PATH.is_file() else '缺失'})")
        print(f"数据目录：{DEFAULT_EVENT_PATH.parent}")
        return 0

    root = tk.Tk()
    app = JJClient(root, event_path=args.log_file)
    if args.my_side:
        app.my_side_var.set(MY_SIDE_LABELS[args.my_side])
        app._draw_board()
    if args.auto_start:
        root.after(800, app.start_probe)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
