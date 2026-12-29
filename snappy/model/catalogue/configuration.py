"""Load and validate Snappy's local or shared snapshot catalogue settings."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile

from snappy.application.app import (
    DEFAULT_SETTING_CATALOGUE_PATH,
    PATH_CATALOGUE_CLIENT_STATE,
    AppSettings,
    app_settings,
    snap_settings,
)
from snappy.application.i18n import tr
from snappy.core.catalogue.configuration import CatalogueConfiguration as CatalogueConfiguration
from snappy.core.catalogue.configuration import CatalogueLoader
from snappy.core.catalogue.configuration import (
    PreparedCatalogueConfiguration as PreparedCatalogueConfiguration,
)
from snappy.core.snap import (
    RemoteCatalogueMismatch,
    RemoteCatalogueUnavailable,
    RemoteIdentityUnavailable,
    RemoteShareMismatch,
    SnapshotBusyError,
    SnapshotCatalogue,
    SnapshotSettings,
)


def _loader() -> CatalogueLoader:
    return CatalogueLoader(
        PATH_CATALOGUE_CLIENT_STATE,
        Path(DEFAULT_SETTING_CATALOGUE_PATH),
        _configuration_from_settings,
        tr,
    )


def _configuration_from_settings() -> CatalogueConfiguration:
    return _loader().from_saved(
        app_settings.get(AppSettings.catalogue_path),
        remote=app_settings.get(AppSettings.catalogue_remote_enabled),
        filesystem=str(app_settings.get(AppSettings.catalogue_remote_filesystem) or "").strip(),
        source=str(app_settings.get(AppSettings.catalogue_remote_source) or "").strip(),
        identity=str(app_settings.get(AppSettings.catalogue_remote_id) or "").strip(),
    )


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


def open_configured_catalogue() -> PreparedCatalogueConfiguration:
    """Open the saved selection without provisioning or changing its identity."""
    configuration = _configuration_from_settings()
    prepared = _loader()._open_catalogue(
        configuration, base_settings=snap_settings, create_default_local=True
    )
    snap_settings.client_state_directory = prepared.settings.client_state_directory
    prepared.catalogue.settings = snap_settings
    prepared.settings = snap_settings
    return prepared


def catalogue_from_saved_configuration() -> SnapshotCatalogue:
    """Construct the saved catalogue for non-startup callers and test fixtures."""
    configuration = _configuration_from_settings()
    settings = _loader()._settings_for(configuration, snap_settings)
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
    return _loader().prepare_catalogue_configuration(
        path, remote=remote, base_settings=base_settings or snap_settings
    )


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
