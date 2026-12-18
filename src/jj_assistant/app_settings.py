from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

APP_NAME = "JJ象棋助手"

DEFAULT_SETTINGS: dict[str, Any] = {
    "my_side": "auto",
    "opening": "auto",
    "auto_analyze": True,
    "probe_mode": "local",
    "probe_process": "WeChatAppEx",
    "probe_port": 8080,
    "engine_path": "",
    "engine_movetime_ms": 1500,
    "engine_multipv": 3,
    "window_geometry": "1180x830",
    "event_path": "",
}


def app_data_dir() -> Path:
    override = os.environ.get("JJ_APP_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "JJ-Xiangqi-Assistant"
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        return (
            Path(base) / "JJ-Xiangqi-Assistant"
            if base
            else Path.home() / "JJ-Xiangqi-Assistant"
        )
    base = os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home() / ".config") / "jj-xiangqi-assistant"


def settings_path() -> Path:
    return app_data_dir() / "settings.json"


def load_settings() -> dict[str, Any]:
    data = dict(DEFAULT_SETTINGS)
    try:
        stored = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return data
    if isinstance(stored, dict):
        data.update({key: value for key, value in stored.items() if key in DEFAULT_SETTINGS})
    return data


def save_settings(settings: dict[str, Any]) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {key: settings.get(key, value) for key, value in DEFAULT_SETTINGS.items()}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
