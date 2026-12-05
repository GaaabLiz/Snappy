"""Discover shells in known OS-specific installation locations."""

import os
import platform
from dataclasses import asdict, dataclass
from pathlib import Path

from loguru import logger

from snappy.application.app import AppSettings, app_settings
from snappy.model.script_management.domain import Shell


@dataclass(frozen=True)
class ShellProfile:
    name: str
    executable: str
    family: Shell


def shell_profiles() -> list[ShellProfile]:
    profiles = []
    items = app_settings.get(AppSettings.script_shells)
    if not isinstance(items, list):
        logger.warning("Ignoring invalid shell preferences")
        return profiles
    for item in items:
        try:
            name, executable = item["name"], item["executable"]
            if not isinstance(name, str) or not name.strip() or not isinstance(executable, str):
                raise ValueError("Invalid shell name or path")
            if not Path(executable).is_absolute():
                raise ValueError("Shell path is not absolute")
            profiles.append(ShellProfile(name, executable, Shell(item["family"])))
        except (KeyError, TypeError, ValueError):
            logger.warning("Ignoring an invalid shell profile")
    return profiles


def save_shells(profiles: list[ShellProfile]):
    logger.debug("Saving script shell profiles count={}", len(profiles))
    app_settings.set(AppSettings.script_shells, [asdict(profile) for profile in profiles])


def shell_path_key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _known_shells() -> list[ShellProfile]:
    system = platform.system()
    if system == "Windows":
        windows = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        programs = {
            Path(os.environ.get(key, default))
            for key, default in (
                ("ProgramFiles", r"C:\Program Files"),
                ("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            )
        }
        paths = [
            ShellProfile("Command Prompt", str(windows / "System32/cmd.exe"), Shell.CMD),
            ShellProfile(
                "Windows PowerShell",
                str(windows / "System32/WindowsPowerShell/v1.0/powershell.exe"),
                Shell.POWERSHELL,
            ),
        ]
        for directory in sorted(programs):
            paths.extend(
                (
                    ShellProfile(
                        "PowerShell", str(directory / "PowerShell/7/pwsh.exe"), Shell.POWERSHELL
                    ),
                    ShellProfile("Git Bash", str(directory / "Git/bin/bash.exe"), Shell.POSIX),
                )
            )
        return paths
    if system not in {"Darwin", "Linux"}:
        return []
    directories = [Path("/bin"), Path("/usr/bin"), Path("/usr/local/bin")]
    if system == "Darwin":
        directories.append(Path("/opt/homebrew/bin"))
    entries = [
        ("sh", "sh", Shell.POSIX),
        ("Bash", "bash", Shell.POSIX),
        ("Zsh", "zsh", Shell.POSIX),
        ("Fish", "fish", Shell.POSIX),
        ("Dash", "dash", Shell.POSIX),
        ("KornShell", "ksh", Shell.POSIX),
        ("PowerShell", "pwsh", Shell.POWERSHELL),
    ]
    return [
        ShellProfile(name, str(directory / executable), family)
        for directory in directories
        for name, executable, family in entries
    ]


def discover_shells():
    profiles = shell_profiles()
    initial_count = len(profiles)
    known = {shell_path_key(profile.executable) for profile in profiles}
    ignored = set(app_settings.get(AppSettings.ignored_script_shells))
    for profile in _known_shells():
        key = shell_path_key(profile.executable)
        if key in known or key in ignored:
            continue
        try:
            available = Path(profile.executable).is_file() and os.access(
                profile.executable, os.X_OK
            )
        except OSError:
            continue
        if available:
            profiles.append(profile)
            known.add(key)
    if len(profiles) != initial_count:
        try:
            save_shells(profiles)
        except OSError:
            logger.exception("Could not save discovered shells. Startup will continue.")
