"""Check GitHub releases, download verified assets, and install updates."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from snappy.core.updates.domain import ReleaseUpdate, UpdateError

_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?$", re.IGNORECASE)
_SHA256_RE = re.compile(r"^sha256:([a-f0-9]{64})$", re.IGNORECASE)
_ASSET_HOSTS = {
    "github.com",
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
}
_CHUNK_SIZE = 1024 * 1024
_MAX_ASSET_SIZE = 2 * 1024 * 1024 * 1024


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
        endpoint = f"https://api.github.com/repos/{self.owner}/{self.repository}/releases/latest"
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


def platform_asset_name(system: str, machine: str) -> str | None:
    machine = machine.lower()
    if system == "win32":
        return "snappy-setup.exe" if machine in {"amd64", "x86_64", "x64"} else None
    if system == "darwin":
        architecture = {"aarch64": "arm64", "arm64": "arm64", "x86_64": "x86_64"}.get(machine)
        return f"snappy-macos-{architecture}.app.zip" if architecture else None
    if system.startswith("linux"):
        return "snappy-linux-x86_64.AppImage" if machine in {"x86_64", "amd64"} else None
    return None


@dataclass(frozen=True)
class CheckSchedule:
    """Persist the last check in the existing profile timestamp format."""

    path: Path
    interval_seconds: int

    def due(self, now: float) -> bool:
        try:
            last_check = float(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            last_check = 0
        return now - last_check >= self.interval_seconds

    def record_check(self, now: float) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(str(now), encoding="utf-8")

    def record_failure(self, now: float) -> None:
        retry_after = 6 * 60 * 60
        self.path.write_text(str(now - self.interval_seconds + retry_after), encoding="utf-8")
