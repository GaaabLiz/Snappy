"""Check GitHub releases, download verified assets, and install updates."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?$", re.IGNORECASE)
_SHA256_RE = re.compile(r"^sha256:([a-f0-9]{64})$", re.IGNORECASE)
_ASSET_HOSTS = {
    "github.com",
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
}
_CHUNK_SIZE = 1024 * 1024
_MAX_ASSET_SIZE = 2 * 1024 * 1024 * 1024


class UpdateError(RuntimeError):
    """An update could not be checked, downloaded, or verified."""


@dataclass(frozen=True)
class ReleaseUpdate:
    """One newer release and the exact native asset selected for this platform."""

    version: str
    tag: str
    title: str
    notes: str
    asset_name: str
    download_url: str
    size: int
    sha256: str


def _version_key(value: str) -> tuple[int, int, int, int, int]:
    """Parse the PEP 440 versions emitted by the template's release targets."""
    match = _VERSION_RE.fullmatch(value.strip())
    if match is None:
        raise UpdateError(f"Unsupported release version: {value!r}")
    major, minor, patch, stage, stage_number = match.groups()
    stage_order = {"a": 0, "b": 1, "rc": 2, None: 3}[stage.lower() if stage else None]
    return int(major), int(minor), int(patch), stage_order, int(stage_number or 0)


