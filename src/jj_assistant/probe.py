from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .app_settings import app_data_dir

DOWNLOAD_TIMEOUT = 20.0


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def project_root() -> Path:
    override = os.environ.get("JJ_PROJECT_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "src" / "jj_assistant").is_dir():
            return parent
    return Path.cwd().resolve()


def installed_root() -> Path | None:
    """便携安装目录（Windows zip/安装包：python.exe 与 assets/engine 同目录）。"""

    override = os.environ.get("JJ_RESOURCE_ROOT")
    if override:
        candidate = Path(override).expanduser().resolve()
        if candidate.is_dir():
            return candidate
    exe_dir = Path(sys.executable).resolve().parent
    if (exe_dir / "assets").is_dir() or (exe_dir / "engine").is_dir():
        return exe_dir
    return None


def resource_root() -> Path:
    """资源目录：PyInstaller 解包目录、便携安装目录或开发仓库根目录。"""

    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    installed = installed_root()
    if installed is not None:
        return installed
    return project_root()


ROOT = project_root()
RESOURCE = resource_root()
IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

DATA_DIR = app_data_dir()
DEFAULT_EVENT_PATH = DATA_DIR / "events.jsonl"
CONF_DIR = DATA_DIR / "mitmproxy"
CERT_PEM = CONF_DIR / "mitmproxy-ca-cert.pem"
CERT_CER = CONF_DIR / "mitmproxy-ca-cert.cer"
FINGERPRINT_PATH = DATA_DIR / ".probe-ca-sha1"
LOGIN_KEYCHAIN = Path.home() / "Library" / "Keychains" / "login.keychain-db"
SYSTEM_KEYCHAIN = Path("/Library/Keychains/System.keychain")
REDIRECTOR = Path("/Applications/Mitmproxy Redirector.app")

if is_frozen() or RESOURCE != ROOT:
    ASSETS_DIR = RESOURCE / "assets"
    DEFAULT_ENGINE_PATH = RESOURCE / "engine" / ("pikafish.exe" if IS_WINDOWS else "pikafish")
    ADDON_PATH = RESOURCE / "mitm_addon.py"
else:
    ASSETS_DIR = RESOURCE / "assets"
    DEFAULT_ENGINE_PATH = ROOT / "third_party" / "pikafish" / "src" / (
        "pikafish.exe" if IS_WINDOWS else "pikafish"
    )
    ADDON_PATH = ROOT / "src" / "jj_assistant" / "mitm_addon.py"

_SECURITY = "/usr/bin/security"


def mitmdump_command() -> list[str]:
    """返回启动 mitmproxy 的命令前缀（不含参数）。"""

    if is_frozen():
        return [sys.executable, "--mitmdump"]
    venv = Path(os.environ.get("PROBE_VENV", ROOT / ".venv")).expanduser()
    executable = venv / "bin" / ("mitmdump.exe" if IS_WINDOWS else "mitmdump")
    if executable.is_file():
        return [str(executable)]
    python_exe = Path(sys.executable).resolve()
    if IS_WINDOWS and python_exe.name.lower() == "pythonw.exe":
        console_exe = python_exe.with_name("python.exe")
        if console_exe.is_file():
            python_exe = console_exe
    return [str(python_exe), "-m", "jj_assistant.mitm_runner"]


# ---------------------------------------------------------------- CA status


def _cert_file() -> Path | None:
    for candidate in (CERT_PEM, CERT_CER):
        if candidate.is_file():
            return candidate
    return None


def cert_sha1() -> str:
    path = _cert_file()
    if path is None:
        return ""
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes

        data = path.read_bytes()
        try:
            certificate = x509.load_pem_x509_certificate(data)
        except ValueError:
            certificate = x509.load_der_x509_certificate(data)
        return certificate.fingerprint(hashes.SHA1()).hex().upper()
    except Exception:  # noqa: BLE001
        return ""


def saved_fingerprint() -> str:
    try:
        return FINGERPRINT_PATH.read_text(encoding="utf-8").strip().upper()
    except OSError:
        return ""


def _keychain_has(fingerprint: str, keychain: Path) -> bool:
    if not fingerprint or not keychain.is_file() or not IS_MAC:
        return False
    try:
        result = subprocess.run(
            [_SECURITY, "find-certificate", "-Z", "-a", "-c", "mitmproxy", str(keychain)],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if result.returncode != 0:
        return False
    return any(
        token.upper() == fingerprint
        for token in re.findall(r"\b[0-9A-Fa-f]{40}\b", result.stdout)
    )


def _windows_store_has(fingerprint: str) -> bool:
    if not fingerprint or not IS_WINDOWS:
        return False
    try:
        result = subprocess.run(
            ["certutil", "-user", "-store", "Root", fingerprint],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0 and fingerprint in (result.stdout or "").upper()


def ca_status() -> dict[str, Any]:
    fingerprint = saved_fingerprint() or cert_sha1()
    if IS_MAC:
        login = _keychain_has(fingerprint, LOGIN_KEYCHAIN)
        system = _keychain_has(fingerprint, SYSTEM_KEYCHAIN)
        installed = login or system
        where = "登录钥匙串" if login else ("系统钥匙串" if system else "")
        redirector = REDIRECTOR.is_dir()
    elif IS_WINDOWS:
        installed = _windows_store_has(fingerprint)
        where = "当前用户证书库" if installed else ""
        redirector = True
    else:
        installed = False
        where = ""
        redirector = True
    return {
        "generated": _cert_file() is not None,
        "fingerprint": fingerprint,
        "installed": installed,
        "keychain": where,
        "redirector": redirector,
    }


def ensure_certificate() -> tuple[bool, str]:
    """若无 CA 则启动一个临时 mitmdump 生成。"""

    if _cert_file() is not None:
        return True, ""
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    command = mitmdump_command() + [
        "--mode",
        "regular",
        "--listen-host",
        "127.0.0.1",
        "--listen-port",
        "0",
        "--set",
        f"confdir={CONF_DIR}",
    ]
    popen_kwargs: dict[str, Any] = {}
    if IS_WINDOWS:
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        process = subprocess.Popen(
            command,
            cwd=str(DATA_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **popen_kwargs,
        )
    except OSError as exc:
        return False, f"无法启动 mitmproxy 生成证书：{exc}"
    try:
        deadline = time.monotonic() + DOWNLOAD_TIMEOUT
        while time.monotonic() < deadline:
            if _cert_file() is not None:
                return True, ""
            if process.poll() is not None:
                break
            time.sleep(0.1)
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
    if _cert_file() is None:
        return False, "mitmproxy 未能生成本机 CA，请检查安装包是否完整。"
    return True, ""


def install_ca() -> tuple[bool, str]:
    ok, message = ensure_certificate()
    if not ok:
        return False, message
    fingerprint = cert_sha1()
    if not fingerprint:
        return False, "无法读取生成的 CA 指纹。"
    path = _cert_file()
    assert path is not None

    if IS_MAC:
        if _keychain_has(fingerprint, LOGIN_KEYCHAIN) or _keychain_has(
            fingerprint, SYSTEM_KEYCHAIN
        ):
            FINGERPRINT_PATH.parent.mkdir(parents=True, exist_ok=True)
            FINGERPRINT_PATH.write_text(fingerprint, encoding="utf-8")
            return True, f"探针 CA 已安装。\nSHA-1：{fingerprint}"
        result = subprocess.run(
            [
                _SECURITY,
                "add-trusted-cert",
                "-r",
                "trustRoot",
                "-k",
                str(LOGIN_KEYCHAIN),
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()[:300]
            return False, f"安装 CA 失败：{detail or '钥匙串授权被取消'}"
        if not _keychain_has(fingerprint, LOGIN_KEYCHAIN):
            return False, "证书导入后未在登录钥匙串中找到。"
        FINGERPRINT_PATH.parent.mkdir(parents=True, exist_ok=True)
        FINGERPRINT_PATH.write_text(fingerprint, encoding="utf-8")
        return True, f"已把探针 CA 加入登录钥匙串并设为受信任根证书。\nSHA-1：{fingerprint}"

    if IS_WINDOWS:
        if _windows_store_has(fingerprint):
            FINGERPRINT_PATH.parent.mkdir(parents=True, exist_ok=True)
            FINGERPRINT_PATH.write_text(fingerprint, encoding="utf-8")
            return True, f"探针 CA 已安装。\nSHA-1：{fingerprint}"
        result = subprocess.run(
            ["certutil", "-user", "-addstore", "Root", str(path)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()[:300]
            return False, f"导入证书失败：{detail}"
        FINGERPRINT_PATH.parent.mkdir(parents=True, exist_ok=True)
        FINGERPRINT_PATH.write_text(fingerprint, encoding="utf-8")
        return True, f"已把探针 CA 加入当前用户受信任根证书库。\nSHA-1：{fingerprint}"

    return False, "当前系统暂不支持自动安装证书，请参考 docs/probe-runbook.md。"


def remove_ca() -> tuple[bool, str]:
    fingerprint = saved_fingerprint() or cert_sha1()
    if not fingerprint:
        return False, "没有已保存的证书指纹，也没有找到 CA 文件。"

    if IS_MAC:
        removed = False
        for keychain, label in (
            (LOGIN_KEYCHAIN, "登录钥匙串"),
            (SYSTEM_KEYCHAIN, "系统钥匙串"),
        ):
            if not _keychain_has(fingerprint, keychain):
                continue
            if keychain == SYSTEM_KEYCHAIN and os.geteuid() != 0:
                return False, "系统钥匙串中仍有该证书，请以管理员权限运行移除。"
            result = subprocess.run(
                [_SECURITY, "delete-certificate", "-Z", fingerprint, str(keychain)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0 or _keychain_has(fingerprint, keychain):
                return False, "移除证书失败，请检查钥匙串权限。"
            FINGERPRINT_PATH.unlink(missing_ok=True)
            removed = True
            return True, f"已从{label}移除探针 CA。\nSHA-1：{fingerprint}"
        if not removed:
            FINGERPRINT_PATH.unlink(missing_ok=True)
            return True, "钥匙串中没有找到该探针 CA。"

    if IS_WINDOWS:
        if not _windows_store_has(fingerprint):
            FINGERPRINT_PATH.unlink(missing_ok=True)
            return True, "当前用户证书库中没有该探针 CA。"
        result = subprocess.run(
            ["certutil", "-user", "-delstore", "Root", fingerprint],
            capture_output=True,
            text=True,
            timeout=30,
        )
        FINGERPRINT_PATH.unlink(missing_ok=True)
        if result.returncode != 0:
            return False, "移除证书失败。"
        return True, f"已从当前用户证书库移除探针 CA。\nSHA-1：{fingerprint}"

    return False, "当前系统暂不支持自动移除证书。"


# --------------------------------------------------------------- processes


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


pid_running = _pid_alive


def external_probe_pids() -> list[int]:
    """返回由其他客户端/脚本启动的探针 PID。"""

    if IS_WINDOWS:
        command = [
            "powershell",
            "-NoProfile",
            "-Command",
            "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match '--mitmdump' } "
            "| Select-Object -ExpandProperty ProcessId",
        ]
    else:
        command = ["/usr/bin/pgrep", "-f", "jj_assistant/mitm_addon.py|--mitmdump"]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=6
        )
    except (OSError, subprocess.SubprocessError):
        return []
    pids: list[int] = []
    for line in result.stdout.splitlines():
        try:
            pid = int(line.strip())
        except ValueError:
            continue
        if pid != os.getpid():
            pids.append(pid)
    return pids


def stop_external_probe(pids: list[int]) -> None:
    for pid in pids:
        try:
            os.kill(pid, 15)
        except OSError:
            continue


class ProbeProcess:
    """在后台运行 mitmdump，并把输出转交给 UI。"""

    def __init__(
        self,
        on_line: Callable[[str], None],
        on_exit: Callable[[int | None], None] | None = None,
    ) -> None:
        self.on_line = on_line
        self.on_exit = on_exit
        self._process: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None

    @property
    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(
        self,
        *,
        mode: str = "local",
        process_name: str = "WeChatAppEx",
        port: int = 8080,
        output_path: Path | None = None,
        capture_unknown: bool = False,
    ) -> tuple[bool, str]:
        if self.is_running:
            return False, "探针已经在运行。"
        if not ADDON_PATH.is_file():
            return False, f"找不到插件文件：{ADDON_PATH}"

        output = output_path or DEFAULT_EVENT_PATH
        output.parent.mkdir(parents=True, exist_ok=True)
        CONF_DIR.mkdir(parents=True, exist_ok=True)

        args = mitmdump_command() + [
            "-s",
            str(ADDON_PATH),
            "--set",
            f"jj_output={output}",
            "--set",
            f"confdir={CONF_DIR}",
            "--set",
            "flow_detail=0",
        ]
        if mode == "local":
            target = process_name
            if IS_WINDOWS and not target.lower().endswith(".exe"):
                target += ".exe"
            args += ["--mode", f"local:{target}"]
        else:
            args += [
                "--mode",
                "regular",
                "--listen-host",
                "127.0.0.1",
                "--listen-port",
                str(port),
            ]
        if capture_unknown:
            args += ["--set", "jj_capture_unknown=true"]

        popen_kwargs: dict[str, Any] = {}
        if IS_WINDOWS:
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        try:
            self._process = subprocess.Popen(
                args,
                cwd=str(DATA_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **popen_kwargs,
            )
        except OSError as exc:
            self._process = None
            return False, f"无法启动 mitmproxy：{exc}"

        self._reader = threading.Thread(target=self._read_output, daemon=True)
        self._reader.start()
        return True, "已启动"

    def _read_output(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        for line in process.stdout:
            self.on_line(line.rstrip())
        code = process.wait()
        if self.on_exit is not None:
            self.on_exit(code)

    def stop(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)


def bundled_assets() -> Path:
    return ASSETS_DIR


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()
