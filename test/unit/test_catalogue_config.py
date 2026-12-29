import json
import os
import stat
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

from pylizlib.core.os.filesystem.mounts import MountIdentity

from snappy.application.app import AppSettings
from snappy.core.catalogue import configuration as loading
from snappy.core.snap import (
    RemoteCatalogueIdentity,
    RemoteCatalogueMismatch,
    RemoteCatalogueUnavailable,
    RemoteIdentityUnavailable,
    RemoteShareMismatch,
    SnapshotBusyError,
    SnapshotSettings,
)
from snappy.model.catalogue import configuration as catalogue_config


def _identity():
    return RemoteCatalogueIdentity(
        "cifs",
        "//server/share",
        UUID("9c52d606-6ea4-4ff6-b397-bf0f3db6b404"),
    )


def test_share_permission_probe_creates_modifies_renames_reads_and_removes(tmp_path):
    catalogue_config._loader()._check_share_file_operations(tmp_path)

    assert list(tmp_path.iterdir()) == []


def test_private_client_state_is_profile_local_and_owner_only(monkeypatch, tmp_path):
    state_directory = tmp_path / "private-state"
    monkeypatch.setattr(catalogue_config, "PATH_CATALOGUE_CLIENT_STATE", state_directory)

    result = catalogue_config._loader()._settings_for(
        catalogue_config.CatalogueConfiguration(tmp_path, _identity()),
        SnapshotSettings(),
    )

    assert result.client_state_directory == state_directory
    assert state_directory.is_dir()
    if os.name != "nt":
        assert stat.S_IMODE(state_directory.stat().st_mode) == 0o700


def test_saved_remote_configuration_contains_path_protocol_source_and_uuid(monkeypatch, tmp_path):
    options = (
        AppSettings.catalogue_path,
        AppSettings.catalogue_remote_enabled,
        AppSettings.catalogue_remote_filesystem,
        AppSettings.catalogue_remote_source,
        AppSettings.catalogue_remote_id,
    )

    class _Settings:
        file = tmp_path / "settings.json"

        def __init__(self):
            self.values = {}

        def toDict(self):
            return {option.group: {} for option in options}

        def set(self, option, value, *, save):
            assert save is False
            self.values[(option.group, option.name)] = value

    settings = _Settings()
    monkeypatch.setattr(catalogue_config, "app_settings", settings)
    identity = _identity()
    path = tmp_path / "mounted-share" / "catalogue"
    configuration = catalogue_config.CatalogueConfiguration(path, identity)

    catalogue_config.save_catalogue_configuration(configuration)

    document = json.loads(settings.file.read_text(encoding="utf-8"))
    group = AppSettings.catalogue_path.group
    assert document[group][AppSettings.catalogue_path.name] == str(path)
    assert document[group][AppSettings.catalogue_remote_enabled.name] is True
    assert document[group][AppSettings.catalogue_remote_filesystem.name] == "cifs"
    assert document[group][AppSettings.catalogue_remote_source.name] == "//server/share"
    assert document[group][AppSettings.catalogue_remote_id.name] == identity.catalogue_id.hex
    assert len(settings.values) == len(options)


def test_existing_remote_catalogue_is_verified_before_permission_probe(monkeypatch, tmp_path):
    path = tmp_path / "catalogue"
    identity = _identity()
    configuration = catalogue_config.CatalogueConfiguration(path, identity)
    events = []
    prepared = catalogue_config.PreparedCatalogueConfiguration(
        configuration, object(), SnapshotSettings()
    )
    monkeypatch.setattr(
        loading,
        "get_mount_identity",
        lambda _path: MountIdentity("cifs", "//server/share"),
    )
    monkeypatch.setattr(catalogue_config, "_configuration_from_settings", lambda: configuration)
    monkeypatch.setattr(
        RemoteCatalogueIdentity,
        "verify",
        lambda _identity, _path: events.append("verify"),
    )
    monkeypatch.setattr(
        loading.CatalogueLoader,
        "_check_share_file_operations",
        lambda _self, _path: events.append("permission-probe"),
    )
    monkeypatch.setattr(
        loading.CatalogueLoader,
        "_open_catalogue",
        lambda *_args, **_kwargs: events.append("open") or prepared,
    )
    provision = Mock(side_effect=AssertionError("existing identity must not be provisioned"))
    monkeypatch.setattr(RemoteCatalogueIdentity, "provision", provision)

    result = catalogue_config.prepare_catalogue_configuration(path, remote=True)

    assert result is prepared
    assert events == ["verify", "permission-probe", "open"]
    provision.assert_not_called()


