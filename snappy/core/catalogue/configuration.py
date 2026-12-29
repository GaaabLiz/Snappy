"""Load and validate Snappy's local or shared snapshot catalogue settings."""

from __future__ import annotations

import copy
import os
import re
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from loguru import logger
from pylizlib.core.os.filesystem.mounts import MountIdentity, get_mount_identity

from snappy.core.snap import (
    RemoteCatalogueIdentity,
    SnapshotCatalogue,
    SnapshotSettings,
)
from snappy.core.snap.storage.layout import require_supported_root

_LOCAL_FILESYSTEMS = {
    "apfs",
    "btrfs",
    "devtmpfs",
    "exfat",
    "ext2",
    "ext3",
    "ext4",
    "fuseblk",
    "hfs",
    "hfsplus",
    "local",
    "ntfs",
    "overlay",
    "proc",
    "refs",
    "sysfs",
    "tmpfs",
    "vfat",
    "xfs",
    "zfs",
}


@dataclass(frozen=True)
class CatalogueConfiguration:
    """The persisted identity needed to open one catalogue."""

    path: Path
    remote_identity: RemoteCatalogueIdentity | None = None

    @property
    def is_remote(self) -> bool:
        return self.remote_identity is not None


@dataclass
class PreparedCatalogueConfiguration:
    """A configuration whose catalogue has already been opened and checked."""

    configuration: CatalogueConfiguration
    catalogue: SnapshotCatalogue
    settings: SnapshotSettings


@dataclass(frozen=True)
class CatalogueLoader:
    client_state_directory: Path
    default_path: Path
    read_saved: Callable[[], CatalogueConfiguration]
    tr: Callable[..., str]

    def _client_state_directory(
        self,
    ) -> Path:
        """Create the per-profile journal directory with owner-only POSIX access."""
        directory = Path(self.client_state_directory).expanduser().absolute()
        if directory.is_symlink():
            raise ValueError(
                self.tr("The private catalogue state folder cannot be a symbolic link.")
            )
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        if not directory.is_dir():
            raise NotADirectoryError(directory)
        if os.name != "nt":
            directory.chmod(0o700)
            if stat.S_IMODE(directory.stat().st_mode) != 0o700:
                raise PermissionError(self.tr("The private catalogue state folder is not private."))
        return directory

    def _settings_for(
        self, configuration: CatalogueConfiguration, base: SnapshotSettings
    ) -> SnapshotSettings:
        settings = copy.copy(base)
        settings.client_state_directory = (
            self._client_state_directory() if configuration.is_remote else None
        )
        return settings

    def _validated_path(self, path: str | Path) -> Path:
        selected = Path(path).expanduser()
        if not selected.is_absolute():
            raise ValueError(self.tr("Choose an absolute catalogue path."))
        return selected

    def _share_source(self, mount: MountIdentity) -> str:
        """Remove an optional SMB username while keeping the server and share."""
        source = mount.source.replace("\\", "/")
        if mount.filesystem.casefold() in {"cifs", "smb", "smbfs"}:
            source = re.sub(r"^(//)[^/]*@", r"\1", source)
        return source.rstrip("/")

    def _require_network_mount(self, mount: MountIdentity) -> None:
        filesystem = mount.filesystem.casefold()
        if filesystem in _LOCAL_FILESYSTEMS:
            raise ValueError(
                self.tr(
                    "The selected folder is on a local filesystem ({filesystem}), not a mounted "
                    "network share.",
                    filesystem=mount.filesystem,
                )
            )

    def _check_share_file_operations(self, path: Path) -> None:
        """Check create, modify, rename, read-back and delete using the current account."""
        token = uuid4().hex
        original = path / f".snappy-share-check-{token}.tmp"
        renamed = path / f".snappy-share-check-{token}.renamed"
        try:
            with original.open("xb") as stream:
                stream.write(b"created")
                stream.flush()
                os.fsync(stream.fileno())
            with original.open("ab") as stream:
                stream.write(b"-modified")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(original, renamed)
            if renamed.read_bytes() != b"created-modified":
                raise OSError(
                    self.tr("The share changed the contents of the permission-check file.")
                )
            renamed.unlink()
        finally:
            original.unlink(missing_ok=True)
            renamed.unlink(missing_ok=True)

    def from_saved(
        self, path: str | Path, *, remote: bool, filesystem: str, source: str, identity: str
    ) -> CatalogueConfiguration:
        path = self._validated_path(path)
        if not remote:
            return CatalogueConfiguration(path)
        if not filesystem or not source or not identity:
            raise ValueError(
                self.tr("The remote catalogue identity is incomplete. Configure the share again.")
            )
        try:
            catalogue_id = UUID(identity)
        except ValueError as error:
            raise ValueError(
                self.tr("The remote catalogue identity is invalid. Configure the share again.")
            ) from error
        return CatalogueConfiguration(
            path, RemoteCatalogueIdentity(filesystem, source, catalogue_id)
        )

    def _open_catalogue(
        self,
        configuration: CatalogueConfiguration,
        *,
        base_settings: SnapshotSettings,
        create_default_local: bool = False,
    ) -> PreparedCatalogueConfiguration:
        settings = self._settings_for(configuration, base_settings)
        if configuration.is_remote:
            catalogue = SnapshotCatalogue(
                configuration.path,
                settings,
                remote_identity=configuration.remote_identity,
            )
        else:
            if create_default_local and configuration.path == Path(self.default_path):
                configuration.path.mkdir(parents=True, exist_ok=True)
            elif not configuration.path.is_dir():
                raise FileNotFoundError(configuration.path)
            catalogue = SnapshotCatalogue(configuration.path, settings)
        catalogue.get_overview()
        return PreparedCatalogueConfiguration(configuration, catalogue, settings)

    def prepare_catalogue_configuration(
        self,
        path: str | Path,
        *,
        remote: bool,
        base_settings: SnapshotSettings,
    ) -> PreparedCatalogueConfiguration:
        """Validate a user-selected catalogue, provisioning remote identity only here."""
        selected = self._validated_path(path)
        settings = base_settings

        if remote:
            mount = get_mount_identity(selected)
            self._require_network_mount(mount)
            try:
                previous = self.read_saved()
            except (TypeError, ValueError):
                previous = None
            if previous is not None and previous.is_remote and previous.path == selected:
                identity = previous.remote_identity
                # Verify the mounted volume before writing even a temporary permission probe.
                if identity is None:
                    raise ValueError("Remote catalogue identity is unavailable")
                identity.verify(selected)
                self._check_share_file_operations(selected)
            else:
                require_supported_root(selected)
                self._check_share_file_operations(selected)
                identity = RemoteCatalogueIdentity.provision(
                    selected,
                    filesystem=mount.filesystem,
                    source=self._share_source(mount),
                )
            configuration = CatalogueConfiguration(selected, identity)
        else:
            configuration = CatalogueConfiguration(selected)

        prepared = self._open_catalogue(configuration, base_settings=settings)
        logger.info(
            "Validated {} catalogue path={}",
            "remote" if remote else "local",
            selected,
        )
        return prepared
