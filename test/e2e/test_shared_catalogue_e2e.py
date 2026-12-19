"""Exercise shared-catalogue client mappings on one local machine."""

from types import SimpleNamespace

import pytest
from pylizlib.core.os.snap import SnapshotCatalogue, SnapshotSettings


@pytest.fixture
def shared_catalogue_setup(tmp_path):
    """Use a local directory as a shared catalogue and a separate client profile."""
    source = tmp_path / "captured-source"
    source.mkdir()
    (source / "settings.ini").write_text("shared snapshot data\n", encoding="utf-8")
    destination = tmp_path / "this-pc" / "settings"
    catalogue = SnapshotCatalogue(
        tmp_path / "shared-catalogue",
        SnapshotSettings(
            backup_path=tmp_path / "backups",
            client_state_directory=tmp_path / "private-client-state",
        ),
    )
    snapshot = catalogue.create_snapshot(
        snap_id="shared-e2e",
        name="Shared E2E snapshot",
        directory_paths=[source],
    )
    # Snapshot creation records this client's source path; clear it so the test exercises the mapping dialog.
    catalogue.set_client_paths(snapshot.id, {})
    return SimpleNamespace(
        catalogue=catalogue,
        snapshot=snapshot,
        destination=destination,
        source=source,
    )


@pytest.fixture
def dashboard_catalogue(shared_catalogue_setup):
    """Start Snappy against the one-client shared-catalogue fixture."""
    return shared_catalogue_setup.catalogue


def test_shared_catalogue_mapping_installs_to_this_client_path_e2e(
    running_dashboard, shared_catalogue_setup, monkeypatch, qtbot
):
    """Read the persisted mapping and complete an install to this profile's folder."""
    import snappy.controller.catalogue
    from snappy.view.client_paths_dialog import ClientPathsDialog

    dashboard = running_dashboard
    setup = shared_catalogue_setup
    errors = []
    completions = []
    mapping_dialogs = []

    def provide_mapping(dialog):
        dialog._edits[setup.snapshot.directories[0].folder_id].setText(str(setup.destination))
        mapping_dialogs.append(dialog)
        return True

    monkeypatch.setattr(snappy.controller.catalogue, "confirm_operation", lambda *_args: True)
    monkeypatch.setattr(ClientPathsDialog, "exec", provide_mapping)
    dashboard.model.signal_on_heavy_operation_error.connect(
        lambda title, message: errors.append((title, message))
    )
    dashboard.model.signal_on_update_complete.connect(lambda: completions.append(True))

    dashboard.catalogue.view.signal_install_requested.emit(setup.snapshot)
    qtbot.waitUntil(
        lambda: (
            len(completions) >= 4
            and (setup.destination / "settings.ini").read_text(encoding="utf-8")
            == "shared snapshot data\n"
        ),
        timeout=20000,
    )

    assert len(mapping_dialogs) == 1
    assert setup.catalogue.get_client_paths(setup.snapshot.id) == {
        setup.snapshot.directories[0].folder_id: setup.destination
    }
    assert not errors
    assert setup.destination in setup.catalogue.get_removable_paths(setup.snapshot.id)
