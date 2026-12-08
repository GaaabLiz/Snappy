"""Manage Snappy's per-user launch-at-login entry."""

import os
import plistlib
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

_APP_NAME = "Snappy"
_MACOS_LAUNCH_AGENT_LABEL = "com.snappy.app"


def _launch_command() -> list[str]:
    """Return a command that starts this installed or packaged application."""
    if getattr(sys, "frozen", False):
        return [sys.executable]

    executable = sys.executable
    if sys.platform == "win32":
        # Avoid opening a console window when Snappy is run from a Python install.
        pythonw = Path(executable).with_name("pythonw.exe")
        if pythonw.is_file():
            executable = str(pythonw)
    return [executable, "-m", "snappy.main"]


def _configure_windows(enabled: bool) -> None:
    import winreg

    winreg_api = cast(Any, winreg)
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    if enabled:
        command = subprocess.list2cmdline(_launch_command())
        with winreg_api.CreateKeyEx(
            winreg_api.HKEY_CURRENT_USER, key_path, 0, winreg_api.KEY_SET_VALUE
        ) as key:
            winreg_api.SetValueEx(key, _APP_NAME, 0, winreg_api.REG_SZ, command)
        return

    try:
        with winreg_api.OpenKey(
            winreg_api.HKEY_CURRENT_USER, key_path, 0, winreg_api.KEY_SET_VALUE
        ) as key:
            winreg_api.DeleteValue(key, _APP_NAME)
    except FileNotFoundError:
        pass


def _configure_macos(enabled: bool) -> None:
    launch_agent = Path.home() / "Library" / "LaunchAgents" / f"{_MACOS_LAUNCH_AGENT_LABEL}.plist"
    if not enabled:
        launch_agent.unlink(missing_ok=True)
        return

    launch_agent.parent.mkdir(parents=True, exist_ok=True)
    contents = {
        "Label": _MACOS_LAUNCH_AGENT_LABEL,
        "ProgramArguments": _launch_command(),
        "RunAtLoad": True,
    }
    temporary_file = launch_agent.with_suffix(".plist.tmp")
    try:
        with temporary_file.open("wb") as stream:
            plistlib.dump(contents, stream)
        temporary_file.replace(launch_agent)
    finally:
        temporary_file.unlink(missing_ok=True)


def _desktop_exec_argument(argument: str) -> str:
    """Quote one argument according to the freedesktop Desktop Entry Exec format."""
    escaped = (
        argument.replace("%", "%%")
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("`", "\\`")
        .replace("$", "\\$")
    )
    return f'"{escaped}"'


def _linux_autostart_path() -> Path:
    config_home = os.environ.get("XDG_CONFIG_HOME")
    if config_home:
        path = Path(config_home).expanduser()
        if path.is_absolute():
            return path / "autostart" / "snappy.desktop"
    return Path.home() / ".config" / "autostart" / "snappy.desktop"


def _configure_linux(enabled: bool) -> None:
    desktop_file = _linux_autostart_path()
    if not enabled:
        desktop_file.unlink(missing_ok=True)
        return

    desktop_file.parent.mkdir(parents=True, exist_ok=True)
    command = " ".join(_desktop_exec_argument(arg) for arg in _launch_command())
    contents = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={_APP_NAME}\n"
        f"Exec={command}\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )
    temporary_file = desktop_file.with_suffix(".desktop.tmp")
    try:
        temporary_file.write_text(contents, encoding="utf-8")
        temporary_file.replace(desktop_file)
    finally:
        temporary_file.unlink(missing_ok=True)


def configure_startup(enabled: bool) -> None:
    """Enable or remove Snappy's launch-at-login entry for the current user."""
    if sys.platform == "win32":
        _configure_windows(enabled)
    elif sys.platform == "darwin":
        _configure_macos(enabled)
    elif sys.platform.startswith("linux"):
        _configure_linux(enabled)
    else:
        raise RuntimeError(f"Automatic startup is not supported on {sys.platform}.")
