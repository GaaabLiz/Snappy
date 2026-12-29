"""Prepare native installers for application shutdown."""

from __future__ import annotations

import base64
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path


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

    helper = cache_directory / "install-update.sh"
    if platform_name == "darwin":
        if sha256 is None or re.fullmatch(r"[a-fA-F0-9]{64}", sha256) is None:
            raise ValueError("A valid SHA-256 digest is required for macOS updates.")
        protected_target = not os.access(target.parent, os.W_OK)
        script = _macos_install_script(
            target,
            installer,
            wait_for_pid,
            sha256=sha256,
            launch_app=not protected_target,
            remove_helper=not protected_target,
        )
        if protected_target:
            encoded_script = base64.b64encode(script.encode("utf-8")).decode("ascii")
            shell_command = f"/bin/echo {encoded_script} | /usr/bin/base64 -D | /bin/sh"
            apple_command = (
                f"do shell script {_applescript_literal(shell_command)} "
                "with administrator privileges\n"
                'tell application "Finder" to open POSIX file '
                f"{_applescript_literal(str(target))}"
            )
            return subprocess.Popen(
                ["/usr/bin/osascript", "-e", apple_command],
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        helper.write_text(script, encoding="utf-8")
        helper.chmod(0o700)
    elif platform_name.startswith("linux"):
        helper.write_text(_linux_install_script(target, installer, wait_for_pid), encoding="utf-8")
        helper.chmod(0o700)
    else:
        raise ValueError(f"Automatic installation is not supported on {platform_name}.")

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
) -> str:
    if re.fullmatch(r"[a-fA-F0-9]{64}", sha256) is None:
        raise ValueError("A valid SHA-256 digest is required for macOS updates.")
    target_arg = shlex.quote(str(target))
    archive_arg = shlex.quote(str(archive))
    return (
        "#!/bin/sh\n"
        "set -eu\n"
        "TMPDIR=/private/tmp\n"
        "export TMPDIR\n"
        f"pid={wait_for_pid}\n"
        'while kill -0 "$pid" 2>/dev/null; do sleep 0.5; done\n'
        'work="$(mktemp -d)"\n'
        "trap 'rm -rf \"$work\"' EXIT\n"
        'archive_copy="$work/update.zip"\n'
        f'cp {archive_arg} "$archive_copy"\n'
        'actual_sha256="$(/usr/bin/shasum -a 256 "$archive_copy" | /usr/bin/awk \'{print $1}\')"\n'
        f"expected_sha256={shlex.quote(sha256.lower())}\n"
        '[ "$actual_sha256" = "$expected_sha256" ]\n'
        f'/usr/bin/ditto -x -k --sequesterRsrc --keepParent "$archive_copy" "$work"\n'
        'replacement="$(find "$work" -type d -name "*.app" -print -quit)"\n'
        '[ -n "$replacement" ]\n'
        f"target={target_arg}\n"
        'backup="$' + '{target}.old"\n'
        'rm -rf "$backup"\n'
        'mv "$target" "$backup"\n'
        'if mv "$replacement" "$target"; then\n'
        '  rm -rf "$backup"\n'
        f"  rm -f {archive_arg}\n"
        + (f"  /usr/bin/open {target_arg}\n" if launch_app else "")
        + "else\n"
        '  mv "$backup" "$target"\n'
        "  exit 1\n"
        "fi\n" + ('rm -f "$0"\n' if remove_helper else "")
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
        'replacement="$' + '{target}.new"\n'
        'backup="$' + '{target}.old"\n'
        'cp "$download" "$replacement"\n'
        'chmod 755 "$replacement"\n'
        'rm -f "$backup"\n'
        'mv "$target" "$backup"\n'
        'if mv "$replacement" "$target"; then\n'
        '  rm -f "$backup" "$download"\n'
        '  nohup "$target" >/dev/null 2>&1 &\n'
        "else\n"
        '  mv "$backup" "$target"\n'
        "  exit 1\n"
        "fi\n"
        'rm -f "$0"\n'
    )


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