def test_new_remote_selection_provisions_only_during_explicit_configuration(monkeypatch, tmp_path):
    path = tmp_path / "catalogue"
    identity = _identity()
    events = []
    monkeypatch.setattr(
        loading,
        "get_mount_identity",
        lambda _path: MountIdentity("cifs", "//server/share"),
    )
    monkeypatch.setattr(
        catalogue_config,
        "_configuration_from_settings",
        lambda: catalogue_config.CatalogueConfiguration(tmp_path / "other"),
    )
    monkeypatch.setattr(
        loading.CatalogueLoader,
        "_check_share_file_operations",
        lambda _self, _path: events.append("permission-probe"),
    )

    def provision(_class, root, *, filesystem, source):
        events.append(("provision", root, filesystem, source))
        return identity

    monkeypatch.setattr(RemoteCatalogueIdentity, "provision", classmethod(provision))
    prepared = catalogue_config.PreparedCatalogueConfiguration(
        catalogue_config.CatalogueConfiguration(path, identity), object(), SnapshotSettings()
    )
    monkeypatch.setattr(
        loading.CatalogueLoader,
        "_open_catalogue",
        lambda _self, configuration, **_kwargs: events.append("open") or prepared,
    )

    result = catalogue_config.prepare_catalogue_configuration(path, remote=True)

    assert result is prepared
    assert events == [
        "permission-probe",
        ("provision", path, "cifs", "//server/share"),
        "open",
    ]


def test_remote_errors_are_presented_as_distinct_connection_states(tmp_path):
    identity = _identity()
    configuration = catalogue_config.CatalogueConfiguration(tmp_path, identity)
    try:
        try:
            raise PermissionError("access denied")
        except PermissionError as cause:
            raise RemoteCatalogueUnavailable("denied") from cause
    except RemoteCatalogueUnavailable as error:
        access_message = catalogue_config.catalogue_error_message(error, configuration)

    assert "permissions" in access_message
    assert "share" in catalogue_config.catalogue_error_message(
        RemoteShareMismatch("wrong mount"), configuration
    )
    assert identity.catalogue_id.hex in catalogue_config.catalogue_error_message(
        RemoteCatalogueMismatch("wrong uuid"), configuration
    )
    assert "unavailable" in catalogue_config.catalogue_error_message(
        RemoteCatalogueUnavailable("missing"), configuration
    )
    try:
        try:
            raise PermissionError("access denied")
        except PermissionError as cause:
            raise RemoteIdentityUnavailable("marker denied") from cause
    except RemoteIdentityUnavailable as error:
        identity_message = catalogue_config.catalogue_error_message(error, configuration)
    assert "cannot read" in identity_message
    assert "locked" in catalogue_config.catalogue_error_message(
        SnapshotBusyError("busy"), configuration
    )


def test_opening_saved_catalogue_does_not_provision_or_change_remote_identity(
    monkeypatch, tmp_path
):
    identity = _identity()
    configuration = catalogue_config.CatalogueConfiguration(tmp_path, identity)
    settings = SimpleNamespace(client_state_directory=tmp_path / "client-state")
    catalogue = SimpleNamespace(settings=settings, remote_identity=identity)
    prepared = catalogue_config.PreparedCatalogueConfiguration(configuration, catalogue, settings)
    monkeypatch.setattr(catalogue_config, "_configuration_from_settings", lambda: configuration)
    monkeypatch.setattr(
        loading.CatalogueLoader, "_open_catalogue", lambda *_args, **_kwargs: prepared
    )
    monkeypatch.setattr(catalogue_config, "snap_settings", settings)
    provision = Mock(side_effect=AssertionError("startup must not provision"))
    monkeypatch.setattr(RemoteCatalogueIdentity, "provision", provision)

    result = catalogue_config.open_configured_catalogue()

    assert result.catalogue is catalogue
    assert settings.client_state_directory is not None
    assert catalogue.settings is settings
    provision.assert_not_called()
