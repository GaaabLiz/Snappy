"""Exercise snapshot integrity verification from the catalogue workflow."""

import pytest


@pytest.mark.parametrize("corrupt", [False, True], ids=["valid", "corrupt"])
def test_snapshot_integrity_e2e(running_dashboard, monkeypatch, qtbot, corrupt):
    """Verify that the catalogue command reports a real manifest check's outcome."""
    from qfluentwidgets import InfoBar

    dashboard = running_dashboard
    workspace = dashboard.model.snap_catalogue
    snapshot = dashboard.cached_data.snapshots[0]

    if corrupt:
        stored_file = next(workspace.get_snap_directory_path(snapshot).rglob("settings.ini"))
        stored_file.write_text("tampered after capture\n", encoding="utf-8")

    successes = []
    errors = []
    phases = []
    monkeypatch.setattr(InfoBar, "success", lambda **kwargs: successes.append(kwargs))
    dashboard.model.signal_on_heavy_operation_error.connect(
        lambda title, message: errors.append((title, message))
    )
    dashboard.model.signal_on_update_started.connect(phases.append)

    with qtbot.waitSignal(dashboard.model.signal_on_update_complete, timeout=10000):
        dashboard.catalogue.view.signal_verify_integrity_requested.emit(snapshot)

    assert any("Verifying snapshot integrity" in phase for phase in phases)
    if corrupt:
        assert not successes
        assert len(errors) == 1
        assert "E2E snapshot" in errors[0][1]
    else:
        assert not errors
        assert len(successes) == 1
        assert "E2E snapshot" in successes[0]["content"]


def test_catalogue_delete_keeps_the_captured_local_folder_e2e(
    running_dashboard, local_snapshot_workspace, monkeypatch, qtbot
):
    """Delete a stored entry and confirm that its original source folder stays in place."""
    import snappy.controller.catalogue

    dashboard = running_dashboard
    workspace = local_snapshot_workspace
    monkeypatch.setattr(snappy.controller.catalogue, "confirm_operation", lambda *_args: True)

    with qtbot.waitSignal(dashboard.model.signal_on_update_complete, timeout=10000):
        dashboard.catalogue.view.signal_delete_requested.emit(workspace.snapshot)

    assert workspace.catalogue.get_by_id(workspace.snapshot.id) is None
    assert workspace.config_file.read_text(encoding="utf-8") == "Mode = Safe\nNeedle in config\n"
    assert dashboard.catalogue.model.count() == 0
