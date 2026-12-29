"""Load and validate Snappy's local or shared snapshot catalogue settings."""

from __future__ import annotations

import copy
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from loguru import logger
from pylizlib.core.os.filesystem.mounts import MountIdentity, get_mount_identity
from PySide6.QtCore import QIODevice, QSaveFile

from snappy.application.app import (
    DEFAULT_SETTING_CATALOGUE_PATH,
    PATH_CATALOGUE_CLIENT_STATE,
    AppSettings,
    app_settings,
    snap_settings,
)
from snappy.application.i18n import tr
from snappy.core.snap import (
    RemoteCatalogueIdentity,
    RemoteCatalogueMismatch,
    RemoteCatalogueUnavailable,
    RemoteIdentityUnavailable,
    RemoteShareMismatch,
    SnapshotBusyError,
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


def _client_state_directory() -> Path:
    """Create the per-profile journal directory with owner-only POSIX access."""
    directory = Path(PATH_CATALOGUE_CLIENT_STATE).expanduser().absolute()
    if directory.is_symlink():
        raise ValueError(tr("The private catalogue state folder cannot be a symbolic link."))
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    if not directory.is_dir():
        raise NotADirectoryError(directory)
    if os.name != "nt":
        directory.chmod(0o700)
        if stat.S_IMODE(directory.stat().st_mode) != 0o700:
            raise PermissionError(tr("The private catalogue state folder is not private."))
    return directory


def _settings_for(
    configuration: CatalogueConfiguration, base: SnapshotSettings
) -> SnapshotSettings:
    settings = copy.copy(base)
    settings.client_state_directory = _client_state_directory() if configuration.is_remote else None
    return settings


def _validated_path(path: str | Path) -> Path:
    selected = Path(path).expanduser()
    if not selected.is_absolute():
        raise ValueError(tr("Choose an absolute catalogue path."))
    return selected


def _share_source(mount: MountIdentity) -> str:
    """Remove an optional SMB username while keeping the server and share."""
    source = mount.source.replace("\\", "/")
    if mount.filesystem.casefold() in {"cifs", "smb", "smbfs"}:
        source = re.sub(r"^(//)[^/]*@", r"\1", source)
    return source.rstrip("/")


def _require_network_mount(mount: MountIdentity) -> None:
    filesystem = mount.filesystem.casefold()
    if filesystem in _LOCAL_FILESYSTEMS:
        raise ValueError(
            tr(
                "The selected folder is on a local filesystem ({filesystem}), not a mounted "
                "network share.",
                filesystem=mount.filesystem,
            )
        )


def _check_share_file_operations(path: Path) -> None:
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
            raise OSError(tr("The share changed the contents of the permission-check file."))
        renamed.unlink()
    finally:
        original.unlink(missing_ok=True)
        renamed.unlink(missing_ok=True)


def _configuration_from_settings() -> CatalogueConfiguration:
    path = _validated_path(app_settings.get(AppSettings.catalogue_path))
    if not app_settings.get(AppSettings.catalogue_remote_enabled):
        return CatalogueConfiguration(path)

    filesystem = str(app_settings.get(AppSettings.catalogue_remote_filesystem) or "").strip()
    source = str(app_settings.get(AppSettings.catalogue_remote_source) or "").strip()
    identity = str(app_settings.get(AppSettings.catalogue_remote_id) or "").strip()
    if not filesystem or not source or not identity:
        raise ValueError(
            tr("The remote catalogue identity is incomplete. Configure the share again.")
        )
    try:
        catalogue_id = UUID(identity)
    except ValueError as error:
        raise ValueError(
            tr("The remote catalogue identity is invalid. Configure the share again.")
        ) from error
    return CatalogueConfiguration(path, RemoteCatalogueIdentity(filesystem, source, catalogue_id))


def configured_catalogue_configuration() -> CatalogueConfiguration:
    """Return the saved selection without attempting to reach its storage."""
    return _configuration_from_settings()


def catalogue_configuration_label(configuration: CatalogueConfiguration) -> str:
    """Format the current choice for the settings card and connection dialogs."""
    if configuration.remote_identity is None:
        return tr("Local folder · {path}", path=configuration.path)
    identity = configuration.remote_identity
    return tr(
        "Remote share · {filesystem} · {source}\n{path}\nUUID {catalogue_id}",
        filesystem=identity.filesystem,
        source=identity.source,
        path=configuration.path,
        catalogue_id=identity.catalogue_id.hex,
    )


def _open_catalogue(
    configuration: CatalogueConfiguration,
    *,
    base_settings: SnapshotSettings,
    create_default_local: bool = False,
) -> PreparedCatalogueConfiguration:
    settings = _settings_for(configuration, base_settings)
    if configuration.is_remote:
        catalogue = SnapshotCatalogue(
            configuration.path,
            settings,
            remote_identity=configuration.remote_identity,
        )
    else:
        if create_default_local and configuration.path == Path(DEFAULT_SETTING_CATALOGUE_PATH):
            configuration.path.mkdir(parents=True, exist_ok=True)
        elif not configuration.path.is_dir():
            raise FileNotFoundError(configuration.path)
        catalogue = SnapshotCatalogue(configuration.path, settings)
    catalogue.get_overview()
    return PreparedCatalogueConfiguration(configuration, catalogue, settings)


def open_configured_catalogue() -> PreparedCatalogueConfiguration:
    """Open the saved selection without provisioning or changing its identity."""
    configuration = _configuration_from_settings()
    prepared = _open_catalogue(
        configuration, base_settings=snap_settings, create_default_local=True
    )
    snap_settings.client_state_directory = prepared.settings.client_state_directory
    prepared.catalogue.settings = snap_settings
    prepared.settings = snap_settings
    return prepared


def catalogue_from_saved_configuration() -> SnapshotCatalogue:
    """Construct the saved catalogue for non-startup callers and test fixtures."""
    configuration = _configuration_from_settings()
    settings = _settings_for(configuration, snap_settings)
    snap_settings.client_state_directory = settings.client_state_directory
    return SnapshotCatalogue(
        configuration.path,
        snap_settings,
        remote_identity=configuration.remote_identity,
    )


def prepare_catalogue_configuration(
    path: str | Path,
    *,
    remote: bool,
    base_settings: SnapshotSettings | None = None,
) -> PreparedCatalogueConfiguration:
    """Validate a user-selected catalogue, provisioning remote identity only here."""
    selected = _validated_path(path)
    settings = base_settings or snap_settings

    if remote:
        mount = get_mount_identity(selected)
        _require_network_mount(mount)
        try:
            previous = _configuration_from_settings()
        except (TypeError, ValueError):
            previous = None
        if previous is not None and previous.is_remote and previous.path == selected:
            identity = previous.remote_identity
            # Verify the mounted volume before writing even a temporary permission probe.
            if identity is None:
                raise ValueError("Remote catalogue identity is unavailable")
            identity.verify(selected)
            _check_share_file_operations(selected)
        else:
            require_supported_root(selected)
            _check_share_file_operations(selected)
            identity = RemoteCatalogueIdentity.provision(
                selected,
                filesystem=mount.filesystem,
                source=_share_source(mount),
            )
        configuration = CatalogueConfiguration(selected, identity)
    else:
        configuration = CatalogueConfiguration(selected)

    prepared = _open_catalogue(configuration, base_settings=settings)
    logger.info(
        "Validated {} catalogue path={}",
        "remote" if remote else "local",
        selected,
    )
    return prepared


def save_catalogue_configuration(configuration: CatalogueConfiguration) -> None:
    """Atomically persist the path and complete remote identity in app settings."""
    values = {
        AppSettings.catalogue_path: str(configuration.path),
        AppSettings.catalogue_remote_enabled: configuration.is_remote,
        AppSettings.catalogue_remote_filesystem: (
            configuration.remote_identity.filesystem if configuration.remote_identity else ""
        ),
        AppSettings.catalogue_remote_source: (
            configuration.remote_identity.source if configuration.remote_identity else ""
        ),
        AppSettings.catalogue_remote_id: (
            configuration.remote_identity.catalogue_id.hex if configuration.remote_identity else ""
        ),
    }
    document = app_settings.toDict()
    for item, value in values.items():
        document[item.group][item.name] = value

    app_settings.file.parent.mkdir(parents=True, exist_ok=True)
    target = QSaveFile(str(app_settings.file))
    if not target.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(target.errorString())
    contents = json.dumps(document, ensure_ascii=False, indent=4).encode("utf-8")
    if target.write(contents) != len(contents):
        error = target.errorString()
        target.cancelWriting()
        raise OSError(error)
    if not target.commit():
        raise OSError(target.errorString())

    for item, value in values.items():
        app_settings.set(item, value, save=False)


def catalogue_error_message(
    error: BaseException, configuration: CatalogueConfiguration | None = None
) -> str:
    """Translate common connection failures into actionable remote-catalogue guidance."""
    cause = error.__cause__
    expected = configuration.remote_identity if configuration else None

    if isinstance(error, SnapshotBusyError):
        return tr(
            "The catalogue is locked by another Snappy instance. Wait for its operation to finish, "
            "then retry."
        )
    if isinstance(error, RemoteShareMismatch):
        return tr(
            "A different share is mounted at the selected path. Expected {filesystem} share "
            "{source}.",
            filesystem=expected.filesystem if expected else "",
            source=expected.source if expected else str(error),
        )
    if isinstance(error, RemoteCatalogueMismatch):
        return tr(
            "The share is mounted, but its catalogue identity does not match the saved UUID "
            "{catalogue_id}. Check that this is the intended catalogue.",
            catalogue_id=expected.catalogue_id.hex if expected else "",
        )
    if isinstance(error, RemoteCatalogueUnavailable):
        if isinstance(cause, PermissionError):
            return tr(
                "Access to the catalogue share was denied. Check this account's share permissions."
            )
        return tr(
            "The expected share is absent or unavailable at {path}. Mount it and retry.",
            path=configuration.path if configuration else "",
        )
    if isinstance(error, RemoteIdentityUnavailable):
        if isinstance(cause, PermissionError):
            return tr(
                "This account cannot read the catalogue identity. Check the share permissions."
            )
        return tr("The share or its catalogue identity could not be verified: {error}", error=error)
    if isinstance(error, PermissionError):
        return tr(
            "This account does not have the required access to the catalogue: {error}", error=error
        )
    if isinstance(error, FileNotFoundError):
        return tr("The selected catalogue folder is unavailable: {error}", error=error)
    return tr("The catalogue could not be opened: {error}", error=error)
