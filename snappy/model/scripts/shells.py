"""Manage Snappy’s shell preferences and add newly discovered interpreters."""

from dataclasses import asdict
from pathlib import Path

from loguru import logger
from pylizlib.core.os.shells import Shell, ShellProfile
from pylizlib.core.os.shells import discover_shells as discover_installed_shells
from pylizlib.core.os.shells import shell_path_key as shell_path_key

from snappy.application.app import AppSettings, app_settings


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


def discover_shells():
    profiles = shell_profiles()
    initial_count = len(profiles)
    known = {shell_path_key(profile.executable) for profile in profiles}
    ignored = set(app_settings.get(AppSettings.ignored_script_shells))
    for shell in discover_installed_shells():
        key = shell_path_key(shell.executable)
        if key in known or key in ignored:
            continue
        profiles.append(ShellProfile(shell.name, str(shell.executable), Shell(shell.family)))
        known.add(key)
    if len(profiles) != initial_count:
        try:
            save_shells(profiles)
        except OSError:
            logger.exception("Could not save discovered shells. Startup will continue.")
