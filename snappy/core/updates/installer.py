"""Prepare native installers for application shutdown."""

from __future__ import annotations

import base64
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp


def launch_update(
    installer: Path,
    target: Path,
    cache_directory: Path,
    *,
    wait_for_pid: int,
    platform_name: str = sys.platform,
    sha256: str | None = None,
) -> subprocess.Popen:
    """Install a downloaded Windows setup, macOS app archive, or Linux AppImage.

    The release-specific updater chooses the asset and target. This helper writes
    a small OS-native script that waits for the current process to exit before
    replacing the application.
    """
    if not installer.is_file():
        raise FileNotFoundError(f"Update installer not found: {installer}")
    if not target.exists():
        raise FileNotFoundError(f"Installed application not found: {target}")
    cache_directory.mkdir(parents=True, exist_ok=True)

    if platform_name == "win32":
        helper = cache_directory / "install-update.cmd"
        helper.write_text(
            _windows_install_script(installer, target, wait_for_pid), encoding="utf-8"
        )
        return subprocess.Popen(
            f'cmd.exe /d /s /c ""{helper}""',
            cwd=helper.parent,
            creationflags=0x00000008 | 0x00000200,  # DETACHED_PROCESS | NEW_PROCESS_GROUP
            close_fds=True,
        )

    if platform_name == "darwin":
        if sha256 is None or re.fullmatch(r"[a-fA-F0-9]{64}", sha256) is None:
            raise ValueError("A valid SHA-256 digest is required for macOS updates.")
        protected_target = not os.access(target.parent, os.W_OK)
        receipt = (
            Path(mkdtemp(prefix=".snappy-update.", dir=cache_directory)) / "started"
            if protected_target
            else None
        )
        script = _macos_install_script(
            target,
            installer,
            wait_for_pid,
            sha256=sha256,
            launch_app=not protected_target,
            remove_helper=not protected_target,
            receipt=receipt,
        )
        if protected_target:
            encoded_script = base64.b64encode(script.encode("utf-8")).decode("ascii")
            shell_command = f"/bin/echo {encoded_script} | /usr/bin/base64 -D | /bin/sh"
            assert receipt is not None
            launch_command = shlex.join(
                ["/usr/bin/open", str(target), "--args", "--snappy-update-ack", str(receipt)]
            )
            apple_command = (
                f"do shell script {_applescript_literal(shell_command)} "
                "with administrator privileges\n"
                f"do shell script {_applescript_literal(launch_command)}"
            )
            return subprocess.Popen(
                ["/usr/bin/osascript", "-e", apple_command],
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    elif platform_name.startswith("linux"):
        script = _linux_install_script(target, installer, wait_for_pid)
    else:
        raise ValueError(f"Automatic installation is not supported on {platform_name}.")

    with NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        prefix="install-update-",
        suffix=".sh",
        dir=cache_directory,
        delete=False,
    ) as stream:
        stream.write(script)
        helper = Path(stream.name)

    return subprocess.Popen(
        ["/bin/sh", str(helper)],
        cwd=helper.parent,
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _windows_install_script(installer: Path, executable: Path, wait_for_pid: int) -> str:
    installer_arg = subprocess.list2cmdline([str(installer)])
    executable_arg = subprocess.list2cmdline([str(executable)])
    return (
        "@echo off\r\n"
        ":wait_for_app\r\n"
        f'tasklist /FI "PID eq {wait_for_pid}" /NH | findstr /C:"{wait_for_pid}" >NUL\r\n'
        "if not errorlevel 1 (timeout /t 1 /nobreak >NUL & goto wait_for_app)\r\n"
        f'start /wait "" {installer_arg} /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-\r\n'
        "if errorlevel 1 goto failed\r\n"
        f'start "" {executable_arg}\r\n'
        f"del /q {installer_arg}\r\n"
        'del /q "%~f0"\r\n'
        "exit /b 0\r\n"
        ":failed\r\n"
        f'start "" {executable_arg}\r\n'
        'del /q "%~f0"\r\n'
        "exit /b 1\r\n"
    )


def _macos_install_script(
    target: Path,
    archive: Path,
    wait_for_pid: int,
    *,
    sha256: str,
    launch_app: bool,
    remove_helper: bool,
    receipt: Path | None = None,
) -> str:
    if re.fullmatch(r"[a-fA-F0-9]{64}", sha256) is None:
        raise ValueError("A valid SHA-256 digest is required for macOS updates.")
    target_arg = shlex.quote(str(target))
    archive_arg = shlex.quote(str(archive))
    after_swap = "  :\n"
    if launch_app:
        after_swap = (
            '  /usr/bin/open "$target" --args --snappy-update-ack "$work/started"\n'
            + _wait_for_start()
        )
    elif receipt is not None:
        after_swap = _wait_for_start(shlex.quote(str(receipt)), background=True)
    return (
        "#!/bin/sh\n"
        "set -eu\n"
        f"pid={wait_for_pid}\n"
        'while kill -0 "$pid" 2>/dev/null; do sleep 0.5; done\n'
        f"target={target_arg}\n" + _reserve_update_directory() + 'archive_copy="$work/update.zip"\n'
        f'cp {archive_arg} "$archive_copy"\n'
        'actual_sha256="$(/usr/bin/shasum -a 256 "$archive_copy" | /usr/bin/awk \'{print $1}\')"\n'
        f"expected_sha256={shlex.quote(sha256.lower())}\n"
        '[ "$actual_sha256" = "$expected_sha256" ]\n'
        'mkdir "$work/extracted"\n'
        '/usr/bin/ditto -x -k "$archive_copy" "$work/extracted"\n'
        'replacement="$(find "$work/extracted" -type d -name "*.app" -print -quit)"\n'
        '[ -n "$replacement" ]\n'
        + _swap_update()
        + after_swap
        + "else\n  exit 1\nfi\n"
        + ('rm -f "$0"\n' if remove_helper else "")
    )


def _linux_install_script(target: Path, appimage: Path, wait_for_pid: int) -> str:
    target_arg = shlex.quote(str(target))
    appimage_arg = shlex.quote(str(appimage))
    return (
        "#!/bin/sh\n"
        "set -eu\n"
        f"pid={wait_for_pid}\n"
        'while kill -0 "$pid" 2>/dev/null; do sleep 0.5; done\n'
        f"target={target_arg}\n"
        f"download={appimage_arg}\n"
        + _reserve_update_directory()
        + 'replacement="$work/replacement"\n'
        'cp "$download" "$replacement"\n'
        'chmod 755 "$replacement"\n'
        + _swap_update()
        + '  nohup "$target" --snappy-update-ack "$work/started" >/dev/null 2>&1 &\n'
        + _wait_for_start()
        + "else\n  exit 1\nfi\n"
        'rm -f "$0"\n'
    )


def _reserve_update_directory() -> str:
    return (
        'work="$(mktemp -d "$(dirname "$target")/.snappy-update.XXXXXXXX")"\n'
        'backup="$work/previous"\n'
        "restore() {\n"
        '  if [ -e "$backup" ]; then\n'
        '    if [ ! -e "$target" ] && [ ! -L "$target" ]; then\n'
        '      mv "$backup" "$target"\n'
        "    else\n"
        "      return 0\n"
        "    fi\n"
        "  fi\n"
        '  rm -rf "$work"\n'
        "}\n"
        "trap restore EXIT\n"
        "trap 'exit 1' HUP INT TERM\n"
    )


def _swap_update() -> str:
    return (
        'mv "$target" "$backup"\n'
        'if [ ! -e "$target" ] && [ ! -L "$target" ] && mv "$replacement" "$target"; then\n'
    )


def _wait_for_start(marker: str = '"$work/started"', *, background: bool = False) -> str:
    wait = (
        "  attempts=0\n"
        f'  while [ ! -f {marker} ] && [ "$attempts" -lt 60 ]; do\n'
        "    sleep 1\n"
        "    attempts=$((attempts + 1))\n"
        "  done\n"
        f'  if [ -f {marker} ]; then rm -rf "$work"; fi\n'
    )
    if background:
        # The privileged helper can return immediately so the app launches as the user.
        return "(\n" + wait + ") </dev/null >/dev/null 2>&1 &\n"
    return wait


def acknowledge_update_start(arguments: list[str]) -> None:
    """Acknowledge startup once the dashboard is ready."""
    if len(arguments) < 3 or arguments[-2] != "--snappy-update-ack":
        return
    marker = Path(arguments[-1])
    if marker.name != "started" or not marker.parent.name.startswith(".snappy-update."):
        return
    try:
        marker.touch(mode=0o600, exist_ok=False)
    except OSError:
        pass


def _applescript_literal(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def install_target() -> Path | None:
    if sys.platform == "darwin":
        executable = Path(sys.executable)
        return next((parent for parent in executable.parents if parent.suffix == ".app"), None)
    if sys.platform.startswith("linux"):
        appimage = os.environ.get("APPIMAGE")
        return Path(appimage) if appimage else Path(sys.executable)
    if sys.platform == "win32":
        return Path(sys.executable)
    return None


def install_location_is_writable() -> bool:
    target = install_target()
    if target is None:
        return False
    return os.access(target.parent, os.W_OK) or sys.platform == "darwin"