class GitHubReleaseUpdater:
    """Check GitHub's latest stable release and download one named platform asset.

    ``asset_name`` must be selected by the caller from a fixed platform/architecture
    map. The release API response is never allowed to choose an arbitrary filename.
    """

    def __init__(
        self,
        owner: str,
        repository: str,
        current_version: str,
        asset_name: str,
        cache_directory: Path,
        *,
        user_agent: str,
    ) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner):
            raise ValueError("Invalid GitHub owner.")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", repository):
            raise ValueError("Invalid GitHub repository.")
        if not asset_name or Path(asset_name).name != asset_name:
            raise ValueError("The update asset must be a plain filename.")
        _version_key(current_version)
        self.owner = owner
        self.repository = repository
        self.current_version = current_version
        self.asset_name = asset_name
        self.cache_directory = cache_directory
        self.user_agent = user_agent

    def check(self) -> ReleaseUpdate | None:
        """Return the newer stable release, or ``None`` when the app is current."""
        endpoint = (
            f"https://api.github.com/repos/{self.owner}/{self.repository}/releases/latest"
        )
        request = Request(
            endpoint,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": self.user_agent,
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            with urlopen(request, timeout=20) as response:
                if urlparse(response.geturl()).hostname != "api.github.com":
                    raise UpdateError("GitHub redirected the release query to an unexpected host.")
                data = json.loads(response.read())
        except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as error:
            raise UpdateError(f"Could not check GitHub Releases: {error}") from error

        if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
            raise UpdateError("GitHub did not return a published stable release.")
        tag = data.get("tag_name")
        if not isinstance(tag, str):
            raise UpdateError("The GitHub release has no valid tag.")
        version = tag.removeprefix("v")
        if _version_key(version) <= _version_key(self.current_version):
            return None

        assets = data.get("assets")
        if not isinstance(assets, list):
            raise UpdateError("The GitHub release has no asset list.")
        asset = next(
            (
                item
                for item in assets
                if isinstance(item, dict)
                and item.get("name") == self.asset_name
                and item.get("state") == "uploaded"
            ),
            None,
        )
        if asset is None:
            raise UpdateError(f"Release {tag} has no {self.asset_name} asset.")

        download_url = asset.get("browser_download_url")
        parsed_url = urlparse(download_url) if isinstance(download_url, str) else None
        expected_prefix = f"/{self.owner}/{self.repository}/releases/download/"
        if (
            parsed_url is None
            or parsed_url.scheme != "https"
            or parsed_url.hostname != "github.com"
            or not parsed_url.path.startswith(expected_prefix)
        ):
            raise UpdateError("GitHub returned an unexpected release asset URL.")

        digest_match = _SHA256_RE.fullmatch(str(asset.get("digest", "")))
        size = asset.get("size")
        if digest_match is None:
            raise UpdateError(f"Release asset {self.asset_name} has no SHA-256 digest.")
        if not isinstance(size, int) or size <= 0 or size > _MAX_ASSET_SIZE:
            raise UpdateError(f"Release asset {self.asset_name} has an invalid size.")

        title = data.get("name")
        notes = data.get("body")
        return ReleaseUpdate(
            version=version,
            tag=tag,
            title=title if isinstance(title, str) and title else tag,
            notes=notes if isinstance(notes, str) else "",
            asset_name=self.asset_name,
            download_url=download_url,
            size=size,
            sha256=digest_match.group(1).lower(),
        )

    def download(
        self,
        update: ReleaseUpdate,
        *,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> Path:
        """Stream the release asset to a cache file and verify its size and digest."""
        self.cache_directory.mkdir(parents=True, exist_ok=True)
        request = Request(
            update.download_url,
            headers={"Accept": "application/octet-stream", "User-Agent": self.user_agent},
        )
        temporary_path: Path | None = None
        try:
            with urlopen(request, timeout=60) as response:
                if (
                    response.geturl().startswith("https://") is False
                    or urlparse(response.geturl()).hostname not in _ASSET_HOSTS
                ):
                    raise UpdateError("GitHub redirected the update to an unexpected host.")
                descriptor, name = tempfile.mkstemp(
                    prefix="app-update-", suffix=".part", dir=self.cache_directory
                )
                temporary_path = Path(name)
                digest = hashlib.sha256()
                received = 0
                with os.fdopen(descriptor, "wb") as output:
                    while chunk := response.read(_CHUNK_SIZE):
                        received += len(chunk)
                        if received > update.size or received > _MAX_ASSET_SIZE:
                            raise UpdateError("The update download exceeded its declared size.")
                        output.write(chunk)
                        digest.update(chunk)
                        if on_progress is not None:
                            on_progress(received, update.size)
                    output.flush()
                    os.fsync(output.fileno())
            if received != update.size:
                raise UpdateError("The update download was incomplete.")
            if digest.hexdigest() != update.sha256:
                raise UpdateError("The downloaded update failed its SHA-256 check.")
            final_path = self.cache_directory / f"{update.version}-{update.asset_name}"
            temporary_path.replace(final_path)
            return final_path
        except (HTTPError, URLError, TimeoutError, OSError) as error:
            raise UpdateError(f"Could not download the update: {error}") from error
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)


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
            shell_command = (
                f"/bin/echo {encoded_script} | /usr/bin/base64 -D | /bin/sh"
            )
            apple_command = (
                f"do shell script {_applescript_literal(shell_command)} "
                "with administrator privileges\n"
                'tell application "Finder" to open POSIX file '
                f'{_applescript_literal(str(target))}'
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
        helper.write_text(
            _linux_install_script(target, installer, wait_for_pid), encoding="utf-8"
        )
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
        f"start /wait \"\" {installer_arg} /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-\r\n"
        "if errorlevel 1 goto failed\r\n"
        f"start \"\" {executable_arg}\r\n"
        f"del /q {installer_arg}\r\n"
        'del /q "%~f0"\r\n'
        "exit /b 0\r\n"
        ":failed\r\n"
        f"start \"\" {executable_arg}\r\n"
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
        f"cp {archive_arg} \"$archive_copy\"\n"
        'actual_sha256="$(/usr/bin/shasum -a 256 "$archive_copy" | /usr/bin/awk \'{print $1}\')"\n'
        f"expected_sha256={shlex.quote(sha256.lower())}\n"
        '[ "$actual_sha256" = "$expected_sha256" ]\n'
        f"/usr/bin/ditto -x -k --sequesterRsrc --keepParent \"$archive_copy\" \"$work\"\n"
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
        + 'else\n'
        '  mv "$backup" "$target"\n'
        "  exit 1\n"
        "fi\n"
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
